"""Single-process bounded background worker with liveness/readiness heartbeat."""

import logging
import os
import signal
import threading
from contextlib import suppress
from functools import partial

from carepulse.config import ConfigError, load_config, worker_tick_seconds
from carepulse.health import probe_readiness
from sqlalchemy.exc import SQLAlchemyError

from apps.worker.jobs import WorkerScheduler
from apps.worker.status import (
    HEARTBEAT_INTERVAL_SECONDS,
    STATUS_PATH,
    process_identity,
    write_status,
)

_LOG = logging.getLogger(__name__)


def _install_shutdown_handlers(shutdown_event: threading.Event) -> None:
    if threading.current_thread() is threading.main_thread():
        for sig in (signal.SIGINT, signal.SIGTERM):
            with suppress(ValueError, OSError):
                signal.signal(sig, lambda _signum, _frame: shutdown_event.set())


def main() -> None:
    config = load_config("worker")
    started = process_identity(os.getpid())
    write_status(STATUS_PATH, started, False)
    shutdown_event = threading.Event()
    _install_shutdown_handlers(shutdown_event)
    scheduler = WorkerScheduler(shutdown_event)
    try:
        while not shutdown_event.is_set():
            ready = probe_readiness("worker")
            write_status(STATUS_PATH, started, ready)
            if shutdown_event.is_set():
                break
            tick_interval = HEARTBEAT_INTERVAL_SECONDS
            try:
                config = load_config("worker")
                configured_tick = worker_tick_seconds(config)
                if configured_tick is not None:
                    tick_interval = min(HEARTBEAT_INTERVAL_SECONDS, configured_tick)
                if ready:
                    scheduler.run_tick(
                        config,
                        on_heartbeat=partial(write_status, STATUS_PATH, started, ready),
                    )
            except (ConfigError, SQLAlchemyError, OSError):
                _LOG.warning(
                    "Worker scheduler tick skipped due to configuration or dependency state"
                )
            shutdown_event.wait(timeout=tick_interval)
    finally:
        scheduler.close()


if __name__ == "__main__":
    main()
