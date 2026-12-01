"""Fail-closed, server-only configuration shared by the API and worker.

Development and test require an explicitly marked synthetic policy. Production
policy numerics are not approved, so production startup is deliberately denied.
No configuration or secret value is included in exception messages or reprs.
"""

import json
import os
import re
import stat
from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

type Consumer = Literal["api", "worker", "operator", "sender"]

_MAX_POLICY_BYTES = 65_536
_MAX_SECRET_BYTES = 8_192
_MAX_POLICY_INTEGER = 2_147_483_647
_POLICY_NUMBERS = (
    "session_idle_minutes",
    "session_absolute_minutes",
    "login_max_attempts",
    "login_window_minutes",
    "recovery_max_attempts",
    "recovery_window_minutes",
    "invitation_expiry_minutes",
    "reset_expiry_minutes",
    "doctor_confirmation_expiry_minutes",
    "signed_request_freshness_seconds",
    "signed_request_max_skew_seconds",
    "download_grant_expiry_seconds",
    "sse_poll_interval_ms",
    "sse_batch_limit",
    "sse_max_auth_recheck_interval_ms",
)
_FILE_POLICY_KEYS = frozenset(
    {
        "allowed_extensions",
        "allowed_mime_types",
        "allowed_classes",
        "max_file_bytes",
        "max_files_per_record",
        "max_total_storage_bytes_per_record",
        "scanner_required",
        "quarantine_on_failure",
    }
)
_EXTENSION = re.compile(r"\.[a-z0-9]+(?:[a-z0-9_-]*[a-z0-9])?\Z")
_MIME = re.compile(r"[a-z0-9][a-z0-9!#$&^_.+-]*/[a-z0-9][a-z0-9!#$&^_.+-]*\Z")
_CLASS = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*\Z")
_HOST_LABEL = re.compile(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\Z")
_SIGNING_KEY_ID = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")
_DELIVERY_KEY_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z")


class ConfigError(RuntimeError):
    """Configuration was rejected; diagnostic strings never contain values."""


@dataclass(frozen=True, slots=True, repr=False)
class FilePolicy:
    allowed_extensions: tuple[str, ...]
    allowed_mime_types: tuple[str, ...]
    allowed_classes: tuple[str, ...]
    max_file_bytes: int
    max_files_per_record: int
    max_total_storage_bytes_per_record: int
    scanner_required: bool
    quarantine_on_failure: bool


@dataclass(frozen=True, slots=True, repr=False)
class SecurityPolicy:
    session_idle_minutes: int
    session_absolute_minutes: int
    login_max_attempts: int
    login_window_minutes: int
    recovery_max_attempts: int
    recovery_window_minutes: int
    invitation_expiry_minutes: int
    reset_expiry_minutes: int
    doctor_confirmation_expiry_minutes: int
    signed_request_freshness_seconds: int
    signed_request_max_skew_seconds: int
    download_grant_expiry_seconds: int
    sse_poll_interval_ms: int
    sse_batch_limit: int
    sse_max_auth_recheck_interval_ms: int
    file_policy: FilePolicy


@dataclass(frozen=True, slots=True, repr=False)
class Endpoint:
    host: str
    port: int


@dataclass(frozen=True, slots=True, repr=False)
class ServiceConfig:
    environment: Literal["development", "test"]
    policy: SecurityPolicy
    db_host: str
    db_port: int
    db_name: str
    db_user: str
    db_password: str
    file_encryption_key: str | None
    service_key: str | None
    signing_key_id: str | None
    mail_enabled: bool
    scan_enabled: bool
    mail: Endpoint | None
    scan: Endpoint | None
    operator_secret: str | None = None
    delivery_public_key_pem: bytes | None = None
    delivery_key_id: str | None = None
    delivery_private_key_path: str | None = None
    delivery_lease_seconds: int | None = None
    delivery_attempt_timeout_seconds: int | None = None
    delivery_max_attempts: int | None = None
    delivery_retry_seconds: int | None = None
    mail_base_url: str | None = None
    gate_db_password: str | None = None


@dataclass(frozen=True, slots=True, repr=False)
class FileRuntimeSettings:
    root: Path
    lease_seconds: int
    scan_timeout_seconds: int
    disposal_enabled: bool


@dataclass(frozen=True, slots=True, repr=False)
class WorkerNotificationSettings:
    batch_limit: int
    lease_seconds: int
    max_attempts: int
    retry_seconds: int


@dataclass(frozen=True, slots=True, repr=False)
class WorkerCutoffSettings:
    batch_limit: int


@dataclass(frozen=True, slots=True, repr=False)
class WorkerMailSettings:
    socket_path: Path
    timeout_seconds: int


@dataclass(frozen=True, slots=True, repr=False)
class WorkerCleanupSettings:
    root: Path
    lease_seconds: int
    scan_timeout_seconds: int
    disposal_enabled: bool
    batch_limit: int


@dataclass(frozen=True, slots=True, repr=False)
class WorkerPushSettings:
    batch_limit: int
    lease_seconds: int
    max_attempts: int
    retry_seconds: int
    private_key_path: Path
    subject: str
    transport_timeout_seconds: int
    transport_ttl_seconds: int
    transport_vapid_expiry_seconds: int


def _positive_bounded(
    name: str, *, minimum: int = 1, maximum: int = _MAX_POLICY_INTEGER
) -> int:
    value = _positive_seconds(name)
    if not minimum <= value <= maximum:
        raise ConfigError(f"Invalid {name}")
    return value


def report_range_limit(purpose: str) -> int:
    """Only the affected reporting route requires its explicit range policy."""
    name = {
        "REPORT_TRENDS_READ": "CP_REPORT_TRENDS_MAX_DAYS",
        "REPORT_THROUGHPUT_READ": "CP_REPORT_THROUGHPUT_MAX_SECONDS",
    }[purpose]
    return _positive_bounded(name)


def worker_tick_seconds(config: ServiceConfig) -> int | None:
    if config.db_user != "carepulse_worker":
        raise ConfigError("Invalid worker runtime identity")
    raw = os.environ.get("CP_WORKER_TICK_SECONDS", "")
    if raw == "":
        return None
    return _positive_bounded("CP_WORKER_TICK_SECONDS", maximum=60)


def worker_notification_settings(
    config: ServiceConfig,
) -> WorkerNotificationSettings:
    """Explicit bounded notification-scheduling policy required for worker dispatch."""
    if config.db_user != "carepulse_worker":
        raise ConfigError("Invalid worker runtime identity")
    return WorkerNotificationSettings(
        batch_limit=_positive_bounded(
            "CP_WORKER_NOTIFICATION_BATCH_LIMIT", maximum=1000
        ),
        lease_seconds=_positive_bounded(
            "CP_WORKER_NOTIFICATION_LEASE_SECONDS", maximum=86_400
        ),
        max_attempts=_positive_bounded(
            "CP_WORKER_NOTIFICATION_MAX_ATTEMPTS", maximum=100
        ),
        retry_seconds=_positive_bounded(
            "CP_WORKER_NOTIFICATION_RETRY_SECONDS", maximum=86_400
        ),
    )


def worker_cutoff_settings(config: ServiceConfig) -> WorkerCutoffSettings:
    """Explicit bounded cutoff-discovery policy required for worker selection."""
    if config.db_user != "carepulse_worker":
        raise ConfigError("Invalid worker runtime identity")
    return WorkerCutoffSettings(
        batch_limit=_positive_bounded("CP_WORKER_CUTOFF_BATCH_LIMIT", maximum=1000)
    )


def worker_mail_settings(config: ServiceConfig) -> WorkerMailSettings:
    """Private Unix-socket polling settings when worker mail scheduling is enabled."""
    if config.db_user != "carepulse_worker" or not config.mail_enabled:
        raise ConfigError("Worker mail scheduling unavailable")
    socket_path = Path(_required_path("CP_WORKER_MAIL_SOCKET_PATH"))
    if (
        not socket_path.is_absolute()
        or ".." in socket_path.parts
        or socket_path.is_symlink()
    ):
        raise ConfigError("Invalid CP_WORKER_MAIL_SOCKET_PATH")
    timeout = _positive_bounded("CP_WORKER_MAIL_TIMEOUT_SECONDS", maximum=5)
    return WorkerMailSettings(socket_path=socket_path, timeout_seconds=timeout)


def worker_cleanup_settings(config: ServiceConfig) -> WorkerCleanupSettings:
    """Explicit bounded abandoned-export disposal policy for worker dispatch.

    Only the narrow cleanup capability is configured here; the B-21 owner
    handler keeps every eligibility and fencing rule.
    """
    if config.db_user != "carepulse_worker":
        raise ConfigError("Invalid worker runtime identity")
    root = Path(_required_path("CP_FILE_ROOT"))
    if not root.is_absolute() or ".." in root.parts:
        raise ConfigError("Invalid CP_FILE_ROOT")
    lease_seconds = _positive_bounded("CP_FILE_LEASE_SECONDS", maximum=86_400)
    scan_timeout_seconds = _positive_bounded(
        "CP_FILE_SCAN_TIMEOUT_SECONDS", maximum=86_400
    )
    if scan_timeout_seconds >= lease_seconds:
        raise ConfigError("File scan timeout exceeds lease")
    return WorkerCleanupSettings(
        root=root,
        lease_seconds=lease_seconds,
        scan_timeout_seconds=scan_timeout_seconds,
        disposal_enabled=_flag("CP_FILE_DISPOSAL_ENABLED"),
        batch_limit=_positive_bounded("CP_WORKER_CLEANUP_BATCH_LIMIT", maximum=1000),
    )


def worker_push_settings(config: ServiceConfig) -> WorkerPushSettings:
    """Explicit bounded Doctor-attendance push policy required for dispatch.

    Synthetic transport values only configure the B-24 owner send handler;
    no production provider value is approved by this configuration.
    """
    if config.db_user != "carepulse_worker":
        raise ConfigError("Invalid worker runtime identity")
    private_key_path = Path(_required_path("CP_PUSH_VAPID_PRIVATE_KEY_FILE"))
    if not private_key_path.is_absolute() or ".." in private_key_path.parts:
        raise ConfigError("Invalid CP_PUSH_VAPID_PRIVATE_KEY_FILE")
    return WorkerPushSettings(
        batch_limit=_positive_bounded("CP_WORKER_PUSH_BATCH_LIMIT", maximum=1000),
        lease_seconds=_positive_bounded("CP_WORKER_PUSH_LEASE_SECONDS", maximum=86_400),
        max_attempts=_positive_bounded("CP_WORKER_PUSH_MAX_ATTEMPTS", maximum=100),
        retry_seconds=_positive_bounded("CP_WORKER_PUSH_RETRY_SECONDS", maximum=86_400),
        private_key_path=private_key_path,
        subject=_required("CP_PUSH_VAPID_SUBJECT"),
        transport_timeout_seconds=_positive_bounded(
            "CP_PUSH_TRANSPORT_TIMEOUT_SECONDS", maximum=300
        ),
        transport_ttl_seconds=_positive_bounded(
            "CP_PUSH_TTL_SECONDS", maximum=2_147_483_647
        ),
        transport_vapid_expiry_seconds=_positive_bounded(
            "CP_PUSH_VAPID_EXPIRY_SECONDS", maximum=86_400
        ),
    )


def validate_worker_readiness_config(config: ServiceConfig) -> None:
    """Reject partial or malformed worker scheduler policy while permitting disabled capabilities."""
    if config.db_user != "carepulse_worker":
        raise ConfigError("Invalid worker runtime identity")
    worker_tick_seconds(config)
    notification_keys = (
        "CP_WORKER_NOTIFICATION_BATCH_LIMIT",
        "CP_WORKER_NOTIFICATION_LEASE_SECONDS",
        "CP_WORKER_NOTIFICATION_MAX_ATTEMPTS",
        "CP_WORKER_NOTIFICATION_RETRY_SECONDS",
    )
    if any(os.environ.get(key, "") != "" for key in notification_keys):
        worker_notification_settings(config)
    if os.environ.get("CP_WORKER_CUTOFF_BATCH_LIMIT", "") != "":
        worker_cutoff_settings(config)
    cleanup_keys = ("CP_WORKER_CLEANUP_BATCH_LIMIT", "CP_FILE_LEASE_SECONDS")
    if any(os.environ.get(key, "") != "" for key in cleanup_keys):
        worker_cleanup_settings(config)
    push_keys = (
        "CP_WORKER_PUSH_BATCH_LIMIT",
        "CP_WORKER_PUSH_LEASE_SECONDS",
        "CP_WORKER_PUSH_MAX_ATTEMPTS",
        "CP_WORKER_PUSH_RETRY_SECONDS",
        "CP_PUSH_TRANSPORT_TIMEOUT_SECONDS",
        "CP_PUSH_TTL_SECONDS",
        "CP_PUSH_VAPID_EXPIRY_SECONDS",
    )
    if any(os.environ.get(key, "") != "" for key in push_keys):
        worker_push_settings(config)
    if config.mail_enabled:
        worker_mail_settings(config)
    elif os.environ.get("CP_WORKER_MAIL_TIMEOUT_SECONDS", "") != "":
        _positive_bounded("CP_WORKER_MAIL_TIMEOUT_SECONDS", maximum=5)


def file_policy_digest(policy: SecurityPolicy) -> str:
    fields = asdict(policy.file_policy)
    for name in ("allowed_classes", "allowed_extensions", "allowed_mime_types"):
        fields[name] = sorted(fields[name])
    payload = {
        "profile": "synthetic",
        "file_policy": fields,
        "download_grant_expiry_seconds": policy.download_grant_expiry_seconds,
    }
    return sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def sse_policy_digest(policy: SecurityPolicy) -> str:
    payload = {
        "profile": "synthetic",
        "sse_poll_interval_ms": policy.sse_poll_interval_ms,
        "sse_batch_limit": policy.sse_batch_limit,
        "sse_max_auth_recheck_interval_ms": policy.sse_max_auth_recheck_interval_ms,
    }
    return sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def file_runtime_settings(config: ServiceConfig) -> FileRuntimeSettings:
    """File-only capability; unrelated operations retain their existing config."""
    from carepulse.files.crypto import parse_keyring
    from carepulse.files.tables import ATTACHMENT_CLASSES

    policy = config.policy.file_policy
    if (
        not ATTACHMENT_CLASSES.intersection(policy.allowed_classes)
        or not policy.scanner_required
        or not config.scan_enabled
        or config.file_encryption_key is None
    ):
        raise ConfigError("Medical attachment processing unavailable")
    parse_keyring(config.file_encryption_key)
    root = Path(_required_path("CP_FILE_ROOT"))
    if not root.is_absolute() or ".." in root.parts:
        raise ConfigError("Invalid CP_FILE_ROOT")
    lease = _positive_seconds("CP_FILE_LEASE_SECONDS")
    timeout = _positive_seconds("CP_FILE_SCAN_TIMEOUT_SECONDS")
    if timeout >= lease:
        raise ConfigError("File scan timeout exceeds lease")
    return FileRuntimeSettings(root, lease, timeout, _flag("CP_FILE_DISPOSAL_ENABLED"))


def _required(name: str) -> str:
    value = os.environ.get(name)
    if value is None or not value or len(value) > 2_048 or value != value.strip():
        raise ConfigError(f"Invalid or missing {name}")
    if any(ord(char) < 33 or ord(char) == 127 for char in value):
        raise ConfigError(f"Invalid or missing {name}")
    return value


def _required_path(name: str) -> str:
    # Windows user profiles can contain spaces; secret file paths are not host
    # names or credentials, but must still be absolute and free of controls.
    value = os.environ.get(name)
    if (
        value is None
        or not value
        or len(value) > 2_048
        or value != value.strip()
        or any(ord(char) < 32 or ord(char) == 127 for char in value)
    ):
        raise ConfigError(f"Invalid or missing {name}")
    return value


def _flag(name: str) -> bool:
    value = _required(name)
    if value not in ("true", "false"):
        raise ConfigError(f"Invalid {name}: expected true or false")
    return value == "true"


def _host(name: str) -> str:
    value = _required(name)
    # Compose DNS names and ordinary IP literals are permitted; no URLs or
    # credentials are allowed in host fields.
    if len(value) > 253 or not all(
        _HOST_LABEL.fullmatch(label) for label in value.split(".")
    ):
        raise ConfigError(f"Invalid {name}")
    return value


def _signing_key_id() -> str:
    value = _required("CP_SIGNING_KEY_ID")
    if not _SIGNING_KEY_ID.fullmatch(value):
        raise ConfigError("Invalid CP_SIGNING_KEY_ID")
    return value


def _port(name: str) -> int:
    value = _required(name)
    if not value.isascii() or not value.isdecimal() or len(value) > 5:
        raise ConfigError(f"Invalid {name}")
    port = int(value)
    if not 1 <= port <= 65_535:
        raise ConfigError(f"Invalid {name}")
    return port


def _positive_seconds(name: str) -> int:
    value = _required(name)
    if not re.fullmatch(r"[1-9][0-9]{0,8}", value):
        raise ConfigError(f"Invalid {name}")
    return int(value)


def _read_file(name: str, *, max_bytes: int) -> str:
    path_value = _required_path(name)
    path = Path(path_value)
    if not path.is_absolute() or ".." in path.parts:
        raise ConfigError(f"Invalid {name} path")

    flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0)
    flags |= getattr(os, "O_NOFOLLOW", 0)
    try:
        if path.is_symlink():
            raise ConfigError(f"Invalid {name} path")
        descriptor = os.open(path, flags)
        try:
            info = os.fstat(descriptor)
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_size > max_bytes
                or (os.name == "posix" and info.st_mode & 0o022)
            ):
                raise ConfigError(f"Invalid {name} file")
            with os.fdopen(descriptor, "rb", closefd=False) as file:
                content = file.read(max_bytes + 1)
        finally:
            os.close(descriptor)
        if not content or len(content) > max_bytes:
            raise ConfigError(f"Invalid {name} file")
        return content.decode("utf-8")
    except (OSError, UnicodeError):
        raise ConfigError(f"Cannot read {name}") from None


def _secret(name: str, *, minimum: int) -> str:
    # A final line ending is allowed for operator-created text secret files.
    value = _read_file(name, max_bytes=_MAX_SECRET_BYTES).rstrip("\r\n")
    if (
        not minimum <= len(value) <= 4_096
        or value != value.strip()
        or not value.isprintable()
    ):
        raise ConfigError(f"Invalid {name} content")
    return value


def _strict_keys(value: object, keys: frozenset[str], label: str) -> dict:
    if not isinstance(value, dict) or set(value) != keys:
        raise ConfigError(f"Invalid {label} structure")
    return value


def _positive(value: object, label: str) -> int:
    if type(value) is not int or not 1 <= value <= _MAX_POLICY_INTEGER:
        raise ConfigError(f"Invalid {label} policy value")
    return value


def _allowed_list(
    value: object, pattern: re.Pattern[str], label: str
) -> tuple[str, ...]:
    if (
        not isinstance(value, list)
        or not 1 <= len(value) <= 128
        or any(
            not isinstance(item, str)
            or len(item) > 128
            or pattern.fullmatch(item) is None
            for item in value
        )
        or len(set(value)) != len(value)
    ):
        raise ConfigError(f"Invalid {label} policy value")
    return tuple(value)


def _boolean(value: object, label: str) -> bool:
    if type(value) is not bool:
        raise ConfigError(f"Invalid {label} policy value")
    return value


def _unique_json_keys(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ConfigError("Duplicate CP_POLICY_FILE key")
        result[key] = value
    return result


def _load_policy() -> SecurityPolicy:
    content = _read_file("CP_POLICY_FILE", max_bytes=_MAX_POLICY_BYTES)
    try:
        parsed = json.loads(content, object_pairs_hook=_unique_json_keys)
    except (json.JSONDecodeError, ValueError, TypeError):
        raise ConfigError("Invalid CP_POLICY_FILE JSON") from None
    policy = _strict_keys(
        parsed,
        frozenset({"profile", "file_policy", *_POLICY_NUMBERS}),
        "CP_POLICY_FILE",
    )
    if policy["profile"] != "synthetic":
        raise ConfigError("Unapproved CP_POLICY_FILE profile")

    numbers = {name: _positive(policy[name], name) for name in _POLICY_NUMBERS}
    if numbers["session_absolute_minutes"] <= numbers["session_idle_minutes"]:
        raise ConfigError("Invalid session policy relationship")

    files = _strict_keys(policy["file_policy"], _FILE_POLICY_KEYS, "file_policy")
    return SecurityPolicy(
        **numbers,
        file_policy=FilePolicy(
            allowed_extensions=_allowed_list(
                files["allowed_extensions"], _EXTENSION, "allowed_extensions"
            ),
            allowed_mime_types=_allowed_list(
                files["allowed_mime_types"], _MIME, "allowed_mime_types"
            ),
            allowed_classes=_allowed_list(
                files["allowed_classes"], _CLASS, "allowed_classes"
            ),
            max_file_bytes=_positive(files["max_file_bytes"], "max_file_bytes"),
            max_files_per_record=_positive(
                files["max_files_per_record"], "max_files_per_record"
            ),
            max_total_storage_bytes_per_record=_positive(
                files["max_total_storage_bytes_per_record"],
                "max_total_storage_bytes_per_record",
            ),
            scanner_required=_boolean(files["scanner_required"], "scanner_required"),
            quarantine_on_failure=_boolean(
                files["quarantine_on_failure"], "quarantine_on_failure"
            ),
        ),
    )


def _endpoint(prefix: str, *, enabled: bool) -> Endpoint | None:
    if not enabled:
        return None
    return Endpoint(host=_host(f"{prefix}_HOST"), port=_port(f"{prefix}_PORT"))


def load_config(consumer: Consumer) -> ServiceConfig:
    """Load only this process's inputs; deny any incomplete active policy."""
    if consumer not in ("api", "worker", "operator", "sender"):
        raise ConfigError("Invalid config consumer")

    environment = _required("CP_ENV")
    if environment not in ("development", "test", "production"):
        raise ConfigError("Invalid CP_ENV")
    if environment == "production":
        raise ConfigError("Production security policy approvals are pending")
    if not _flag("CP_SYNTHETIC_TEST_PROFILE"):
        raise ConfigError("Synthetic policy marker required for nonproduction")

    policy = _load_policy()
    mail_enabled = _flag("CP_MAIL_ENABLED") if consumer != "operator" else False
    scan_enabled = _flag("CP_SCAN_ENABLED") if consumer != "operator" else False
    if consumer == "api" and policy.file_policy.scanner_required and not scan_enabled:
        raise ConfigError("Required file scanner is disabled")

    is_operator = consumer == "operator"
    is_sender = consumer == "sender"
    if is_sender and (not mail_enabled or scan_enabled):
        raise ConfigError("Invalid sender capabilities")
    public_key = (
        _read_file("CP_DELIVERY_PUBLIC_KEY_FILE", max_bytes=_MAX_SECRET_BYTES).encode()
        if consumer in ("api", "operator")
        else None
    )
    delivery_key_id = (
        _required("CP_DELIVERY_KEY_ID") if consumer in ("api", "operator") else None
    )
    if delivery_key_id and not _DELIVERY_KEY_ID.fullmatch(delivery_key_id):
        raise ConfigError("Invalid CP_DELIVERY_KEY_ID")
    db_user = _required("CP_DB_USER")
    if db_user != f"carepulse_{consumer}":
        raise ConfigError("Invalid CP_DB_USER database role")
    db_password_source = (
        "CP_OPERATOR_DB_PASSWORD_FILE"
        if is_operator
        else "CP_SENDER_DB_PASSWORD_FILE"
        if is_sender
        else "CP_DB_PASSWORD_FILE"
    )
    lease = timeout = max_attempts = retry = None
    private_key_path = mail_base_url = None
    if is_sender:
        lease = _positive_seconds("CP_DELIVERY_LEASE_SECONDS")
        timeout = _positive_seconds("CP_DELIVERY_ATTEMPT_TIMEOUT_SECONDS")
        max_attempts = _positive_seconds("CP_DELIVERY_MAX_ATTEMPTS")
        retry = _positive_seconds("CP_DELIVERY_RETRY_SECONDS")
        if timeout >= lease:
            raise ConfigError("Delivery timeout exceeds lease")
        private_key_path = _required_path("CP_DELIVERY_PRIVATE_KEY_FILE")
        _read_file("CP_DELIVERY_PRIVATE_KEY_FILE", max_bytes=_MAX_SECRET_BYTES)
        _required("CP_DELIVERY_PRIVATE_KEY_FILES")
        mail_base_url = _required("CP_MAIL_BASE_URL")
        try:
            origin = urlsplit(mail_base_url)
            valid_origin = (
                origin.scheme == "http"
                and origin.hostname in ("localhost", "127.0.0.1")
                and origin.port == 3000
                and not origin.username
                and not origin.password
                and origin.path in ("", "/")
                and not origin.query
                and not origin.fragment
            )
        except ValueError as invalid:
            raise ConfigError("Invalid CP_MAIL_BASE_URL") from invalid
        if not valid_origin:
            raise ConfigError("Invalid CP_MAIL_BASE_URL")
    mail = _endpoint("CP_SMTP", enabled=is_sender)
    if mail is not None and (mail.host != "mail" or mail.port != 1025):
        raise ConfigError("Unapproved synthetic SMTP")
    db_password = _secret(db_password_source, minimum=16)
    gate_db_password = (
        _secret("CP_GATE_DB_PASSWORD_FILE", minimum=16) if consumer == "api" else None
    )
    if gate_db_password == db_password:
        raise ConfigError("Invalid CP_GATE_DB_PASSWORD_FILE: reused database password")
    return ServiceConfig(
        environment=environment,
        policy=policy,
        db_host=_host("CP_DB_HOST"),
        db_port=_port("CP_DB_PORT"),
        db_name=_required("CP_DB_NAME"),
        db_user=db_user,
        db_password=db_password,
        file_encryption_key=_secret("CP_FILE_ENCRYPTION_KEY_FILE", minimum=32)
        if consumer in ("api", "worker")
        else None,
        service_key=_secret("CP_SERVICE_KEY_FILE", minimum=32)
        if consumer == "api"
        else None,
        signing_key_id=_signing_key_id() if consumer == "api" else None,
        mail_enabled=mail_enabled,
        scan_enabled=scan_enabled,
        # Only one-shot sender receives synthetic SMTP configuration.
        mail=mail,
        scan=_endpoint("CP_SCAN", enabled=consumer == "api" and scan_enabled),
        operator_secret=_secret("CP_OPERATOR_CREDENTIAL_FILE", minimum=32)
        if is_operator and os.environ.get("CP_OPERATOR_CREDENTIAL_FILE")
        else None,
        delivery_public_key_pem=public_key,
        delivery_key_id=delivery_key_id,
        delivery_private_key_path=private_key_path,
        delivery_lease_seconds=lease,
        delivery_attempt_timeout_seconds=timeout,
        delivery_max_attempts=max_attempts,
        delivery_retry_seconds=retry,
        mail_base_url=mail_base_url,
        gate_db_password=gate_db_password,
    )
