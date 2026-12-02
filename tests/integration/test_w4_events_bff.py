"""T042: actual authenticated SSE, recipient receipts and transport revocation."""

import base64
import json
from contextlib import contextmanager
from hashlib import sha256
from hmac import new
from http.client import HTTPConnection, IncompleteRead
from pathlib import Path
from time import monotonic, sleep, time
from types import SimpleNamespace
from urllib.parse import urlencode
from uuid import uuid4

import pytest
from carepulse.config import _load_policy, sse_policy_digest
from carepulse.notifications.outbox import NotificationPolicy, dispatch_one
from carepulse.provisioning.operators import authenticate_operator
from carepulse.provisioning.service import change_clinic_state
from test_patients import browser_request
from test_patients import invited_patients as invited_patients  # noqa: PLC0414
from test_recovery import _complete, _issue
from test_recovery import sender_lab as sender_lab  # noqa: PLC0414
from test_sessions import _database
from test_staff import _changes, _staff_command
from test_w3_visit_bff import _admitted_visit
from test_w4_files_bff import (
    _denied,
    _http,
    _invite_manager,
    _private,
    _public,
    _temporary_policy,
)

STREAM = "/api/events/stream"
CONTROL = Path("/tmp/b23-sse-control")
POLICIES = Path("/tmp/b21-policy-control")
WIRE_FIELDS = {
    "event_id",
    "notification_id",
    "type",
    "aggregate_type",
    "aggregate_id",
    "service_date",
    "status",
    "revision",
    "origin_role",
    "notification_type",
}
NARRATIVE = "Synthetic T042 confidential narrative"


def _data(cookie, path):
    status, reply = browser_request(cookie, path)
    assert status == 200 and set(reply) == {"data", "revision"}
    return reply["data"]


def _session(cookie):
    status, reply = browser_request(cookie, "/api/session")
    assert status == 200
    return reply["data"]["id"]


@pytest.fixture
def published_events(invited_patients, role_engine):
    sessions = invited_patients
    manager = _invite_manager(sessions)
    visit = _admitted_visit(sessions)
    status, initial = browser_request(
        sessions.owner, f"/api/visits/{visit['visit_id']}"
    )
    assert status == 200
    status, _ = browser_request(
        sessions.owner,
        f"/api/visits/{visit['visit_id']}",
        method="PATCH",
        body={"expected_visit_revision": initial["revision"], "diagnosis": NARRATIVE},
        key=str(uuid4()),
    )
    assert status == 200
    with _database() as connection:
        rows = connection.execute(
            """SELECT id,event_type FROM public.outbox_events WHERE organization_id=%s
               AND event_type IN ('APPOINTMENT_INTAKE','APPOINTMENT_ADMITTED')""",
            (sessions.clinic,),
        ).fetchall()
    sources = {kind: event for event, kind in rows}
    assert set(sources) == {"APPOINTMENT_INTAKE", "APPOINTMENT_ADMITTED"}
    engine = role_engine("carepulse_worker")
    try:
        for kind in ("APPOINTMENT_INTAKE", "APPOINTMENT_ADMITTED"):
            result = dispatch_one(
                engine, sessions.clinic, NotificationPolicy(30, 3, 1), sources[kind]
            )
            assert result is not None and result["outcome"] == "PUBLISHED"
    finally:
        engine.dispose()
    return (
        sessions,
        manager,
        [str(sources[kind]) for kind in ("APPOINTMENT_INTAKE", "APPOINTMENT_ADMITTED")],
    )


@contextmanager
def _stream(cookie, *, path=STREAM, headers=None):
    connection = HTTPConnection("web", 3000, timeout=8)
    try:
        connection.request("GET", path, headers={"Cookie": cookie, **(headers or {})})
        response = connection.getresponse()
        try:
            assert response.status == 200
            assert response.getheader("Content-Type").startswith("text/event-stream")
            assert response.getheader("Cache-Control") == "no-store"
            yield response
        finally:
            response.close()
    finally:
        connection.close()


def _frame(response):
    frame = {}
    while True:
        line = response.readline()
        assert line, "stream ended before expected frame"
        if line == b"\n":
            if frame:
                return frame
            continue
        if line.startswith(b":"):
            frame["comment"] = line.decode().strip()
            continue
        name, value = line.decode().rstrip("\n").split(": ", 1)
        frame[name] = json.loads(value) if name == "data" else value


def _protected_frame(response):
    for _ in range(8):
        frame = _frame(response)
        if "id" in frame:
            assert set(frame) == {"id", "event", "data"}
            assert set(frame["data"]) <= WIRE_FIELDS
            assert frame["data"]["type"] == frame["event"]
            assert NARRATIVE not in json.dumps(frame)
            return frame
    pytest.fail("no protected frame")


def _cursor_body(cursor):
    encoded, _ = cursor.split(".")
    return json.loads(base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)))


def _gap_cursor(cursor):
    # Independently sign an incompatible version using disposable CI signer material.
    decoded = _cursor_body(cursor)
    decoded["version"] = 2
    raw = json.dumps(decoded, separators=(",", ":")).encode()
    key = bytes.fromhex(Path("/run/secrets/db_identity_key").read_text().strip())
    signature = new(
        key, b"carepulse-notification-cursor-v1\x00" + raw, sha256
    ).hexdigest()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=") + "." + signature


def _proofs(tenant):
    with _database(bootstrap=True) as connection:
        return connection.execute(
            """SELECT nonce,staff_id,session_id,query,registered_at FROM f01_private.requests
               WHERE organization_id=%s AND purpose='EVENT_STREAM_READ' ORDER BY id""",
            (tenant,),
        ).fetchall()


def _stored(tenant):
    with _database() as connection:
        return {
            table: connection.execute(
                f"SELECT to_jsonb(r) FROM public.{table} r WHERE organization_id=%s ORDER BY to_jsonb(r)::text",
                (tenant,),
            ).fetchall()
            for table in (
                "recipient_notifications",
                "outbox_events",
                "outbox_deliveries",
                "idempotency_receipts",
                "sensitive_audit",
            )
        }


def _assert_unlocked(tenant):
    # A stream waiting at the transport boundary must not retain DB authority locks.
    with _database() as connection:
        connection.execute("SET LOCAL lock_timeout='250ms'")
        assert connection.execute(
            "SELECT id FROM public.organizations WHERE id=%s FOR UPDATE", (tenant,)
        ).fetchone()
        assert connection.execute(
            "SELECT id FROM public.staff_accounts WHERE organization_id=%s FOR UPDATE",
            (tenant,),
        ).fetchall()


def test_reconnect_cursor_snapshot_and_signed_boundary(published_events):
    sessions, manager, sources = published_events
    owner = sessions.owner
    with _stream(owner, path=STREAM + "?limit=2") as response:
        first = _protected_frame(response)
    assert first["data"]["event_id"] == sources[0]
    with _stream(owner, headers={"Last-Event-ID": first["id"]}) as response:
        second = _protected_frame(response)
    assert second["data"]["event_id"] == sources[1]
    assert (
        _cursor_body(first["id"])["position"] < _cursor_body(second["id"])["position"]
    )
    proofs = _proofs(sessions.clinic)
    assert len(proofs) >= 4 and len({row[0] for row in proofs}) == len(proofs)
    assert any("limit=2" in row[3] for row in proofs)
    assert any("cursor=" + first["id"] in row[3] for row in proofs)
    before = _stored(sessions.clinic)
    snapshots = []
    for cookie in (owner, sessions.receptionist, manager, sessions.other):
        snapshot = _data(cookie, "/api/events/snapshot")
        listed = _data(cookie, "/api/notifications?limit=2")
        assert snapshot["stream_projection_version"] == 1
        assert NARRATIVE not in json.dumps([snapshot, listed])
        assert snapshot["items"] == listed["items"]
        for item in listed["items"]:
            assert set(item) <= WIRE_FIELDS | {"cursor", "published_at", "read_at"}
            assert _cursor_body(item["cursor"])["recipient"] == _session(cookie)
        snapshots.append(snapshot)
    assert [len(snapshot["items"]) for snapshot in snapshots] == [2, 2, 2, 0]
    assert [item["notification_type"] for item in snapshots[0]["items"]] == [
        "DOCTOR_ATTENDANCE",
        "OPERATIONAL_UPDATE",
    ]
    for snapshot in snapshots[1:3]:
        assert [item["notification_type"] for item in snapshot["items"]] == [
            "OPERATIONAL_UPDATE",
            "RECEPTIONIST_ADMISSION",
        ]
    for (row,) in before["recipient_notifications"]:
        assert set(row["payload"]) <= WIRE_FIELDS
        assert NARRATIVE not in json.dumps(row["payload"])
        assert row["payload"]["notification_id"] == row["id"]
    assert all(not snapshots[-1][key] for key in ("appointments", "items"))
    assert (
        len({snapshot["items"][0]["notification_id"] for snapshot in snapshots[:3]})
        == 3
    )
    assert (
        _cursor_body(snapshots[0]["cursor"])["position"]
        >= _cursor_body(second["id"])["position"]
    )
    with _stream(
        owner, headers={"Last-Event-ID": _gap_cursor(first["id"])}
    ) as response:
        assert _frame(response) == {"event": "requires_snapshot", "data": {}}
        assert response.read() == b""
    tampered = first["id"][:-1] + ("0" if first["id"][-1] != "0" else "1")
    _denied(_public(owner, STREAM, headers={"Last-Event-ID": tampered}), 403)
    for cookie in (sessions.receptionist, sessions.other):
        _denied(_public(cookie, STREAM, headers={"Last-Event-ID": first["id"]}), 403)
    _denied(
        _public(
            owner,
            STREAM + "?" + urlencode({"cursor": first["id"]}),
            headers={"Last-Event-ID": first["id"]},
        ),
        422,
    )
    for suffix in ("?limit=1&limit=2", "?limit=0", "?limit=99999", "?unknown=x"):
        _denied(_public(owner, STREAM + suffix), 422)
    _denied(
        _private(
            sessions,
            "/v1/events/stream",
            "NOTIFICATION_LIST",
            method="GET",
            query={"limit": 2, "policy_digest": sse_policy_digest(_load_policy())},
            policy_selector=False,
        ),
        403,
    )
    _denied(
        _http(
            "http://api:8000/v1/events/stream",
            "GET",
            {"Last-Event-ID": first["id"], "X-CarePulse-Purpose": "EVENT_STREAM_READ"},
        ),
        401,
    )
    _denied(
        _public(
            sessions.other,
            STREAM,
            headers={
                "Last-Event-ID": first["id"],
                "X-CarePulse-Organization-Id": str(sessions.clinic),
            },
        ),
        403,
    )
    assert _stored(sessions.clinic) == before


def test_mark_read_receipt_is_recipient_scoped(published_events):
    sessions, manager, _ = published_events
    notification = _data(sessions.receptionist, "/api/notifications")["items"][0]
    assert notification["read_at"] is None
    path = f"/api/notifications/{notification['notification_id']}/read"
    before = _stored(sessions.clinic)
    key = str(uuid4())
    for cookie in (sessions.owner, manager, sessions.other):
        status, _ = browser_request(cookie, path, method="POST", body={}, key=key)
        assert status == 404
    assert _stored(sessions.clinic) == before
    status, marked = browser_request(
        sessions.receptionist, path, method="POST", body={}, key=key
    )
    assert (
        status == 200
        and marked["data"]["notification_id"] == notification["notification_id"]
    )
    assert marked["data"]["read_at"] is not None
    after = _stored(sessions.clinic)
    assert len(after["idempotency_receipts"]) == len(before["idempotency_receipts"]) + 1
    for table in ("outbox_events", "outbox_deliveries", "sensitive_audit"):
        assert after[table] == before[table]
    old = {row[0]["id"]: row[0] for row in before["recipient_notifications"]}
    updated = {row[0]["id"]: row[0] for row in after["recipient_notifications"]}
    assert set(old) == set(updated)
    old[notification["notification_id"]]["read_at"] = updated[
        notification["notification_id"]
    ]["read_at"]
    assert old == updated
    assert browser_request(
        sessions.receptionist, path, method="POST", body={}, key=key
    ) == (200, marked)
    own = _data(sessions.receptionist, "/api/notifications")["items"]
    assert any(
        item["notification_id"] == notification["notification_id"]
        and item["read_at"] == marked["data"]["read_at"]
        for item in own
    )
    for cookie in (sessions.owner, manager, sessions.other):
        assert all(
            item["notification_id"] != notification["notification_id"]
            for item in _data(cookie, "/api/notifications")["items"]
        )
    assert _stored(sessions.clinic) == after


def _assert_closed(response, *, empty=False):
    remaining = bytearray()
    try:
        while chunk := response.read1(4096):
            remaining.extend(chunk)
    except IncompleteRead as denied:
        remaining.extend(denied.partial)
    except ConnectionResetError:
        pass
    assert b"id:" not in remaining and b"notification_id" not in remaining
    if empty:
        assert not remaining


def _logout(cookie):
    status, _ = browser_request(cookie, "/api/auth/logout", method="POST", body={})
    assert status == 200


def _wait_for(predicate, timeout):
    deadline = monotonic() + timeout
    while monotonic() < deadline:
        result = predicate()
        if result:
            return result
        sleep(0.025)
    pytest.fail("expected transport checkpoint not observed")


def test_idle_stream_rechecks_after_logout(invited_patients):
    sessions = invited_patients
    cookie = sessions.owner
    bound = _load_policy().sse_max_auth_recheck_interval_ms / 1000
    with _stream(cookie) as response:
        assert "comment" in _frame(response)
        initial = len(_proofs(sessions.clinic))
        _wait_for(lambda: len(_proofs(sessions.clinic)) > initial, bound)
        start = monotonic()
        _logout(cookie)
        _assert_closed(response)
        assert monotonic() - start <= bound + 0.5
    _denied(_public(cookie, STREAM), 401)


def test_stream_policy_denies_before_open(invited_patients):
    sessions = invited_patients
    for name in ("web", "api"):
        path = POLICIES / f"{name}.json"
        original = json.loads(path.read_bytes())
        mismatched = {
            **original,
            "sse_poll_interval_ms": original["sse_poll_interval_ms"] + 1,
        }
        invalid = {**original, "sse_max_auth_recheck_interval_ms": 0}
        for candidate in (
            None,
            json.dumps(invalid).encode(),
            json.dumps(mismatched).encode(),
        ):
            before = _proofs(sessions.clinic)
            with _temporary_policy(path, candidate):
                _denied(_public(sessions.owner, STREAM), 503)
            assert _proofs(sessions.clinic) == before


def _marker(token, kind):
    path = CONTROL / f"{token}.{kind}"
    return json.loads(path.read_text()) if path.exists() else None


def _release(token):
    (CONTROL / f"{token}.release").touch()


def _write_control(path, token, staff):
    temporary = path.with_suffix(".pending")
    temporary.write_text(json.dumps({"token": token, "staff": staff}))
    temporary.replace(path)


def _change_staff(sessions, cookie, mode):
    staff = _session(cookie)
    with _database() as connection:
        revision, security_revision = connection.execute(
            "SELECT revision,security_revision FROM public.staff_accounts WHERE id=%s",
            (staff,),
        ).fetchone()
    command = _changes({"revision": revision, "security_revision": security_revision})
    path = f"/api/staff/receptionists/{staff}"
    if mode == "grant":
        status, _ = _staff_command(
            path + "/permissions",
            sessions.owner,
            {**command, "operational_manager": True},
            method="PATCH",
        )
    else:
        status, _ = _staff_command(path + "/disable", sessions.owner, command)
    assert status == 200


def _suspend(sessions, role_engine):
    secret = f"synthetic-operator-{uuid4()}"
    with _database() as connection:
        actor, lifecycle = connection.execute(
            "SELECT created_by_operator_id,lifecycle_revision FROM public.organizations WHERE id=%s",
            (sessions.clinic,),
        ).fetchone()
        connection.execute(
            "UPDATE public.operator_identities SET credential_digest=%s WHERE id=%s",
            (sha256(secret.encode()).hexdigest(), actor),
        )
    engine = role_engine("carepulse_operator")
    try:
        operator = authenticate_operator(engine, actor, secret, _load_policy())
        result = change_clinic_state(
            engine,
            operator,
            sessions.clinic,
            lifecycle,
            "SUSPENDED",
            "Synthetic SSE revocation",
        )
        assert result["revision"] == lifecycle + 1
    finally:
        engine.dispose()


@pytest.mark.parametrize("mode", ["logout", "disable", "grant", "suspend"])
def test_backpressure_buffered_pre_emission_denies_after_revocation(
    published_events, mode, role_engine
):
    sessions, _, _ = published_events
    cookie = sessions.receptionist
    token = uuid4().hex
    control = CONTROL / "pre-emission.json"
    _write_control(control, token, _session(cookie))
    try:
        with _stream(cookie, path=STREAM + "?limit=2") as response:
            _wait_for(lambda: _marker(token, "held"), 3)
            _assert_unlocked(sessions.clinic)
            if mode == "logout":
                _logout(cookie)
            elif mode == "suspend":
                _suspend(sessions, role_engine)
            else:
                _change_staff(sessions, cookie, mode)
            _release(token)
            _assert_closed(response, empty=True)
        _denied(_public(cookie, STREAM), 401)
    finally:
        _release(token)
        control.unlink(missing_ok=True)


def test_backpressure_reset_revokes_buffered_frame(published_events, sender_lab):
    sessions, _, _ = published_events
    cookie = sessions.owner
    staff = _session(cookie)
    with _database() as connection:
        email, user = connection.execute(
            "SELECT verified_email,auth_user_id FROM public.staff_accounts WHERE id=%s",
            (staff,),
        ).fetchone()
    owner = SimpleNamespace(clinic=sessions.clinic, email=email, user=user)
    proof = _issue(owner, sender_lab)
    token = uuid4().hex
    control = CONTROL / "pre-emission.json"
    _write_control(control, token, staff)
    try:
        with _stream(cookie, path=STREAM + "?limit=2") as response:
            _wait_for(lambda: _marker(token, "held"), 3)
            assert _complete(proof, f"Synthetic-T042-{uuid4()}!") == (
                200,
                {"data": {"success": True}},
            )
            _release(token)
            _assert_closed(response, empty=True)
        _denied(_public(cookie, STREAM), 401)
    finally:
        _release(token)
        control.unlink(missing_ok=True)


@pytest.mark.parametrize("mode", ["logout", "api-policy", "transport-outage"])
def test_backpressure_blocked_native_write_cancels_without_drain(
    published_events, mode
):
    sessions, _, sources = published_events
    cookie = sessions.owner
    token = uuid4().hex
    outage = CONTROL / "outage.json"
    bound = _load_policy().sse_max_auth_recheck_interval_ms / 1000
    try:
        with _stream(
            cookie, path=STREAM + "?limit=2", headers={"X-CarePulse-B23-Witness": token}
        ) as response:
            assert _protected_frame(response)["data"]["event_id"] == sources[0]
            blocked = _wait_for(lambda: _marker(token, "blocked"), 3)
            assert (
                blocked["accepted"] is False
                and blocked["pending"] > 0
                and blocked["corked"] > 0
            )
            initial = len(_proofs(sessions.clinic))
            _wait_for(lambda: len(_proofs(sessions.clinic)) > initial, bound)
            # Keep consumer and native transport blocked through the authorization bound.
            _wait_for(
                lambda: time() * 1000 >= blocked["at"] + bound * 1000, bound + 0.5
            )
            assert _marker(token, "closed") is None
            start = time() * 1000
            if mode == "logout":
                _logout(cookie)
                closed = _wait_for(lambda: _marker(token, "closed"), bound + 0.5)
            elif mode == "api-policy":
                with _temporary_policy(POLICIES / "api.json", None):
                    closed = _wait_for(lambda: _marker(token, "closed"), bound + 0.5)
            else:
                _write_control(outage, token, _session(cookie))
                _wait_for(lambda: _marker(token, "outage"), bound + 0.5)
                cancelled = _wait_for(lambda: _marker(token, "cancelled"), bound + 0.5)
                assert cancelled["aborted"] is True
                closed = _wait_for(lambda: _marker(token, "closed"), bound + 0.5)
            assert closed["destroyed"] is True and closed["released"] is False
            assert closed["frames"] == 2 and closed["at"] - start <= bound * 1000 + 500
            _release(token)
            _assert_closed(response, empty=True)
    finally:
        _release(token)
        outage.unlink(missing_ok=True)
