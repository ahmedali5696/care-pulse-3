"""B-21 file publication under real signed PostgreSQL authority and locks."""

import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime
from hashlib import sha256
from threading import Event, get_ident
from time import monotonic, sleep
from urllib.parse import urlencode
from uuid import UUID, uuid4

import pytest
from carepulse.config import Endpoint, FileRuntimeSettings, file_policy_digest
from carepulse.files import downloads
from carepulse.files.cleanup import CleanupTarget, cleanup_generation
from carepulse.files.context import FileRequest
from carepulse.files.contracts import (
    MAX_CHUNK,
    ChunkIdentity,
    ChunkPublish,
    ChunkStage,
    FinalizePublish,
    FinalizeStatus,
    Generation,
    InitiateAttachment,
)
from carepulse.files.crypto import open_stage
from carepulse.files.downloads import (
    download_status,
    issue_grant,
    preflight_download,
    redeem_download,
)
from carepulse.files.lifecycle import (
    finalize_status,
    initiate_attachment,
    prepare_finalization,
    publish_finalization,
)
from carepulse.files.scanner import ScanEvidence
from carepulse.files.uploads import publish_chunk, stage_chunk, upload_status
from carepulse.identity.contracts import ContractError
from carepulse.identity.signing import canonical_query
from carepulse.identity.staff import change_receptionist
from carepulse.identity.staff_contracts import StaffCommand
from carepulse.provisioning.operators import authenticate_operator
from carepulse.provisioning.service import change_clinic_state
from postgres_locks import wait_for_postgres_lock
from runtime_identity_fixture import registered_test_request, signed_test_transaction
from sqlalchemy import event, text
from sqlalchemy.exc import DBAPIError
from test_patients import patient_backend as patient_backend  # noqa: PLC0414
from test_pricing import _fresh_receptionist_session, _owner_changes_manager
from test_provisioning import operator_identity as operator_identity  # noqa: PLC0414
from test_request_boundary import boundary_data as boundary_data  # noqa: PLC0414
from test_w3_boundary_security import _foreign_actor_and_patient
from test_w3_checkin import _new_patient
from test_w3_cutoff_races import worker as worker  # noqa: PLC0414


@pytest.fixture
def files(patient_backend, tmp_path, monkeypatch):
    clinic = patient_backend
    policy = replace(
        clinic.config.policy.file_policy,
        allowed_classes=("preliminary-report",),
        max_file_bytes=2 * MAX_CHUNK,
        max_total_storage_bytes_per_record=2 * MAX_CHUNK,
        scanner_required=True,
    )
    clinic.config = replace(
        clinic.config,
        policy=replace(
            clinic.config.policy, file_policy=policy, download_grant_expiry_seconds=120
        ),
        scan_enabled=True,
        scan=Endpoint("scan", 3310),
        file_encryption_key="synthetic-v1=" + "ab" * 32,
    )
    clinic.file_settings = FileRuntimeSettings(tmp_path, 120, 10, True)

    # DB-lane tests isolate the external ClamAV dependency only. T022 uses the actual scanner.
    def scanned(config, attachment, content, timeout):
        assert (
            config.scan_enabled
            and attachment.declared_mime == "text/plain"
            and timeout == 10
        )
        return ScanEvidence(
            "CLEAN",
            "ClamAV",
            "synthetic-protocol",
            sha256(content).hexdigest(),
            "text/plain",
        )

    monkeypatch.setattr("carepulse.files.lifecycle.scan_attachment", scanned)
    return clinic


def _phase(
    clinic,
    actor,
    purpose,
    path,
    execute,
    *,
    method="POST",
    body=None,
    key="",
    query=None,
    timestamp=None,
):
    payload = (
        body
        if isinstance(body, bytes)
        else (
            json.dumps(body, separators=(",", ":")).encode()
            if body is not None
            else b""
        )
    )
    identity = replace(
        actor,
        method=method,
        path=path,
        purpose=purpose,
        query=canonical_query(
            urlencode(
                {
                    "policy_digest": file_policy_digest(clinic.config.policy),
                    **(query or {}),
                }
            )
        ),
        body_sha256=sha256(payload).hexdigest(),
        timestamp=timestamp or str(int(datetime.now(UTC).timestamp() * 1000)),
        nonce=f"synthetic_{uuid4().hex}",
        idempotency_key=key,
    )
    with registered_test_request(clinic, identity, payload):
        return execute(
            FileRequest(clinic.runtime, identity, clinic.config, clinic.file_settings)
        )


def _initiate(clinic, actor, patient, length, key):
    body = {
        "patient_id": str(patient),
        "class": "preliminary-report",
        "filename": "synthetic.txt",
        "declared_mime": "text/plain",
        "size_bytes": length,
    }
    return _phase(
        clinic,
        actor,
        "ATTACHMENT_INITIATE",
        "/v1/attachments/initiate",
        lambda ctx: initiate_attachment(ctx, InitiateAttachment.model_validate(body)),
        body=body,
        key=key,
    )


def _stage(clinic, actor, attachment, body, *, offset, total, whole, revision):
    command = ChunkStage(
        generation=1,
        offset=offset,
        total_length=total,
        whole_digest=whole,
        expected_revision=revision,
    )
    return _phase(
        clinic,
        actor,
        "ATTACHMENT_UPLOAD",
        f"/v1/attachments/{attachment}/upload",
        lambda ctx: stage_chunk(ctx, attachment, command, body),
        body=body,
        query=command.model_dump(),
        key=f"upload:1:{offset}",
    )


def _publish(clinic, actor, attachment, staged, **overrides):
    fields = {
        name: staged[name]
        for name in (
            "attempt_id",
            "generation",
            "offset",
            "chunk_length",
            "chunk_digest",
            "total_length",
            "whole_digest",
        )
    }
    command = ChunkPublish.model_validate(
        fields | {"expected_revision": staged["revision"]} | overrides
    )
    return _phase(
        clinic,
        actor,
        "ATTACHMENT_UPLOAD_PUBLISH",
        f"/v1/attachments/{attachment}/upload/publish",
        lambda ctx: publish_chunk(ctx, attachment, command),
        body=command.model_dump(mode="json"),
        key=f"upload:1:{command.offset}",
    )


def _status(clinic, actor, attachment, staged):
    fields = {
        name: staged[name]
        for name in (
            "generation",
            "offset",
            "chunk_length",
            "chunk_digest",
            "total_length",
            "whole_digest",
        )
    }
    chunk = ChunkIdentity.model_validate(fields)
    return _phase(
        clinic,
        actor,
        "ATTACHMENT_UPLOAD_STATUS",
        f"/v1/attachments/{attachment}/upload/status",
        lambda ctx: upload_status(ctx, attachment, 1, chunk),
        method="GET",
        query=fields,
        key=f"upload:{chunk.generation}:{chunk.offset}",
    )


def _prepare(clinic, actor, attachment, revision, key):
    command = Generation(generation=1, expected_revision=revision)
    return _phase(
        clinic,
        actor,
        "ATTACHMENT_FINALIZE_PREPARE",
        f"/v1/attachments/{attachment}/finalize/prepare",
        lambda ctx: prepare_finalization(ctx, attachment, command),
        body=command.model_dump(),
        key=key,
    )


def _finalize(clinic, actor, attachment, prepared, key, *, timestamp=None):
    command = FinalizePublish(
        generation=1,
        expected_revision=prepared["revision"],
        attempt_id=UUID(prepared["attempt_id"]),
        source_digest=prepared["source_digest"],
        candidate_digest=prepared["candidate_digest"],
    )
    return _phase(
        clinic,
        actor,
        "ATTACHMENT_FINALIZE_PUBLISH",
        f"/v1/attachments/{attachment}/finalize/publish",
        lambda ctx: publish_finalization(ctx, attachment, command),
        body=command.model_dump(mode="json"),
        key=key,
        timestamp=timestamp,
    )


def _prepared_file(
    clinic, actor, patient, content=b"synthetic original", *, lease_seconds=None
):
    attachment = UUID(
        _initiate(clinic, actor, patient, len(content), str(uuid4()))["attachment_id"]
    )
    staged = _stage(
        clinic,
        actor,
        attachment,
        content,
        offset=0,
        total=len(content),
        whole=sha256(content).hexdigest(),
        revision=0,
    )
    published = _publish(clinic, actor, attachment, staged)
    if lease_seconds is not None:
        clinic.file_settings = replace(
            clinic.file_settings, lease_seconds=lease_seconds
        )
    key = str(uuid4())
    return (
        attachment,
        _prepare(clinic, actor, attachment, published["revision"], key),
        key,
    )


def _rows(clinic, relation, *, patient=None):
    # These fixed table names are test code, never user input.
    assert relation in {
        "attachments",
        "upload_chunks",
        "staging_attempts",
        "private_objects",
        "download_grants",
        "sensitive_audit",
        "idempotency_receipts",
        "outbox_events",
    }
    clause = " AND patient_id=:patient" if patient else ""
    with clinic.migration.connect() as conn:
        return conn.scalars(
            text(
                f"SELECT to_jsonb(r) FROM public.{relation} r WHERE organization_id=:tenant{clause} ORDER BY to_jsonb(r)::text"
            ),
            {"tenant": clinic.tenant, "patient": patient},
        ).all()


def _snapshot(clinic):
    return {
        name: _rows(clinic, name)
        for name in (
            "attachments",
            "upload_chunks",
            "staging_attempts",
            "private_objects",
            "download_grants",
            "sensitive_audit",
            "idempotency_receipts",
            "outbox_events",
        )
    }


def _ordered(
    clinic,
    holder,
    waiter,
    checkpoint_sql,
    checkpoint,
    *,
    holder_engine=None,
    waiter_engine=None,
    waiter_sql="SELECT public.f01_activate()",
):
    """Observe exact lock dependency across independent real runtime logins."""
    holder_engine = holder_engine or clinic.runtime
    waiter_engine = waiter_engine or clinic.runtime
    held, waiting, release = Event(), Event(), Event()
    threads, pids = {}, {}

    def after(conn, _cursor, sql, _params, _context, _many):
        if (
            threads.get(get_ident()) == "holder"
            and checkpoint_sql in sql
            and not held.is_set()
        ):
            pids["holder"] = conn.connection.driver_connection.info.backend_pid
            held.set()
            assert release.wait(15), "Missing PostgreSQL race release"

    def before(conn, _cursor, sql, _params, _context, _many):
        if threads.get(get_ident()) == "waiter" and waiter_sql in sql:
            pids["waiter"] = conn.connection.driver_connection.info.backend_pid
            waiting.set()

    def run(lane, call):
        threads[get_ident()] = lane
        return call()

    event.listen(holder_engine, "after_cursor_execute", after)
    event.listen(waiter_engine, "before_cursor_execute", before)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(run, "holder", holder)
            try:
                assert held.wait(15), "Holder did not reach tentative write"
                second = pool.submit(run, "waiter", waiter)
                assert waiting.wait(15), "Waiter did not reach authority"
                with clinic.migration.connect() as observer:
                    wait_for_postgres_lock(observer, pids["waiter"], pids["holder"])
                    checkpoint(observer)
            finally:
                release.set()
            return first.result(timeout=15), second
    finally:
        event.remove(holder_engine, "after_cursor_execute", after)
        event.remove(waiter_engine, "before_cursor_execute", before)


@pytest.mark.parametrize("owner_first", [True, False])
def test_quota_reservation_serializes_exact_winner(files, owner_first):
    clinic = files
    patient = UUID(_new_patient(clinic, clinic.owner, "Quota"))
    first, second = (
        (clinic.owner, clinic.receptionist)
        if owner_first
        else (clinic.receptionist, clinic.owner)
    )

    def checkpoint(observer):
        assert (
            observer.scalar(
                text("SELECT count(*) FROM public.attachments WHERE patient_id=:p"),
                {"p": patient},
            )
            == 0
        )

    winner, loser = _ordered(
        clinic,
        lambda: _initiate(clinic, first, patient, 17, str(uuid4())),
        lambda: _initiate(clinic, second, patient, 17, str(uuid4())),
        "INSERT INTO public.attachments",
        checkpoint,
    )
    with pytest.raises(ContractError) as denied:
        loser.result()
    assert denied.value.status_code == 409
    rows = _rows(clinic, "attachments", patient=patient)
    assert [(r["id"], r["uploader_id"], r["reserved_bytes"]) for r in rows] == [
        (winner["attachment_id"], first.staff_id, 17)
    ]
    assert (
        len(
            [
                r
                for r in _rows(clinic, "sensitive_audit")
                if r["action"] == "ATTACHMENT_INITIATED"
            ]
        )
        == 1
    )
    assert (
        len(
            [
                r
                for r in _rows(clinic, "idempotency_receipts")
                if r["operation"] == "attachments.initiate"
            ]
        )
        == 1
    )


def test_distinct_identical_chunks_and_fresh_acknowledgments(files):
    clinic, part = files, b"a" * MAX_CHUNK
    patient = UUID(_new_patient(clinic, clinic.owner, "Chunks"))
    attachment = UUID(
        _initiate(clinic, clinic.owner, patient, 2 * len(part), str(uuid4()))[
            "attachment_id"
        ]
    )
    whole = sha256(part + part).hexdigest()
    first = _stage(
        clinic,
        clinic.owner,
        attachment,
        part,
        offset=0,
        total=2 * len(part),
        whole=whole,
        revision=0,
    )
    assert _status(clinic, clinic.owner, attachment, first)["phase"] == "STAGED"
    ack = _publish(clinic, clinic.owner, attachment, first)
    before = _snapshot(clinic)
    assert _publish(clinic, clinic.owner, attachment, first) == ack
    assert _status(clinic, clinic.owner, attachment, first)["ack"] == ack
    with pytest.raises(ContractError):
        _stage(
            clinic,
            clinic.owner,
            attachment,
            b"b" * MAX_CHUNK,
            offset=0,
            total=2 * len(part),
            whole=whole,
            revision=ack["revision"],
        )
    assert _snapshot(clinic) == before
    second = _stage(
        clinic,
        clinic.owner,
        attachment,
        part,
        offset=len(part),
        total=2 * len(part),
        whole=whole,
        revision=ack["revision"],
    )
    assert second["attempt_id"] != first["attempt_id"]
    before = _snapshot(clinic)
    with pytest.raises(ContractError):
        _publish(
            clinic, clinic.owner, attachment, second, attempt_id=first["attempt_id"]
        )
    assert _snapshot(clinic) == before
    final = _publish(clinic, clinic.owner, attachment, second)
    assert final["committed_offset"] == 2 * len(part) and final["state"] == "STAGED"
    rows = sorted(
        _rows(clinic, "upload_chunks", patient=patient), key=lambda r: r["chunk_offset"]
    )
    assert [
        (r["chunk_offset"], r["chunk_length"], r["chunk_digest"]) for r in rows
    ] == [
        (0, len(part), sha256(part).hexdigest()),
        (len(part), len(part), sha256(part).hexdigest()),
    ]
    from carepulse.files.crypto import parse_keyring

    assembled = open_stage(
        parse_keyring(clinic.config.file_encryption_key),
        UUID(second["attempt_id"]),
        (clinic.file_settings.root / second["attempt_id"]).read_bytes(),
        2 * len(part),
    )
    assert assembled == part + part
    row = _rows(clinic, "attachments", patient=patient)[0]
    assert (row["assembly_length"], row["assembly_digest"], row["reserved_bytes"]) == (
        2 * len(part),
        whole,
        2 * len(part),
    )

    # Distinct complete-file identities compete at the same fresh position.
    # Reverse the winner on an independently initiated attachment.
    def competing_identity(winning, losing):
        patient = UUID(_new_patient(clinic, clinic.owner, "Offset Race"))
        attachment = UUID(
            _initiate(clinic, clinic.owner, patient, len(winning), str(uuid4()))[
                "attachment_id"
            ]
        )
        winner_digest = sha256(winning).hexdigest()

        def stage(content, revision=0):
            return _stage(
                clinic,
                clinic.owner,
                attachment,
                content,
                offset=0,
                total=len(content),
                whole=sha256(content).hexdigest(),
                revision=revision,
            )

        def checkpoint(observer):
            assert observer.execute(
                text(
                    "SELECT state, committed_offset, reserved_bytes FROM public.attachments WHERE id=:a"
                ),
                {"a": attachment},
            ).one() == (expected_state, 0, len(winning))
            assert (
                observer.scalar(
                    text(
                        "SELECT count(*) FROM public.upload_chunks WHERE attachment_id=:a"
                    ),
                    {"a": attachment},
                )
                == 0
            )

        expected_state = "INITIATED"
        before = _snapshot(clinic)
        staged, denied = _ordered(
            clinic,
            lambda: stage(winning),
            lambda: stage(losing),
            "INSERT INTO public.staging_attempts",
            checkpoint,
        )
        with pytest.raises(ContractError) as rejected:
            denied.result()
        assert rejected.value.status_code == 409
        reserved = _snapshot(clinic)
        for relation in before:
            if relation not in {"attachments", "staging_attempts"}:
                assert reserved[relation] == before[relation]
        attempts = [
            r
            for r in reserved["staging_attempts"]
            if r["attachment_id"] == str(attachment)
        ]
        assert len(attempts) == 1
        assert (attempts[0]["attempt_id"], attempts[0]["chunk_digest"]) == (
            staged["attempt_id"],
            winner_digest,
        )
        expected_state = "UPLOADING"
        ack, denied = _ordered(
            clinic,
            lambda: _publish(clinic, clinic.owner, attachment, staged),
            lambda: stage(losing, staged["revision"]),
            "INSERT INTO public.upload_chunks",
            checkpoint,
        )
        with pytest.raises(ContractError) as rejected:
            denied.result()
        assert rejected.value.status_code == 409
        assert (ack["committed_offset"], ack["state"]) == (len(winning), "STAGED")
        committed = _snapshot(clinic)
        for relation in reserved:
            if relation not in {"attachments", "staging_attempts", "upload_chunks"}:
                assert committed[relation] == reserved[relation]
        chunks = _rows(clinic, "upload_chunks", patient=patient)
        assert len(chunks) == 1
        assert (
            chunks[0]["attempt_id"],
            chunks[0]["chunk_offset"],
            chunks[0]["chunk_length"],
            chunks[0]["chunk_digest"],
            chunks[0]["whole_digest"],
        ) == (staged["attempt_id"], 0, len(winning), winner_digest, winner_digest)
        attempts = _rows(clinic, "staging_attempts", patient=patient)
        assert len(attempts) == 1 and attempts[0]["state"] == "COMMITTED"
        row = _rows(clinic, "attachments", patient=patient)[0]
        assert (
            row["committed_offset"],
            row["reserved_bytes"],
            row["assembly_digest"],
        ) == (
            len(winning),
            len(winning),
            winner_digest,
        )
        assert stage(winning, ack["revision"]) == {**ack, "phase": "COMMITTED"}
        assert _publish(clinic, clinic.owner, attachment, staged) == ack
        assert _snapshot(clinic) == committed

    competing_identity(b"first", b"other")
    competing_identity(b"other", b"first")


def test_assembled_digest_mismatch_never_publishes(files):
    clinic, part = files, b"a" * MAX_CHUNK
    patient = UUID(_new_patient(clinic, clinic.owner, "Assembly"))
    attachment = UUID(
        _initiate(clinic, clinic.owner, patient, len(part) + 1, str(uuid4()))[
            "attachment_id"
        ]
    )
    wrong = sha256(part + b"b").hexdigest()
    first = _stage(
        clinic,
        clinic.owner,
        attachment,
        part,
        offset=0,
        total=len(part) + 1,
        whole=wrong,
        revision=0,
    )
    ack = _publish(clinic, clinic.owner, attachment, first)
    prior = _snapshot(clinic)
    candidates = {
        p.name: sha256(p.read_bytes()).hexdigest()
        for p in clinic.file_settings.root.iterdir()
    }
    with pytest.raises(ContractError) as denied:
        _stage(
            clinic,
            clinic.owner,
            attachment,
            b"c",
            offset=len(part),
            total=len(part) + 1,
            whole=wrong,
            revision=ack["revision"],
        )
    assert denied.value.status_code == 409
    after = _snapshot(clinic)
    for relation in prior:
        if relation != "staging_attempts":
            assert after[relation] == prior[relation]
    new_attempts = [
        r for r in after["staging_attempts"] if r not in prior["staging_attempts"]
    ]
    assert len(new_attempts) == 1
    assert all(r in after["staging_attempts"] for r in prior["staging_attempts"])
    assert new_attempts[0]["state"] == "RESERVED"
    assert new_attempts[0]["chunk_offset"] == len(part)
    assert new_attempts[0]["chunk_digest"] == sha256(b"c").hexdigest()
    assert new_attempts[0]["whole_digest"] == wrong
    assert new_attempts[0]["candidate_digest"] is None
    assert {
        p.name: sha256(p.read_bytes()).hexdigest()
        for p in clinic.file_settings.root.iterdir()
    } == candidates
    assert len(_rows(clinic, "upload_chunks", patient=patient)) == 1
    row = _rows(clinic, "attachments", patient=patient)[0]
    assert (
        row["state"],
        row["committed_offset"],
        row["assembly_digest"],
        row["private_object_id"],
    ) == ("UPLOADING", len(part), None, None)


@pytest.mark.parametrize("first_index", [0, 1])
def test_two_redemptions_one_grant_exact_committed_winner(files, first_index):
    clinic, content = files, b"synthetic original"
    patient = UUID(_new_patient(clinic, clinic.owner, "Redemption"))
    attachment, prepared, key = _prepared_file(clinic, clinic.owner, patient, content)

    def finalize_checkpoint(observer):
        assert (
            observer.scalar(
                text("SELECT state FROM public.attachments WHERE id=:a"),
                {"a": attachment},
            )
            == "SCANNING"
        )
        assert (
            observer.scalar(
                text(
                    "SELECT count(*) FROM public.private_objects WHERE attachment_id=:a"
                ),
                {"a": attachment},
            )
            == 0
        )
        assert (
            observer.scalar(
                text(
                    "SELECT count(*) FROM public.idempotency_receipts WHERE organization_id=:t AND operation='attachments.finalize'"
                ),
                {"t": clinic.tenant},
            )
            == 0
        )

    finalize = lambda: _finalize(clinic, clinic.owner, attachment, prepared, key)
    published, duplicate = _ordered(
        clinic,
        finalize,
        finalize,
        "INSERT INTO public.private_objects",
        finalize_checkpoint,
    )
    assert published["state"] == "CLEAN" and duplicate.result() == published
    before = _snapshot(clinic)
    assert len(before["private_objects"]) == 1
    assert (
        len(
            [
                r
                for r in before["sensitive_audit"]
                if r["action"] == "ATTACHMENT_FINALIZED"
            ]
        )
        == 1
    )
    assert (
        len(
            [
                r
                for r in before["idempotency_receipts"]
                if r["operation"] == "attachments.finalize"
            ]
        )
        == 1
    )
    assert (
        _finalize(clinic, clinic.owner, attachment, prepared, key)["state"] == "CLEAN"
    )
    assert _snapshot(clinic) == before
    grant = _phase(
        clinic,
        clinic.owner,
        "ATTACHMENT_GRANT_ISSUE",
        f"/v1/attachments/{attachment}/download-grants",
        lambda ctx: issue_grant(ctx, attachment),
        body={},
    )
    bearer = grant["bearer"]
    attempts = [
        UUID(
            _phase(
                clinic,
                clinic.owner,
                "ATTACHMENT_DOWNLOAD_PREFLIGHT",
                f"/v1/attachments/{attachment}/download/preflight",
                lambda ctx: preflight_download(ctx, attachment, bearer),
                body={"bearer": bearer},
            )["attempt_id"]
        )
        for _ in range(2)
    ]

    def redeem(index):
        attempt = attempts[index]
        return _phase(
            clinic,
            clinic.owner,
            "ATTACHMENT_DOWNLOAD_REDEEM",
            f"/v1/attachments/{attachment}/download/redeem",
            lambda ctx: redeem_download(ctx, attachment, bearer, attempt),
            body={"bearer": bearer, "attempt_id": str(attempt)},
        )

    def checkpoint(observer):
        assert (
            observer.scalar(
                text("SELECT state FROM public.download_grants WHERE attachment_id=:a"),
                {"a": attachment},
            )
            == "ISSUED"
        )
        assert (
            observer.scalar(
                text(
                    "SELECT count(*) FROM public.sensitive_audit WHERE organization_id=:t AND action='DOWNLOAD_GRANT_REDEEMED'"
                ),
                {"t": clinic.tenant},
            )
            == 0
        )

    winner, loser = _ordered(
        clinic,
        lambda: redeem(first_index),
        lambda: redeem(1 - first_index),
        "UPDATE public.download_grants",
        checkpoint,
    )
    assert winner.content == content
    with pytest.raises(ContractError) as denied:
        loser.result()
    assert denied.value.status_code == 404
    snapshot = _snapshot(clinic)
    with pytest.raises(ContractError):
        redeem(first_index)
    assert _snapshot(clinic) == snapshot
    status = _phase(
        clinic,
        clinic.owner,
        "ATTACHMENT_DOWNLOAD_STATUS",
        f"/v1/attachments/{attachment}/download/status",
        lambda ctx: download_status(ctx, attachment, attempts[first_index]),
        method="GET",
        query={"attempt_id": str(attempts[first_index])},
    )
    assert status["outcome"] == "COMMITTED"
    assert (
        len(
            [
                r
                for r in snapshot["sensitive_audit"]
                if r["action"] == "DOWNLOAD_GRANT_REDEEMED"
            ]
        )
        == 1
    )
    assert snapshot["download_grants"][0]["state"] == "CONSUMED"
    assert [
        r["attempt_id"]
        for r in snapshot["staging_attempts"]
        if r["phase"] == "ATTACHMENT_DOWNLOAD_PREFLIGHT" and r["state"] == "COMMITTED"
    ] == [str(attempts[first_index])]


def test_committed_original_is_not_worker_disposable(files, worker):
    clinic = files
    patient = UUID(_new_patient(clinic, clinic.owner, "Cleanup"))
    attachment, prepared, key = _prepared_file(clinic, clinic.owner, patient)
    _finalize(clinic, clinic.owner, attachment, prepared, key)
    before = _snapshot(clinic)
    original = clinic.file_settings.root / prepared["attempt_id"]
    encrypted = original.read_bytes()
    target = CleanupTarget(clinic.tenant, "ATTACHMENT", attachment, 1, uuid4())
    with pytest.raises(ContractError):
        cleanup_generation(worker, clinic.file_settings, target)
    assert original.read_bytes() == encrypted and _snapshot(clinic) == before


@pytest.mark.parametrize("finalize_first", [True, False])
def test_cleanup_and_finalize_serialize_exact_generation(files, worker, finalize_first):
    clinic = files
    patient = UUID(_new_patient(clinic, clinic.owner, "Cleanup Race"))
    attachment, prepared, key = _prepared_file(
        clinic, clinic.owner, patient, lease_seconds=None if finalize_first else 5
    )
    if not finalize_first:
        with clinic.migration.connect() as observer:
            horizon = observer.scalar(
                text("""
                SELECT greatest(lease_expires_at,created_at+make_interval(secs=>:lease))
                FROM public.staging_attempts WHERE attempt_id=:attempt
            """),
                {"lease": 5, "attempt": UUID(prepared["attempt_id"])},
            )
            deadline = monotonic() + 10
            while observer.scalar(text("SELECT clock_timestamp()")) <= horizon:
                assert monotonic() < deadline, "Database lease did not expire"
                sleep(0.02)
    target = CleanupTarget(clinic.tenant, "ATTACHMENT", attachment, 1, uuid4())
    original = clinic.file_settings.root / prepared["attempt_id"]
    encrypted = original.read_bytes()

    def checkpoint(observer):
        assert (
            observer.scalar(
                text("SELECT state FROM public.attachments WHERE id=:a"),
                {"a": attachment},
            )
            == "SCANNING"
        )
        assert (
            observer.scalar(
                text(
                    "SELECT count(*) FROM public.private_objects WHERE attachment_id=:a"
                ),
                {"a": attachment},
            )
            == 0
        )
        assert original.read_bytes() == encrypted

    publish = lambda: _finalize(clinic, clinic.owner, attachment, prepared, key)
    dispose = lambda: cleanup_generation(worker, clinic.file_settings, target)
    claim_sql = "SELECT * FROM public.f01_b21_cleanup_claim("
    if finalize_first:
        before = _snapshot(clinic)
        with pytest.raises(ContractError) as active:
            dispose()
        assert active.value.status_code == 503
        assert _snapshot(clinic) == before and original.read_bytes() == encrypted
        result, denied = _ordered(
            clinic,
            publish,
            dispose,
            "INSERT INTO public.private_objects",
            checkpoint,
            waiter_engine=worker,
            waiter_sql=claim_sql,
        )
        assert result["state"] == "CLEAN"
        with pytest.raises(ContractError) as rejected:
            denied.result()
        assert rejected.value.status_code == 503
        assert original.read_bytes() == encrypted
        assert len(_snapshot(clinic)["private_objects"]) == 1
    else:
        _, denied = _ordered(
            clinic, dispose, publish, claim_sql, checkpoint, holder_engine=worker
        )
        with pytest.raises(ContractError):
            denied.result()
        assert not original.exists()
        after = _snapshot(clinic)
        assert after["attachments"][0]["state"] == "DISPOSED"
        assert after["private_objects"] == []
        dispose()
        assert _snapshot(clinic) == after
        with pytest.raises(ContractError):
            cleanup_generation(
                worker, clinic.file_settings, replace(target, claimant_id=uuid4())
            )
        assert _snapshot(clinic) == after
        # Exercise the real D10 generation-replacement transition as a trusted
        # migration fixture; B21 does not expose a replacement-generation API.
        with clinic.migration.begin() as connection:
            assert (
                connection.execute(
                    text("""
                    UPDATE public.attachments SET generation=2, revision=revision+1,
                        state='INITIATED', committed_offset=0, total_length=NULL,
                        whole_digest=NULL, assembly_length=NULL, assembly_digest=NULL,
                        byte_length=NULL, source_digest=NULL, scan_outcome=NULL,
                        scan_engine=NULL, scan_engine_version=NULL, scan_source_digest=NULL,
                        detected_mime=NULL, failure_category=NULL
                    WHERE id=:a AND generation=1 AND state='DISPOSED'
                """),
                    {"a": attachment},
                ).rowcount
                == 1
            )
        replaced = _snapshot(clinic)
        with pytest.raises(ContractError) as stale:
            dispose()
        assert stale.value.status_code == 503
        with pytest.raises(DBAPIError) as stale_finish, worker.begin() as connection:
            connection.execute(
                text("SELECT public.f01_b21_cleanup_finish(:t,'ATTACHMENT',:a,1,:c)"),
                {"t": clinic.tenant, "a": attachment, "c": target.claimant_id},
            )
        assert stale_finish.value.orig.sqlstate == "23514"
        assert _snapshot(clinic) == replaced
        assert not original.exists()
        cleanup_generation(
            worker,
            clinic.file_settings,
            replace(target, generation=2, claimant_id=uuid4()),
        )
        assert _rows(clinic, "attachments", patient=patient)[0]["state"] == "DISPOSED"
        _initiate(clinic, clinic.owner, patient, 1, str(uuid4()))


def test_same_key_version_nonce_is_globally_unique(files):
    clinic = files
    first_patient = UUID(_new_patient(clinic, clinic.owner, "Nonce One"))
    second_patient = UUID(_new_patient(clinic, clinic.owner, "Nonce Two"))
    first, prepared, key = _prepared_file(clinic, clinic.owner, first_patient)
    _finalize(clinic, clinic.owner, first, prepared, key)
    second, candidate, _ = _prepared_file(clinic, clinic.owner, second_patient)
    before = _snapshot(clinic)
    with pytest.raises(DBAPIError) as denied, clinic.migration.begin() as connection:
        connection.execute(
            text("""
            INSERT INTO public.private_objects (id, organization_id, patient_id, owner_kind,
                attachment_id, artifact_kind, generation, relative_locator, ciphertext_digest,
                ciphertext_length, format_version, key_version, nonce, authentication_tag,
                source_digest, claimant_id, lease_expires_at)
            SELECT s.attempt_id, s.organization_id, s.patient_id, 'ATTACHMENT', s.attachment_id,
                'ORIGINAL', s.generation, s.relative_locator, o.ciphertext_digest,
                o.ciphertext_length, o.format_version, o.key_version, o.nonce, o.authentication_tag,
                s.input_digest, s.claimant_id, s.lease_expires_at
            FROM public.staging_attempts s CROSS JOIN public.private_objects o
            WHERE s.attempt_id=:attempt AND s.attachment_id=:second AND o.attachment_id=:first
        """),
            {
                "first": first,
                "second": second,
                "attempt": UUID(candidate["attempt_id"]),
            },
        )
    assert denied.value.orig.sqlstate == "23505"
    assert "nonce" in denied.value.orig.diag.constraint_name
    assert _snapshot(clinic) == before


def test_definite_publication_rollback_then_fresh_recovery(files):
    clinic = files
    patient = UUID(_new_patient(clinic, clinic.owner, "Rollback"))
    attachment, prepared, key = _prepared_file(clinic, clinic.owner, patient)
    before = _snapshot(clinic)

    def abort(_conn, _cursor, sql, _params, _context, _many):
        if "INSERT INTO public.sensitive_audit" in sql:
            raise RuntimeError("synthetic definite rollback after tentative audit")

    event.listen(clinic.runtime, "after_cursor_execute", abort)
    try:
        with pytest.raises(RuntimeError, match="synthetic definite rollback"):
            _finalize(clinic, clinic.owner, attachment, prepared, key)
    finally:
        event.remove(clinic.runtime, "after_cursor_execute", abort)
    assert _snapshot(clinic) == before
    assert (
        _finalize(clinic, clinic.owner, attachment, prepared, key)["state"] == "CLEAN"
    )
    committed = _snapshot(clinic)
    assert (
        _finalize(clinic, clinic.owner, attachment, prepared, key)["state"] == "CLEAN"
    )
    assert _snapshot(clinic) == committed


def _disable_receptionist(clinic):
    target = UUID(clinic.receptionist.staff_id)
    command = StaffCommand(
        reason="Synthetic file authority withdrawal",
        expected_revision=0,
        expected_security_revision=0,
    )
    with signed_test_transaction(
        clinic,
        clinic.owner,
        method="POST",
        path=f"/v1/staff/receptionists/{target}/disable",
        purpose="STAFF_MANAGEMENT",
        body=command.model_dump(),
    ) as (connection, owner):
        return change_receptionist(connection, owner, target, command, "disable")


@pytest.mark.parametrize("phase", ["finalize", "redeem"])
@pytest.mark.parametrize("file_first", [True, False])
@pytest.mark.parametrize("withdrawal", ["disable", "manager", "session", "suspension"])
def test_staff_disable_serializes_file_publication_and_disclosure(
    files, phase, file_first, withdrawal, request
):
    clinic, actor, content = files, files.receptionist, b"synthetic original"
    withdrawal_engine = clinic.runtime
    withdrawal_sql = "UPDATE public.staff_accounts"
    waiter_sql = "SELECT public.f01_activate()"
    if withdrawal == "disable":
        withdraw = lambda: _disable_receptionist(clinic)
    elif withdrawal == "manager":
        _owner_changes_manager(clinic, True, 0)
        actor = _fresh_receptionist_session(clinic, 1)
        withdraw = lambda: _owner_changes_manager(clinic, False, 1)
        withdrawal_sql = "SELECT public.set_receptionist_operational_manager("
    elif withdrawal == "session":
        # Actual native authority row deletion, using the same trusted fixture
        # boundary as the existing F-01 session-revocation races.
        withdrawal_engine = clinic.migration
        withdrawal_sql = 'DELETE FROM public."session"'
        waiter_sql = withdrawal_sql

        def withdraw():
            with withdrawal_engine.begin() as connection:
                assert (
                    connection.execute(
                        text(withdrawal_sql + " WHERE id=:id"), {"id": actor.session_id}
                    ).rowcount
                    == 1
                )
    else:
        _, withdrawal_engine, operator_id, secret = request.getfixturevalue(
            "operator_identity"
        )
        verified = authenticate_operator(
            withdrawal_engine, operator_id, secret, clinic.config.policy
        )
        with clinic.migration.connect() as connection:
            revision = connection.scalar(
                text(
                    "SELECT lifecycle_revision FROM public.organizations WHERE id=:id"
                ),
                {"id": clinic.tenant},
            )
        withdraw = lambda: change_clinic_state(
            withdrawal_engine,
            verified,
            clinic.tenant,
            revision,
            "SUSPENDED",
            "Synthetic file authority withdrawal",
        )
        withdrawal_sql = "SELECT public.operator_change_clinic_state("
        waiter_sql = withdrawal_sql
    patient = UUID(_new_patient(clinic, clinic.owner, "Disable"))
    attachment, prepared, key = _prepared_file(clinic, actor, patient, content)
    if phase == "finalize":
        execute = lambda: _finalize(clinic, actor, attachment, prepared, key)
        file_checkpoint = "INSERT INTO public.private_objects"
        expected_prior = "SCANNING"
    else:
        _finalize(clinic, actor, attachment, prepared, key)
        grant = _phase(
            clinic,
            actor,
            "ATTACHMENT_GRANT_ISSUE",
            f"/v1/attachments/{attachment}/download-grants",
            lambda ctx: issue_grant(ctx, attachment),
            body={},
        )
        bearer = grant["bearer"]
        attempt = UUID(
            _phase(
                clinic,
                actor,
                "ATTACHMENT_DOWNLOAD_PREFLIGHT",
                f"/v1/attachments/{attachment}/download/preflight",
                lambda ctx: preflight_download(ctx, attachment, bearer),
                body={"bearer": bearer},
            )["attempt_id"]
        )

        def execute():
            return _phase(
                clinic,
                actor,
                "ATTACHMENT_DOWNLOAD_REDEEM",
                f"/v1/attachments/{attachment}/download/redeem",
                lambda ctx: redeem_download(ctx, attachment, bearer, attempt),
                body={"bearer": bearer, "attempt_id": str(attempt)},
            )

        file_checkpoint = "UPDATE public.download_grants"
        expected_prior = "CLEAN"
    prior = _snapshot(clinic)

    def checkpoint(observer):
        assert (
            observer.scalar(
                text("SELECT enabled FROM public.staff_accounts WHERE id=:staff"),
                {"staff": UUID(actor.staff_id)},
            )
            is True
        )
        assert (
            observer.scalar(
                text("SELECT state FROM public.attachments WHERE id=:a"),
                {"a": attachment},
            )
            == expected_prior
        )
        if phase == "redeem":
            assert (
                observer.scalar(
                    text(
                        "SELECT state FROM public.download_grants WHERE attachment_id=:a"
                    ),
                    {"a": attachment},
                )
                == "ISSUED"
            )

    if file_first:
        result, denied = _ordered(
            clinic,
            execute,
            withdraw,
            file_checkpoint,
            checkpoint,
            waiter_engine=withdrawal_engine,
            waiter_sql=waiter_sql,
        )
        denied.result()
        if phase == "redeem":
            assert result.content == content
        else:
            assert result["state"] == "CLEAN"
    else:
        _, denied = _ordered(
            clinic,
            withdraw,
            execute,
            withdrawal_sql,
            checkpoint,
            holder_engine=withdrawal_engine,
        )
        with pytest.raises(ContractError) as rejection:
            denied.result()
        assert rejection.value.status_code in {401, 403}
    after = _snapshot(clinic)
    if not file_first:
        for relation in (
            "attachments",
            "private_objects",
            "upload_chunks",
            "staging_attempts",
            "download_grants",
            "idempotency_receipts",
            "outbox_events",
        ):
            assert after[relation] == prior[relation]
    action = {
        "disable": "RECEPTIONIST_DISABLE",
        "manager": "RECEPTIONIST_PERMISSIONS",
        "suspension": "CLINIC_SUSPENDED",
    }.get(withdrawal)
    if action:
        assert (
            len([r for r in after["sensitive_audit"] if r["action"] == action])
            == len([r for r in prior["sensitive_audit"] if r["action"] == action]) + 1
        )
    if phase == "redeem":
        assert after["download_grants"][0]["state"] == (
            "CONSUMED" if file_first else "ISSUED"
        )
        assert len(
            [
                row
                for row in after["sensitive_audit"]
                if row["action"] == "DOWNLOAD_GRANT_REDEEMED"
            ]
        ) == int(file_first)
    else:
        assert after["attachments"][0]["state"] == (
            "CLEAN" if file_first else "SCANNING"
        )
        assert len(after["private_objects"]) == int(file_first)
    with pytest.raises(ContractError):
        execute()
    assert _snapshot(clinic) == after
    if withdrawal == "manager":
        fresh = _fresh_receptionist_session(clinic, 2)
        # Withdrawal invalidates the old session/grant, not universal upload rights.
        another_patient = UUID(_new_patient(clinic, clinic.owner, "Fresh Receptionist"))
        another, fresh_prepared, fresh_key = _prepared_file(
            clinic, fresh, another_patient, content
        )
        assert (
            _finalize(clinic, fresh, another, fresh_prepared, fresh_key)["state"]
            == "CLEAN"
        )
        fresh_grant = _phase(
            clinic,
            fresh,
            "ATTACHMENT_GRANT_ISSUE",
            f"/v1/attachments/{another}/download-grants",
            lambda ctx: issue_grant(ctx, another),
            body={},
        )
        bearer = fresh_grant["bearer"]
        attempt = UUID(
            _phase(
                clinic,
                fresh,
                "ATTACHMENT_DOWNLOAD_PREFLIGHT",
                f"/v1/attachments/{another}/download/preflight",
                lambda ctx: preflight_download(ctx, another, bearer),
                body={"bearer": bearer},
            )["attempt_id"]
        )
        assert (
            _phase(
                clinic,
                fresh,
                "ATTACHMENT_DOWNLOAD_REDEEM",
                f"/v1/attachments/{another}/download/redeem",
                lambda ctx: redeem_download(ctx, another, bearer, attempt),
                body={"bearer": bearer, "attempt_id": str(attempt)},
            ).content
            == content
        )


def test_publication_proof_expires_while_waiting_for_real_authority_lock(files):
    clinic = files
    patient = UUID(_new_patient(clinic, clinic.owner, "Proof Expiry"))
    attachment, prepared, key = _prepared_file(clinic, clinic.owner, patient)
    prior = _snapshot(clinic)
    freshness = clinic.config.policy.signed_request_freshness_seconds
    horizon = []

    def hold():
        with clinic.migration.begin() as connection:
            connection.execute(
                text("SELECT id FROM public.organizations WHERE id=:id FOR UPDATE"),
                {"id": clinic.tenant},
            )

    def compete():
        with clinic.migration.connect() as connection:
            now = connection.scalar(
                text(
                    "SELECT floor(extract(epoch FROM clock_timestamp()) * 1000)::bigint"
                )
            )
        timestamp = now - freshness * 1000 + 5000
        horizon.append(timestamp + freshness * 1000)
        return _finalize(
            clinic, clinic.owner, attachment, prepared, key, timestamp=str(timestamp)
        )

    def checkpoint(observer):
        assert (
            observer.scalar(
                text("SELECT state FROM public.attachments WHERE id=:a"),
                {"a": attachment},
            )
            == "SCANNING"
        )
        deadline = monotonic() + 10
        while (
            observer.scalar(
                text(
                    "SELECT floor(extract(epoch FROM clock_timestamp()) * 1000)::bigint"
                )
            )
            <= horizon[0]
        ):
            assert monotonic() < deadline, "Signed proof did not expire"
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
    assert _snapshot(clinic) == prior
    assert (
        _finalize(clinic, clinic.owner, attachment, prepared, key)["state"] == "CLEAN"
    )


class LostAcknowledgment(RuntimeError):
    pass


def _lost_commit(clinic, monkeypatch, operation):
    """Lose acknowledgment only after the actual runtime DBAPI commit."""
    commit = clinic.runtime.dialect.do_commit

    def commit_then_disconnect(connection):
        commit(connection)
        raise LostAcknowledgment("synthetic lost database commit acknowledgment")

    with monkeypatch.context() as scoped:
        scoped.setattr(clinic.runtime.dialect, "do_commit", commit_then_disconnect)
        with pytest.raises(LostAcknowledgment):
            operation()


@contextmanager
def _observe_unlocked_digest(clinic, patient, module, expected_digest):
    original = module._digest
    witnessed = []

    def digest_with_lock_probe(content):
        digest = original(content)
        if digest == expected_digest:
            with clinic.migration.connect() as observer:
                assert (
                    observer.scalar(
                        text(
                            "SELECT id FROM public.patients WHERE organization_id=:t AND id=:p FOR UPDATE NOWAIT"
                        ),
                        {"t": clinic.tenant, "p": patient},
                    )
                    == patient
                )
            witnessed.append(digest)
        return digest

    with pytest.MonkeyPatch.context() as scoped:
        scoped.setattr(module, "_digest", digest_with_lock_probe)
        yield
    assert witnessed == [expected_digest]


def test_stage_publish_and_finalize_lost_ack_reconcile_before_retry(files, monkeypatch):
    clinic, actor, content = files, files.owner, b"synthetic acknowledgment"
    patient = UUID(_new_patient(clinic, actor, "Lost Ack"))
    attachment = UUID(
        _initiate(clinic, actor, patient, len(content), str(uuid4()))["attachment_id"]
    )
    whole = sha256(content).hexdigest()
    # Lost stage response after durable file creation, with no attempt ID received.
    _stage(
        clinic,
        actor,
        attachment,
        content,
        offset=0,
        total=len(content),
        whole=whole,
        revision=0,
    )
    chunk = {
        "generation": 1,
        "offset": 0,
        "chunk_length": len(content),
        "chunk_digest": whole,
        "total_length": len(content),
        "whole_digest": whole,
    }
    status = _status(clinic, actor, attachment, chunk)
    assert status["phase"] == "STAGED" and status["committed_offset"] == 0
    staged = chunk | {
        "attempt_id": status["attempt_id"],
        "revision": status["revision"],
    }
    _lost_commit(
        clinic, monkeypatch, lambda: _publish(clinic, actor, attachment, staged)
    )
    status = _status(clinic, actor, attachment, staged)
    assert status["phase"] == "COMMITTED" and status["committed_offset"] == len(content)
    committed = _snapshot(clinic)
    assert _publish(clinic, actor, attachment, staged) == status["ack"]
    assert _snapshot(clinic) == committed
    key = str(uuid4())
    prepared = _prepare(clinic, actor, attachment, status["revision"], key)
    digest = next(
        r["request_digest"]
        for r in _rows(clinic, "staging_attempts")
        if r["attempt_id"] == prepared["attempt_id"]
    )

    def reconcile():
        fields = {"generation": 1, "request_digest": digest}
        return _phase(
            clinic,
            actor,
            "ATTACHMENT_FINALIZE_STATUS",
            f"/v1/attachments/{attachment}/finalize/status",
            lambda ctx: finalize_status(
                ctx, attachment, FinalizeStatus.model_validate(fields)
            ),
            method="GET",
            key=key,
            query=fields,
        )

    assert reconcile()["phase"] == "STAGED"
    _lost_commit(
        clinic, monkeypatch, lambda: _finalize(clinic, actor, attachment, prepared, key)
    )
    status = reconcile()
    assert status["phase"] == "COMMITTED" and status["state"] == "CLEAN"
    committed = _snapshot(clinic)
    assert _finalize(clinic, actor, attachment, prepared, key)["state"] == "CLEAN"
    assert _snapshot(clinic) == committed


def test_redeem_lost_commit_ack_does_not_return_or_restore_bytes(files, monkeypatch):
    clinic, actor = files, files.owner
    patient = UUID(_new_patient(clinic, actor, "Lost Redemption"))
    attachment, prepared, key = _prepared_file(clinic, actor, patient)
    _finalize(clinic, actor, attachment, prepared, key)
    bearer = _phase(
        clinic,
        actor,
        "ATTACHMENT_GRANT_ISSUE",
        f"/v1/attachments/{attachment}/download-grants",
        lambda ctx: issue_grant(ctx, attachment),
        body={},
    )["bearer"]
    attempt = UUID(
        _phase(
            clinic,
            actor,
            "ATTACHMENT_DOWNLOAD_PREFLIGHT",
            f"/v1/attachments/{attachment}/download/preflight",
            lambda ctx: preflight_download(ctx, attachment, bearer),
            body={"bearer": bearer},
        )["attempt_id"]
    )

    def redeem():
        return _phase(
            clinic,
            actor,
            "ATTACHMENT_DOWNLOAD_REDEEM",
            f"/v1/attachments/{attachment}/download/redeem",
            lambda ctx: redeem_download(ctx, attachment, bearer, attempt),
            body={"bearer": bearer, "attempt_id": str(attempt)},
        )

    with _observe_unlocked_digest(
        clinic, patient, downloads, prepared["source_digest"]
    ):
        _lost_commit(clinic, monkeypatch, redeem)
    status = _phase(
        clinic,
        actor,
        "ATTACHMENT_DOWNLOAD_STATUS",
        f"/v1/attachments/{attachment}/download/status",
        lambda ctx: download_status(ctx, attachment, attempt),
        method="GET",
        query={"attempt_id": str(attempt)},
    )
    assert status["outcome"] == "COMMITTED"
    committed = _snapshot(clinic)
    assert committed["download_grants"][0]["state"] == "CONSUMED"
    assert (
        len(
            [
                r
                for r in committed["sensitive_audit"]
                if r["action"] == "DOWNLOAD_GRANT_REDEEMED"
            ]
        )
        == 1
    )
    with pytest.raises(ContractError):
        redeem()
    assert _snapshot(clinic) == committed


def test_signed_publication_denies_wrong_scope_and_reused_primary(files):
    clinic, actor, content = files, files.owner, b"synthetic scope"
    patient = UUID(_new_patient(clinic, actor, "Scope"))
    attachment = UUID(
        _initiate(clinic, actor, patient, len(content), str(uuid4()))["attachment_id"]
    )
    staged = _stage(
        clinic,
        actor,
        attachment,
        content,
        offset=0,
        total=len(content),
        whole=sha256(content).hexdigest(),
        revision=0,
    )
    foreign, foreign_patient = _foreign_actor_and_patient(clinic)
    other = UUID(
        _initiate(clinic, foreign, UUID(foreign_patient), len(content), str(uuid4()))[
            "attachment_id"
        ]
    )
    other_stage = _stage(
        clinic,
        foreign,
        other,
        content,
        offset=0,
        total=len(content),
        whole=sha256(content).hexdigest(),
        revision=0,
    )
    prior = _snapshot(clinic)
    with clinic.migration.connect() as observer:
        foreign_prior = observer.scalar(
            text("SELECT to_jsonb(a) FROM public.attachments a WHERE id=:id"),
            {"id": other},
        )
    for changes in (
        {"attempt_id": other_stage["attempt_id"]},
        {"generation": 2},
        {"chunk_digest": "0" * 64},
        {"whole_digest": "0" * 64},
        {"offset": MAX_CHUNK},
    ):
        with pytest.raises((ContractError, DBAPIError)):
            _publish(clinic, actor, attachment, staged, **changes)
        assert _snapshot(clinic) == prior
    with pytest.raises((ContractError, DBAPIError)):
        _publish(clinic, foreign, attachment, staged)
    with pytest.raises((ContractError, DBAPIError)):
        _publish(clinic, clinic.receptionist, attachment, staged)
    fields = {
        name: staged[name]
        for name in (
            "attempt_id",
            "generation",
            "offset",
            "chunk_length",
            "chunk_digest",
            "total_length",
            "whole_digest",
        )
    }
    command = ChunkPublish.model_validate(
        fields | {"expected_revision": staged["revision"]}
    )
    with pytest.raises((ContractError, DBAPIError)):
        _phase(
            clinic,
            actor,
            "ATTACHMENT_FINALIZE_PUBLISH",
            f"/v1/attachments/{attachment}/upload/publish",
            lambda ctx: publish_chunk(ctx, attachment, command),
            body=command.model_dump(mode="json"),
            key="upload:1:0",
        )
    assert _snapshot(clinic) == prior
    with clinic.migration.connect() as observer:
        assert (
            observer.scalar(
                text("SELECT to_jsonb(a) FROM public.attachments a WHERE id=:id"),
                {"id": other},
            )
            == foreign_prior
        )

    def once(ctx):
        acknowledgment = publish_chunk(ctx, attachment, command)
        committed = _snapshot(clinic)
        with pytest.raises((ContractError, DBAPIError)):
            publish_chunk(ctx, attachment, command)
        assert _snapshot(clinic) == committed
        return acknowledgment

    ack = _phase(
        clinic,
        actor,
        "ATTACHMENT_UPLOAD_PUBLISH",
        f"/v1/attachments/{attachment}/upload/publish",
        once,
        body=command.model_dump(mode="json"),
        key="upload:1:0",
    )
    assert _status(clinic, actor, attachment, staged)["ack"] == ack
