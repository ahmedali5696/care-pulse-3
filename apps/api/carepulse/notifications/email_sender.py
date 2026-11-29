"""D-09 claim/reclaim/send invocation: one-shot CLI or bounded Unix-socket worker server."""

import argparse
import json
import os
import signal
import socket
import stat
import subprocess
import threading
from contextlib import suppress
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from uuid import UUID

from sqlalchemy import URL, create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from carepulse.compat.admission import (
    CompatAdmissionError,
    CompatRuntimeConfig,
    acquire_invocation_permit,
    is_compat_enabled,
    record_attempt_disposition,
    release_invocation_permit,
)
from carepulse.config import ConfigError, load_config
from carepulse.notifications.evidence import (
    ClaimedJob,
    ClaimPolicy,
    JobOutcome,
    _supports_handoff_fence,
    claim_delivery_job,
    confirm_delivery_handoff_fence,
    finish_delivery_job,
    get_claimed_delivery_material,
    readback_delivery_settlement,
    record_delivery_handoff_fence,
)

_NODE = "/usr/local/bin/node"
_ADAPTER = "/srv/apps/web/mail/send-job.ts"
_DEFAULT_SOCKET_PATH = Path("/run/carepulse-mail/worker.sock")
_MAX_SOCKET_REQUEST_BYTES = 128
_SOCKET_IO_TIMEOUT_SECONDS = 2.0
_ALLOWED_DISPOSITIONS = frozenset(
    {"SENT", "NOT_DUE", "READY", "FAILED", "AMBIGUOUS", "STALE"}
)


@dataclass(frozen=True)
class SenderSettings:
    policy: ClaimPolicy
    timeout_seconds: int
    retry_seconds: int
    connection_url: URL


def _settings() -> SenderSettings:
    config = load_config("sender")
    if not config.mail_enabled:
        raise ConfigError("Sender requires configured mail")
    url = URL.create(
        "postgresql+psycopg",
        username=config.db_user,
        password=config.db_password,
        host=config.db_host,
        port=config.db_port,
        database=config.db_name,
    )
    return SenderSettings(
        ClaimPolicy(
            timedelta(seconds=config.delivery_lease_seconds),
            config.delivery_max_attempts,
        ),
        config.delivery_attempt_timeout_seconds,
        config.delivery_retry_seconds,
        url,
    )


def _sender_tenant_batch_limit() -> int:
    raw = os.environ.get("CP_SENDER_TENANT_BATCH_LIMIT", "")
    if not raw or not raw.isascii() or not raw.isdecimal():
        raise ConfigError("Invalid or missing CP_SENDER_TENANT_BATCH_LIMIT")
    limit = int(raw)
    if not 1 <= limit <= 1000:
        raise ConfigError("Invalid or missing CP_SENDER_TENANT_BATCH_LIMIT")
    return limit


def _tenant(connection, organization_id: UUID, attempt_id: str | None = None) -> None:
    connection.execute(
        text("SELECT set_config('app.organization_id', :tenant, true)"),
        {"tenant": str(organization_id)},
    )
    if attempt_id is not None:
        connection.execute(
            text("SELECT set_config('app.compat_attempt_id', :attempt, true)"),
            {"attempt": attempt_id},
        )


def _material_payload(
    connection, claim: ClaimedJob
) -> tuple[bytes, float, bool] | None:
    material = get_claimed_delivery_material(connection, claim)
    if material is None:
        return None
    committed = (
        connection.execute(
            text("""
            SELECT j.id, j.proof_reference, j.purpose, j.organization_id,
                   j.recipient, j.proof_expires_at, j.template,
                   COALESCE(i.proof_digest,
                     CASE WHEN j.verification_id IS NOT NULL AND
                               j.proof_reference ~ '^[a-f0-9]{64}$'
                          THEN j.proof_reference END) AS verifier_digest,
                   EXTRACT(EPOCH FROM (j.lease_expires_at - clock_timestamp())) AS remaining
            FROM public.delivery_jobs j
            LEFT JOIN public.invitations i ON i.id = j.invitation_id
            WHERE j.id = :job AND j.claim_owner = :owner
              AND j.claim_generation = :generation
        """),
            {"job": claim.id, "owner": claim.owner, "generation": claim.generation},
        )
        .mappings()
        .one_or_none()
    )
    if committed is None or committed["verifier_digest"] is None:
        raise ConfigError("Missing committed delivery verifier")
    payload = {
        "context": {
            "job_id": str(committed["id"]),
            "proof_reference": committed["proof_reference"],
            "purpose": committed["purpose"],
            "tenant_id": str(committed["organization_id"]),
            "committed_recipient": committed["recipient"],
            "expiry_epoch_ms": str(
                int(committed["proof_expires_at"].timestamp() * 1000)
            ),
        },
        "material": {
            "version": material["format_version"],
            "key_id": material["delivery_key_id"],
            "ciphertext_base64url": material["ciphertext_base64url"],
        },
        "verifier_digest": committed["verifier_digest"],
        "template": committed["template"],
    }
    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode(
        "utf-8"
    )
    if len(encoded) > 4096:
        raise ConfigError("Oversized committed delivery request")
    return encoded, float(committed["remaining"]), _supports_handoff_fence(connection)


def _node_call(input_bytes: bytes | None, timeout: float) -> str:
    """Invoke Node transport and distinguish SENT, NOT_SENT, and AMBIGUOUS (T035)."""
    command = [_NODE, _ADAPTER]
    if input_bytes is None:
        command.append("--check")
    try:
        completed = subprocess.run(
            command,
            input=input_bytes,
            capture_output=True,
            timeout=timeout,
            check=False,
        )
        if completed.returncode == 0 and completed.stdout == b"SENT\n":
            return "SENT"
        if b"NOT_SENT" in completed.stderr or (
            input_bytes is None and completed.returncode != 0
        ):
            return "NOT_SENT"
        return "AMBIGUOUS"
    except subprocess.TimeoutExpired:
        return "AMBIGUOUS"
    except OSError:
        return "NOT_SENT"


def _build_finish_outcome(
    connection, claim: ClaimedJob, sent: bool, settings: SenderSettings
) -> JobOutcome:
    if sent:
        return JobOutcome("SENT", detail="SMTP_ACCEPTED")
    attempts = connection.scalar(
        text("SELECT attempts FROM public.delivery_jobs WHERE id = :job"),
        {"job": claim.id},
    )
    if attempts is not None and attempts >= settings.policy.max_attempts:
        return JobOutcome("FAILED", detail="ATTEMPTS_EXHAUSTED")
    retry_at = connection.scalar(
        text("SELECT clock_timestamp() + (:seconds * interval '1 second')"),
        {"seconds": settings.retry_seconds},
    )
    return JobOutcome("READY", not_before=retry_at, detail="RETRY_SCHEDULED")


def _fence_before_handoff(
    engine, organization_id: UUID, claim: ClaimedJob
) -> tuple[str | None, float]:
    """Commit and confirm the durable pre-handoff fence before external transport."""
    with engine.begin() as connection:
        _tenant(connection, organization_id)
        if not record_delivery_handoff_fence(connection, claim):
            return "STALE", 0.0
    with engine.begin() as observer:
        _tenant(observer, organization_id)
        confirmed = confirm_delivery_handoff_fence(observer, organization_id, claim)
        if confirmed is None:
            persisted = readback_delivery_settlement(observer, organization_id, claim)
            if (
                persisted is not None
                and persisted.get("handoff_generation") == claim.generation
            ):
                return "AMBIGUOUS", 0.0
            return "STALE", 0.0
    return None, confirmed


def _readback_finish_committed(
    engine, organization_id: UUID, claim: ClaimedJob, outcome: JobOutcome
) -> bool:
    with engine.begin() as observer:
        _tenant(observer, organization_id)
        row = readback_delivery_settlement(observer, organization_id, claim)
    return bool(
        row is not None
        and row["claim_generation"] == claim.generation
        and row["claim_owner"] is None
        and row.get("handoff_generation") is None
        and row["state"] == outcome.state
        and (outcome.state != "READY" or row["not_before"] == outcome.not_before)
    )


def send_one_job(
    organization_id: UUID, job_id: UUID | None, settings: SenderSettings
) -> str:
    """Commit claim before Node; finish only if D-09 still owns the generation."""
    if _node_call(None, settings.timeout_seconds) != "SENT":
        raise ConfigError("Sender key or transport configuration unavailable")
    engine = create_engine(settings.connection_url, hide_parameters=True)
    permit = None
    permit_conn = None
    final_disposition = "UNKNOWN"
    claimed_job_id: str | None = str(job_id) if job_id else None
    claimed_lease_gen: int | None = None
    try:
        if is_compat_enabled():
            compat_cfg = CompatRuntimeConfig.from_env("sender")
            assert compat_cfg is not None
            permit, permit_conn = acquire_invocation_permit(
                engine,
                config=compat_cfg,
                expected_login="carepulse_sender",
                invocation_class="sender_claim",
                correlation_id=str(job_id) if job_id else f"org:{organization_id}",
                record_attempt=True,
            )
        with engine.begin() as connection:
            _tenant(connection, organization_id, permit.attempt_id if permit else None)
            claim = claim_delivery_job(connection, settings.policy, job_id)
            if claim is not None and permit is not None:
                connection.execute(
                    text("""
                        SELECT compat_control.record_own_attempt(
                            :aid, :tid, :epoch, :generation, 'sender',
                            'sender_claim', :job, :lease, 'PENDING'
                        )
                    """),
                    {
                        "aid": permit.attempt_id,
                        "tid": permit.target_id,
                        "epoch": permit.owner_epoch,
                        "generation": permit.generation,
                        "job": str(claim.id),
                        "lease": claim.generation,
                    },
                )
        if claim is None:
            final_disposition = "NOT_SENT"
            return "NOT_DUE"
        claimed_job_id = str(claim.id)
        claimed_lease_gen = claim.generation
        with engine.begin() as connection:
            _tenant(connection, organization_id)
            material = _material_payload(connection, claim)
        if material is None:
            final_disposition = "NOT_SENT"
            return "STALE"
        payload, seconds_remaining, supports_fence = material
        if supports_fence:
            fence_error, confirmed_remaining = _fence_before_handoff(
                engine, organization_id, claim
            )
            if fence_error is not None:
                final_disposition = (
                    "UNKNOWN" if fence_error == "AMBIGUOUS" else "NOT_SENT"
                )
                return fence_error
            seconds_remaining = confirmed_remaining
        deadline = min(float(settings.timeout_seconds), seconds_remaining - 0.5)
        transport_status = (
            _node_call(payload, deadline) if deadline > 0 else "AMBIGUOUS"
        )
        if transport_status == "AMBIGUOUS":
            # Never auto-retry, discard material, or count ambiguous ack as settled (T035).
            final_disposition = "UNKNOWN"
            return "AMBIGUOUS"
        sent = transport_status == "SENT"
        outcome: JobOutcome | None = None
        updated = False
        try:
            with engine.begin() as connection:
                _tenant(connection, organization_id)
                outcome = _build_finish_outcome(connection, claim, sent, settings)
                updated = finish_delivery_job(connection, claim, outcome)
        except SQLAlchemyError:
            if outcome is not None and _readback_finish_committed(
                engine, organization_id, claim, outcome
            ):
                final_disposition = "SENT" if sent else "NOT_SENT"
                return outcome.state
            raise
        if not updated or outcome is None:
            if not sent:
                final_disposition = "NOT_SENT"  # Transport was definitely absent.
            return "STALE"
        # Independent readback using only the sender's column-scoped SELECT grants.
        # An acknowledged finish does not prove the transaction committed.
        if _readback_finish_committed(engine, organization_id, claim, outcome):
            final_disposition = "SENT" if sent else "NOT_SENT"
        return outcome.state
    except Exception:
        if claimed_lease_gen is not None:
            final_disposition = "UNKNOWN"
        raise
    finally:
        if permit is not None and permit_conn is not None:
            try:
                record_attempt_disposition(
                    permit_conn,
                    permit,
                    invocation_class="sender_claim",
                    disposition=final_disposition,  # type: ignore[arg-type]
                    correlation_id=claimed_job_id,
                    lease_generation=claimed_lease_gen,
                )
            except CompatAdmissionError:
                pass
            release_invocation_permit(permit_conn, permit)
        engine.dispose()


def enumerate_sender_tenants(engine, after: UUID | None, limit: int) -> list[UUID]:
    """Return eligible provisioning or active tenant IDs in keyset order."""
    if type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError("Invalid sender tenant limit")
    with engine.begin() as connection:
        return list(
            connection.scalars(
                text(
                    "SELECT organization_id FROM public.f01_b25_sender_tenants(:after, :limit)"
                ),
                {"after": after, "limit": limit},
            )
        )


def _unique_json_pairs(pairs: list[tuple[str, object]]) -> dict:
    parsed = {}
    for key, value in pairs:
        if key in parsed:
            raise ValueError("Duplicate request field")
        parsed[key] = value
    return parsed


def parse_worker_socket_request(raw: bytes) -> str | None:
    """Validate bounded socket requests; disallow tenant, job, or material selectors."""
    if not 0 < len(raw) <= _MAX_SOCKET_REQUEST_BYTES:
        return None
    try:
        parsed = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_json_pairs)
    except (UnicodeError, json.JSONDecodeError, ValueError):
        return None
    if not isinstance(parsed, dict) or set(parsed) != {"op"}:
        return None
    operation = parsed.get("op")
    return operation if operation in ("health", "poll") else None


def handle_worker_poll(
    engine,
    settings: SenderSettings,
    after_tenant: UUID | None,
    batch_limit: int,
) -> tuple[str, UUID | None]:
    """Fairly cycle eligible tenants and dispatch at most one bounded poll unit."""
    tenants = enumerate_sender_tenants(engine, after_tenant, batch_limit)
    if not tenants and after_tenant is not None:
        after_tenant = None
        tenants = enumerate_sender_tenants(engine, None, batch_limit)
    cursor = after_tenant
    for tenant_id in tenants:
        cursor = tenant_id
        disposition = send_one_job(tenant_id, None, settings)
        if disposition != "NOT_DUE":
            return (
                disposition if disposition in _ALLOWED_DISPOSITIONS else "UNAVAILABLE"
            ), cursor
    next_cursor = None if len(tenants) < batch_limit else cursor
    return "NOT_DUE", next_cursor


def _validate_socket_directory(directory: Path) -> None:
    if not directory.is_absolute() or ".." in directory.parts:
        raise ConfigError("Invalid sender socket path")
    info = os.lstat(directory)
    if (
        not stat.S_ISDIR(info.st_mode)
        or stat.S_ISLNK(info.st_mode)
        or (
            os.name == "posix" and (info.st_uid != os.geteuid() or info.st_mode & 0o077)
        )
    ):
        raise ConfigError("Unsafe sender socket directory")


def _prepare_unix_socket(socket_path: Path):
    if not hasattr(socket, "AF_UNIX"):
        raise ConfigError("Unix sockets unavailable")
    if socket_path.is_symlink():
        raise ConfigError("Invalid sender socket symlink")
    _validate_socket_directory(socket_path.parent)
    try:
        existing = os.lstat(socket_path)
    except FileNotFoundError:
        existing = None
    if existing is not None:
        if not stat.S_ISSOCK(existing.st_mode) or (
            os.name == "posix" and existing.st_uid != os.geteuid()
        ):
            raise ConfigError("Unsafe existing socket path")
        socket_path.unlink()
    previous_umask = os.umask(0o077)
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        server.bind(str(socket_path))
        os.chmod(socket_path, 0o600)
        server.listen(8)
        server.settimeout(0.5)
    except Exception:
        server.close()
        raise
    finally:
        os.umask(previous_umask)
    return server


def _read_bounded_request(client: socket.socket) -> bytes:
    client.settimeout(_SOCKET_IO_TIMEOUT_SECONDS)
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = client.recv(_MAX_SOCKET_REQUEST_BYTES + 1)
        if not chunk:
            break
        total += len(chunk)
        if total > _MAX_SOCKET_REQUEST_BYTES:
            return b""
        chunks.append(chunk)
        if b"\n" in chunk:
            break
    return b"".join(chunks).split(b"\n", 1)[0]


def _probe_sender_health(engine, settings: SenderSettings) -> str:
    if _node_call(None, min(float(settings.timeout_seconds), 2.0)) != "SENT":
        return "UNAVAILABLE"
    with engine.connect() as connection:
        connection.execute(text("SET LOCAL statement_timeout = 1500"))
        if connection.scalar(text("SELECT 1")) != 1:
            return "UNAVAILABLE"
    return "READY"


def _handle_socket_client(
    client: socket.socket,
    engine,
    settings: SenderSettings,
    after_tenant: UUID | None,
    batch_limit: int,
) -> UUID | None:
    try:
        op = parse_worker_socket_request(_read_bounded_request(client))
    except OSError:
        return after_tenant
    if op is None:
        disposition = "DENIED"
    elif op == "health":
        try:
            disposition = _probe_sender_health(engine, settings)
        except (ConfigError, SQLAlchemyError, OSError):
            disposition = "UNAVAILABLE"
    else:
        try:
            disposition, after_tenant = handle_worker_poll(
                engine, settings, after_tenant, batch_limit
            )
        except (
            CompatAdmissionError,
            ConfigError,
            SQLAlchemyError,
            OSError,
            ValueError,
        ):
            disposition = "UNAVAILABLE"
    # A timed-out worker must not stop the sender or undo durable settlement.
    with suppress(OSError):
        client.sendall(json.dumps({"disposition": disposition}).encode("ascii") + b"\n")
    return after_tenant


def serve_worker_requests(
    socket_path: Path,
    batch_limit: int,
    *,
    stop_event: threading.Event | None = None,
) -> None:
    """Serve bounded poll/health requests from the local worker over a private socket."""
    settings = _settings()
    if _node_call(None, settings.timeout_seconds) != "SENT":
        raise ConfigError("Sender key or transport configuration unavailable")
    stop = stop_event or threading.Event()
    if threading.current_thread() is threading.main_thread():
        for sig in (signal.SIGINT, signal.SIGTERM):
            with suppress(ValueError, OSError):
                signal.signal(sig, lambda _signum, _frame: stop.set())
    engine = create_engine(settings.connection_url, hide_parameters=True)
    server = _prepare_unix_socket(socket_path)
    after_tenant: UUID | None = None
    try:
        while not stop.is_set():
            try:
                client, _ = server.accept()
            except TimeoutError:
                continue
            with client:
                after_tenant = _handle_socket_client(
                    client, engine, settings, after_tenant, batch_limit
                )
    finally:
        server.close()
        with suppress(OSError):
            socket_path.unlink()
        engine.dispose()


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Nonclinical email sender: one-shot CLI or bounded socket server"
    )
    parser.add_argument("--serve-worker", action="store_true")
    parser.add_argument("--socket-path", type=Path, default=_DEFAULT_SOCKET_PATH)
    parser.add_argument("--organization-id", type=UUID)
    parser.add_argument(
        "--job-id", type=UUID, help="Optional exact committed delivery job"
    )
    return parser


def main() -> int:
    args = _build_parser().parse_args()
    try:
        if args.serve_worker:
            if args.organization_id is not None or args.job_id is not None:
                raise ConfigError("Conflicting sender CLI options")
            serve_worker_requests(args.socket_path, _sender_tenant_batch_limit())
            return 0
        if args.organization_id is None:
            raise ConfigError(
                "Sender mode requires --organization-id or --serve-worker"
            )
        print(send_one_job(args.organization_id, args.job_id, _settings()))
        return 0
    except (
        CompatAdmissionError,
        ConfigError,
        SQLAlchemyError,
        OSError,
        ValueError,
        TypeError,
        KeyError,
    ):
        print("Delivery unavailable")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
