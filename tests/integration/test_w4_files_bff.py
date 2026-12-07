"""T022 actual invited browser sessions, signed API phases, scanner and private volume."""

import base64
import json
import os
import secrets
import socket
from contextlib import ExitStack, contextmanager
from dataclasses import replace
from datetime import UTC, datetime
from hashlib import sha256
from hmac import new
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Event, Lock, Thread
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen
from uuid import UUID, uuid4

import pytest
from carepulse.config import _load_policy, file_policy_digest
from carepulse.files.candidates import pack_candidate, unpack_candidate
from carepulse.files.crypto import decrypt_object, open_stage, parse_keyring
from carepulse.identity.signing import (
    PROTOCOL_VERSION,
    CanonicalEnvelope,
    canonical_payload,
    canonical_query,
)
from psycopg.rows import dict_row
from runtime_identity_fixture import db_proof_headers
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from test_patients import PATIENT, browser_request
from test_patients import invited_patients as invited_patients  # noqa: PLC0414
from test_sessions import (
    _WEB,
    EXPECTED_SESSION,
    _database,
    _login,
    _mutation_headers,
    discover_session_marker,
    record_continuity_canaries,
)
from test_staff import _changes, _staff_command
from test_w3_visit_bff import _admitted_visit

CHUNK = 1_048_576
MAX_FILE = 2 * CHUNK
ROOT = Path("/srv/private-files")
EICAR = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"


def _digest(body):
    return sha256(body).hexdigest()


def _http(url, method, headers, body=None, *, discard=False):
    try:
        response = urlopen(
            Request(url, data=body, method=method, headers=headers), timeout=90
        )
    except HTTPError as denied:
        response = denied
    with response:
        return (
            response.status,
            response.headers,
            b"" if discard else response.read(MAX_FILE + 8192),
        )


def _headers_only(url, headers, body_length):
    """Require a response while a nonempty declared body is still withheld."""
    target = urlsplit(url)
    conn = HTTPConnection(target.hostname, target.port, timeout=15)
    try:
        conn.putrequest("POST", target.path + "?" + target.query)
        for name, value in {
            **headers,
            "Content-Length": str(body_length),
            "Connection": "close",
        }.items():
            conn.putheader(name, value)
        conn.endheaders()
        with conn.getresponse() as response:
            return response.status, response.headers, response.read(8192)
    finally:
        conn.close()


def _public(cookie, path, *, method="GET", body=None, headers=None):
    return _http(
        _WEB + path,
        method,
        {**_mutation_headers(), "Cookie": cookie, **(headers or {})},
        body,
    )


def _projection(response, status):
    actual, _, raw = response
    assert actual == status
    reply = json.loads(raw)
    assert set(reply) == {"data", "revision"}
    assert reply["data"]["revision"] == reply["revision"]
    return reply["data"]


def _denied(response, status):
    actual, _, raw = response
    assert actual == status
    reply = json.loads(raw)
    assert set(reply) == {"error"}
    codes = {
        401: {"UNAUTHENTICATED"},
        403: {"FORBIDDEN"},
        404: {"NOT_FOUND"},
        409: {"CONFLICT", "STALE_REVISION", "IDEMPOTENCY_CONFLICT"},
        422: {"INVALID_INPUT"},
        503: {"UNAVAILABLE"},
    }
    assert reply["error"]["code"] in codes[status]


def _patient(cookie, *, marker=None):
    status, reply = browser_request(
        cookie, method="POST", body=PATIENT, key=str(uuid4()), marker=marker
    )
    assert status == 201
    return reply["data"]["id"]


def _init_command(patient, length, **overrides):
    return {
        "patient_id": str(patient),
        "class": "preliminary-report",
        "filename": "synthetic.txt",
        "declared_mime": "text/plain",
        "size_bytes": length,
        **overrides,
    }


def _json_public(cookie, path, command, key=None):
    return _public(
        cookie,
        path,
        method="POST",
        body=json.dumps(command, separators=(",", ":")).encode(),
        headers={
            "Content-Type": "application/json",
            "Idempotency-Key": key or str(uuid4()),
        },
    )


def _init(cookie, patient, length, **overrides):
    result = _projection(
        _json_public(
            cookie,
            "/api/attachments/initiate",
            _init_command(patient, length, **overrides),
        ),
        201,
    )
    assert set(result) == {
        "attachment_id",
        "state",
        "generation",
        "revision",
        "upload_route",
    }
    target = result["attachment_id"]
    (row,) = _rows("attachments", target)
    assert result["upload_route"] == f"/api/attachments/{target}/upload"
    assert (
        (result["state"], result["generation"], result["revision"])
        == (row["state"], row["generation"], row["revision"])
        == ("INITIATED", 1, 0)
    )
    assert row["reserved_bytes"] == length and row["committed_offset"] == 0
    return result


def _upload(
    cookie, attachment, body, *, mime="text/plain", revision=None, headers=None
):
    path = f"/api/attachments/{attachment['attachment_id']}/upload"
    query = urlencode(
        {
            "generation": attachment["generation"],
            "expected_revision": attachment["revision"]
            if revision is None
            else revision,
        }
    )
    return _public(
        cookie,
        f"{path}?{query}",
        method="POST",
        body=body,
        headers={"Content-Type": mime, **(headers or {})},
    )


def _finalize(cookie, attachment, key=None):
    return _json_public(
        cookie,
        f"/api/attachments/{attachment['attachment_id']}/finalize",
        {
            "generation": attachment["generation"],
            "expected_revision": attachment["revision"],
        },
        key,
    )


def _effects(tenant):
    with _database() as connection:
        return {
            table: connection.execute(
                f"SELECT to_jsonb(r) FROM public.{table} r WHERE organization_id=%s {condition} ORDER BY to_jsonb(r)::text",
                (tenant,),
            ).fetchall()
            for table, condition in (
                ("attachments", ""),
                ("staging_attempts", ""),
                ("upload_chunks", ""),
                ("private_objects", ""),
                ("download_grants", ""),
                ("idempotency_receipts", "AND operation LIKE 'attachments.%%'"),
                (
                    "sensitive_audit",
                    "AND action IN ('ATTACHMENT_INITIATED','ATTACHMENT_FINALIZED','DOWNLOAD_GRANT_REDEEMED')",
                ),
            )
        }


def _rows(table, attachment_id):
    column = "id" if table == "attachments" else "attachment_id"
    with _database() as connection, connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute(
            f"SELECT * FROM public.{table} WHERE {column}=%s", (attachment_id,)
        )
        return cursor.fetchall()


def _live_owner(sessions):
    with _database() as connection:
        return connection.execute(
            """SELECT s.id,u.id,s.role,s.security_revision
               FROM public.staff_accounts s JOIN public."session" u ON u."userId"=s.auth_user_id
               WHERE s.organization_id=%s AND s.role='DOCTOR_OWNER'
               AND u."expiresAt">clock_timestamp() ORDER BY u."createdAt" DESC LIMIT 1""",
            (sessions.clinic,),
        ).fetchone()


def _private(
    sessions,
    path,
    purpose,
    *,
    body=b"",
    query=None,
    key="",
    method="POST",
    mime="application/json",
    signed_body=None,
    signed_path=None,
    policy_selector=True,
    timestamp=None,
    reuse=False,
    discard=False,
    withhold_body=False,
):
    staff, session, role, revision = _live_owner(sessions)
    selectors = dict(query or {})
    if policy_selector:
        selectors.setdefault("policy_digest", file_policy_digest(_load_policy()))
    encoded_query = canonical_query(urlencode(selectors))
    identity = CanonicalEnvelope(
        PROTOCOL_VERSION,
        os.environ["CP_SIGNING_KEY_ID"],
        "web",
        method,
        signed_path or path,
        encoded_query,
        _digest(body if signed_body is None else signed_body),
        str(sessions.clinic),
        str(staff),
        session,
        role,
        str(revision),
        str(
            int(datetime.now(UTC).timestamp() * 1000)
            if timestamp is None
            else timestamp
        ),
        f"synthetic_{uuid4().hex}",
        purpose,
        key,
    )
    headers = {
        "x-carepulse-" + name.replace("_", "-"): str(getattr(identity, name))
        for name in (
            "protocol_version",
            "key_id",
            "service",
            "organization_id",
            "staff_id",
            "session_id",
            "role",
            "security_revision",
            "timestamp",
            "nonce",
            "purpose",
            "idempotency_key",
        )
    }
    secret = Path("/run/secrets/service_key").read_text().strip()
    headers.update(
        {
            "x-carepulse-service-key": secret,
            "x-carepulse-signature": new(
                secret.encode(), canonical_payload(identity), sha256
            ).hexdigest(),
            "Content-Type": mime,
        }
    )
    headers.update(
        {name.decode(): value.decode() for name, value in db_proof_headers(identity)}
    )
    if withhold_body:
        assert method == "POST" and body and not reuse and not discard
        return _headers_only(
            "http://api:8000" + path + "?" + encoded_query, headers, len(body)
        )
    response = _http(
        "http://api:8000" + path + "?" + encoded_query,
        method,
        headers,
        body if method == "POST" else None,
        discard=discard,
    )
    if reuse:
        _denied(
            _http(
                "http://api:8000" + path + "?" + encoded_query,
                method,
                headers,
                body if method == "POST" else None,
            ),
            401,
        )
    return response


def _stage(sessions, attachment, chunk, whole, offset=0, revision=0, **options):
    query = {
        "generation": attachment["generation"],
        "offset": offset,
        "total_length": len(whole),
        "whole_digest": _digest(whole),
        "expected_revision": revision,
    }
    return _private(
        sessions,
        f"/v1/attachments/{attachment['attachment_id']}/upload",
        "ATTACHMENT_UPLOAD",
        body=chunk,
        query=query,
        key=f"upload:{attachment['generation']}:{offset}",
        mime="application/octet-stream",
        **options,
    )


def _publish(sessions, attachment, staged, *, discard=False, **overrides):
    command = {
        name: staged[name]
        for name in (
            "generation",
            "offset",
            "chunk_length",
            "chunk_digest",
            "total_length",
            "whole_digest",
            "attempt_id",
        )
    }
    command["expected_revision"] = staged["revision"]
    command.update(overrides)
    return _private(
        sessions,
        f"/v1/attachments/{attachment['attachment_id']}/upload/publish",
        "ATTACHMENT_UPLOAD_PUBLISH",
        body=json.dumps(command, separators=(",", ":")).encode(),
        key=f"upload:{command['generation']}:{command['offset']}",
        discard=discard,
    )


def _chunk_status(sessions, attachment, chunk, whole, offset):
    query = {
        "generation": attachment["generation"],
        "offset": offset,
        "chunk_length": len(chunk),
        "chunk_digest": _digest(chunk),
        "total_length": len(whole),
        "whole_digest": _digest(whole),
    }
    return _projection(
        _private(
            sessions,
            f"/v1/attachments/{attachment['attachment_id']}/upload/status",
            "ATTACHMENT_UPLOAD_STATUS",
            method="GET",
            query=query,
            key=f"upload:{attachment['generation']}:{offset}",
        ),
        200,
    )


def _keyring():
    return parse_keyring(Path("/run/secrets/file_encryption_key").read_text().strip())


def _private_bytes(locator):
    path = ROOT / str(locator)
    assert path.is_file() and not path.is_symlink()
    assert path.stat().st_mode & 0o077 == 0
    return path.read_bytes()


def _assert_staged(attachment_id, whole):
    chunks = sorted(
        _rows("upload_chunks", attachment_id), key=lambda row: row["chunk_offset"]
    )
    assert [row["chunk_offset"] for row in chunks] == list(range(0, len(whole), CHUNK))
    attempts = {
        row["attempt_id"]: row for row in _rows("staging_attempts", attachment_id)
    }
    for row in chunks:
        attempt = attempts[row["attempt_id"]]
        offset = row["chunk_offset"]
        part = whole[offset : offset + CHUNK]
        assert row["chunk_digest"] == _digest(part)
        assert row["chunk_length"] == len(part)
        assert row["whole_digest"] == _digest(whole)
        assert attempt["state"] == "COMMITTED"
        assert attempt["relative_locator"] == str(row["attempt_id"])
        expected = whole if offset + len(part) == len(whole) else part
        blob = _private_bytes(attempt["relative_locator"])
        assert blob != expected and expected not in blob
        assert (
            open_stage(_keyring(), row["attempt_id"], blob, len(expected)) == expected
        )
    (attachment,) = _rows("attachments", attachment_id)
    assert attachment["state"] == "STAGED"
    assert attachment["committed_offset"] == len(whole)
    assert attachment["assembly_digest"] == _digest(whole)
    assert not _rows("private_objects", attachment_id)


def _assert_clean(attachment_id, whole):
    (attachment,) = _rows("attachments", attachment_id)
    (obj,) = _rows("private_objects", attachment_id)
    assert attachment["state"] == "CLEAN" and attachment["scan_outcome"] == "CLEAN"
    assert attachment["private_object_id"] == obj["id"] and obj["state"] == "COMMITTED"
    assert obj["source_digest"] == attachment["scan_source_digest"] == _digest(whole)
    blob = _private_bytes(obj["relative_locator"])
    assert whole not in blob
    scan, encrypted, identity = unpack_candidate(_keyring(), obj["id"], blob, MAX_FILE)
    assert scan.outcome == "CLEAN" and scan.engine == "ClamAV" and scan.engine_version
    assert scan.source_digest == _digest(whole)
    assert (
        identity.owner_id == UUID(attachment_id)
        and identity.organization_id == attachment["organization_id"]
    )
    assert encrypted.ciphertext_digest == obj["ciphertext_digest"]
    assert encrypted.ciphertext_length == obj["ciphertext_length"] == len(whole)
    assert encrypted.nonce == bytes(
        obj["nonce"]
    ) and encrypted.authentication_tag == bytes(obj["authentication_tag"])
    assert decrypt_object(_keyring(), identity, encrypted) == whole


def _grant(cookie, attachment_id):
    return _projection(
        _json_public(cookie, f"/api/attachments/{attachment_id}/download-grants", {}),
        201,
    )["bearer"]


def _download(cookie, attachment_id, bearer, **headers):
    return _public(
        cookie,
        f"/api/attachments/{attachment_id}/download",
        headers={"X-Download-Grant": bearer, **headers},
    )


def test_public_maximum_two_identical_chunks_encrypt_scan_and_one_use_download(
    invited_patients,
):
    sessions = invited_patients
    patient = _patient(sessions.owner)
    line = b"Synthetic confidential attachment\n"
    chunk = (line * (CHUNK // len(line) + 1))[:CHUNK]
    whole = chunk * 2
    attachment = _init(sessions.owner, patient, len(whole))
    target = attachment["attachment_id"]
    before = _effects(sessions.clinic)
    _denied(_upload(sessions.owner, attachment, iter((whole, b"x"))), 422)
    assert _effects(sessions.clinic) == before
    staged = _projection(_upload(sessions.owner, attachment, whole), 200)
    assert staged["accepted_length"] == MAX_FILE and staged["state"] == "STAGED"
    _assert_staged(target, whole)
    with _database(bootstrap=True) as connection:
        stages = connection.execute(
            """SELECT idempotency_key,body_sha256,session_id
               FROM f01_private.requests WHERE organization_id=%s
               AND path=%s AND purpose='ATTACHMENT_UPLOAD' ORDER BY id""",
            (sessions.clinic, f"/v1/attachments/{target}/upload"),
        ).fetchall()
        publications = connection.execute(
            """SELECT idempotency_key,session_id
               FROM f01_private.requests WHERE organization_id=%s
               AND path=%s AND purpose='ATTACHMENT_UPLOAD_PUBLISH' ORDER BY id""",
            (sessions.clinic, f"/v1/attachments/{target}/upload/publish"),
        ).fetchall()
    _, session, _, _ = _live_owner(sessions)
    assert stages == [
        (f"upload:1:{offset}", _digest(chunk), session) for offset in (0, CHUNK)
    ]
    assert publications == [(f"upload:1:{offset}", session) for offset in (0, CHUNK)]
    key = str(uuid4())
    clean = _projection(_finalize(sessions.owner, staged, key), 200)
    assert clean["state"] == "CLEAN"
    _assert_clean(target, whole)
    before = _effects(sessions.clinic)
    _denied(_http(f"http://api:8000/v1/attachments/{target}", "GET", {}), 401)
    _denied(_public(sessions.owner, f"/api/attachments/{target}/object"), 403)
    assert _projection(_finalize(sessions.owner, staged, key), 200) == clean
    assert _effects(sessions.clinic) == before

    bearer = _grant(sessions.receptionist, target)
    before = _effects(sessions.clinic)
    _denied(_download(sessions.owner, target, bearer), 404)
    _denied(_download(sessions.receptionist, target, bearer, Range="bytes=0-1"), 422)
    assert _effects(sessions.clinic) == before
    status, headers, payload = _download(sessions.receptionist, target, bearer)
    assert status == 200 and payload == whole
    assert (
        headers["Cache-Control"] == "no-store"
        and headers["X-Content-Type-Options"] == "nosniff"
    )
    assert headers["Content-Disposition"].startswith("attachment;")
    assert headers["Content-Type"].startswith("text/plain")
    (grant,) = _rows("download_grants", target)
    assert grant["state"] == "CONSUMED" and grant["redemption_audit_id"] is not None
    assert grant["bearer_digest"] == _digest(bearer.encode("ascii"))
    before = _effects(sessions.clinic)
    _denied(_download(sessions.receptionist, target, bearer), 404)
    assert _effects(sessions.clinic) == before
    # A client disconnect after response headers cannot undo consumption.
    bearer = _grant(sessions.receptionist, target)
    with urlopen(
        Request(
            _WEB + f"/api/attachments/{target}/download",
            headers={"Cookie": sessions.receptionist, "X-Download-Grant": bearer},
        ),
        timeout=90,
    ) as response:
        assert response.status == 200
    grants = _rows("download_grants", target)
    assert len(grants) == 2 and all(row["state"] == "CONSUMED" for row in grants)
    before = _effects(sessions.clinic)
    _denied(_download(sessions.receptionist, target, bearer), 404)
    assert _effects(sessions.clinic) == before


def test_private_prefix_replay_mismatch_and_public_resubmission(invited_patients):
    sessions = invited_patients
    patient = _patient(sessions.owner)
    first, last = b"a" * CHUNK, b"b" * 17
    whole = first + last
    attachment = _init(sessions.owner, patient, len(whole))
    target = attachment["attachment_id"]
    before = _effects(sessions.clinic)
    _denied(_stage(sessions, attachment, first + b"x", whole), 422)
    _denied(_stage(sessions, attachment, last, whole, CHUNK), 409)
    _denied(_stage(sessions, attachment, first[:-1], whole), 422)
    _denied(_stage(sessions, attachment, first, whole, 1), 422)
    _denied(
        _private(
            sessions,
            f"/v1/attachments/{target}/upload",
            "ATTACHMENT_FINALIZE_PREPARE",
            body=first,
            query={
                "generation": 1,
                "offset": 0,
                "total_length": len(whole),
                "whole_digest": _digest(whole),
                "expected_revision": 0,
            },
            key="upload:1:0",
            mime="application/octet-stream",
        ),
        403,
    )
    assert _effects(sessions.clinic) == before
    staged = _projection(_stage(sessions, attachment, first, whole), 200)
    assert staged["phase"] == "STAGED"
    before = _effects(sessions.clinic)
    _denied(_publish(sessions, attachment, staged, attempt_id=str(uuid4())), 409)
    _denied(_publish(sessions, attachment, staged, chunk_digest=_digest(b"wrong")), 409)
    assert _effects(sessions.clinic) == before
    ack = _projection(_publish(sessions, attachment, staged), 200)
    assert ack["committed_offset"] == CHUNK and ack["state"] == "UPLOADING"
    before = _effects(sessions.clinic)
    assert _projection(_publish(sessions, attachment, staged), 200) == ack
    assert _projection(_stage(sessions, attachment, first, whole), 200) == {
        **ack,
        "phase": "COMMITTED",
    }
    _denied(_stage(sessions, attachment, b"z" * CHUNK, whole), 409)
    # A stale revision must be rejected before the declared upload body is read.
    stale_query = urlencode(
        {
            "generation": attachment["generation"],
            "expected_revision": attachment["revision"],
        }
    )
    _denied(
        _headers_only(
            f"{_WEB}/api/attachments/{target}/upload?{stale_query}",
            {
                **_mutation_headers(),
                "Cookie": sessions.owner,
                "Content-Type": "text/plain",
            },
            len(whole),
        ),
        409,
    )
    _denied(
        _upload(
            sessions.owner,
            attachment,
            first + b"c" * len(last),
            revision=ack["revision"],
        ),
        409,
    )
    assert _effects(sessions.clinic) == before
    _denied(
        _stage(sessions, attachment, b"c" * len(last), whole, CHUNK, ack["revision"]),
        409,
    )
    after = _effects(sessions.clinic)
    # A rejected assembly may retain one RESERVED attempt, never a published
    # chunk, revision advance, charge, object, grant or success evidence.
    assert {k: v for k, v in after.items() if k != "staging_attempts"} == {
        k: v for k, v in before.items() if k != "staging_attempts"
    }
    new_attempts = [
        entry[0]
        for entry in after["staging_attempts"]
        if entry not in before["staging_attempts"]
    ]
    assert len(new_attempts) == 1
    failed = new_attempts[0]
    assert failed["state"] == "RESERVED" and failed["chunk_offset"] == CHUNK
    assert failed["committed_offset"] is None and failed["assembly_digest"] is None
    assert not (ROOT / failed["relative_locator"]).exists()
    (published,) = _rows("upload_chunks", target)
    assert published["committed_offset"] == CHUNK
    (row,) = _rows("attachments", target)
    assert row["state"] == "UPLOADING" and row["committed_offset"] == CHUNK
    assert row["revision"] == ack["revision"] and row["assembly_digest"] is None
    assert not _rows("private_objects", target)
    # Assembly mismatch reserves a failed candidate; a separate intact interrupted
    # generation proves complete-file resubmission without re-appending its prefix.
    resumed = _init(sessions.owner, patient, len(whole))
    assert _stage(sessions, resumed, first, whole, discard=True)[0] == 200
    pending = _chunk_status(sessions, resumed, first, whole, 0)
    assert pending["phase"] == "STAGED" and pending["committed_offset"] == 0
    prefix = {
        **pending,
        "offset": 0,
        "chunk_length": CHUNK,
        "chunk_digest": _digest(first),
        "total_length": len(whole),
        "whole_digest": _digest(whole),
    }
    assert _publish(sessions, resumed, prefix, discard=True)[0] == 200
    committed = _chunk_status(sessions, resumed, first, whole, 0)
    assert committed["phase"] == "COMMITTED"
    assert committed["attempt_id"] == prefix["attempt_id"]
    finished = _projection(
        _upload(
            sessions.owner, resumed, iter((first, last)), revision=committed["revision"]
        ),
        200,
    )
    assert finished["state"] == "STAGED"
    _assert_staged(resumed["attachment_id"], whole)
    with _database(bootstrap=True) as connection:
        checks = connection.execute(
            """SELECT b21_command FROM f01_private.requests WHERE organization_id=%s
               AND path=%s AND purpose='ATTACHMENT_UPLOAD_STATUS' ORDER BY id""",
            (
                sessions.clinic,
                f"/v1/attachments/{resumed['attachment_id']}/upload/status",
            ),
        ).fetchall()
    assert len(checks) >= 5
    exact = [command for (command,) in checks if command.get("offset") == "0"]
    assert len(exact) >= 3
    assert all(
        command["whole_digest"] == _digest(whole)
        and command["chunk_digest"] == _digest(first)
        and int(command["total_length"]) == len(whole)
        for command in exact
    )


def test_malware_spoof_and_class_read_separation(invited_patients):
    sessions = invited_patients
    visit = _admitted_visit(sessions)
    target_visit = visit["visit_id"]
    with _database() as connection:
        (patient,) = connection.execute(
            "SELECT patient_id FROM public.visits WHERE id=%s AND organization_id=%s",
            (target_visit, sessions.clinic),
        ).fetchone()
    before = _effects(sessions.clinic)
    for override in (
        {"filename": "../synthetic.txt"},
        {"class": "synthetic-unmapped"},
        {"size_bytes": MAX_FILE + 1},
    ):
        _denied(
            _json_public(
                sessions.owner,
                "/api/attachments/initiate",
                _init_command(patient, 5, **override),
            ),
            422,
        )
    assert _effects(sessions.clinic) == before
    _denied(
        _json_public(
            sessions.owner,
            "/api/attachments/initiate",
            _init_command(patient, 5, **{"class": "clinical-report"}),
        ),
        403,
    )
    assert _effects(sessions.clinic) == before

    for content, filename, mime in (
        (EICAR, "synthetic.txt", "text/plain"),
        (b"not a pdf", "synthetic.pdf", "application/pdf"),
    ):
        attachment = _init(
            sessions.owner, patient, len(content), filename=filename, declared_mime=mime
        )
        staged = _projection(
            _upload(sessions.owner, attachment, content, mime=mime), 200
        )
        _denied(_finalize(sessions.owner, staged), 422)
        (row,) = _rows("attachments", attachment["attachment_id"])
        assert (
            row["state"] in ("QUARANTINED", "REJECTED")
            and row["private_object_id"] is None
        )
        assert not _rows("private_objects", attachment["attachment_id"])
        assert row["failure_category"] == (
            "MALWARE" if content == EICAR else "INVALID_CONTENT"
        )
        assert not any(
            r[0]["action"] == "ATTACHMENT_FINALIZED"
            for r in _effects(sessions.clinic)["sensitive_audit"]
        )

    body = b"synthetic visit-bound prescription"
    attachment = _init(
        sessions.receptionist,
        patient,
        len(body),
        **{"class": "handwritten-prescription", "visit_id": target_visit},
    )
    target = attachment["attachment_id"]
    staged = _projection(_upload(sessions.receptionist, attachment, body), 200)
    clean = _projection(_finalize(sessions.receptionist, staged), 200)
    assert clean["state"] == "CLEAN"
    _assert_clean(target, body)
    _projection(_public(sessions.receptionist, f"/api/attachments/{target}"), 200)
    before = _effects(sessions.clinic)
    _denied(
        _json_public(
            sessions.receptionist, f"/api/attachments/{target}/download-grants", {}
        ),
        403,
    )
    _denied(_public(sessions.other, f"/api/attachments/{target}"), 404)
    assert _effects(sessions.clinic) == before
    bearer = _grant(sessions.owner, target)
    assert _download(sessions.owner, target, bearer)[2] == body


def test_signed_target_body_phase_replay_and_policy_selectors(invited_patients):
    sessions = invited_patients
    body = b"synthetic signed binary"
    patient = _patient(sessions.owner)
    other_patient = _patient(sessions.owner)
    key = str(uuid4())
    _projection(
        _json_public(
            sessions.owner,
            "/api/attachments/initiate",
            _init_command(patient, len(body)),
            key,
        ),
        201,
    )
    before = _effects(sessions.clinic)
    _denied(
        _json_public(
            sessions.owner,
            "/api/attachments/initiate",
            _init_command(other_patient, len(body)),
            key,
        ),
        409,
    )
    assert _effects(sessions.clinic) == before
    attachment = _init(sessions.owner, patient, len(body))
    target = attachment["attachment_id"]
    path = f"/v1/attachments/{target}/upload"
    query = {
        "generation": 1,
        "offset": 0,
        "total_length": len(body),
        "whole_digest": _digest(body),
        "expected_revision": 0,
    }
    before = _effects(sessions.clinic)
    _denied(
        _private(
            sessions,
            path,
            "ATTACHMENT_UPLOAD",
            body=body,
            query=query,
            key="upload:1:0",
            mime="text/plain",
        ),
        422,
    )
    assert _effects(sessions.clinic) == before
    for options, status in (
        ({"signed_body": b"other"}, 401),
        ({"signed_path": f"/v1/attachments/{uuid4()}/upload"}, 401),
        ({"timestamp": int(datetime.now(UTC).timestamp() * 1000) - 180_000}, 401),
        ({"policy_selector": False}, 503),
        ({"query": {**query, "policy_digest": "0" * 64}}, 503),
    ):
        kwargs = {"query": query, **options}
        _denied(
            _private(
                sessions,
                path,
                "ATTACHMENT_UPLOAD",
                body=body,
                key="upload:1:0",
                mime="application/octet-stream",
                **kwargs,
            ),
            status,
        )
        assert _effects(sessions.clinic) == before
    _denied(
        _private(
            sessions,
            path,
            "ATTACHMENT_FINALIZE_PREPARE",
            body=body,
            query=query,
            key="upload:1:0",
            mime="application/octet-stream",
        ),
        403,
    )
    _denied(
        _private(
            sessions,
            f"/v1/attachments/{uuid4()}/upload",
            "ATTACHMENT_UPLOAD",
            body=body,
            query=query,
            key="upload:1:0",
            mime="application/octet-stream",
        ),
        404,
    )
    assert _effects(sessions.clinic) == before
    _denied(
        _json_public(sessions.owner, f"/api/attachments/{target}/download-grants", {}),
        403,
    )
    staged = _projection(_stage(sessions, attachment, body, body, reuse=True), 200)
    second = _init(sessions.owner, patient, len(body))
    before = _effects(sessions.clinic)
    _denied(_publish(sessions, second, staged), 409)
    assert _effects(sessions.clinic) == before
    _projection(_publish(sessions, attachment, staged), 200)
    _assert_staged(target, body)


def _invite_manager(sessions):
    email, password = f"{uuid4()}@example.invalid", f"Synthetic-T022-{uuid4()}!"
    status, created = _staff_command(
        "/api/staff/receptionists",
        sessions.owner,
        {"email": email, "name": "Synthetic Manager", "reason": "T022"},
        key=str(uuid4()),
    )
    assert status == 201
    staff = created["data"]["id"]
    invitation, proof = uuid4(), secrets.token_urlsafe(32)
    with _database() as connection:
        (owner,) = connection.execute(
            "SELECT id FROM public.staff_accounts WHERE organization_id=%s AND role='DOCTOR_OWNER'",
            (sessions.clinic,),
        ).fetchone()
        connection.execute(
            """INSERT INTO public.invitations
               (id,organization_id,staff_id,purpose,target_email,proof_digest,issued_by_staff_id,expires_at)
               VALUES (%s,%s,%s,'RECEPTIONIST',%s,%s,%s,now()+interval '20 minutes')""",
            (invitation, sessions.clinic, staff, email, _digest(proof.encode()), owner),
        )
    status, accepted = browser_request(
        None,
        "/api/auth/invite-accept",
        method="POST",
        body={
            "organization_id": str(sessions.clinic),
            "invitation_id": str(invitation),
            "proof": proof,
            "name": "Synthetic Manager",
            "password": password,
        },
    )
    assert status == 200 and accepted["data"]["verified"]
    with _database() as connection:
        revision, security_revision = connection.execute(
            "SELECT revision,security_revision FROM public.staff_accounts WHERE id=%s",
            (staff,),
        ).fetchone()
    status, granted = _staff_command(
        f"/api/staff/receptionists/{staff}/permissions",
        sessions.owner,
        {
            **_changes({"revision": revision, "security_revision": security_revision}),
            "operational_manager": True,
        },
        method="PATCH",
    )
    assert status == 200 and granted["data"]["operational_manager"] is True
    with _database() as connection:
        connection.execute(
            "DELETE FROM public.auth_login_attempts WHERE dimension='source'"
        )
    return _login(SimpleNamespace(email=email, password=password))


def test_manager_and_receptionist_clinical_upload_not_original_authority(
    invited_patients,
    role_engine,
):
    sessions = invited_patients
    manager = _invite_manager(sessions)
    visit = _admitted_visit(sessions)["visit_id"]
    with _database() as connection:
        (patient,) = connection.execute(
            "SELECT patient_id FROM public.visits WHERE id=%s", (visit,)
        ).fetchone()
    other_patient = _patient(sessions.owner)
    clinical_originals = []
    for cookie in (sessions.receptionist, manager):
        before = _effects(sessions.clinic)
        _denied(
            _json_public(
                cookie,
                "/api/attachments/initiate",
                _init_command(
                    other_patient, 5, **{"class": "clinical-report", "visit_id": visit}
                ),
            ),
            404,
        )
        assert _effects(sessions.clinic) == before
        for category in ("clinical-report", "handwritten-prescription"):
            body = b"synthetic approved visit file"
            fields = {"class": category, "visit_id": visit}
            if cookie == manager and category == "clinical-report":
                # Valid one-pixel PNG provides an independently revocable extension.
                body = base64.b64decode(
                    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a9ZkAAAAASUVORK5CYII="
                )
                fields.update(filename="synthetic.png", declared_mime="image/png")
            attachment = _init(cookie, patient, len(body), **fields)
            target = attachment["attachment_id"]
            staged = _projection(
                _upload(
                    cookie,
                    attachment,
                    body,
                    mime=fields.get("declared_mime", "text/plain"),
                ),
                200,
            )
            _projection(_finalize(cookie, staged), 200)
            _assert_clean(target, body)
            _projection(_public(cookie, f"/api/attachments/{target}"), 200)
            before = _effects(sessions.clinic)
            _denied(
                _json_public(cookie, f"/api/attachments/{target}/download-grants", {}),
                403,
            )
            assert _effects(sessions.clinic) == before
            bearer = _grant(sessions.owner, target)
            assert _download(sessions.owner, target, bearer)[2] == body
            clinical_originals.append(
                (target, body, fields.get("filename") == "synthetic.png")
            )
    body = b"synthetic preliminary report"
    attachment = _init(manager, other_patient, len(body))
    staged = _projection(_upload(manager, attachment, body), 200)
    _projection(_finalize(manager, staged), 200)
    for cookie in (sessions.receptionist, manager):
        bearer = _grant(cookie, attachment["attachment_id"])
        assert _download(cookie, attachment["attachment_id"], bearer)[2] == body
    preliminary = attachment["attachment_id"]

    before = _effects(sessions.clinic)
    operator = role_engine("carepulse_operator")
    try:
        with operator.connect() as connection:
            assert connection.execute(
                text("SELECT current_user, session_user")
            ).one() == ("carepulse_operator", "carepulse_operator")
        for table in (
            "attachments",
            "upload_chunks",
            "staging_attempts",
            "private_objects",
            "download_grants",
        ):
            column = "id" if table == "attachments" else "attachment_id"
            with operator.connect() as connection, pytest.raises(DBAPIError) as denied:
                connection.execute(
                    text(f"SELECT 1 FROM public.{table} WHERE {column}=:target"),
                    {"target": clinical_originals[0][0]},
                )
            assert denied.value.orig.sqlstate == "42501"
    finally:
        operator.dispose()
    assert _effects(sessions.clinic) == before

    control = Path("/tmp/b21-policy-control")
    web_policy, api_policy = control / "web.json", control / "api.json"
    original = web_policy.read_bytes()
    assert api_policy.read_bytes() == original
    restricted = json.loads(original)
    assert restricted["profile"] == "synthetic"
    policy = restricted["file_policy"]
    assert {"clinical-report", "handwritten-prescription", "preliminary-report"} <= set(
        policy["allowed_classes"]
    )
    assert (
        ".png" in policy["allowed_extensions"]
        and "image/png" in policy["allowed_mime_types"]
    )
    policy["allowed_classes"] = [
        category
        for category in reversed(policy["allowed_classes"])
        if category != "preliminary-report"
    ]
    policy["allowed_extensions"] = [
        extension
        for extension in reversed(policy["allowed_extensions"])
        if extension != ".png"
    ]
    # Preserve PNG MIME independently, so its denial proves extension restriction.
    policy["allowed_mime_types"].reverse()
    replacement = json.dumps(restricted).encode()
    grants = {
        target: _grant(sessions.owner, target) for target, _, _ in clinical_originals
    }
    preliminary_grants = [
        (cookie, _grant(cookie, preliminary))
        for cookie in (sessions.owner, sessions.receptionist, manager)
    ]
    with (
        _temporary_policy(web_policy, replacement),
        _temporary_policy(api_policy, replacement),
    ):
        assert web_policy.read_bytes() == api_policy.read_bytes() == replacement
        for target, expected, revoked_extension in clinical_originals:
            before = _effects(sessions.clinic)
            for cookie in (sessions.receptionist, manager):
                _denied(
                    _json_public(
                        cookie, f"/api/attachments/{target}/download-grants", {}
                    ),
                    403,
                )
                _denied(_download(cookie, target, grants[target]), 403)
            assert _effects(sessions.clinic) == before
            if revoked_extension:
                _denied(
                    _json_public(
                        sessions.owner, f"/api/attachments/{target}/download-grants", {}
                    ),
                    404,
                )
                _denied(_download(sessions.owner, target, grants[target]), 404)
                assert _effects(sessions.clinic) == before
            else:
                assert _download(sessions.owner, target, grants[target])[2] == expected
                fresh = _grant(sessions.owner, target)
                assert _download(sessions.owner, target, fresh)[2] == expected
        before = _effects(sessions.clinic)
        for cookie, bearer in preliminary_grants:
            _denied(
                _json_public(
                    cookie, f"/api/attachments/{preliminary}/download-grants", {}
                ),
                404,
            )
            _denied(_download(cookie, preliminary, bearer), 404)
        assert _effects(sessions.clinic) == before
    assert all(
        path.read_bytes() == original and path.stat().st_mode & 0o777 == 0o444
        for path in (web_policy, api_policy)
    )
    # The restrictions did not consume grants or corrupt the committed objects.
    for target, expected, revoked_extension in clinical_originals:
        if revoked_extension:
            assert _download(sessions.owner, target, grants[target])[2] == expected
    for cookie, bearer in preliminary_grants:
        assert _download(cookie, preliminary, bearer)[2] == body


def test_real_private_object_storage_key_and_tag_tampering_denies_download(
    invited_patients,
):
    sessions = invited_patients
    body = b"synthetic protected original"
    attachment = _init(sessions.owner, _patient(sessions.owner), len(body))
    target = attachment["attachment_id"]
    staged = _projection(_upload(sessions.owner, attachment, body), 200)
    _projection(_finalize(sessions.owner, staged), 200)
    (obj,) = _rows("private_objects", target)
    path = ROOT / obj["relative_locator"]
    original = _private_bytes(obj["relative_locator"])
    scan, encrypted, identity = unpack_candidate(
        _keyring(), obj["id"], original, MAX_FILE
    )
    bad_tag = (
        bytes([encrypted.authentication_tag[0] ^ 1]) + encrypted.authentication_tag[1:]
    )
    variants = (
        pack_candidate(
            _keyring(), identity, scan, replace(encrypted, authentication_tag=bad_tag)
        ),
        pack_candidate(
            _keyring(),
            identity,
            scan,
            replace(encrypted, key_version="unconfigured-key"),
        ),
        original[:-1],
    )
    for invalid in variants:
        bearer = _grant(sessions.owner, target)
        before = _effects(sessions.clinic)
        try:
            path.write_bytes(invalid)
            _denied(_download(sessions.owner, target, bearer), 503)
        finally:
            path.write_bytes(original)
        after = _effects(sessions.clinic)
        assert {k: v for k, v in after.items() if k != "staging_attempts"} == {
            k: v for k, v in before.items() if k != "staging_attempts"
        }
        added = [
            r[0]
            for r in after["staging_attempts"]
            if r not in before["staging_attempts"]
        ]
        assert len(added) == 1 and added[0]["state"] == "RESERVED"
        assert not (ROOT / added[0]["relative_locator"]).exists()
        assert _download(sessions.owner, target, bearer)[2] == body
    _assert_clean(target, body)


def test_public_truncated_stream_after_committed_prefix_requires_full_resubmission(
    invited_patients,
):
    sessions = invited_patients
    first, last = b"a" * CHUNK, b"b" * 29
    whole = first + last
    attachment = _init(sessions.owner, _patient(sessions.owner), len(whole))
    staged = _projection(_stage(sessions, attachment, first, whole), 200)
    committed = _projection(_publish(sessions, attachment, staged), 200)
    target = attachment["attachment_id"]
    before = _effects(sessions.clinic)
    # Send a genuine incomplete HTTP request with a false Content-Length.
    # Node may reject it at ingress or close the transport; neither may publish.
    web = urlsplit(_WEB)
    conn = HTTPConnection(web.hostname, web.port, timeout=10)
    path = f"/api/attachments/{target}/upload?generation=1&expected_revision={committed['revision']}"
    try:
        conn.putrequest("POST", path)
        for name, value in {
            **_mutation_headers(),
            "Cookie": sessions.owner,
            "Content-Type": "text/plain",
            "Content-Length": str(len(whole)),
            "Connection": "close",
        }.items():
            conn.putheader(name, value)
        conn.endheaders()
        conn.send(first[:4096])
        conn.sock.shutdown(socket.SHUT_WR)
        try:
            response = conn.getresponse()
        except (ConnectionError, OSError):
            pass
        else:
            assert response.status in (400, 422, 503)
            response.close()
    finally:
        conn.close()
    assert _effects(sessions.clinic) == before
    _denied(
        _upload(sessions.owner, attachment, last, revision=committed["revision"]), 409
    )
    assert _effects(sessions.clinic) == before
    completed = _projection(
        _upload(
            sessions.owner,
            attachment,
            iter((first, last)),
            revision=committed["revision"],
        ),
        200,
    )
    assert completed["state"] == "STAGED"
    _assert_staged(target, whole)


def test_scanner_outage_denies_finalization(invited_patients):
    sessions = invited_patients
    body = b"synthetic scanner outage"
    attachment = _init(sessions.owner, _patient(sessions.owner), len(body))
    staged = _projection(_upload(sessions.owner, attachment, body), 200)
    _denied(_finalize(sessions.owner, staged), 503)
    (row,) = _rows("attachments", attachment["attachment_id"])
    assert row["state"] != "CLEAN" and row["private_object_id"] is None
    assert not _rows("private_objects", attachment["attachment_id"])
    assert not any(
        r[0]["action"] == "ATTACHMENT_FINALIZED"
        for r in _effects(sessions.clinic)["sensitive_audit"]
    )


def test_policy_mismatch_denies_before_progress(invited_patients):
    sessions = invited_patients
    body = b"synthetic policy mismatch"
    patient = _patient(sessions.owner)
    command = json.dumps(
        _init_command(patient, len(body)), separators=(",", ":")
    ).encode()
    attachment = _projection(
        _private(
            sessions,
            "/v1/attachments/initiate",
            "ATTACHMENT_INITIATE",
            body=command,
            key=str(uuid4()),
        ),
        201,
    )
    before = _effects(sessions.clinic)
    _denied(_upload(sessions.owner, attachment, body), 503)
    assert _effects(sessions.clinic) == before
    assert not _rows("staging_attempts", attachment["attachment_id"])
    assert not _rows("upload_chunks", attachment["attachment_id"])


@contextmanager
def _temporary_policy(path, replacement):
    # Directory mounts must observe removal and replacement of the actual inode.
    saved = path.with_name(f"{path.name}.{uuid4().hex}.saved")
    candidate = saved.with_suffix(".new")
    mode = path.stat().st_mode & 0o777
    path.replace(saved)
    try:
        if replacement is not None:
            candidate.write_bytes(replacement)
            candidate.chmod(mode)
            candidate.replace(path)
        yield
    finally:
        saved.replace(path)
        candidate.unlink(missing_ok=True)


def _assert_no_upload_registration(sessions, target):
    with _database(bootstrap=True) as connection:
        assert not connection.execute(
            """SELECT id FROM f01_private.requests WHERE organization_id=%s
               AND path LIKE %s""",
            (sessions.clinic, f"/v1/attachments/{target}/upload%"),
        ).fetchall()


def test_runtime_policy_missing_invalid_or_scanner_disabled_denies_before_body(
    invited_patients,
):
    sessions = invited_patients
    control = Path("/tmp/b21-policy-control")
    web_policy, api_policy = control / "web.json", control / "api.json"
    original = web_policy.read_bytes()
    assert original == api_policy.read_bytes()
    assert all(
        path.stat().st_mode & 0o777 == 0o444 for path in (web_policy, api_policy)
    )
    policy = _load_policy()
    disabled = json.loads(original)
    assert disabled["file_policy"]["scanner_required"] is True
    disabled["file_policy"]["scanner_required"] = False
    disabled_bytes = json.dumps(disabled).encode()
    disabled_digest = file_policy_digest(
        replace(policy, file_policy=replace(policy.file_policy, scanner_required=False))
    )
    body = b"synthetic policy pre-body denial"
    attachment = _init(sessions.owner, _patient(sessions.owner), len(body))
    target = attachment["attachment_id"]
    public_url = _WEB + attachment["upload_route"] + "?generation=1&expected_revision=0"
    public_headers = {
        **_mutation_headers(),
        "Cookie": sessions.owner,
        "Content-Type": "text/plain",
    }
    before = _effects(sessions.clinic)
    for paths in ((web_policy,), (api_policy,), (web_policy, api_policy)):
        for invalid in (None, b"{", disabled_bytes):
            with ExitStack() as stack:
                for path in paths:
                    stack.enter_context(_temporary_policy(path, invalid))
                _denied(_headers_only(public_url, public_headers, len(body)), 503)
                if api_policy in paths:
                    query = {
                        "generation": 1,
                        "offset": 0,
                        "total_length": len(body),
                        "whole_digest": _digest(body),
                        "expected_revision": 0,
                        "policy_digest": disabled_digest
                        if invalid == disabled_bytes
                        else file_policy_digest(policy),
                    }
                    _denied(
                        _private(
                            sessions,
                            f"/v1/attachments/{target}/upload",
                            "ATTACHMENT_UPLOAD",
                            body=body,
                            query=query,
                            key="upload:1:0",
                            mime="application/octet-stream",
                            withhold_body=True,
                        ),
                        503,
                    )
                assert _effects(sessions.clinic) == before
                _assert_no_upload_registration(sessions, target)
            assert all(
                path.read_bytes() == original for path in (web_policy, api_policy)
            )
            assert all(
                path.stat().st_mode & 0o777 == 0o444
                for path in (web_policy, api_policy)
            )
    staged = _projection(_upload(sessions.owner, attachment, body), 200)
    _assert_staged(target, body)
    _projection(_finalize(sessions.owner, staged), 200)
    short_policy = json.loads(original)
    short_policy["download_grant_expiry_seconds"] = 1
    short_bytes = json.dumps(short_policy).encode()
    with (
        _temporary_policy(web_policy, short_bytes),
        _temporary_policy(api_policy, short_bytes),
    ):
        bearer = _grant(sessions.owner, target)
        (grant,) = _rows("download_grants", target)
        assert (grant["expires_at"] - grant["issued_at"]).total_seconds() == 1
        with _database() as connection:
            connection.execute(
                "SELECT pg_sleep(GREATEST(0, EXTRACT(EPOCH FROM (%s::timestamptz - clock_timestamp()))) + 0.01)",
                (grant["expires_at"],),
            )
        before = _effects(sessions.clinic)
        _denied(_download(sessions.owner, target, bearer), 404)
        _denied(_download(sessions.other, target, bearer), 404)
        assert _effects(sessions.clinic) == before
    fresh = _grant(sessions.owner, target)
    foreign_tenant = UUID(
        json.loads(_public(sessions.other, "/api/session")[2])["data"][
            "organization_id"
        ]
    )
    before, foreign_before = _effects(sessions.clinic), _effects(foreign_tenant)
    _denied(_download(sessions.other, target, fresh), 404)
    assert (
        _effects(sessions.clinic) == before
        and _effects(foreign_tenant) == foreign_before
    )
    assert _download(sessions.owner, target, fresh)[2] == body


class _TransportProxy(ThreadingHTTPServer):
    def __init__(self):
        super().__init__(("0.0.0.0", 18000), _TransportHandler)
        self.lock = Lock()
        self.recover_target = None
        self.interrupt_target = None
        self.dropped = {}
        self.checkpoint = Event()
        self.release = Event()
        self.ack_dropped = Event()
        self.resume = Event()
        self.resume_preflights = 0
        self.errors = []
        self.continuity_marker = None
        self.continuity_checked = Event()

    def handle_error(self, request, client_address):
        self.errors.append("proxy handler failed")

    def permits(self, method, url):
        target = self.interrupt_target
        if (
            not target
            or not url.path.startswith(target + "/upload")
            or not self.checkpoint.is_set()
        ):
            return True
        with self.lock:
            if not self.resume.is_set():
                return False
            if (
                method == "GET"
                and url.path == target + "/upload/status"
                and set(parse_qs(url.query)) == {"generation", "policy_digest"}
            ):
                self.resume_preflights += 1
                return True
            return self.resume_preflights >= 2


class _TransportHandler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def _drop(self):
        self.close_connection = True
        try:
            self.connection.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    def _forward(self, body):
        upstream = HTTPConnection("api", 8000, timeout=90)
        try:
            upstream.putrequest(
                self.command, self.path, skip_host=True, skip_accept_encoding=True
            )
            for name, value in self.headers.items():
                if name.lower() not in {
                    "connection",
                    "proxy-connection",
                    "keep-alive",
                    "transfer-encoding",
                }:
                    upstream.putheader(name, value)
            upstream.putheader("Connection", "close")
            upstream.endheaders(body)
            with upstream.getresponse() as response:
                payload = response.read(MAX_FILE + 8193)
                assert len(payload) <= MAX_FILE + 8192
                return response.status, response.getheaders(), payload
        finally:
            upstream.close()

    def _serve(self):
        assert self.headers.get("Transfer-Encoding") is None
        length = int(self.headers.get("Content-Length", "0"))
        assert 0 <= length <= CHUNK
        body = self.rfile.read(length)
        assert len(body) == length
        url = urlsplit(self.path)
        path = url.path
        server = self.server
        if server.continuity_marker is not None and (self.command, path) == (
            "POST",
            "/v1/patients",
        ):
            if (
                EXPECTED_SESSION in self.headers
                or "Cookie" in self.headers
                or not self.headers.get("X-CarePulse-Session-Id")
                or any(
                    server.continuity_marker in value for value in self.headers.values()
                )
            ):
                server.errors.append(
                    "private Patient request leaked continuity input or lost signed identity"
                )
            else:
                server.continuity_checked.set()
        interrupt = server.interrupt_target
        if not server.permits(self.command, url):
            self._drop()
            return
        status, headers, payload = self._forward(body)
        if status == 200 and self.command == "POST":
            recovery = server.recover_target
            if recovery and path in (
                recovery + "/upload",
                recovery + "/upload/publish",
            ):
                with server.lock:
                    if path not in server.dropped:
                        server.dropped[path] = json.loads(payload)["data"]
                        self._drop()
                        return
            if (
                interrupt
                and path == interrupt + "/upload/publish"
                and not server.checkpoint.is_set()
            ):
                server.dropped[path] = json.loads(payload)["data"]
                server.checkpoint.set()
                assert server.release.wait(45)
                self._drop()
                server.ack_dropped.set()
                return
        self.send_response_only(status)
        for name, value in headers:
            if name.lower() not in {
                "connection",
                "transfer-encoding",
                "content-length",
                "keep-alive",
            }:
                self.send_header(name, value)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Connection", "close")
        try:
            self.end_headers()
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        self.close_connection = True

    do_GET = do_POST = do_PATCH = do_PUT = do_DELETE = _serve


@pytest.fixture
def transport_proxy(disposable_ci, request):
    with _TransportProxy() as proxy:
        serving = Thread(target=proxy.serve_forever, daemon=True)
        serving.start()
        try:
            # Web was recreated with the disposable witness URL. Its health
            # probe can succeed only after this proxy is listening.
            from time import monotonic, sleep

            deadline = monotonic() + 60
            while True:
                try:
                    with urlopen(_WEB + "/health/ready", timeout=2) as ready:
                        if ready.status == 200:
                            break
                except OSError:
                    pass
                assert monotonic() < deadline, "transport witness Web not ready"
                sleep(1)
            yield proxy, request.getfixturevalue("invited_patients")
        finally:
            proxy.release.set()
            proxy.shutdown()
            serving.join(timeout=5)
            assert not serving.is_alive() and not proxy.errors


def _upload_proofs(sessions, target):
    with _database(bootstrap=True) as connection:
        proofs = connection.execute(
            """SELECT purpose,idempotency_key,b21_command,body_sha256,nonce,session_id
               FROM f01_private.requests WHERE organization_id=%s AND path LIKE %s ORDER BY id""",
            (sessions.clinic, f"/v1/attachments/{target}/upload%"),
        ).fetchall()
    assert len({proof[4] for proof in proofs}) == len(proofs)
    session = _live_owner(sessions)[1]
    assert all(proof[5] == session for proof in proofs)
    return proofs


def _proof_order(proofs):
    return [(purpose, key) for purpose, key, *_ in proofs]


def _assert_only_upload_progress(sessions, target, before):
    after = _effects(sessions.clinic)
    assert {
        k: v
        for k, v in before.items()
        if k not in {"attachments", "staging_attempts", "upload_chunks"}
    } == {
        k: v
        for k, v in after.items()
        if k not in {"attachments", "staging_attempts", "upload_chunks"}
    }
    attempts = _rows("staging_attempts", target)
    assert len(attempts) == 2 and all(row["state"] == "COMMITTED" for row in attempts)
    assert {row["attempt_id"] for row in attempts} == {
        row["attempt_id"] for row in _rows("upload_chunks", target)
    }


def _assert_upload_proof_content(proofs, target, whole):
    chunks = {row["chunk_offset"]: row for row in _rows("upload_chunks", target)}
    for purpose, key, command, body_digest, *_ in proofs:
        assert int(command["generation"]) == 1
        if not key:
            continue
        offset = int(command["offset"])
        row = chunks[offset]
        assert key == f"upload:1:{offset}"
        assert int(command["total_length"]) == len(whole)
        assert command["whole_digest"] == _digest(whole)
        if purpose == "ATTACHMENT_UPLOAD":
            assert body_digest == row["chunk_digest"]
        else:
            assert int(command["chunk_length"]) == row["chunk_length"]
            assert command["chunk_digest"] == row["chunk_digest"]
        if purpose == "ATTACHMENT_UPLOAD_PUBLISH":
            assert UUID(command["attempt_id"]) == row["attempt_id"]


def _interrupt_public_upload(sessions, attachment, whole, proxy):
    web = urlsplit(_WEB)
    conn = HTTPConnection(web.hostname, web.port, timeout=90)
    try:
        conn.request(
            "POST",
            attachment["upload_route"] + "?generation=1&expected_revision=0",
            whole,
            {
                **_mutation_headers(),
                "Cookie": sessions.owner,
                "Content-Type": "text/plain",
            },
        )
        assert proxy.checkpoint.wait(45), "real first publication did not commit"
        conn.sock.shutdown(socket.SHUT_RDWR)
    finally:
        conn.close()


def test_bff_transport_loss_and_interruption_reconciles_exact_progress(transport_proxy):
    proxy, sessions = transport_proxy
    first, last = b"a" * CHUNK, b"b" * 29
    whole = first + last
    proxy.continuity_marker = discover_session_marker(sessions.owner)
    record_continuity_canaries(proxy.continuity_marker)
    patient = _patient(sessions.owner, marker=proxy.continuity_marker)
    assert proxy.continuity_checked.is_set() and not proxy.errors
    proxy.continuity_marker = None
    recovered = _init(sessions.owner, patient, len(whole))
    target = recovered["attachment_id"]
    proxy.recover_target = f"/v1/attachments/{target}"
    before = _effects(sessions.clinic)
    staged = _projection(_upload(sessions.owner, recovered, whole), 200)
    assert staged["revision"] == 3 and staged["accepted_length"] == len(whole)
    _assert_staged(target, whole)
    _assert_only_upload_progress(sessions, target, before)
    (prefix, suffix) = sorted(
        _rows("upload_chunks", target), key=lambda row: row["chunk_offset"]
    )
    assert prefix["attempt_id"] != suffix["attempt_id"]
    for path in (
        proxy.recover_target + "/upload",
        proxy.recover_target + "/upload/publish",
    ):
        assert UUID(proxy.dropped[path]["attempt_id"]) == prefix["attempt_id"]
    status, stage, publish = (
        "ATTACHMENT_UPLOAD_STATUS",
        "ATTACHMENT_UPLOAD",
        "ATTACHMENT_UPLOAD_PUBLISH",
    )
    key0, key1 = "upload:1:0", f"upload:1:{CHUNK}"
    proofs = _upload_proofs(sessions, target)
    assert _proof_order(proofs) == [
        (status, ""),
        (status, ""),
        (status, key0),
        (stage, key0),
        (status, key0),
        (publish, key0),
        (status, key0),
        (status, key1),
        (stage, key1),
        (publish, key1),
    ]
    _assert_upload_proof_content(proofs, target, whole)
    (row,) = _rows("attachments", target)
    assert row["reserved_bytes"] == len(whole)

    interrupted = _init(sessions.owner, patient, len(whole))
    target = interrupted["attachment_id"]
    proxy.interrupt_target = f"/v1/attachments/{target}"
    try:
        _interrupt_public_upload(sessions, interrupted, whole, proxy)
        (row,) = _rows("attachments", target)
        (prefix,) = _rows("upload_chunks", target)
        assert row["state"] == "UPLOADING" and row["committed_offset"] == CHUNK
        assert row["revision"] == 2 and row["reserved_bytes"] == len(whole)
        assert prefix["chunk_digest"] == _digest(first)
        assert (
            UUID(
                proxy.dropped[proxy.interrupt_target + "/upload/publish"]["attempt_id"]
            )
            == prefix["attempt_id"]
        )
        before = _effects(sessions.clinic)
        proof_prefix = _upload_proofs(sessions, target)
        assert _proof_order(proof_prefix) == [
            (status, ""),
            (status, ""),
            (status, key0),
            (stage, key0),
            (publish, key0),
        ]
    finally:
        proxy.release.set()
    assert proxy.ack_dropped.wait(5)
    assert _effects(sessions.clinic) == before
    proxy.resume.set()
    resumed = _projection(
        _upload(sessions.owner, interrupted, whole, revision=row["revision"]), 200
    )
    assert resumed["revision"] == 3 and resumed["accepted_length"] == len(whole)
    _assert_staged(target, whole)
    _assert_only_upload_progress(sessions, target, before)
    assert prefix in _rows("upload_chunks", target)
    proofs = _upload_proofs(sessions, target)
    assert proofs[: len(proof_prefix)] == proof_prefix
    assert _proof_order(proofs[len(proof_prefix) :]) == [
        (status, ""),
        (status, ""),
        (status, key0),
        (status, key1),
        (stage, key1),
        (publish, key1),
    ]
    _assert_upload_proof_content(proofs, target, whole)
    (row,) = _rows("attachments", target)
    assert row["reserved_bytes"] == len(whole)
