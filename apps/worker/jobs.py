"""One-process bounded worker scheduler orchestrating B-23, B-20, B-21, B-24 and mail."""

import json
import logging
import os
import re
import socket
import stat
import threading
from collections.abc import Callable
from datetime import date
from uuid import UUID, uuid4

from carepulse.appointments.cutoff import apply_selected_cutoff
from carepulse.compat.admission import is_compat_enabled
from carepulse.config import (
    ConfigError,
    FileRuntimeSettings,
    ServiceConfig,
    WorkerMailSettings,
    WorkerPushSettings,
    load_config,
    worker_cleanup_settings,
    worker_cutoff_settings,
    worker_mail_settings,
    worker_notification_settings,
    worker_push_settings,
)
from carepulse.db import create_db_engine
from carepulse.files.cleanup import CleanupTarget, cleanup_generation, cleanup_preflight
from carepulse.identity.contracts import ContractError
from carepulse.notifications.devices import PostgresPushAttemptStore
from carepulse.notifications.outbox import (
    NotificationPolicy,
    dispatch_one,
    enumerate_notification_tenants,
)
from carepulse.notifications.webpush import (
    PinnedWebPushProvider,
    PushDeliveryPolicy,
    PushTarget,
    PushTransportPolicy,
    send_push,
)
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError, SQLAlchemyError

_ALLOWED_POLL_DISPOSITIONS = frozenset(
    {"SENT", "NOT_DUE", "READY", "FAILED", "AMBIGUOUS", "STALE"}
)
_STALE_CUTOFF_SQLSTATES = frozenset({"23514", "40001", "42501", "P0002"})
_MAX_SOCKET_REPLY_BYTES = 128
_LOG = logging.getLogger(__name__)


class WorkerMailUnavailableError(RuntimeError):
    """Sanitized marker when the private worker-to-sender socket cannot serve a poll."""


def enumerate_due_cutoffs(
    engine: Engine, after: tuple[UUID, date] | None, limit: int
) -> list[tuple[UUID, date, int]]:
    """Return due (organization_id, service_date, policy_version) tuples in keyset order."""
    if type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError("Invalid cutoff discovery limit")
    after_tenant, after_day = after if after is not None else (None, None)
    with engine.begin() as connection:
        rows = connection.execute(
            text("""
                SELECT organization_id, service_date, policy_version
                FROM public.f01_b25_cutoff_selections(:after_tenant, :after_day, :limit)
            """),
            {"after_tenant": after_tenant, "after_day": after_day, "limit": limit},
        ).all()
    return [(row[0], row[1], int(row[2])) for row in rows]


def enumerate_cleanup_targets(
    engine: Engine, after: tuple[UUID, UUID] | None, cutoff_seconds: int, limit: int
) -> list[CleanupTarget]:
    """Discover eligible generations and resume the exact durable cleanup claimant."""
    if type(cutoff_seconds) is not int or not 1 <= cutoff_seconds <= 86_400:
        raise ValueError("Invalid cleanup discovery cutoff")
    if type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError("Invalid cleanup discovery limit")
    after_tenant, after_owner = after if after is not None else (None, None)
    with engine.begin() as connection:
        rows = connection.execute(
            text("""
                SELECT organization_id, owner_kind, owner_id, generation, claimant_id
                FROM public.f01_b27_cleanup_selections(
                    :after_tenant, :after_owner, :cutoff_seconds, :limit)
            """),
            {
                "after_tenant": after_tenant,
                "after_owner": after_owner,
                "cutoff_seconds": cutoff_seconds,
                "limit": limit,
            },
        ).all()
    return [
        CleanupTarget(row[0], row[1], row[2], int(row[3]), row[4] or uuid4())
        for row in rows
    ]


def enumerate_preflight_targets(
    engine: Engine, after: tuple[UUID, UUID] | None, limit: int
) -> list[tuple[CleanupTarget, UUID]]:
    """Discover exact preflight attempts, including their durable claimant."""
    if type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError("Invalid preflight cleanup discovery limit")
    after_tenant, after_attempt = after if after is not None else (None, None)
    with engine.begin() as connection:
        rows = connection.execute(
            text("""
                SELECT organization_id, owner_kind, owner_id, generation, attempt_id, claimant_id
                FROM public.f01_b27_preflight_selections(:after_tenant, :after_attempt, :limit)
            """),
            {
                "after_tenant": after_tenant,
                "after_attempt": after_attempt,
                "limit": limit,
            },
        ).all()
    return [
        (CleanupTarget(row[0], row[1], row[2], int(row[3]), row[5] or uuid4()), row[4])
        for row in rows
    ]


def enumerate_push_targets(
    engine: Engine, after: tuple[UUID, UUID] | None, limit: int
) -> list[PushTarget]:
    """Return bounded due Doctor-attendance (tenant, event, device) push targets."""
    if type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError("Invalid push discovery limit")
    after_tenant, after_owner = after if after is not None else (None, None)
    with engine.begin() as connection:
        rows = connection.execute(
            text("""
                SELECT organization_id, event_id, device_subscription_id
                FROM public.f01_b27_push_selections(:after_tenant, :after_owner, :limit)
            """),
            {"after_tenant": after_tenant, "after_owner": after_owner, "limit": limit},
        ).all()
    return [PushTarget(row[0], row[1], row[2]) for row in rows]


def _push_provider(settings: WorkerPushSettings) -> PinnedWebPushProvider:
    """Build the B-24 owner transport from the explicit synthetic VAPID configuration."""
    return PinnedWebPushProvider(
        settings.private_key_pem,
        settings.subject,
        PushTransportPolicy(
            settings.transport_timeout_seconds,
            settings.transport_ttl_seconds,
            settings.transport_vapid_expiry_seconds,
        ),
    )


def _validate_client_socket(mail_settings: WorkerMailSettings) -> None:
    if not hasattr(socket, "AF_UNIX"):
        raise WorkerMailUnavailableError("Unix sockets unavailable")
    path = mail_settings.socket_path
    if not path.is_absolute() or ".." in path.parts:
        raise WorkerMailUnavailableError("Invalid sender socket path")
    try:
        dir_info = os.lstat(path.parent)
        sock_info = os.lstat(path)
    except OSError as exc:
        raise WorkerMailUnavailableError("Sender socket unavailable") from exc
    if not stat.S_ISDIR(dir_info.st_mode) or stat.S_ISLNK(dir_info.st_mode):
        raise WorkerMailUnavailableError("Invalid sender socket directory")
    if not stat.S_ISSOCK(sock_info.st_mode) or stat.S_ISLNK(sock_info.st_mode):
        raise WorkerMailUnavailableError("Invalid sender socket target")
    if os.name == "posix" and (
        dir_info.st_uid != os.geteuid()
        or dir_info.st_mode & 0o077
        or sock_info.st_uid != os.geteuid()
        or sock_info.st_mode & 0o022
    ):
        raise WorkerMailUnavailableError("Unsafe sender socket permissions")


def poll_sender_once(mail_settings: WorkerMailSettings) -> str:
    """Submit a bounded poll request over the private Unix socket with no selectors."""
    _validate_client_socket(mail_settings)
    client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    client.settimeout(float(mail_settings.timeout_seconds))
    try:
        client.connect(str(mail_settings.socket_path))
        client.sendall(b'{"op":"poll"}\n')
        chunks: list[bytes] = []
        total = 0
        while True:
            chunk = client.recv(_MAX_SOCKET_REPLY_BYTES + 1)
            if not chunk:
                break
            total += len(chunk)
            if total > _MAX_SOCKET_REPLY_BYTES:
                raise WorkerMailUnavailableError("Oversized sender socket reply")
            chunks.append(chunk)
            if b"\n" in chunk:
                break
        raw = b"".join(chunks).split(b"\n", 1)[0]
        parsed = json.loads(raw.decode("ascii"))
    except (
        OSError,
        TimeoutError,
        UnicodeError,
        json.JSONDecodeError,
        ValueError,
    ) as exc:
        raise WorkerMailUnavailableError("Sender socket communication failed") from exc
    finally:
        client.close()
    if not isinstance(parsed, dict) or set(parsed) != {"disposition"}:
        raise WorkerMailUnavailableError("Invalid sender socket disposition")
    disposition = parsed["disposition"]
    if disposition not in _ALLOWED_POLL_DISPOSITIONS:
        raise WorkerMailUnavailableError("Sender unavailable")
    return disposition


class WorkerScheduler:
    """Coordinate bounded worker orchestration without duplicating owner rules."""

    def __init__(
        self,
        shutdown_event: threading.Event | None = None,
        *,
        engine: Engine | None = None,
    ):
        self.shutdown_event = shutdown_event or threading.Event()
        self._engine = engine
        self._owns_engine = engine is None
        self._notification_after: UUID | None = None
        self._cutoff_after: tuple[UUID, date] | None = None
        self._cleanup_after: tuple[UUID, UUID] | None = None
        self._preflight_after: tuple[UUID, UUID] | None = None
        self._push_after: tuple[UUID, UUID] | None = None

    def _ensure_engine(self, config: ServiceConfig) -> Engine:
        if self._engine is None:
            self._engine = create_db_engine(config)
            self._owns_engine = True
        return self._engine

    def _run_notifications(
        self,
        engine: Engine,
        config: ServiceConfig,
        on_heartbeat: Callable[[], None] | None,
    ) -> int:
        try:
            settings = worker_notification_settings(config)
        except ConfigError:
            return 0
        policy = NotificationPolicy(
            lease_seconds=settings.lease_seconds,
            max_attempts=settings.max_attempts,
            retry_seconds=settings.retry_seconds,
        )
        tenants = enumerate_notification_tenants(
            engine, self._notification_after, settings.batch_limit
        )
        if not tenants and self._notification_after is not None:
            self._notification_after = None
            tenants = enumerate_notification_tenants(engine, None, settings.batch_limit)
        processed = 0
        for organization_id in tenants:
            if self.shutdown_event.is_set():
                break
            self._notification_after = organization_id
            dispatch_one(engine, organization_id, policy)
            processed += 1
            if on_heartbeat is not None:
                on_heartbeat()
        if len(tenants) < settings.batch_limit and not self.shutdown_event.is_set():
            self._notification_after = None
        return processed

    def _run_cutoffs(
        self,
        engine: Engine,
        config: ServiceConfig,
        on_heartbeat: Callable[[], None] | None,
    ) -> int:
        try:
            settings = worker_cutoff_settings(config)
        except ConfigError:
            return 0
        selections = enumerate_due_cutoffs(
            engine, self._cutoff_after, settings.batch_limit
        )
        if not selections and self._cutoff_after is not None:
            self._cutoff_after = None
            selections = enumerate_due_cutoffs(engine, None, settings.batch_limit)
        applied = 0
        for organization_id, service_date, policy_version in selections:
            if self.shutdown_event.is_set():
                break
            self._cutoff_after = (organization_id, service_date)
            try:
                applied += apply_selected_cutoff(
                    engine, organization_id, service_date, policy_version
                )
            except DBAPIError as exc:
                sqlstate = getattr(exc.orig, "sqlstate", None)
                if sqlstate not in _STALE_CUTOFF_SQLSTATES:
                    raise
            if on_heartbeat is not None:
                on_heartbeat()
        if len(selections) < settings.batch_limit and not self.shutdown_event.is_set():
            self._cutoff_after = None
        return applied

    def _run_cleanup(
        self,
        engine: Engine,
        config: ServiceConfig,
        on_heartbeat: Callable[[], None] | None,
    ) -> int:
        try:
            settings = worker_cleanup_settings(config)
        except ConfigError:
            return 0
        targets = enumerate_cleanup_targets(
            engine, self._cleanup_after, settings.lease_seconds, settings.batch_limit
        )
        if not targets and self._cleanup_after is not None:
            self._cleanup_after = None
            targets = enumerate_cleanup_targets(
                engine, None, settings.lease_seconds, settings.batch_limit
            )
        disposed = 0
        for target in targets:
            if self.shutdown_event.is_set():
                break
            self._cleanup_after = (target.organization_id, target.owner_id)
            # The B-21 owner keeps every eligibility and fencing rule; a denied
            # claim only marks this candidate not disposable in this tick.
            try:
                cleanup_generation(
                    engine,
                    FileRuntimeSettings(
                        settings.root,
                        settings.lease_seconds,
                        settings.scan_timeout_seconds,
                        settings.disposal_enabled,
                    ),
                    target,
                )
            except ContractError:
                continue
            disposed += 1
            if on_heartbeat is not None:
                on_heartbeat()
        if len(targets) < settings.batch_limit and not self.shutdown_event.is_set():
            self._cleanup_after = None
        return disposed

    def _run_preflight_cleanup(
        self,
        engine: Engine,
        config: ServiceConfig,
        on_heartbeat: Callable[[], None] | None,
    ) -> int:
        try:
            settings = worker_cleanup_settings(config)
        except ConfigError:
            return 0
        if not settings.disposal_enabled or self.shutdown_event.is_set():
            return 0
        targets = enumerate_preflight_targets(
            engine, self._preflight_after, settings.batch_limit
        )
        if not targets and self._preflight_after is not None:
            self._preflight_after = None
            targets = enumerate_preflight_targets(engine, None, settings.batch_limit)
        runtime = FileRuntimeSettings(
            settings.root,
            settings.lease_seconds,
            settings.scan_timeout_seconds,
            settings.disposal_enabled,
        )
        disposed = 0
        for target, attempt_id in targets:
            if self.shutdown_event.is_set():
                break
            self._preflight_after = (target.organization_id, attempt_id)
            try:
                cleanup_preflight(engine, runtime, target, attempt_id)
            except ContractError:
                continue
            disposed += 1
            if on_heartbeat is not None:
                on_heartbeat()
        if len(targets) < settings.batch_limit and not self.shutdown_event.is_set():
            self._preflight_after = None
        return disposed

    def _run_push(
        self,
        engine: Engine,
        config: ServiceConfig,
        on_heartbeat: Callable[[], None] | None,
    ) -> int:
        try:
            settings = worker_push_settings(config)
        except ConfigError:
            return 0
        try:
            provider = _push_provider(settings)
        except (ConfigError, ValueError, OSError):
            # A missing or invalid synthetic VAPID configuration only disables
            # push scheduling for this tick; the worker keeps serving owners.
            return 0
        store = PostgresPushAttemptStore(engine)
        policy = PushDeliveryPolicy(
            NotificationPolicy(
                settings.lease_seconds,
                settings.max_attempts,
                settings.retry_seconds,
            ),
            config.policy.session_idle_minutes,
        )
        targets = enumerate_push_targets(engine, self._push_after, settings.batch_limit)
        if not targets and self._push_after is not None:
            self._push_after = None
            targets = enumerate_push_targets(engine, None, settings.batch_limit)
        attempted = 0
        for target in targets:
            if self.shutdown_event.is_set():
                break
            self._push_after = (target.organization_id, target.device_subscription_id)
            # The B-24 owner keeps every claim, consent and outcome rule.
            if send_push(store, target, policy, provider) != "NO_WORK":
                attempted += 1
            if on_heartbeat is not None:
                on_heartbeat()
        if len(targets) < settings.batch_limit and not self.shutdown_event.is_set():
            self._push_after = None
        return attempted

    def _run_mail_poll(
        self, config: ServiceConfig, on_heartbeat: Callable[[], None] | None
    ) -> str | None:
        if not config.mail_enabled or self.shutdown_event.is_set():
            return None
        try:
            mail_settings = worker_mail_settings(config)
            disposition = poll_sender_once(mail_settings)
        except (ConfigError, WorkerMailUnavailableError):
            return None
        if on_heartbeat is not None:
            on_heartbeat()
        return disposition

    def run_tick(
        self,
        config: ServiceConfig | None = None,
        *,
        on_heartbeat: Callable[[], None] | None = None,
    ) -> dict[str, object]:
        """Run one bounded tick across enabled notification, cutoff, and mail owners."""
        active_config = config or load_config("worker")
        if is_compat_enabled() or self.shutdown_event.is_set():
            return {
                "notifications": 0,
                "cutoffs": 0,
                "cleanup": 0,
                "push": 0,
                "mail": None,
            }
        engine = self._ensure_engine(active_config)
        notifications = 0
        cutoffs = 0
        cleanup = 0
        push = 0
        try:
            notifications = self._run_notifications(engine, active_config, on_heartbeat)
        except SQLAlchemyError as exc:
            sqlstate = getattr(getattr(exc, "orig", None), "sqlstate", None)
            _LOG.warning(
                "Worker notification tick unavailable sqlstate=%s",
                sqlstate
                if isinstance(sqlstate, str) and re.fullmatch(r"[A-Z0-9]{5}", sqlstate)
                else "unavailable",
            )
        try:
            cutoffs = self._run_cutoffs(engine, active_config, on_heartbeat)
        except SQLAlchemyError:
            _LOG.warning("Worker cutoff tick unavailable")
        try:
            cleanup = self._run_cleanup(engine, active_config, on_heartbeat)
        except SQLAlchemyError:
            _LOG.warning("Worker cleanup tick unavailable")
        try:
            cleanup += self._run_preflight_cleanup(engine, active_config, on_heartbeat)
        except SQLAlchemyError:
            _LOG.warning("Worker preflight cleanup tick unavailable")
        try:
            push = self._run_push(engine, active_config, on_heartbeat)
        except SQLAlchemyError:
            _LOG.warning("Worker push tick unavailable")
        mail_disposition = self._run_mail_poll(active_config, on_heartbeat)
        return {
            "notifications": notifications,
            "cutoffs": cutoffs,
            "cleanup": cleanup,
            "push": push,
            "mail": mail_disposition,
        }

    def close(self) -> None:
        if self._engine is not None and self._owns_engine:
            self._engine.dispose()
        self._engine = None
