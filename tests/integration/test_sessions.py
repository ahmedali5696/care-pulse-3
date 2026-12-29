"""B-02 real Better Auth and BFF session checks in disposable CI."""

import json
import os
import re
import secrets
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from hashlib import scrypt, sha256
from http.client import HTTPConnection
from pathlib import Path
from threading import Barrier
from time import monotonic, sleep
from types import SimpleNamespace
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import UUID, uuid4

import psycopg
import pytest

_WEB = "http://web:3000"
EXPECTED_SESSION = "X-CarePulse-Expected-Session"
_POLICY = json.loads(
    (Path(__file__).parents[1] / "fixtures/foundation-policy.json").read_text()
)


@pytest.fixture(scope="module", autouse=True)
def disposable_project():
    if os.getenv("CI") != "true":
        pytest.skip("Live Better Auth checks require disposable Compose CI")
    project = os.environ["CP_CI_PROJECT"]
    assert re.fullmatch(r"carepulse-ci-[0-9]+-[0-9]+", project)
    config = json.loads(Path(os.environ["CP_COMPOSE_CONFIG_PATH"]).read_text())
    assert config["name"] == project
    assert not config["services"]["db"].get("ports")
    assert not config["services"]["api"].get("ports")


def _database(*, bootstrap=False):
    """Use migration-owned fixtures; bootstrap is only for grants and backend stats."""
    connection = psycopg.connect(
        host="db",
        dbname="carepulse",
        user="carepulse_bootstrap",
        password=Path("/run/secrets/postgres_password").read_text().strip(),
    )
    if not bootstrap:
        connection.execute("SET SESSION AUTHORIZATION carepulse_migration")
    return connection


def _password_hash(password):
    # Same NFKC/scrypt encoding as installed @better-auth/utils 0.5.0 (Node export).
    salt = secrets.token_hex(16)
    digest = scrypt(
        unicodedata.normalize("NFKC", password).encode(),
        salt=salt.encode(),
        n=16384,
        r=16,
        p=1,
        dklen=64,
        maxmem=128 * 16384 * 16 * 2,
    )
    return f"{salt}:{digest.hex()}"


def _seed_owner(connection, *, email=None, password=None):
    operator, clinic, staff = uuid4(), uuid4(), uuid4()
    user = f"synthetic-b02-{uuid4()}"
    email = email or f"{uuid4()}@example.invalid"
    password = password or f"Synthetic-B02-{uuid4()}!"
    invitation = uuid4()
    connection.execute(
        """INSERT INTO public.operator_identities
               (id, credential_digest, issued_by_reference, issued_at)
             VALUES (%s, %s, 'synthetic-b02-ci', clock_timestamp())""",
        (operator, f"synthetic:{operator}"),
    )
    connection.execute(
        "INSERT INTO public.organizations (id, branch, created_by_operator_id) VALUES (%s, %s, %s)",
        (clinic, "Synthetic B-02 clinic", operator),
    )
    connection.execute(
        """INSERT INTO public."user" (id, name, email, "emailVerified", "createdAt", "updatedAt")
             VALUES (%s, 'Synthetic B-02 Owner', %s, true, clock_timestamp(), clock_timestamp())""",
        (user, email),
    )
    connection.execute(
        """INSERT INTO public."account"
               (id, "accountId", "providerId", "userId", password, "createdAt", "updatedAt")
             VALUES (%s, %s, 'credential', %s, %s, clock_timestamp(), clock_timestamp())""",
        (f"synthetic-b02-account-{uuid4()}", user, user, _password_hash(password)),
    )
    connection.execute(
        """INSERT INTO public.staff_accounts
               (id, organization_id, auth_user_id, verified_email, role, enabled, verified)
             VALUES (%s, %s, %s, %s, 'DOCTOR_OWNER', true, true)""",
        (staff, clinic, user, email),
    )
    connection.execute(
        """INSERT INTO public.invitations
               (id, organization_id, purpose, target_email, proof_digest,
                issued_by_operator_id, expires_at)
             VALUES (%s, %s, 'FIRST_OWNER', %s, %s, %s, clock_timestamp() + interval '1 hour')""",
        (
            invitation,
            clinic,
            email,
            sha256(str(invitation).encode()).hexdigest(),
            operator,
        ),
    )
    connection.execute(
        "UPDATE public.invitations SET state='ACCEPTED', accepted_by_user_id=%s WHERE id=%s",
        (user, invitation),
    )
    connection.execute(
        "UPDATE public.organizations SET state='ACTIVE' WHERE id=%s", (clinic,)
    )
    return SimpleNamespace(
        staff=staff, clinic=clinic, user=user, email=email, password=password
    )


@pytest.fixture
def owner(disposable_project):
    with _database() as connection:
        # Shared source limiter must not carry another test's attempts into this case.
        connection.execute(
            "DELETE FROM public.auth_login_attempts WHERE dimension='source'"
        )
        return _seed_owner(connection)


def _request(path, *, method="GET", payload=None, cookie=None, headers=None, timeout=6):
    supplied = dict(headers or {})
    if cookie:
        supplied["Cookie"] = cookie
    if payload is not None:
        supplied.setdefault("Content-Type", "application/json")
        encoded = json.dumps(payload).encode()
    else:
        encoded = b"" if method == "POST" else None
    try:
        response = urlopen(
            Request(_WEB + path, data=encoded, headers=supplied, method=method),
            timeout=timeout,
        )
    except HTTPError as error:
        response = error
    with response:
        return response.status, response.headers, response.read(8192)


def _mutation_headers():
    return {
        "Origin": _WEB,
        "X-Requested-With": "XMLHttpRequest",
        "Sec-Fetch-Site": "same-origin",
    }


def _login(owner):
    status, headers, body = _request(
        "/api/auth/login",
        method="POST",
        payload={"email": owner.email, "password": owner.password},
        headers=_mutation_headers(),
    )
    assert status == 200, body
    assert headers["Cache-Control"] == "no-store"
    assert b"token" not in body.lower() and b"password" not in body.lower()
    assert set(json.loads(body)["data"]) == {
        "id",
        "organization_id",
        "role",
        "revision",
    }
    cookies = headers.get_all("Set-Cookie") or []
    native = next(
        header for header in cookies if header.startswith("better-auth.session_token=")
    )
    assert "httponly" in native.lower()
    assert "samesite=" in native.lower()
    assert "secure" not in native.lower()  # Synthetic CI runs over private HTTP.
    return native.split(";", 1)[0]


def _denied(response, status, code):
    actual, headers, body = response
    assert actual == status, body
    assert headers["Cache-Control"] == "no-store"
    error = json.loads(body)["error"]
    assert set(error) == {"code", "message", "request_id"}
    assert error["code"] == code
    assert UUID(error["request_id"]).version == 4


def session_projection(body):
    projection = json.loads(body)["data"]
    marker = projection.pop("session_marker", None)
    if not isinstance(marker, str) or not re.fullmatch(r"[0-9a-f]{64}", marker):
        pytest.fail("Missing or malformed session marker")
    return projection, marker


def discover_session_marker(cookie):
    status, headers, body = _request("/api/session", cookie=cookie)
    assert status == 200
    assert headers["Cache-Control"] == "no-store"
    return session_projection(body)[1]


def record_continuity_canaries(*canaries):
    # The disposable CI runner mounts this private scan input separately from reports.
    if any(
        not re.fullmatch(r"[A-Za-z0-9._~%+/=-]{24,256}", canary) for canary in canaries
    ):
        pytest.fail("Invalid continuity scan input")
    try:
        with Path("/tmp/t029-scan-input/canaries").open(
            "a", encoding="ascii"
        ) as scan_input:
            scan_input.writelines(f"{canary}\n" for canary in canaries)
    except OSError as error:
        pytest.fail(
            f"Private continuity scan input unavailable (errno={error.errno})",
            pytrace=False,
        )


def _session_token(connection, user):
    return connection.execute(
        'SELECT id, token, "securityRevision" FROM public."session" WHERE "userId"=%s',
        (user,),
    ).fetchone()


def test_verified_login_session_and_logout_revoke_native_row(owner):
    cookie = _login(owner)
    status, headers, body = _request("/api/session", cookie=cookie)
    assert status == 200, body
    assert headers["Cache-Control"] == "no-store"
    projection, marker = session_projection(body)
    assert projection == {
        "id": str(owner.staff),
        "organization_id": str(owner.clinic),
        "role": "DOCTOR_OWNER",
        "revision": 0,
        "operational_manager": False,
    }
    with _database() as connection:
        assert _session_token(connection, owner.user) is not None
    if discover_session_marker(cookie) != marker:
        pytest.fail("Unchanged session marker rotated")
    status, headers, body = _request(
        "/api/auth/logout",
        method="POST",
        cookie=cookie,
        headers=_mutation_headers(),
    )
    assert status == 200, body
    assert any("Max-Age=0" in header for header in headers.get_all("Set-Cookie") or [])
    with _database() as connection:
        assert _session_token(connection, owner.user) is None
    _denied(_request("/api/session", cookie=cookie), 401, "UNAUTHENTICATED")


def _continuity_pair(owner):
    first = _login(owner)
    with _database() as connection:
        first_native, first_token, _ = _session_token(connection, owner.user)
    first_projection, first_marker = session_projection(
        _request("/api/session", cookie=first)[2]
    )
    second = _login(owner)
    with _database() as connection:
        native_sessions = connection.execute(
            'SELECT id, token FROM public."session" WHERE "userId"=%s', (owner.user,)
        ).fetchall()
    if len(native_sessions) != 2 or (first_native, first_token) not in native_sessions:
        pytest.fail("Expected two distinct live native sessions")
    second_native, second_token = next(
        row for row in native_sessions if row[0] != first_native
    )
    second_projection, second_marker = session_projection(
        _request("/api/session", cookie=second)[2]
    )
    record_continuity_canaries(first_marker, second_marker, first_token, second_token)
    assert first_projection == second_projection
    if first_marker == second_marker:
        pytest.fail("Distinct native sessions share a marker")
    if discover_session_marker(first) != first_marker:
        pytest.fail("Second sign-in changed the first session marker")
    return SimpleNamespace(
        first=first,
        second=second,
        first_marker=first_marker,
        second_marker=second_marker,
        first_native=first_native,
        second_native=second_native,
    )


def _private_request_watermark(tenant):
    with _database(bootstrap=True) as connection:
        return connection.execute(
            "SELECT coalesce(max(id), 0) FROM f01_private.requests WHERE organization_id=%s",
            (tenant,),
        ).fetchone()[0]


def _continuity_denied(response, *markers):
    status, headers, raw = response
    if status != 401 or headers["Cache-Control"] != "no-store":
        pytest.fail("Continuity denial was not a sanitized no-store 401")
    if any(marker in str(headers) or marker.encode() in raw for marker in markers):
        pytest.fail("Continuity denial exposed a marker")
    error = json.loads(raw)
    assert set(error) == {"error"}
    assert set(error["error"]) == {"code", "message", "request_id"}
    assert error["error"]["code"] == "UNAUTHENTICATED"
    assert error["error"]["message"] == "Authentication required"
    assert UUID(error["error"]["request_id"]).version == 4


def _duplicate_expected_header(path, method, cookie, marker):
    connection = HTTPConnection("web", 3000, timeout=6)
    try:
        connection.putrequest(method, path)
        for name, value in _mutation_headers().items():
            connection.putheader(name, value)
        connection.putheader("Cookie", cookie)
        connection.putheader(EXPECTED_SESSION, marker)
        connection.putheader(EXPECTED_SESSION, marker)
        if method != "GET":
            connection.putheader("Content-Type", "application/json")
            connection.putheader("Content-Length", "2")
        connection.endheaders(b"{}" if method != "GET" else None)
        with connection.getresponse() as response:
            return response.status, response.headers, response.read(8192)
    finally:
        connection.close()


@pytest.fixture(scope="module")
def continuity_sessions(disposable_project):
    with _database() as connection:
        connection.execute(
            "DELETE FROM public.auth_login_attempts WHERE dimension='source'"
        )
        actor = _seed_owner(connection)
    return actor, _continuity_pair(actor)


@pytest.mark.parametrize(
    "method,route",
    [
        ("GET", "/api/patients"),
        ("POST", "/api/patients"),
        ("GET", "/api/patients/{id}"),
        ("PATCH", "/api/patients/{id}"),
        ("POST", "/api/patients/{id}/archive"),
        ("POST", "/api/patients/{id}/unarchive"),
        ("GET", "/api/appointments"),
        ("POST", "/api/appointments"),
        ("GET", "/api/appointments/{id}"),
        ("GET", "/api/visits/{id}"),
        ("PATCH", "/api/visits/{id}"),
        ("POST", "/api/visits/{id}/complete"),
        ("POST", "/api/visits/{id}/cancel-exceptional"),
        ("POST", "/api/visits/{id}/extend-followup"),
        ("GET", "/api/settings/pricing"),
        ("GET", "/api/slots"),
    ],
    ids=[
        "patients-list",
        "patients-create",
        "patient-detail",
        "patient-patch",
        "patient-archive",
        "patient-unarchive",
        "appointments-list",
        "appointments-create",
        "appointment-detail",
        "visit-detail",
        "visit-patch",
        "visit-complete",
        "visit-cancel-exceptional",
        "visit-extend-followup",
        "pricing",
        "slots",
    ],
)
def test_continuity_denies_each_pair_before_private_forwarding(
    continuity_sessions, method, route
):
    owner, pair = continuity_sessions
    path = route.format(id=uuid4())
    before = _private_request_watermark(owner.clinic)
    headers = _mutation_headers()
    forged = "0" * 64 if pair.first_marker != "0" * 64 else "1" * 64
    for supplied in (
        None,
        "malformed",
        forged,
        pair.second_marker,
        f"{pair.first_marker}, {pair.first_marker}",
    ):
        expectation = {} if supplied is None else {EXPECTED_SESSION: supplied}
        _continuity_denied(
            _request(
                path,
                method=method,
                cookie=pair.first,
                payload={} if method != "GET" else None,
                headers={**headers, **expectation},
            ),
            pair.first_marker,
            pair.second_marker,
        )
    _continuity_denied(
        _duplicate_expected_header(path, method, pair.first, pair.first_marker),
        pair.first_marker,
        pair.second_marker,
    )
    _continuity_denied(
        _request(
            path,
            method=method,
            payload={} if method != "GET" else None,
            headers={**headers, EXPECTED_SESSION: pair.first_marker},
        ),
        pair.first_marker,
        pair.second_marker,
    )
    with _database(bootstrap=True) as connection:
        assert connection.execute(
            "SELECT count(*) FROM f01_private.requests WHERE organization_id=%s AND id>%s",
            (owner.clinic, before),
        ).fetchone() == (0,)


def _patient_command_effects(tenant):
    with _database() as connection:
        return tuple(
            connection.execute(
                f"SELECT count(*) FROM public.{table} WHERE organization_id=%s",
                (tenant,),
            ).fetchone()[0]
            for table in (
                "patients",
                "idempotency_receipts",
                "sensitive_audit",
                "outbox_events",
            )
        )


def test_same_account_replacement_denies_original_and_receipt_recovery(owner):
    from test_patients import PATIENT, browser_request

    pair = _continuity_pair(owner)
    recovery_canary = secrets.token_hex(32)
    record_continuity_canaries(recovery_canary)
    command = {**PATIENT, "phone_raw": "01012345678", "food_allergies": recovery_canary}
    key = str(uuid4())
    expected = {
        **_mutation_headers(),
        EXPECTED_SESSION: pair.first_marker,
        "Idempotency-Key": key,
    }
    before = _patient_command_effects(owner.clinic)
    initial_watermark = _private_request_watermark(owner.clinic)
    _continuity_denied(
        _request(
            "/api/patients",
            method="POST",
            cookie=pair.second,
            payload=command,
            headers=expected,
        ),
        pair.first_marker,
        pair.second_marker,
    )
    assert _patient_command_effects(owner.clinic) == before
    assert _private_request_watermark(owner.clinic) == initial_watermark
    status, receipt = browser_request(
        pair.first, method="POST", body=command, key=key, marker=pair.first_marker
    )
    assert status == 201
    committed = _patient_command_effects(owner.clinic)
    assert committed == (before[0] + 1, before[1] + 1, before[2] + 1, before[3])
    path = f"/api/patients/{receipt['data']['id']}"
    assert browser_request(pair.first, path, marker=pair.first_marker)[0] == 200
    with _database(bootstrap=True) as connection:
        signed = connection.execute(
            "SELECT session_id, staff_id, security_revision, method, path FROM f01_private.requests "
            "WHERE organization_id=%s AND id>%s ORDER BY id",
            (owner.clinic, initial_watermark),
        ).fetchall()
    if signed != [
        (pair.first_native, owner.staff, 0, "POST", "/v1/patients"),
        (pair.first_native, owner.staff, 0, "GET", path.replace("/api/", "/v1/", 1)),
    ]:
        pytest.fail("Private request did not preserve the validated native session")
    if discover_session_marker(pair.first) != pair.first_marker:
        pytest.fail("Ordinary protected activity changed session marker")
    watermark = _private_request_watermark(owner.clinic)
    _continuity_denied(
        _request(
            path, cookie=pair.second, headers={EXPECTED_SESSION: pair.first_marker}
        ),
        pair.first_marker,
        pair.second_marker,
    )
    _continuity_denied(
        _request(
            "/api/patients",
            method="POST",
            cookie=pair.second,
            payload=command,
            headers=expected,
        ),
        pair.first_marker,
        pair.second_marker,
    )
    assert _private_request_watermark(owner.clinic) == watermark
    assert _patient_command_effects(owner.clinic) == committed
    status, headers, raw = _request(
        path, cookie=pair.second, headers={EXPECTED_SESSION: pair.second_marker}
    )
    assert status == 200 and headers["Cache-Control"] == "no-store"
    for secret in (
        pair.first_native,
        pair.second_native,
        pair.first_marker,
        pair.second_marker,
    ):
        if secret in str(headers) or secret.encode() in raw:
            pytest.fail("Protected response exposed session identity or marker")
    assert _patient_command_effects(owner.clinic) == committed
    assert browser_request(
        pair.first, method="POST", body=command, key=key, marker=pair.first_marker
    ) == (201, receipt)
    assert _patient_command_effects(owner.clinic) == committed


def test_legacy_bulk_true_is_absent_from_receptionist_login_and_session(owner):
    receptionist = SimpleNamespace(
        staff=uuid4(),
        clinic=owner.clinic,
        user=f"synthetic-b02-receptionist-{uuid4()}",
        email=f"{uuid4()}@example.invalid",
        password=f"Synthetic-B02-{uuid4()}!",
    )
    with _database() as connection:
        connection.execute(
            'INSERT INTO public."user" '
            '(id, name, email, "emailVerified", "createdAt", "updatedAt") '
            "VALUES (%s, 'Synthetic Receptionist', %s, true, clock_timestamp(), clock_timestamp())",
            (receptionist.user, receptionist.email),
        )
        connection.execute(
            'INSERT INTO public."account" '
            '(id, "accountId", "providerId", "userId", password, "createdAt", "updatedAt") '
            "VALUES (%s, %s, 'credential', %s, %s, clock_timestamp(), clock_timestamp())",
            (
                f"synthetic-b02-account-{uuid4()}",
                receptionist.user,
                receptionist.user,
                _password_hash(receptionist.password),
            ),
        )
        connection.execute(
            """INSERT INTO public.staff_accounts
                 (id, organization_id, auth_user_id, verified_email, role,
                  enabled, verified, bulk_reschedule)
               VALUES (%s, %s, %s, %s, 'RECEPTIONIST', true, true, true)""",
            (
                receptionist.staff,
                receptionist.clinic,
                receptionist.user,
                receptionist.email,
            ),
        )
        assert connection.execute(
            "SELECT bulk_reschedule FROM public.staff_accounts WHERE id=%s",
            (receptionist.staff,),
        ).fetchone() == (True,)

    cookie = _login(receptionist)
    status, _, body = _request("/api/session", cookie=cookie)
    assert status == 200, body
    assert session_projection(body)[0] == {
        "id": str(receptionist.staff),
        "organization_id": str(owner.clinic),
        "role": "RECEPTIONIST",
        "revision": 0,
        "operational_manager": False,
    }


def test_anonymous_session_and_event_stream_remain_closed(disposable_project):
    for path in ("/api/session", "/api/events/stream"):
        _denied(_request(path), 401, "UNAUTHENTICATED")


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Origin": "http://attacker.invalid", "X-Requested-With": "XMLHttpRequest"},
        {"Origin": _WEB},
        {
            "Origin": _WEB,
            "X-Requested-With": "XMLHttpRequest",
            "Sec-Fetch-Site": "cross-site",
        },
    ],
)
def test_login_rejects_missing_or_cross_origin_csrf(owner, headers):
    _denied(
        _request(
            "/api/auth/login",
            method="POST",
            payload={"email": owner.email, "password": owner.password},
            headers=headers,
        ),
        403,
        "FORBIDDEN",
    )
    with _database() as connection:
        assert _session_token(connection, owner.user) is None


def test_browser_authority_headers_do_not_change_own_tenant(owner):
    with _database() as connection:
        foreign = _seed_owner(connection)
    cookie = _login(owner)
    status, _, body = _request(
        "/api/session",
        cookie=cookie,
        headers={
            "X-CarePulse-Organization-Id": str(foreign.clinic),
            "X-CarePulse-Staff-Id": str(foreign.staff),
            "X-CarePulse-Role": "RECEPTIONIST",
        },
    )
    assert status == 200, body
    assert json.loads(body)["data"]["organization_id"] == str(owner.clinic)
    _denied(
        _request(
            "/api/backend/__foreign_unlisted__",
            cookie=cookie,
            headers={
                "X-CarePulse-Organization-Id": str(foreign.clinic),
            },
        ),
        403,
        "FORBIDDEN",
    )


@pytest.mark.parametrize(
    "age_seconds,expected",
    [
        (_POLICY["session_idle_minutes"] * 60 - 60, 200),
        (_POLICY["session_idle_minutes"] * 60, 401),
        (_POLICY["session_idle_minutes"] * 60 + 60, 401),
    ],
)
def test_idle_deadline_is_strict(owner, age_seconds, expected):
    cookie = _login(owner)
    with _database() as connection:
        connection.execute(
            'UPDATE public."session" SET "lastActivity"=clock_timestamp()-(%s * interval \'1 second\') '
            'WHERE "userId"=%s',
            (age_seconds, owner.user),
        )
    response = _request("/api/session", cookie=cookie)
    if expected == 401:
        _denied(response, 401, "UNAUTHENTICATED")
    else:
        assert response[0] == 200, response[2]


@pytest.mark.parametrize("offset_seconds,expected", [(60, 200), (0, 401), (-60, 401)])
def test_absolute_deadline_is_strict_with_native_session(
    owner, offset_seconds, expected
):
    cookie = _login(owner)
    with _database() as connection:
        session_id, token, revision = _session_token(connection, owner.user)
        connection.execute('DELETE FROM public."session" WHERE id=%s', (session_id,))
        connection.execute(
            """INSERT INTO public."session"
                 (id, "userId", token, "expiresAt", "createdAt", "updatedAt",
                  "securityRevision", "absoluteDeadline", "lastActivity")
               VALUES (%s, %s, %s, clock_timestamp() + interval '1 hour',
                       clock_timestamp(), clock_timestamp(), %s,
                       clock_timestamp() + (%s * interval '1 second'), clock_timestamp())""",
            (session_id, owner.user, token, revision, offset_seconds),
        )
    response = _request("/api/session", cookie=cookie)
    if expected == 401:
        _denied(response, 401, "UNAUTHENTICATED")
    else:
        assert response[0] == 200, response[2]


def test_revoked_revision_blocks_existing_cookie(owner):
    cookie = _login(owner)
    with _database() as connection:
        connection.execute(
            "UPDATE public.staff_accounts SET security_revision=security_revision+1 WHERE id=%s",
            (owner.staff,),
        )
    _denied(_request("/api/session", cookie=cookie), 401, "UNAUTHENTICATED")
    _denied(_request("/api/events/stream", cookie=cookie), 401, "UNAUTHENTICATED")


def test_two_valid_signins_share_bounded_web_pool_without_leaking_tenant(owner):
    with _database() as connection:
        other = _seed_owner(connection)

    # B-23 native SSE must not initialize a second auth pool outside Next.
    stale_cookie = _login(other)
    with _database() as connection:
        connection.execute(
            'DELETE FROM public."session" WHERE "userId"=%s', (other.user,)
        )
    _denied(_request("/api/events/stream", cookie=stale_cookie), 401, "UNAUTHENTICATED")

    start = Barrier(3)

    def sign_in(actor):
        start.wait(timeout=6)
        return _login(actor)

    with ThreadPoolExecutor(max_workers=2) as workers:
        with _database(bootstrap=True) as observer:
            # Hold session INSERTs only until both actual PostgreSQL backends
            # are concurrently waiting; a mere thread barrier is insufficient.
            observer.execute('LOCK TABLE public."session" IN SHARE MODE')
            first = workers.submit(sign_in, owner)
            second = workers.submit(sign_in, other)
            start.wait(timeout=6)

            deadline = monotonic() + 3
            blocked_pids = []
            while monotonic() < deadline:
                blocked_pids = [
                    row[0]
                    for row in observer.execute(
                        """SELECT DISTINCT pid FROM pg_locks
                           WHERE NOT granted AND pid <> pg_backend_pid()
                             AND relation = 'public."session"'::regclass
                             AND mode = 'RowExclusiveLock'"""
                    )
                ]
                if len(blocked_pids) == 2:
                    break
                if first.done() or second.done():
                    pytest.fail(
                        "A valid sign-in ended before two session INSERTs overlapped"
                    )
                # Poll a PostgreSQL lock condition, not a timing-based release.
                sleep(0.01)
            else:
                pytest.fail("Two concurrent session INSERT waiters were not observed")

            backends = observer.execute(
                """SELECT pid, client_addr::text FROM pg_stat_activity
                   WHERE pid = ANY(%s) AND usename = 'carepulse_auth'""",
                (blocked_pids,),
            ).fetchall()
            assert len(backends) == 2
            assert backends[0][1] and backends[0][1] == backends[1][1]
            assert (
                observer.execute(
                    """SELECT count(*) FROM pg_stat_activity
                   WHERE datname = 'carepulse' AND usename = 'carepulse_auth'
                     AND client_addr::text = %s""",
                    (backends[0][1],),
                ).fetchone()[0]
                == 2
            )
        # Releasing the table lock must unblock both real sign-in transactions.
        first_cookie = first.result(timeout=8)
        second_cookie = second.result(timeout=8)

    for actor, cookie in ((owner, first_cookie), (other, second_cookie)):
        status, _, body = _request("/api/session", cookie=cookie)
        assert status == 200, body
        assert session_projection(body)[0] == {
            "id": str(actor.staff),
            "organization_id": str(actor.clinic),
            "role": "DOCTOR_OWNER",
            "revision": 0,
            "operational_manager": False,
        }
    with _database(bootstrap=True) as connection:
        for actor in (owner, other):
            session = connection.execute(
                """SELECT s."securityRevision", staff.security_revision
                     FROM public."session" s
                     JOIN public.staff_accounts staff ON staff.auth_user_id = s."userId"
                    WHERE s."userId" = %s""",
                (actor.user,),
            ).fetchall()
            assert session == [(0, 0)]
        released = connection.execute(
            """SELECT pid, state, xact_start FROM pg_stat_activity
               WHERE pid = ANY(%s)""",
            (blocked_pids,),
        ).fetchall()
        assert {pid for pid, _, _ in released} == set(blocked_pids)
        assert all(
            state == "idle" and transaction_start is None
            for _, state, transaction_start in released
        )
        connection.execute(
            "UPDATE public.staff_accounts SET security_revision=security_revision+1 WHERE id=%s",
            (owner.staff,),
        )
    _denied(_request("/api/session", cookie=first_cookie), 401, "UNAUTHENTICATED")
    assert _request("/api/session", cookie=second_cookie)[0] == 200


def test_inflight_old_password_login_cannot_issue_stale_cookie(owner):
    with ThreadPoolExecutor(max_workers=1) as pool:
        with _database() as connection:
            connection.execute('LOCK TABLE public."session" IN SHARE MODE')
            attempt = pool.submit(
                _request,
                "/api/auth/login",
                method="POST",
                payload={"email": owner.email, "password": owner.password},
                headers=_mutation_headers(),
            )
            deadline = monotonic() + 3
            while monotonic() < deadline:
                waiting = connection.execute("""
                    SELECT EXISTS (
                      SELECT 1 FROM pg_locks
                       WHERE pid <> pg_backend_pid() AND NOT granted
                         AND relation = 'public."session"'::regclass
                         AND mode = 'RowExclusiveLock'
                    )
                """).fetchone()[0]
                if waiting:
                    break
                if attempt.done():
                    pytest.fail(
                        f"Sign-in finished before session INSERT lock: {attempt.result()}"
                    )
                sleep(0.025)
            else:
                pytest.fail("No in-flight session insertion observed")
            connection.execute(
                "UPDATE public.staff_accounts SET security_revision=security_revision+1 WHERE id=%s",
                (owner.staff,),
            )
        status, headers, body = attempt.result(timeout=6)
    assert status == 401, body
    assert not any(
        "session_token=" in value for value in headers.get_all("Set-Cookie") or []
    )
    with _database() as connection:
        assert (
            connection.execute(
                'SELECT count(*) FROM public."session" WHERE "userId"=%s '
                'AND "securityRevision"=(SELECT security_revision FROM public.staff_accounts WHERE id=%s)',
                (owner.user, owner.staff),
            ).fetchone()[0]
            == 0
        )


def test_deleted_session_cannot_be_revived_by_parallel_activity(owner):
    cookie = _login(owner)
    with ThreadPoolExecutor(max_workers=3) as pool:
        reads = [pool.submit(_request, "/api/session", cookie=cookie) for _ in range(3)]
        with _database() as connection:
            connection.execute(
                'DELETE FROM public."session" WHERE "userId"=%s', (owner.user,)
            )
        for read in reads:
            assert read.result()[0] in (200, 401)
    _denied(_request("/api/session", cookie=cookie), 401, "UNAUTHENTICATED")
    with _database() as connection:
        assert _session_token(connection, owner.user) is None


def test_wrong_password_throttle_blocks_subsequent_correct_login(owner):
    for _ in range(_POLICY["login_max_attempts"]):
        response = _request(
            "/api/auth/login",
            method="POST",
            payload={"email": owner.email, "password": "wrong-password"},
            headers=_mutation_headers(),
        )
        assert response[0] in (401, 429), response[2]
    _denied(
        _request(
            "/api/auth/login",
            method="POST",
            payload={"email": owner.email, "password": owner.password},
            headers=_mutation_headers(),
        ),
        429,
        "RATE_LIMITED",
    )


def test_browser_cannot_reach_an_unstamped_web_listener(disposable_project):
    with pytest.raises(URLError):
        urlopen("http://web:3001/api/auth/login", timeout=2)


def test_locked_native_session_storage_fails_closed(owner):
    cookie = _login(owner)
    with _database() as connection:
        connection.execute('LOCK TABLE public."session" IN ACCESS EXCLUSIVE MODE')
        _denied(_request("/api/session", cookie=cookie), 503, "UNAVAILABLE")
    assert _request("/api/session", cookie=cookie)[0] == 200


def test_logout_requires_origin_and_csrf(owner):
    cookie = _login(owner)
    _denied(
        _request("/api/auth/logout", method="POST", cookie=cookie), 403, "FORBIDDEN"
    )
    assert _request("/api/session", cookie=cookie)[0] == 200
