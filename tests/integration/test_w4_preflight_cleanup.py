"""T076: scheduled disposal of abandoned and consumed download preflights."""

import os
import signal
from dataclasses import replace
from uuid import UUID, uuid4

import pytest
from carepulse.files.cleanup import CleanupTarget, cleanup_preflight
from carepulse.files.downloads import issue_grant, preflight_download, redeem_download
from carepulse.identity.contracts import ContractError
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from test_booking import booking_clinic as booking_clinic  # noqa: PLC0414
from test_patients import patient_backend as patient_backend  # noqa: PLC0414
from test_request_boundary import boundary_data as boundary_data  # noqa: PLC0414
from test_w3_cutoff_races import worker as worker  # noqa: PLC0414
from test_w4_backend_interactions import (
    _FORBIDDEN_ROLES,
    _assert_no_worker_candidates,
    _configure_tick,
    _finish_tick,
    _process_tick,
    _worker_config,
)
from test_w4_export_races import (
    _after_disposal,
    _create,
    _grant_attempt,
    _new,
    _only_changes,
    _physical,
    _quota_observed,
    _redeem,
    _state,
)
from test_w4_exports import exports as exports  # noqa: PLC0414
from test_w4_file_races import _finalize, _lost_commit, _ordered, _phase, _prepared_file
from test_w4_worker import _wait_until

from apps.worker import jobs


@pytest.fixture(autouse=True)
def _isolated_cleanup_candidates(worker, role_engine):
    migration = role_engine("carepulse_migration")
    try:
        _assert_no_worker_candidates(worker, migration)
        assert jobs.enumerate_preflight_targets(worker, None, 1) == []
        yield
        _assert_no_worker_candidates(worker, migration)
        assert jobs.enumerate_preflight_targets(worker, None, 1) == []
    finally:
        migration.dispose()


def _retained_owner(clinic, kind):
    patient = _new(clinic)
    if kind == "attachment":
        owner, prepared, key = _prepared_file(clinic, clinic.owner, patient)
        assert _finalize(clinic, clinic.owner, owner, prepared, key)["state"] == "CLEAN"
    else:
        ready, _, _, _ = _create(clinic, clinic.owner, patient)
        owner = UUID(ready["export_id"])
    return patient, owner


def _attempt(clinic, kind, owner):
    if kind != "attachment":
        return _grant_attempt(clinic, clinic.owner, owner, kind)
    bearer = _phase(
        clinic,
        clinic.owner,
        "ATTACHMENT_GRANT_ISSUE",
        f"/v1/attachments/{owner}/download-grants",
        lambda ctx: issue_grant(ctx, owner),
        body={},
    )["bearer"]
    attempt = _phase(
        clinic,
        clinic.owner,
        "ATTACHMENT_DOWNLOAD_PREFLIGHT",
        f"/v1/attachments/{owner}/download/preflight",
        lambda ctx: preflight_download(ctx, owner, bearer),
        body={"bearer": bearer},
    )["attempt_id"]
    return bearer, UUID(attempt)


def _redeem_attempt(clinic, kind, owner, credentials):
    bearer, attempt = credentials
    if kind != "attachment":
        return _redeem(clinic, clinic.owner, owner, kind, bearer, attempt)
    return _phase(
        clinic,
        clinic.owner,
        "ATTACHMENT_DOWNLOAD_REDEEM",
        f"/v1/attachments/{owner}/download/redeem",
        lambda ctx: redeem_download(ctx, owner, bearer, attempt),
        body={"bearer": bearer, "attempt_id": str(attempt)},
    )


def _target(clinic, kind, owner):
    return CleanupTarget(
        clinic.tenant,
        "ATTACHMENT" if kind == "attachment" else "EXPORT",
        owner,
        1,
        uuid4(),
    )


def _stage_row(state, attempt):
    return next(s for s in state["staging_attempts"] if s["attempt_id"] == str(attempt))


def _claim_row(clinic, attempt):
    with clinic.migration.connect() as observer:
        return observer.execute(
            text("""SELECT claimant_id, completed, lease_expires_at <= clock_timestamp()
                FROM public.b21_cleanup_claims WHERE organization_id=:tenant
                    AND owner_kind IN ('ATTACHMENT_PREFLIGHT','EXPORT_PREFLIGHT')
                    AND owner_id=:attempt AND generation=1"""),
            {"tenant": clinic.tenant, "attempt": attempt},
        ).first()


def _wait_expired(clinic, attempts):
    with clinic.migration.connect() as observer:
        _wait_until(
            lambda: observer.scalar(
                text("""SELECT bool_and(lease_expires_at <= clock_timestamp())
                    FROM public.staging_attempts WHERE organization_id=:tenant
                        AND attempt_id=ANY(:attempts)"""),
                {"tenant": clinic.tenant, "attempts": list(attempts)},
            ),
            message="Preflight leases did not expire",
        )


def _retained_quota(clinic, patient):
    with clinic.migration.connect() as observer:
        attachment_count, attachment_bytes = observer.execute(
            text("""SELECT count(*), coalesce(sum(coalesce(reserved_bytes,total_length)),0)
                FROM public.attachments WHERE organization_id=:tenant AND patient_id=:patient
                    AND state<>'DISPOSED'"""),
            {"tenant": clinic.tenant, "patient": patient},
        ).one()
    export_count, export_bytes = _quota_observed(clinic, patient)
    return attachment_count + export_count, attachment_bytes + export_bytes


def _assert_disposed(clinic, before, physical, disposed, committed=()):
    after = _state(clinic)
    _only_changes(before, after, {"staging_attempts"})
    expected = {str(attempt) for attempt in disposed}
    assert len(before["staging_attempts"]) == len(after["staging_attempts"])
    for row in before["staging_attempts"]:
        attempt = row["attempt_id"]
        observed = _stage_row(after, attempt)
        if attempt in expected and UUID(attempt) not in committed:
            assert observed == row | {
                "state": "DISPOSED",
                "claimant_id": None,
                "lease_expires_at": None,
            }
        else:
            assert observed == row
    assert _physical(clinic) == _after_disposal(physical, *disposed)


def test_preflight_discovery_actual_login_bounds_and_exact_projection(
    exports, worker, role_engine, monkeypatch
):
    clinic = exports
    _, owner = _retained_owner(clinic, "record")
    credentials = _attempt(clinic, "record", owner)
    attempt = credentials[1]
    assert _redeem_attempt(clinic, "record", owner, credentials).content
    statement = text("SELECT * FROM public.f01_b27_preflight_selections(NULL, NULL, 1)")
    for role in (*_FORBIDDEN_ROLES, "carepulse_migration"):
        engine = role_engine(role)
        try:
            with pytest.raises(DBAPIError) as denied, engine.begin() as conn:
                conn.execute(statement)
            assert denied.value.orig.sqlstate == "42501"
        finally:
            engine.dispose()

    invalid = (
        (clinic.tenant, None, 1),
        (None, attempt, 1),
        (None, None, 0),
        (None, None, 1001),
        (None, None, None),
    )
    for tenant, after, limit in invalid:
        with pytest.raises(DBAPIError) as denied, worker.begin() as conn:
            conn.execute(
                text(
                    "SELECT * FROM public.f01_b27_preflight_selections(:tenant,:after,:limit)"
                ),
                {"tenant": tenant, "after": after, "limit": limit},
            )
        assert denied.value.orig.sqlstate == "22023"
    with worker.connect().execution_options(isolation_level="REPEATABLE READ") as conn:
        with pytest.raises(DBAPIError) as denied:
            conn.execute(statement)
        assert denied.value.orig.sqlstate == "42501"

    with worker.connect() as conn:
        rows = conn.execute(statement)
        assert tuple(rows.keys()) == (
            "organization_id",
            "owner_kind",
            "owner_id",
            "generation",
            "attempt_id",
            "claimant_id",
        )
        assert rows.one() == (clinic.tenant, "EXPORT", owner, 1, attempt, None)
        assert not conn.execute(
            text("SELECT * FROM public.f01_b27_preflight_selections(:tenant,:after,1)"),
            {"tenant": clinic.tenant, "after": attempt},
        ).all()

    before, physical = _state(clinic), _physical(clinic)
    _configure_tick(monkeypatch, clinic)
    scheduler = jobs.WorkerScheduler(engine=worker)
    try:
        assert scheduler.run_tick(_worker_config(clinic))["cleanup"] == 1
        assert _claim_row(clinic, attempt)[1] is True
        assert scheduler.run_tick(_worker_config(clinic))["cleanup"] == 0
        assert _state(clinic) == before and _physical(clinic) == physical
    finally:
        scheduler.close()


@pytest.mark.parametrize("kind", ["attachment", "record", "manifest"])
def test_process_preflight_cleanup_resumes_exact_claim_and_preserves_owner(
    exports, worker, monkeypatch, kind
):
    import fcntl

    clinic = exports
    patient, owner = _retained_owner(clinic, kind)
    runtime = clinic.file_settings
    clinic.file_settings = replace(runtime, lease_seconds=5, scan_timeout_seconds=1)
    abandoned = [_attempt(clinic, kind, owner)[1] for _ in range(2)]
    clinic.file_settings = runtime
    uncertain = _attempt(clinic, kind, owner)
    _lost_commit(
        clinic, monkeypatch, lambda: _redeem_attempt(clinic, kind, owner, uncertain)
    )
    live_kind = {"record": "manifest", "manifest": "record"}.get(kind, kind)
    live = _attempt(clinic, live_kind, owner)
    _wait_expired(clinic, abandoned)
    eligible = sorted([*abandoned, uncertain[1]])
    first = eligible[0]
    before, physical = _state(clinic), _physical(clinic)
    quota = _retained_quota(clinic, patient)
    assert quota[0] == (1 if kind == "attachment" else 2) and quota[1] > 0
    assert all(str(attempt) in physical for attempt in [*eligible, live[1]])
    assert _stage_row(before, uncertain[1])["state"] == "COMMITTED"
    assert _stage_row(before, live[1])["state"] == "RESERVED"
    assert [
        a for _, a in jobs.enumerate_preflight_targets(worker, None, 10)
    ] == eligible
    with pytest.raises(ContractError) as denied:
        cleanup_preflight(worker, runtime, _target(clinic, kind, owner), live[1])
    assert denied.value.status_code == 503

    clinic.file_settings = replace(runtime, lease_seconds=5, scan_timeout_seconds=1)
    _configure_tick(monkeypatch, clinic, CP_WORKER_CLEANUP_BATCH_LIMIT="1")
    scheduler = jobs.WorkerScheduler(engine=worker)
    try:
        for policy in ("false", ""):
            _configure_tick(
                monkeypatch,
                clinic,
                CP_FILE_DISPOSAL_ENABLED=policy,
                CP_WORKER_CLEANUP_BATCH_LIMIT="1",
            )
            assert scheduler.run_tick(_worker_config(clinic))["cleanup"] == 0
            assert _state(clinic) == before and _physical(clinic) == physical
            assert all(_claim_row(clinic, attempt) is None for attempt in eligible)
    finally:
        scheduler.close()

    _configure_tick(monkeypatch, clinic, CP_WORKER_CLEANUP_BATCH_LIMIT="1")
    directory = os.open(clinic.file_settings.root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(directory, fcntl.LOCK_EX)
        with _process_tick() as child:
            claim = _wait_until(
                lambda: _claim_row(clinic, first), message="No durable preflight claim"
            )
            assert claim[1:] == (False, False) and child.poll() is None
            assert _physical(clinic) == physical
            child.kill()
            assert child.wait(timeout=10) == -signal.SIGKILL
    finally:
        os.close(directory)

    assert _claim_row(clinic, first) == claim
    assert [
        a for _, a in jobs.enumerate_preflight_targets(worker, None, 10)
    ] == eligible[1:]
    with pytest.raises(ContractError) as denied:
        cleanup_preflight(worker, runtime, _target(clinic, kind, owner), first)
    assert denied.value.status_code == 503
    assert _physical(clinic) == physical
    _wait_until(
        lambda: _claim_row(clinic, first)[2], message="Claim lease did not expire"
    )
    with _process_tick() as restarted:
        assert _finish_tick(restarted)["cleanup"] == 1
    assert _claim_row(clinic, first)[:2] == (claim[0], True)
    _assert_disposed(clinic, before, physical, [first], [uncertain[1]])

    scheduler = jobs.WorkerScheduler(engine=worker)
    try:
        for index, attempt in enumerate(eligible[1:], start=2):
            assert scheduler.run_tick(_worker_config(clinic))["cleanup"] == 1
            assert _claim_row(clinic, attempt)[1] is True
            _assert_disposed(clinic, before, physical, eligible[:index], [uncertain[1]])
        assert scheduler.run_tick(_worker_config(clinic))["cleanup"] == 0
        assert _retained_quota(clinic, patient) == quota
        assert _claim_row(clinic, live[1]) is None
        assert _redeem_attempt(clinic, live_kind, owner, live).content
        settled = _state(clinic)
        settled_physical = _physical(clinic)
        assert scheduler.run_tick(_worker_config(clinic))["cleanup"] == 1
        assert _state(clinic) == settled and _physical(clinic) == settled_physical
        assert scheduler.run_tick(_worker_config(clinic))["cleanup"] == 0
        assert _retained_quota(clinic, patient) == quota
    finally:
        scheduler.close()


@pytest.mark.parametrize("kind", ["attachment", "record", "manifest"])
@pytest.mark.parametrize(
    "redeem_first", [True, False], ids=["redeem-first", "cleanup-first"]
)
def test_preflight_redemption_cleanup_serialize_exact_attempt(
    exports, worker, monkeypatch, kind, redeem_first
):
    clinic = exports
    patient, owner = _retained_owner(clinic, kind)
    runtime = clinic.file_settings
    if not redeem_first:
        clinic.file_settings = replace(runtime, lease_seconds=5, scan_timeout_seconds=1)
    credentials = _attempt(clinic, kind, owner)
    attempt = credentials[1]
    if not redeem_first:
        _wait_expired(clinic, [attempt])
    clinic.file_settings = runtime
    before, physical = _state(clinic), _physical(clinic)
    quota = _retained_quota(clinic, patient)
    assert quota[0] == (1 if kind == "attachment" else 2) and quota[1] > 0
    target = _target(clinic, kind, owner)
    prefix = "b21" if kind == "attachment" else "b22"
    claim_sql = f"SELECT * FROM public.f01_{prefix}_preflight_cleanup_claim("

    def checkpoint(observer):
        assert _state(clinic, observer) == before
        assert _physical(clinic) == physical
        assert _claim_row(clinic, attempt) is None
        due = [a for _, a in jobs.enumerate_preflight_targets(worker, None, 10)]
        assert due == ([] if redeem_first else [attempt])

    def redeem():
        return _redeem_attempt(clinic, kind, owner, credentials)

    _configure_tick(monkeypatch, clinic)
    scheduler = jobs.WorkerScheduler(engine=worker)
    try:
        if redeem_first:
            winner, cleanup = _ordered(
                clinic,
                redeem,
                lambda: cleanup_preflight(worker, runtime, target, attempt),
                "UPDATE public.download_grants",
                checkpoint,
                waiter_engine=worker,
                waiter_sql=claim_sql,
            )
            assert winner.content
            assert cleanup.result() is None
            after = _state(clinic)
            _only_changes(
                before,
                after,
                {"download_grants", "staging_attempts", "sensitive_audit"},
            )
            (grant,) = after["download_grants"]
            assert grant["state"] == "CONSUMED"
            (audit,) = [
                a
                for a in after["sensitive_audit"]
                if a["id"] == grant["redemption_audit_id"]
            ]
            assert audit["after_state"]["attempt_id"] == str(attempt)
            assert len(after["sensitive_audit"]) == len(before["sensitive_audit"]) + 1
            assert _stage_row(after, attempt)["state"] == "COMMITTED"
            assert _claim_row(clinic, attempt)[:2] == (target.claimant_id, True)
        else:
            tick, denied = _ordered(
                clinic,
                lambda: scheduler.run_tick(_worker_config(clinic)),
                redeem,
                claim_sql,
                checkpoint,
                holder_engine=worker,
            )
            assert tick["cleanup"] == 1
            with pytest.raises(ContractError) as rejected:
                denied.result()
            assert rejected.value.status_code == 404
            _assert_disposed(clinic, before, physical, [attempt])
        assert _claim_row(clinic, attempt)[1] is True
        assert _physical(clinic) == _after_disposal(physical, attempt)
        assert _retained_quota(clinic, patient) == quota
        settled = _state(clinic)
        with pytest.raises(ContractError):
            redeem()
        assert scheduler.run_tick(_worker_config(clinic))["cleanup"] == 0
        assert _state(clinic) == settled
        assert _physical(clinic) == _after_disposal(physical, attempt)
    finally:
        scheduler.close()
