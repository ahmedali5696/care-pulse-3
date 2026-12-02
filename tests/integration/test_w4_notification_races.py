"""T041: observed PostgreSQL authority, claim and stream commit ordering."""

from uuid import UUID, uuid4

import pytest
from carepulse.config import sse_policy_digest
from carepulse.identity import boundary
from carepulse.notifications import outbox
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from test_booking import booking_clinic as booking_clinic  # noqa: PLC0414
from test_patients import patient_backend as patient_backend  # noqa: PLC0414
from test_pricing import _fresh_receptionist_session, _owner_changes_manager
from test_provisioning import operator_identity as operator_identity  # noqa: PLC0414
from test_request_boundary import boundary_data as boundary_data  # noqa: PLC0414
from test_w3_cancel_replace import book_case, cancel_body
from test_w3_cancel_replace_races import _command
from test_w3_checkin import queue_request
from test_w3_cutoff_races import worker as worker  # noqa: PLC0414
from test_w3_intake import intake_clinic as intake_clinic  # noqa: PLC0414
from test_w3_visits import effects
from test_w4_export_races import _withdrawal
from test_w4_file_races import _ordered
from test_w4_notifications import (
    POLICY,
    cancel_source,
    delivery,
    notifications,
    settle_cancel_companion,
    source,
)

PUBLISH_SQL = "SELECT public.f01_b23_publish("
CLAIM_SQL = "SELECT public.f01_b23_claim("


@pytest.fixture
def notification_clinic(intake_clinic, monkeypatch):
    # The in-process signed API fixture has no standalone API secret environment.
    monkeypatch.setattr(boundary, "load_config", lambda _consumer: intake_clinic.config)
    return intake_clinic


def assert_http_status(status, payload, expected):
    if status not in expected:
        error = payload.get("error", {}) if isinstance(payload, dict) else {}
        code = error.get("code") if isinstance(error, dict) else None
        if code not in (
            "UNAUTHENTICATED",
            "FORBIDDEN",
            "NOT_FOUND",
            "CONFLICT",
            "IDEMPOTENCY_CONFLICT",
            "INVALID_INPUT",
            "RATE_LIMITED",
            "UNAVAILABLE",
        ):
            code = "UNAVAILABLE_CODE"
        pytest.fail(f"T041 HTTP {status:d} error_code={code}", pytrace=False)


def snapshot(clinic, actor):
    return queue_request(
        clinic,
        actor,
        method="GET",
        path="/v1/events/snapshot",
        purpose="EVENT_SNAPSHOT_READ",
        query={"policy_digest": sse_policy_digest(clinic.config.policy)},
    )


def replay(clinic, actor, cursor):
    return queue_request(
        clinic,
        actor,
        method="GET",
        path="/v1/events/stream",
        purpose="EVENT_STREAM_READ",
        query={
            "policy_digest": sse_policy_digest(clinic.config.policy),
            "limit": 10,
            "cursor": cursor,
        },
    )


def assert_org_locked(clinic, observer):
    with pytest.raises(DBAPIError) as blocked, observer.begin_nested():
        observer.execute(
            text(
                "SELECT id FROM public.organizations WHERE id=:tenant FOR UPDATE NOWAIT"
            ),
            {"tenant": clinic.tenant},
        )
    assert blocked.value.orig.sqlstate == "55P03"


def watermark(clinic, observer):
    return observer.execute(
        text("""SELECT coalesce((SELECT next_position FROM public.tenant_stream_state
        WHERE organization_id=:tenant),1)-1,
        (SELECT count(*) FROM public.recipient_notifications WHERE organization_id=:tenant)"""),
        {"tenant": clinic.tenant},
    ).one()


def publish_rollback(worker, claim):
    with worker.connect() as conn, conn.begin() as tx:
        result = conn.scalar(
            text(PUBLISH_SQL + ":tenant,:event,:consumer,:claimant,:generation)"),
            claim.selectors(),
        )
        assert result["outcome"] == "PUBLISHED"
        tx.rollback()
        return result


@pytest.mark.parametrize("rollback", [False, True])
def test_origin_commit_visibility_and_rollback(intake_clinic, worker, rollback):
    clinic = intake_clinic
    target = UUID(book_case(clinic))
    before = effects(clinic)
    body = cancel_body(clinic, target)

    def originate():
        with _command(clinic, clinic.owner, target, body, str(uuid4())) as (
            conn,
            execute,
        ):
            result = execute()
            if rollback:
                conn.rollback()
            return result

    def checkpoint(observer):
        assert_org_locked(clinic, observer)
        assert effects(clinic) == before
        assert watermark(clinic, observer) == (0, 0)

    _, acquired = _ordered(
        clinic,
        originate,
        lambda: outbox.claim_delivery(worker, clinic.tenant, POLICY),
        "SELECT public.f01_b17_finish(",
        checkpoint,
        waiter_engine=worker,
        waiter_sql=CLAIM_SQL,
    )
    claim = acquired.result()
    if rollback:
        assert claim is None
        assert effects(clinic) == before
    else:
        assert claim is not None
        assert outbox.publish_delivery(worker, claim)["outcome"] == "PUBLISHED"
        event_id = source(clinic, target, "DOCTOR_CANCELLED_APPOINTMENT").id
        if claim.event_id != event_id:
            assert (
                outbox.dispatch_one(worker, clinic.tenant, POLICY, event_id)["outcome"]
                == "PUBLISHED"
            )
        assert len(notifications(clinic, event_id)) == 1


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("rollback", [False, True])
def test_stream_commit_order_and_snapshot_watermark(
    notification_clinic, worker, reverse, rollback
):
    clinic = notification_clinic
    events = [cancel_source(clinic), cancel_source(clinic)]
    if reverse:
        events.reverse()
    first, second = [
        outbox.claim_delivery(worker, clinic.tenant, POLICY, event_id)
        for event_id in events
    ]
    assert first is not None and second is not None
    before = effects(clinic)
    code, initial = snapshot(clinic, clinic.receptionist)
    assert_http_status(code, initial, {200})
    initial = initial["data"]
    assert initial["items"] == []

    def checkpoint(observer):
        assert_org_locked(clinic, observer)
        assert watermark(clinic, observer) == (0, 0)
        assert notifications(clinic, first.event_id) == []
        assert notifications(clinic, second.event_id) == []

    result, waiting = _ordered(
        clinic,
        lambda: (
            publish_rollback(worker, first)
            if rollback
            else outbox.publish_delivery(worker, first)
        ),
        lambda: outbox.publish_delivery(worker, second),
        PUBLISH_SQL,
        checkpoint,
        holder_engine=worker,
        waiter_engine=worker,
        waiter_sql=PUBLISH_SQL,
    )
    assert result["published_count"] == waiting.result()["published_count"] == 1
    if rollback:
        assert notifications(clinic, first.event_id) == []
        assert outbox.publish_delivery(worker, first)["outcome"] == "PUBLISHED"
        ordered = [second.event_id, first.event_id]
    else:
        ordered = [first.event_id, second.event_id]
    assert [notifications(clinic, event_id)[0]["position"] for event_id in ordered] == [
        1,
        2,
    ]
    code, batch = replay(clinic, clinic.receptionist, initial["cursor"])
    assert_http_status(code, batch, {200})
    assert batch["requires_snapshot"] is False
    assert [row["event_id"] for row in batch["items"]] == [
        str(event_id) for event_id in ordered
    ]
    code, final = snapshot(clinic, clinic.receptionist)
    assert_http_status(code, final, {200})
    assert [row["event_id"] for row in final["data"]["items"]] == [
        str(event_id) for event_id in ordered
    ]
    code, tail = replay(clinic, clinic.receptionist, final["data"]["cursor"])
    assert_http_status(code, tail, {200})
    assert tail["items"] == []
    assert effects(clinic) == before


def test_finish_first_and_unexpired_claim_not_reclaimable(intake_clinic, worker):
    clinic = intake_clinic
    event_id = cancel_source(clinic)
    claim = outbox.claim_delivery(worker, clinic.tenant, POLICY, event_id)
    assert claim is not None
    assert outbox.claim_delivery(worker, clinic.tenant, POLICY, event_id) is None
    before = effects(clinic)

    def checkpoint(observer):
        assert_org_locked(clinic, observer)
        assert notifications(clinic, event_id) == []
        assert delivery(clinic, event_id)["outcome"] == "CLAIMED"

    result, waiting = _ordered(
        clinic,
        lambda: outbox.publish_delivery(worker, claim),
        lambda: outbox.claim_delivery(worker, clinic.tenant, POLICY, event_id),
        PUBLISH_SQL,
        checkpoint,
        holder_engine=worker,
        waiter_engine=worker,
        waiter_sql=CLAIM_SQL,
    )
    assert result["outcome"] == "PUBLISHED"
    assert waiting.result() is None
    assert outbox.reconcile_delivery(worker, claim) == result
    assert outbox.fail_delivery(worker, claim, POLICY, "PUBLICATION_FAILED") == result
    assert len(notifications(clinic, event_id)) == 1
    assert effects(clinic) == before


def test_reclaim_first_fences_stale_finish_and_retry(intake_clinic, worker):
    clinic = intake_clinic
    event_id = cancel_source(clinic)
    settle_cancel_companion(clinic, worker, event_id)
    original = outbox.claim_delivery(worker, clinic.tenant, POLICY, event_id)
    assert original is not None
    assert clinic.tenant not in outbox.enumerate_notification_tenants(
        worker, None, 1000
    )
    with clinic.migration.begin() as conn:
        conn.execute(
            text("""UPDATE public.outbox_deliveries SET lease_expires_at=clock_timestamp()-interval '1 second'
            WHERE organization_id=:tenant AND event_id=:event"""),
            {"tenant": clinic.tenant, "event": event_id},
        )
    assert clinic.tenant in outbox.enumerate_notification_tenants(worker, None, 1000)
    before = effects(clinic)

    def checkpoint(observer):
        assert_org_locked(clinic, observer)
        assert delivery(clinic, event_id)["generation"] == original.generation
        assert notifications(clinic, event_id) == []

    fresh, stale = _ordered(
        clinic,
        lambda: outbox.claim_delivery(worker, clinic.tenant, POLICY, event_id),
        lambda: outbox.publish_delivery(worker, original),
        CLAIM_SQL,
        checkpoint,
        holder_engine=worker,
        waiter_engine=worker,
        waiter_sql=PUBLISH_SQL,
    )
    assert fresh is not None and fresh.generation == original.generation + 1
    with pytest.raises(DBAPIError) as denied:
        stale.result()
    assert denied.value.orig.sqlstate == "42501"
    saved = delivery(clinic, event_id)
    with pytest.raises(DBAPIError) as denied:
        outbox.fail_delivery(worker, original, POLICY, "PUBLICATION_FAILED")
    assert denied.value.orig.sqlstate == "42501"
    assert delivery(clinic, event_id) == saved
    assert notifications(clinic, event_id) == []
    assert outbox.publish_delivery(worker, fresh)["outcome"] == "PUBLISHED"
    assert len(notifications(clinic, event_id)) == 1
    assert effects(clinic) == before


@pytest.mark.parametrize("publication_first", [False, True])
@pytest.mark.parametrize("withdrawal", ["disable", "manager", "session", "suspension"])
def test_publication_authority_order(
    notification_clinic, worker, request, role_engine, withdrawal, publication_first
):
    clinic = notification_clinic
    event_id = cancel_source(clinic)
    actor = clinic.receptionist
    if withdrawal == "manager":
        _owner_changes_manager(clinic, True, 0)
        actor = _fresh_receptionist_session(clinic, 1)
    claim = outbox.claim_delivery(worker, clinic.tenant, POLICY, event_id)
    assert claim is not None
    withdraw, engine, withdrawal_sql, waiter_sql = _withdrawal(
        clinic, actor, withdrawal, request
    )
    before = effects(clinic)

    def checkpoint(observer):
        assert_org_locked(clinic, observer)
        assert effects(clinic) == before
        assert notifications(clinic, event_id) == []

    def publish():
        return outbox.publish_delivery(worker, claim)

    if withdrawal == "session":
        # Native logout deletes a session, not staff eligibility. It does not
        # acquire the Organization barrier, unlike staff/tenant withdrawal.
        auth = role_engine("carepulse_auth")
        try:
            with (
                auth.connect() as native,
                worker.connect() as publisher,
                native.begin() as logout,
                publisher.begin() as publication,
            ):
                assert native.scalar(text("SELECT session_user")) == "carepulse_auth"
                assert publisher.scalar(
                    text("SELECT pg_backend_pid()")
                ) != native.scalar(text("SELECT pg_backend_pid()"))
                for conn in (native, publisher):
                    conn.execute(text("SET LOCAL lock_timeout='2s'"))

                def native_delete():
                    assert (
                        native.execute(
                            text('DELETE FROM public."session" WHERE id=:id'),
                            {"id": actor.session_id},
                        ).rowcount
                        == 1
                    )

                def tentative_publish():
                    result = publisher.scalar(
                        text(
                            PUBLISH_SQL
                            + ":tenant,:event,:consumer,:claimant,:generation)"
                        ),
                        claim.selectors(),
                    )
                    assert result["published_count"] == 1

                if publication_first:
                    tentative_publish()
                    native_delete()
                else:
                    native_delete()
                    tentative_publish()
                with clinic.migration.connect() as observer:
                    checkpoint(observer)
                    assert (
                        observer.scalar(
                            text('SELECT count(*) FROM public."session" WHERE id=:id'),
                            {"id": actor.session_id},
                        )
                        == 1
                    )
                if publication_first:
                    publication.commit()
                    assert len(notifications(clinic, event_id)) == 1
                    logout.commit()
                else:
                    logout.commit()
                    assert notifications(clinic, event_id) == []
                    publication.commit()
        finally:
            auth.dispose()
        expected_count = 1
    elif publication_first:
        published, changed = _ordered(
            clinic,
            publish,
            withdraw,
            PUBLISH_SQL,
            checkpoint,
            holder_engine=worker,
            waiter_engine=engine,
            waiter_sql=waiter_sql,
        )
        changed.result()
        assert published["published_count"] == 1
        expected_count = 1
    else:
        _, pending = _ordered(
            clinic,
            withdraw,
            publish,
            withdrawal_sql,
            checkpoint,
            holder_engine=engine,
            waiter_engine=worker,
            waiter_sql=PUBLISH_SQL,
        )
        if withdrawal == "suspension":
            with pytest.raises(DBAPIError) as denied:
                pending.result()
            assert denied.value.orig.sqlstate == "42501"
            expected_count = 0
        else:
            expected_count = int(withdrawal != "disable")
            assert pending.result()["published_count"] == expected_count
    rows = notifications(clinic, event_id)
    assert len(rows) == expected_count
    code, denied = snapshot(clinic, actor)
    assert_http_status(code, denied, {401, 403})
    assert "data" not in denied
    if withdrawal == "manager":
        fresh = _fresh_receptionist_session(clinic, 2)
        code, current = snapshot(clinic, fresh)
        assert_http_status(code, current, {200})
        assert [row["event_id"] for row in current["data"]["items"]] == [str(event_id)]
    after = effects(clinic)
    for relation in before.keys() - {
        "sensitive_audit",
        "outbox_events",
        "idempotency_receipts",
    }:
        assert after[relation] == before[relation], relation
    assert notifications(clinic, event_id) == rows
