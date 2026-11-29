"""T031: signed export races with real PostgreSQL blockers and private files."""

import csv
import io
import json
from dataclasses import replace
from hashlib import sha256
from time import monotonic, sleep
from uuid import UUID, uuid4

import pytest
from carepulse.files.cleanup import CleanupTarget, cleanup_generation, cleanup_preflight
from carepulse.files.export_downloads import export_download_status
from carepulse.identity.contracts import ContractError
from carepulse.provisioning.operators import authenticate_operator
from carepulse.provisioning.service import change_clinic_state
from sqlalchemy import event, text
from sqlalchemy.exc import DBAPIError
from test_booking import booking_clinic as booking_clinic  # noqa: PLC0414
from test_patients import patient_backend as patient_backend  # noqa: PLC0414
from test_pricing import _fresh_receptionist_session, _owner_changes_manager
from test_provisioning import operator_identity as operator_identity  # noqa: PLC0414
from test_request_boundary import boundary_data as boundary_data  # noqa: PLC0414
from test_w3_boundary_security import _foreign_actor_and_patient
from test_w3_checkin import _new_patient
from test_w3_cutoff_races import worker as worker  # noqa: PLC0414
from test_w3_visit_races import _visit_command
from test_w4_exports import (
    _command,
    _create,
    _extract,
    _history,
    _issue,
    _preflight,
    _publish,
    _redeem,
    _reserve,
    _status,
)
from test_w4_exports import exports as exports  # noqa: PLC0414
from test_w4_file_races import (
    _disable_receptionist,
    _lost_commit,
    _ordered,
    _phase,
)

_TABLES = (
    "patients",
    "appointments",
    "appointment_history",
    "appointment_price_snapshots",
    "visits",
    "clinical_revisions",
    "clinical_audit",
    "completion_attestations",
    "followup_source_state",
    "followup_source_decision_events",
    "attachments",
    "upload_chunks",
    "patient_exports",
    "staging_attempts",
    "private_objects",
    "export_artifacts",
    "download_grants",
    "idempotency_receipts",
    "sensitive_audit",
    "outbox_events",
)


def _state(clinic, connection=None, *, tenant=None):
    if connection is None:
        with clinic.migration.connect() as observer:
            return _state(clinic, observer, tenant=tenant)
    return {
        name: connection.scalars(
            text(
                f"SELECT to_jsonb(r) FROM public.{name} r "
                "WHERE organization_id=:tenant ORDER BY to_jsonb(r)::text"
            ),
            {"tenant": tenant or clinic.tenant},
        ).all()
        for name in _TABLES
    }


def _physical(clinic):
    return {
        p.name: sha256(p.read_bytes()).hexdigest()
        for p in clinic.file_settings.root.iterdir()
        if p.is_file()
    }


def _after_disposal(physical, *locators):
    expected = dict(physical)
    for locator in locators:
        expected.pop(str(locator), None)
        expected[f".disposed-{locator}"] = sha256(b"").hexdigest()
    return expected


def _only_changes(before, after, allowed):
    for table in before:
        if table not in allowed:
            assert before[table] == after[table], table


def _new(clinic):
    return UUID(_new_patient(clinic, clinic.owner, "Export Race"))


def _prepare(clinic, actor, patient, key=None):
    key = key or str(uuid4())
    reserved = _reserve(clinic, actor, patient, key)
    assert reserved["phase"] == "RESERVED"
    prepared = _extract(clinic, actor, reserved, key)
    assert prepared["phase"] == "STAGED"
    return reserved, prepared, key


def _reconcile(clinic, actor, reserved, key):
    return _status(
        clinic,
        actor,
        UUID(reserved["patient_id"]),
        key,
        reserved["request_digest"],
        reserved["generation"],
    )


def _export_rows(state, table, export_id):
    return [
        row
        for row in state[table]
        if row.get("export_id") == str(export_id)
        or (table == "patient_exports" and row["id"] == str(export_id))
    ]


def _ready_evidence(state, ready):
    identity = ready["export_id"]
    (row,) = _export_rows(state, "patient_exports", identity)
    assert (row["state"], row["revision"], row["generation"]) == (
        "READY",
        ready["revision"],
        ready["generation"],
    )
    artifacts = _export_rows(state, "export_artifacts", identity)
    assert {a["kind"]: a["id"] for a in artifacts} == {
        "RECORD": ready["record_artifact_id"],
        "MANIFEST": ready["manifest_artifact_id"],
    }
    objects = _export_rows(state, "private_objects", identity)
    assert len(objects) == 2 and all(o["state"] == "COMMITTED" for o in objects)
    assert {a["private_object_id"] for a in artifacts} == {o["id"] for o in objects}
    (receipt,) = [
        r
        for r in state["idempotency_receipts"]
        if r["operation"] == "exports.create"
        and r["result_projection"].get("export_id") == identity
    ]
    assert receipt["id"] == row["receipt_id"]
    assert receipt["result_projection"] == {
        k: v for k, v in ready.items() if k != "phase"
    }
    (audit,) = [
        a
        for a in state["sensitive_audit"]
        if a["action"] == "PATIENT_EXPORT_READY"
        and a["after_state"]["export_id"] == identity
    ]
    assert audit["id"] == row["success_audit_id"]
    (stage,) = [
        s
        for s in _export_rows(state, "staging_attempts", identity)
        if s["phase"] == "EXPORT_EXTRACT" and s["generation"] == ready["generation"]
    ]
    assert stage["state"] == "COMMITTED"
    assert {stage["candidate_object_id"], stage["manifest_object_id"]} == {
        o["id"] for o in objects
    }


def _no_ready(state, export_id):
    assert not _export_rows(state, "export_artifacts", export_id)
    assert not _export_rows(state, "private_objects", export_id)
    assert not [
        r
        for r in state["idempotency_receipts"]
        if r["operation"] == "exports.create"
        and r["result_projection"].get("export_id") == str(export_id)
    ]
    assert not [
        a
        for a in state["sensitive_audit"]
        if a["action"] == "PATIENT_EXPORT_READY"
        and a["after_state"]["export_id"] == str(export_id)
    ]


def _download_status(clinic, actor, export_id, artifact, attempt_id):
    return _phase(
        clinic,
        actor,
        "EXPORT_DOWNLOAD_STATUS",
        f"/v1/exports/{export_id}/download/status",
        lambda ctx: export_download_status(
            ctx, UUID(str(export_id)), artifact, UUID(str(attempt_id))
        ),
        method="GET",
        query={"artifact": artifact, "attempt_id": str(attempt_id)},
    )


def _grant_attempt(clinic, actor, export_id, artifact):
    bearer = _issue(clinic, actor, UUID(str(export_id)), artifact)["bearer"]
    attempt = _preflight(clinic, actor, UUID(str(export_id)), artifact, bearer)[
        "attempt_id"
    ]
    return bearer, UUID(str(attempt))


@pytest.mark.parametrize("contender", ["same", "body", "patient"])
def test_same_key_reserve_and_publish_serialize(exports, contender):
    clinic, actor = exports, exports.owner
    patient = _new(clinic)
    other = _new(clinic) if contender == "patient" else patient
    key = str(uuid4())
    before = _state(clinic)
    first, second = _ordered(
        clinic,
        lambda: _reserve(clinic, actor, patient, key),
        lambda: _reserve(
            clinic,
            actor,
            other,
            key,
            _command(purpose="Different authorized purpose")
            if contender == "body"
            else None,
        ),
        "INSERT INTO public.staging_attempts",
        lambda observer: _assert_same(clinic, observer, before),
    )
    if contender == "same":
        assert second.result() == first
    else:
        with pytest.raises(ContractError) as conflict:
            second.result()
        assert conflict.value.status_code == 409
    reserved = _state(clinic)
    _only_changes(before, reserved, {"patient_exports", "staging_attempts"})
    assert len(reserved["patient_exports"]) == len(before["patient_exports"]) + 1
    assert len(reserved["staging_attempts"]) == len(before["staging_attempts"]) + 1
    prepared = _extract(clinic, actor, first, key)
    prepublication = _state(clinic)
    physical = _physical(clinic)
    publish = lambda: _publish(clinic, actor, prepared, key)
    ready, replay = _ordered(
        clinic,
        publish,
        publish,
        "INSERT INTO public.private_objects",
        lambda observer: _assert_same(clinic, observer, prepublication),
    )
    assert replay.result() == ready
    committed = _state(clinic)
    _ready_evidence(committed, ready)
    assert _reconcile(clinic, actor, first, key) == ready
    assert _reserve(clinic, actor, patient, key) == ready
    assert _state(clinic) == committed and _physical(clinic) == physical


def _assert_same(clinic, observer, expected):
    assert _state(clinic, observer) == expected


def test_fresh_key_after_competing_publication_is_distinct_logical_export(exports):
    clinic, actor = exports, exports.owner
    patient = _new(clinic)
    reserved, prepared, key = _prepare(clinic, actor, patient)
    second_key = str(uuid4())
    before = _state(clinic)
    ready, competitor = _ordered(
        clinic,
        lambda: _publish(clinic, actor, prepared, key),
        lambda: _create(clinic, actor, patient, key=second_key),
        "INSERT INTO public.private_objects",
        lambda observer: _assert_same(clinic, observer, before),
    )
    other, other_reserved, _, _ = competitor.result()
    assert ready["export_id"] != other["export_id"]
    assert {ready["record_artifact_id"], ready["manifest_artifact_id"]}.isdisjoint(
        {other["record_artifact_id"], other["manifest_artifact_id"]}
    )
    committed = _state(clinic)
    for result in (ready, other):
        _ready_evidence(committed, result)
    assert _reconcile(clinic, actor, reserved, key) == ready
    assert _reconcile(clinic, actor, other_reserved, second_key) == other
    assert _state(clinic) == committed


@pytest.mark.parametrize("extract_first", [True, False])
def test_snapshot_and_actual_clinical_correction_serialize(exports, extract_first):
    clinic = exports
    patient, visit, attachment = _history(clinic)
    with clinic.migration.connect() as observer:
        original = observer.execute(
            text("SELECT clinical_revision,diagnosis FROM public.visits WHERE id=:v"),
            {"v": visit},
        ).one()
    marker = "Synthetic concurrent clinical correction"
    reserved = _reserve(clinic, clinic.owner, patient, key := str(uuid4()))
    before = _state(clinic)

    def change():
        with _visit_command(
            clinic,
            clinic.owner,
            visit,
            "clinical",
            {
                "expected_visit_revision": original.clinical_revision,
                "diagnosis": marker,
            },
            str(uuid4()),
        ) as (_, execute):
            return execute()

    extract = lambda: _extract(clinic, clinic.owner, reserved, key)
    if extract_first:
        prepared, correction = _ordered(
            clinic,
            extract,
            change,
            "SELECT public.f01_b22_snapshot()",
            lambda observer: _assert_same(clinic, observer, before),
        )
        correction.result()
    else:
        _, result = _ordered(
            clinic,
            change,
            extract,
            "SELECT public.f01_b16_mutate()",
            lambda observer: _assert_same(clinic, observer, before),
        )
        prepared = result.result()
    ready = _publish(clinic, clinic.owner, prepared, key)
    export_id = UUID(ready["export_id"])
    bearer, attempt = _grant_attempt(clinic, clinic.owner, export_id, "record")
    record = _redeem(clinic, clinic.owner, export_id, "record", bearer, attempt).content
    rows = list(csv.DictReader(io.StringIO(record.decode("utf-8"))))
    visit_rows = {
        r["field"]: r["value"]
        for r in rows
        if r["section"] == "visits" and r["record_id"] == str(visit)
    }
    assert int(visit_rows["clinical_revision"]) == original.clinical_revision + int(
        not extract_first
    )
    assert visit_rows["diagnosis"] == (original.diagnosis if extract_first else marker)
    revisions = [
        json.loads(r["value"])
        for r in rows
        if r["section"] == "clinical_revisions" and r["field"] == "new_values"
    ]
    assert any(r.get("diagnosis") == marker for r in revisions) is (not extract_first)
    bearer, attempt = _grant_attempt(clinic, clinic.owner, export_id, "manifest")
    manifest = json.loads(
        _redeem(clinic, clinic.owner, export_id, "manifest", bearer, attempt).content
    )
    assert {r["as_of"] for r in rows} == {manifest["as_of"]}
    assert manifest["patient_id"] == str(patient)
    assert str(attachment) in json.dumps(manifest)
    after = _state(clinic)
    assert len(after["clinical_revisions"]) == len(before["clinical_revisions"]) + 1
    _ready_evidence(after, ready)


@pytest.mark.parametrize("artifact", ["record", "manifest"])
@pytest.mark.parametrize("first_index", [0, 1])
def test_same_artifact_grant_has_exactly_one_redeeming_winner(
    exports, artifact, first_index
):
    clinic, actor = exports, exports.owner
    ready, _, _, _ = _create(clinic, actor, _new(clinic))
    export_id = UUID(ready["export_id"])
    bearer, first = _grant_attempt(clinic, actor, export_id, artifact)
    second = UUID(
        str(_preflight(clinic, actor, export_id, artifact, bearer)["attempt_id"])
    )
    attempts = [first, second]
    before = _state(clinic)
    physical = _physical(clinic)
    redeem = lambda index: _redeem(
        clinic, actor, export_id, artifact, bearer, attempts[index]
    )
    winner, loser = _ordered(
        clinic,
        lambda: redeem(first_index),
        lambda: redeem(1 - first_index),
        "UPDATE public.download_grants",
        lambda observer: _assert_same(clinic, observer, before),
    )
    assert winner.content
    with pytest.raises(ContractError) as denial:
        loser.result()
    assert denial.value.status_code == 404
    committed = _state(clinic)
    _only_changes(
        before, committed, {"download_grants", "staging_attempts", "sensitive_audit"}
    )
    (grant,) = _export_rows(committed, "download_grants", export_id)
    assert grant["state"] == "CONSUMED"
    (audit,) = [
        a
        for a in committed["sensitive_audit"]
        if a["id"] == grant["redemption_audit_id"]
    ]
    assert audit["after_state"]["attempt_id"] == str(attempts[first_index])
    assert (
        _download_status(clinic, actor, export_id, artifact, attempts[first_index])[
            "outcome"
        ]
        == "COMMITTED"
    )
    assert (
        _download_status(clinic, actor, export_id, artifact, attempts[1 - first_index])[
            "outcome"
        ]
        == "PENDING"
    )
    for index in (0, 1):
        with pytest.raises(ContractError):
            redeem(index)
    assert _state(clinic) == committed
    assert _physical(clinic) == _after_disposal(physical, attempts[first_index])


@pytest.mark.parametrize("first_kind", ["record", "manifest"])
def test_independent_artifact_grants_each_consume_once(exports, first_kind):
    clinic, actor = exports, exports.owner
    ready, _, _, _ = _create(clinic, actor, _new(clinic))
    export_id = UUID(ready["export_id"])
    second_kind = "manifest" if first_kind == "record" else "record"
    grants = {
        kind: _grant_attempt(clinic, actor, export_id, kind)
        for kind in (first_kind, second_kind)
    }
    before = _state(clinic)
    physical = _physical(clinic)
    redeem = lambda kind: _redeem(clinic, actor, export_id, kind, *grants[kind])
    first, second = _ordered(
        clinic,
        lambda: redeem(first_kind),
        lambda: redeem(second_kind),
        "UPDATE public.download_grants",
        lambda observer: _assert_same(clinic, observer, before),
    )
    contents = {first_kind: first.content, second_kind: second.result().content}
    assert (
        contents["record"]
        and json.loads(contents["manifest"])["patient_id"] == ready["patient_id"]
    )
    after = _state(clinic)
    _only_changes(
        before, after, {"download_grants", "staging_attempts", "sensitive_audit"}
    )
    rows = _export_rows(after, "download_grants", export_id)
    assert {g["artifact_kind"]: g["state"] for g in rows} == {
        "RECORD": "CONSUMED",
        "MANIFEST": "CONSUMED",
    }
    assert len({g["redemption_audit_id"] for g in rows}) == 2
    for kind in grants:
        with pytest.raises(ContractError):
            redeem(kind)
    assert _state(clinic) == after
    assert _physical(clinic) == _after_disposal(
        physical, *(attempt for _, attempt in grants.values())
    )


def _withdrawal(clinic, actor, withdrawal, request):
    if withdrawal == "disable":
        return (
            lambda: _disable_receptionist(clinic),
            clinic.runtime,
            "UPDATE public.staff_accounts",
            "SELECT public.f01_activate()",
        )
    if withdrawal == "manager":
        return (
            lambda: _owner_changes_manager(clinic, False, 1),
            clinic.runtime,
            "SELECT public.set_receptionist_operational_manager(",
            "SELECT public.f01_activate()",
        )
    if withdrawal == "session":
        sql = 'DELETE FROM public."session"'

        def revoke():
            with clinic.migration.begin() as conn:
                assert (
                    conn.execute(
                        text(sql + " WHERE id=:id"), {"id": actor.session_id}
                    ).rowcount
                    == 1
                )

        return revoke, clinic.migration, sql, sql
    _, engine, operator_id, secret = request.getfixturevalue("operator_identity")
    verified = authenticate_operator(engine, operator_id, secret, clinic.config.policy)
    with clinic.migration.connect() as observer:
        revision = observer.scalar(
            text("SELECT lifecycle_revision FROM public.organizations WHERE id=:id"),
            {"id": clinic.tenant},
        )
    sql = "SELECT public.operator_change_clinic_state("
    return (
        lambda: change_clinic_state(
            engine,
            verified,
            clinic.tenant,
            revision,
            "SUSPENDED",
            "Synthetic export authority withdrawal",
        ),
        engine,
        sql,
        sql,
    )


@pytest.mark.parametrize("phase", ["publish", "redeem-record", "redeem-manifest"])
@pytest.mark.parametrize("export_first", [True, False])
@pytest.mark.parametrize("withdrawal", ["disable", "manager", "session", "suspension"])
def test_authority_withdrawal_and_export_commit_serialize(
    exports, phase, export_first, withdrawal, request
):
    clinic = exports
    actor = clinic.receptionist
    if withdrawal == "manager":
        _owner_changes_manager(clinic, True, 0)
        actor = _fresh_receptionist_session(clinic, 1)
    withdraw, engine, withdrawal_sql, waiter_sql = _withdrawal(
        clinic, actor, withdrawal, request
    )
    patient = _new(clinic)
    _, prepared, key = _prepare(clinic, actor, patient)
    export_id = UUID(prepared["export_id"])
    if phase == "publish":
        execute = lambda: _publish(clinic, actor, prepared, key)
        checkpoint_sql = "INSERT INTO public.private_objects"
    else:
        _publish(clinic, actor, prepared, key)
        kind = phase.removeprefix("redeem-")
        bearer, attempt = _grant_attempt(clinic, actor, export_id, kind)
        execute = lambda: _redeem(clinic, actor, export_id, kind, bearer, attempt)
        checkpoint_sql = "UPDATE public.download_grants"
    before, physical = _state(clinic), _physical(clinic)
    checkpoint = lambda observer: _assert_same(clinic, observer, before)
    if export_first:
        result, withdrawal_result = _ordered(
            clinic,
            execute,
            withdraw,
            checkpoint_sql,
            checkpoint,
            waiter_engine=engine,
            waiter_sql=waiter_sql,
        )
        withdrawal_result.result()
        if phase == "publish":
            _ready_evidence(_state(clinic), result)
        else:
            assert result.content
    else:
        _, denied = _ordered(
            clinic,
            withdraw,
            execute,
            withdrawal_sql,
            checkpoint,
            holder_engine=engine,
        )
        with pytest.raises(ContractError) as rejection:
            denied.result()
        assert rejection.value.status_code in {401, 403}
    after = _state(clinic)
    _only_changes(
        before,
        after,
        {
            "sensitive_audit",
            "outbox_events",
            *(
                {
                    "patient_exports",
                    "private_objects",
                    "export_artifacts",
                    "staging_attempts",
                    "idempotency_receipts",
                }
                if export_first and phase == "publish"
                else set()
            ),
            *(
                {"download_grants", "staging_attempts"}
                if export_first and phase != "publish"
                else set()
            ),
        },
    )
    if phase == "publish":
        if not export_first:
            _no_ready(after, export_id)
        assert _physical(clinic) == physical
    else:
        (grant,) = _export_rows(after, "download_grants", export_id)
        assert grant["state"] == ("CONSUMED" if export_first else "ISSUED")
        if export_first:
            (audit,) = [
                a
                for a in after["sensitive_audit"]
                if a["id"] == grant["redemption_audit_id"]
            ]
            assert audit["after_state"]["attempt_id"] == str(attempt)
        assert _physical(clinic) == (
            _after_disposal(physical, attempt) if export_first else physical
        )
    with pytest.raises(ContractError):
        execute()
    assert _state(clinic) == after
    if withdrawal == "manager":
        fresh = _fresh_receptionist_session(clinic, 2)
        # The manager permission is not export authority. A new live session still qualifies.
        ready, _, _, _ = _create(clinic, fresh, _new(clinic))
        bearer, attempt = _grant_attempt(clinic, fresh, ready["export_id"], "record")
        assert _redeem(
            clinic, fresh, UUID(ready["export_id"]), "record", bearer, attempt
        ).content


def _clock_ms(connection):
    return connection.scalar(
        text("SELECT floor(extract(epoch FROM clock_timestamp())*1000)::bigint")
    )


@pytest.mark.parametrize("phase", ["reserve", "extract", "publish", "redeem"])
def test_expired_signed_export_phase_leaves_no_effects(exports, phase):
    clinic, actor = exports, exports.owner
    patient, key = _new(clinic), str(uuid4())
    if phase == "reserve":
        execute = lambda timestamp: _reserve(
            clinic, actor, patient, key, timestamp=timestamp
        )
    elif phase == "extract":
        reserved = _reserve(clinic, actor, patient, key)
        execute = lambda timestamp: _extract(
            clinic, actor, reserved, key, timestamp=timestamp
        )
    else:
        reserved, prepared, key = _prepare(clinic, actor, patient, key)
        if phase == "publish":
            execute = lambda timestamp: _publish(
                clinic, actor, prepared, key, timestamp=timestamp
            )
        else:
            ready = _publish(clinic, actor, prepared, key)
            export_id = UUID(ready["export_id"])
            bearer, attempt = _grant_attempt(clinic, actor, export_id, "record")
            execute = lambda timestamp: _redeem(
                clinic, actor, export_id, "record", bearer, attempt, timestamp=timestamp
            )
    before, physical = _state(clinic), _physical(clinic)
    with clinic.migration.connect() as observer:
        timestamp = str(
            _clock_ms(observer)
            - 1000 * (clinic.config.policy.signed_request_freshness_seconds + 1)
        )
    # Gate registration may reject before the service, or the protected activation may reject.
    with pytest.raises((ContractError, DBAPIError)) as denied:
        execute(timestamp)
    if isinstance(denied.value, ContractError):
        assert denied.value.status_code in {401, 403}
    else:
        assert denied.value.orig.sqlstate in {"22023", "28000", "42501"}
    assert _state(clinic) == before and _physical(clinic) == physical
    assert execute(None)


def test_export_publish_proof_expires_behind_real_authority_lock(exports):
    clinic, actor = exports, exports.owner
    reserved, prepared, key = _prepare(clinic, actor, _new(clinic))
    before, physical = _state(clinic), _physical(clinic)
    horizon = []

    def hold():
        with clinic.migration.begin() as conn:
            conn.execute(
                text("SELECT id FROM public.organizations WHERE id=:id FOR UPDATE"),
                {"id": clinic.tenant},
            )

    def compete():
        freshness = clinic.config.policy.signed_request_freshness_seconds
        with clinic.migration.connect() as observer:
            timestamp = _clock_ms(observer) - freshness * 1000 + 5000
        horizon.append(timestamp + freshness * 1000)
        return _publish(clinic, actor, prepared, key, timestamp=str(timestamp))

    def checkpoint(observer):
        _assert_same(clinic, observer, before)
        deadline = monotonic() + 10
        while _clock_ms(observer) <= horizon[0]:
            assert monotonic() < deadline
            sleep(0.02)

    _, denied = _ordered(
        clinic,
        hold,
        compete,
        "SELECT id FROM public.organizations WHERE id=",
        checkpoint,
        holder_engine=clinic.migration,
    )
    with pytest.raises(ContractError) as rejection:
        denied.result()
    assert rejection.value.status_code in {401, 403}
    assert _state(clinic) == before and _physical(clinic) == physical
    assert _reconcile(clinic, actor, reserved, key) == prepared
    ready = _publish(clinic, actor, prepared, key)
    _ready_evidence(_state(clinic), ready)


def test_reserve_publish_and_redeem_unknown_commit_reconcile_before_replay(
    exports, monkeypatch, worker
):
    clinic, actor = exports, exports.owner
    patient, key = _new(clinic), str(uuid4())
    from carepulse.files.export_contracts import ReserveExport
    from carepulse.identity.contracts import normalized_command_digest

    command = _command()
    digest = normalized_command_digest(
        "exports.create",
        ReserveExport.model_validate(command),
        target={"patient_id": patient},
    )
    _lost_commit(
        clinic, monkeypatch, lambda: _reserve(clinic, actor, patient, key, command)
    )
    reserved = _status(clinic, actor, patient, key, digest)
    assert reserved["phase"] == "RESERVED"
    prepared = _extract(clinic, actor, reserved, key)
    prior, physical = _state(clinic), _physical(clinic)

    def abort(_conn, _cursor, statement, _params, _ctx, _many):
        if "INSERT INTO public.sensitive_audit" in statement:
            raise RuntimeError("synthetic rollback before commit")

    event.listen(clinic.runtime, "after_cursor_execute", abort)
    try:
        with pytest.raises(RuntimeError, match="synthetic rollback before commit"):
            _publish(clinic, actor, prepared, key)
    finally:
        event.remove(clinic.runtime, "after_cursor_execute", abort)
    assert _state(clinic) == prior and _physical(clinic) == physical
    assert _reconcile(clinic, actor, reserved, key) == prepared
    _lost_commit(clinic, monkeypatch, lambda: _publish(clinic, actor, prepared, key))
    ready = _reconcile(clinic, actor, reserved, key)
    committed = _state(clinic)
    _ready_evidence(committed, ready)
    assert _publish(clinic, actor, prepared, key) == ready
    target = CleanupTarget(
        clinic.tenant, "EXPORT", UUID(ready["export_id"]), ready["generation"], uuid4()
    )
    with pytest.raises(ContractError):
        cleanup_generation(worker, clinic.file_settings, target)
    assert _state(clinic) == committed and _physical(clinic) == physical
    for kind in ("record", "manifest"):
        bearer, attempt = _grant_attempt(clinic, actor, target.owner_id, kind)
        _lost_commit(
            clinic,
            monkeypatch,
            lambda kind=kind, bearer=bearer, attempt=attempt: _redeem(
                clinic, actor, target.owner_id, kind, bearer, attempt
            ),
        )
        assert (
            _download_status(clinic, actor, target.owner_id, kind, attempt)["outcome"]
            == "COMMITTED"
        )
        after = _state(clinic)
        with pytest.raises(ContractError):
            _redeem(clinic, actor, target.owner_id, kind, bearer, attempt)
        assert _state(clinic) == after
        preflight = replace(target, claimant_id=uuid4())
        cleanup_preflight(worker, clinic.file_settings, preflight, attempt)
        assert _state(clinic) == after
        assert not (clinic.file_settings.root / str(attempt)).exists()
        physical = _after_disposal(physical, attempt)
    assert _physical(clinic) == physical


def _wait_abandoned(clinic, export_id):
    with clinic.migration.connect() as observer:
        horizon = observer.scalar(
            text("""
            SELECT greatest(e.lease_expires_at,e.created_at+make_interval(secs=>:lease),
                s.lease_expires_at,s.created_at+make_interval(secs=>:lease))
            FROM public.patient_exports e JOIN public.staging_attempts s ON s.export_id=e.id
                AND s.generation=e.generation AND s.phase='EXPORT_EXTRACT' WHERE e.id=:id
        """),
            {"id": export_id, "lease": clinic.file_settings.lease_seconds},
        )
        deadline = monotonic() + clinic.file_settings.lease_seconds + 10
        while observer.scalar(text("SELECT clock_timestamp()")) <= horizon:
            assert monotonic() < deadline, "Export lease never expired"
            sleep(0.02)


def _quota_observed(clinic, patient):
    with clinic.migration.connect() as observer:
        return tuple(
            observer.execute(
                text("SELECT * FROM public.b22_export_reservations(:t,:p)"),
                {"t": clinic.tenant, "p": patient},
            ).one()
        )


@pytest.mark.parametrize("publish_first", [True, False])
def test_cleanup_and_ready_publication_serialize_exact_generation(
    exports, worker, publish_first
):
    clinic, actor = exports, exports.owner
    patient = _new(clinic)
    if not publish_first:
        clinic.file_settings = replace(clinic.file_settings, lease_seconds=5)
    reserved, prepared, key = _prepare(clinic, actor, patient)
    export_id = UUID(prepared["export_id"])
    target = CleanupTarget(clinic.tenant, "EXPORT", export_id, 1, uuid4())
    assert _reconcile(clinic, actor, reserved, key) == prepared
    before, physical = _state(clinic), _physical(clinic)
    assert set(physical) == {
        prepared["record_object_id"],
        prepared["manifest_object_id"],
    }
    count, reserved_bytes = _quota_observed(clinic, patient)
    assert count == 2 and reserved_bytes > 0
    publish = lambda: _publish(clinic, actor, prepared, key)
    dispose = lambda: cleanup_generation(worker, clinic.file_settings, target)
    claim_sql = "SELECT * FROM public.f01_b21_cleanup_claim("

    def checkpoint(observer):
        _assert_same(clinic, observer, before)
        assert _physical(clinic) == physical

    with pytest.raises(ContractError):
        dispose()
    assert _state(clinic) == before
    if publish_first:
        ready, denied = _ordered(
            clinic,
            publish,
            dispose,
            "INSERT INTO public.private_objects",
            checkpoint,
            waiter_engine=worker,
            waiter_sql=claim_sql,
        )
        with pytest.raises(ContractError):
            denied.result()
        committed = _state(clinic)
        _ready_evidence(committed, ready)
        assert _physical(clinic) == physical
        assert _quota_observed(clinic, patient) == (
            2,
            sum(
                a["byte_length"]
                for a in _export_rows(committed, "export_artifacts", export_id)
            ),
        )
    else:
        _wait_abandoned(clinic, export_id)
        _, denied = _ordered(
            clinic,
            dispose,
            publish,
            claim_sql,
            checkpoint,
            holder_engine=worker,
        )
        with pytest.raises(ContractError):
            denied.result()
        after = _state(clinic)
        _no_ready(after, export_id)
        assert _export_rows(after, "patient_exports", export_id)[0]["state"] == "FAILED"
        assert (
            _export_rows(after, "staging_attempts", export_id)[0]["state"] == "DISPOSED"
        )
        assert _quota_observed(clinic, patient) == (0, 0)
        disposed = _after_disposal(physical, *physical)
        assert _physical(clinic) == disposed
        dispose()
        assert _state(clinic) == after and _physical(clinic) == disposed
        with pytest.raises(ContractError):
            cleanup_generation(
                worker, clinic.file_settings, replace(target, claimant_id=uuid4())
            )
        assert _state(clinic) == after
        clinic.file_settings = replace(clinic.file_settings, lease_seconds=120)
        reset = _reserve(clinic, actor, patient, key)
        assert reset["generation"] == 2 and reset["export_id"] == str(export_id)
        replacement = _extract(clinic, actor, reset, key)
        newer = _physical(clinic)
        assert set(newer).isdisjoint(physical)
        assert {k: newer[k] for k in disposed} == disposed
        assert set(newer) - set(disposed) == {
            replacement["record_object_id"],
            replacement["manifest_object_id"],
        }
        with pytest.raises(ContractError):
            dispose()
        with pytest.raises(DBAPIError) as stale_finish, worker.begin() as connection:
            connection.execute(
                text(
                    "SELECT public.f01_b21_cleanup_finish(:tenant,'EXPORT',:id,1,:claimant)"
                ),
                {
                    "tenant": clinic.tenant,
                    "id": export_id,
                    "claimant": target.claimant_id,
                },
            )
        assert stale_finish.value.orig.sqlstate == "23514"
        with pytest.raises(ContractError):
            publish()
        assert _physical(clinic) == newer
        ready = _publish(clinic, actor, replacement, key)
        _ready_evidence(_state(clinic), ready)
        assert _reconcile(clinic, actor, reset, key) == ready


@pytest.mark.parametrize("missing_kind", ["record", "manifest"])
def test_partial_candidate_cleanup_releases_only_failed_reservation(
    exports, worker, missing_kind
):
    clinic, actor = exports, exports.owner
    patient = _new(clinic)
    ready, _, _, _ = _create(clinic, actor, patient)
    actual = _quota_observed(clinic, patient)
    committed_physical = _physical(clinic)
    clinic.file_settings = replace(clinic.file_settings, lease_seconds=5)
    reserved, prepared, key = _prepare(clinic, actor, patient)
    failed = UUID(prepared["export_id"])
    target = CleanupTarget(clinic.tenant, "EXPORT", failed, 1, uuid4())
    # Actual missing private candidate (not a simulated successful renderer).
    (clinic.file_settings.root / prepared[f"{missing_kind}_object_id"]).unlink()
    prior, remaining = _state(clinic), _physical(clinic)
    assert _reconcile(clinic, actor, reserved, key)["phase"] == "PENDING"
    with pytest.raises(ContractError):
        _publish(clinic, actor, prepared, key)
    with pytest.raises(ContractError):
        _issue(clinic, actor, failed, "record")
    assert _state(clinic) == prior and _physical(clinic) == remaining
    assert _quota_observed(clinic, patient)[0] == actual[0] + 2
    with pytest.raises(ContractError):
        cleanup_generation(worker, clinic.file_settings, target)
    _wait_abandoned(clinic, failed)
    cleanup_generation(worker, clinic.file_settings, target)
    after = _state(clinic)
    _no_ready(after, failed)
    _ready_evidence(after, ready)
    assert _quota_observed(clinic, patient) == actual
    assert _physical(clinic) == _after_disposal(
        committed_physical, prepared["record_object_id"], prepared["manifest_object_id"]
    )


def test_extract_lost_commit_without_render_reprepares_only_after_disposal(
    exports, worker, monkeypatch
):
    clinic, actor = exports, exports.owner
    patient, key = _new(clinic), str(uuid4())
    clinic.file_settings = replace(clinic.file_settings, lease_seconds=5)
    reserved = _reserve(clinic, actor, patient, key)
    _lost_commit(clinic, monkeypatch, lambda: _extract(clinic, actor, reserved, key))
    export_id = UUID(reserved["export_id"])
    assert _reconcile(clinic, actor, reserved, key)["phase"] == "PENDING"
    before = _state(clinic)
    _no_ready(before, export_id)
    assert not _physical(clinic)
    target = CleanupTarget(clinic.tenant, "EXPORT", export_id, 1, uuid4())
    with pytest.raises(ContractError):
        cleanup_generation(worker, clinic.file_settings, target)
    assert _state(clinic) == before
    _wait_abandoned(clinic, export_id)
    assert _reconcile(clinic, actor, reserved, key)["phase"] == "ABORTED"
    cleanup_generation(worker, clinic.file_settings, target)
    (old_attempt,) = _export_rows(before, "staging_attempts", export_id)
    disposed = _after_disposal(
        {}, old_attempt["attempt_id"], old_attempt["b22_manifest_locator"]
    )
    assert _physical(clinic) == disposed
    clinic.file_settings = replace(clinic.file_settings, lease_seconds=120)
    reset = _reserve(clinic, actor, patient, key)
    assert reset["generation"] == 2 and reset["export_id"] == str(export_id)
    with pytest.raises(ContractError):
        _extract(clinic, actor, reserved, key)
    replacement = _extract(clinic, actor, reset, key)
    ready = _publish(clinic, actor, replacement, key)
    _ready_evidence(_state(clinic), ready)
    physical = _physical(clinic)
    assert {k: physical[k] for k in disposed} == disposed
    assert set(physical) - set(disposed) == {
        replacement["record_object_id"],
        replacement["manifest_object_id"],
    }


def test_expired_handoff_and_abandoned_preflight_cleanup_preserve_ready_bytes(
    exports, worker
):
    clinic, actor = exports, exports.owner
    ready, _, _, _ = _create(clinic, actor, _new(clinic))
    export_id = UUID(ready["export_id"])
    originals = _physical(clinic)
    clinic.config = replace(
        clinic.config,
        policy=replace(clinic.config.policy, download_grant_expiry_seconds=5),
    )
    bearer, attempt = _grant_attempt(clinic, actor, export_id, "record")
    target = CleanupTarget(
        clinic.tenant, "EXPORT", export_id, ready["generation"], uuid4()
    )
    before = _state(clinic)
    with pytest.raises(ContractError):
        cleanup_preflight(worker, clinic.file_settings, target, attempt)
    assert _state(clinic) == before
    with clinic.migration.connect() as observer:
        horizon = observer.scalar(
            text("SELECT expires_at FROM public.download_grants WHERE export_id=:id"),
            {"id": export_id},
        )
        deadline = monotonic() + 10
        while observer.scalar(text("SELECT clock_timestamp()")) <= horizon:
            assert monotonic() < deadline
            sleep(0.02)
    assert (
        _download_status(clinic, actor, export_id, "record", attempt)["outcome"]
        == "ABORTED"
    )
    with pytest.raises(ContractError) as denied:
        _redeem(clinic, actor, export_id, "record", bearer, attempt)
    assert denied.value.status_code == 404
    assert _state(clinic) == before
    cleanup_preflight(worker, clinic.file_settings, target, attempt)
    after = _state(clinic)
    _only_changes(before, after, {"staging_attempts"})
    assert (
        next(s for s in after["staging_attempts"] if s["attempt_id"] == str(attempt))[
            "state"
        ]
        == "DISPOSED"
    )
    assert _physical(clinic) == _after_disposal(originals, attempt)
    _ready_evidence(after, ready)
    cleanup_preflight(worker, clinic.file_settings, target, attempt)
    assert _state(clinic) == after and _physical(clinic) == _after_disposal(
        originals, attempt
    )


def test_signed_wrong_export_attempt_phase_actor_and_digest_have_zero_effects(exports):
    clinic, actor = exports, exports.owner
    patient = _new(clinic)
    foreign, foreign_patient = _foreign_actor_and_patient(clinic)
    _, prepared, key = _prepare(clinic, actor, patient)
    _, other, _ = _prepare(clinic, foreign, UUID(foreign_patient))
    before, physical = _state(clinic), _physical(clinic)
    foreign_before = _state(clinic, tenant=UUID(foreign.organization_id))
    for overrides in (
        {"attempt_id": other["attempt_id"]},
        {"generation": 2},
        {"request_digest": "0" * 64},
        {"snapshot_digest": "0" * 64},
        {"record_digest": "0" * 64},
        {"manifest_object_id": other["manifest_object_id"]},
    ):
        with pytest.raises(ContractError) as denied:
            _publish(clinic, actor, prepared, key, **overrides)
        assert denied.value.status_code in {403, 404, 409, 503}
        assert _state(clinic) == before and _physical(clinic) == physical
        assert _state(clinic, tenant=UUID(foreign.organization_id)) == foreign_before
    for wrong_actor, wrong_key in (
        (foreign, key),
        (clinic.receptionist, key),
        (actor, str(uuid4())),
    ):
        with pytest.raises(ContractError) as denied:
            _publish(clinic, wrong_actor, prepared, wrong_key)
        assert denied.value.status_code in {403, 404, 409}
        assert _state(clinic) == before and _physical(clinic) == physical
        assert _state(clinic, tenant=UUID(foreign.organization_id)) == foreign_before
    from carepulse.files.export_contracts import PublishExport
    from carepulse.files.exports import publish_export

    body = {
        field: prepared[field]
        for field in (
            "patient_id",
            "generation",
            "request_digest",
            "attempt_id",
            "snapshot_digest",
            "record_object_id",
            "manifest_object_id",
            "record_digest",
            "manifest_digest",
        )
    } | {"expected_revision": prepared["revision"]}
    export_id = UUID(prepared["export_id"])
    with pytest.raises((ContractError, DBAPIError)) as denied:
        _phase(
            clinic,
            actor,
            "EXPORT_PUBLISH",
            f"/v1/exports/{export_id}/extract",
            lambda ctx: publish_export(
                ctx, export_id, PublishExport.model_validate(body)
            ),
            body=body,
            key=key,
        )
    if isinstance(denied.value, DBAPIError):
        assert denied.value.orig.sqlstate in {"22023", "42501", "28000"}
    else:
        assert denied.value.status_code in {401, 403, 404, 422}
    assert _state(clinic) == before and _physical(clinic) == physical
    assert _state(clinic, tenant=UUID(foreign.organization_id)) == foreign_before
    ready = _publish(clinic, actor, prepared, key)
    _ready_evidence(_state(clinic), ready)
