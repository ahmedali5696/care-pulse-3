"""Process liveness and deadline-limited foundation dependency readiness."""

import json
import os
import socket
import stat
import subprocess
import sys

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from carepulse.compat.admission import is_compat_enabled, probe_compat_readiness
from carepulse.config import (
    ConfigError,
    Consumer,
    WorkerMailSettings,
    load_config,
    validate_worker_readiness_config,
    worker_mail_settings,
)
from carepulse.db import create_db_engine, transaction

PROBE_DEADLINE_SECONDS = 4
COMPATIBLE_REVISION = "0088_u05_confirmation_discovery"


def _sender_socket_ready(mail_settings: WorkerMailSettings) -> bool:
    if not hasattr(socket, "AF_UNIX"):
        return False
    try:
        info = os.lstat(mail_settings.socket_path)
        if not stat.S_ISSOCK(info.st_mode) or (
            os.name == "posix" and (info.st_uid != os.geteuid() or info.st_mode & 0o022)
        ):
            return False
        client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        client.settimeout(min(float(mail_settings.timeout_seconds), 1.5))
        try:
            client.connect(str(mail_settings.socket_path))
            client.sendall(b'{"op":"health"}\n')
            reply = client.recv(128).split(b"\n", 1)[0]
        finally:
            client.close()
        parsed = json.loads(reply.decode("ascii"))
        return isinstance(parsed, dict) and parsed == {"disposition": "READY"}
    except (OSError, TimeoutError, UnicodeError, json.JSONDecodeError, ValueError):
        return False


def probe_readiness(consumer: Consumer) -> bool:
    # Killing a probe also bounds DNS, pool waits and blocked driver reads.
    try:
        probe = subprocess.run(
            [sys.executable, "-m", "carepulse.health", consumer],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=PROBE_DEADLINE_SECONDS,
            check=False,
        )
        return probe.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _database_ready(consumer: Consumer) -> bool:
    config = load_config(consumer)
    if consumer == "worker" and not is_compat_enabled():
        validate_worker_readiness_config(config)
    engine = create_db_engine(config)
    try:
        if is_compat_enabled():
            return probe_compat_readiness(engine, consumer)
        with transaction(engine) as connection:
            connection.execute(text("SET LOCAL statement_timeout = 2000"))
            revisions = connection.scalars(
                text("SELECT version_num FROM public.alembic_version")
            ).all()
            if revisions != [COMPATIBLE_REVISION]:
                return False
        if consumer == "worker" and config.mail_enabled:
            return _sender_socket_ready(worker_mail_settings(config))
        return True
    finally:
        engine.dispose()


if __name__ == "__main__":
    if sys.argv[1:] not in (["api"], ["worker"]):
        raise SystemExit(1)
    try:
        raise SystemExit(0 if _database_ready(sys.argv[1]) else 1)
    except (ConfigError, SQLAlchemyError, OSError):
        raise SystemExit(1) from None


# HTTP-only initialization must not consume the standalone probe deadline.
if __name__ != "__main__":
    from fastapi import APIRouter
    from fastapi.responses import JSONResponse

    router = APIRouter()

    @router.get("/health/live")
    def live() -> JSONResponse:
        return JSONResponse({"status": "alive"}, headers={"Cache-Control": "no-store"})

    @router.get("/health/ready")
    def ready() -> JSONResponse:
        healthy = probe_readiness("api")
        return JSONResponse(
            {"status": "ready" if healthy else "not_ready"},
            status_code=200 if healthy else 503,
            headers={"Cache-Control": "no-store"},
        )
