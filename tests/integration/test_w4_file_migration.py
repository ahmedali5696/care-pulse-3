"""T010: isolated D-10 predecessor upgrade and real-login privilege proof."""

import os
import shutil
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from carepulse.config import _load_policy
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError
from test_appointment_persistence import _patient
from test_booking import booking_clinic as booking_clinic  # noqa: PLC0414
from test_database import ROOT
from test_database import admin as admin  # noqa: PLC0414
from test_database import disposable_project as disposable_project  # noqa: PLC0414
from test_database import empty_database as empty_database  # noqa: PLC0414
from test_f01_grants_migration import _bootstrap, _historic_rows, _snapshot, _upgrade
from test_patients import patient_backend as patient_backend  # noqa: PLC0414
from test_request_boundary import boundary_data as boundary_data  # noqa: PLC0414
from test_w3_receipt_boundary import _foreign_appointment
from test_w3_visits import admitted, detail, terminal_body, visit_request

PREDECESSOR = "0072_b20_worker"
HEAD = "0073_d10_files"
B21_HEAD = "0074_b21_files"
TABLES = (
    "attachments",
    "patient_exports",
    "private_objects",
    "export_artifacts",
    "download_grants",
    "staging_attempts",
    "upload_chunks",
)
LOGINS = (
    "carepulse_api",
    "carepulse_web",
    "carepulse_worker",
    "carepulse_gate",
    "carepulse_operator",
    "carepulse_auth",
    "carepulse_sender",
)
CATALOG_ROLES = ("public", "carepulse_runtime", *LOGINS)
PROJECTIONS = (
    "f01_d10_attachment_metadata",
    "f01_d10_original_scope",
    "f01_d10_export_scope",
)
B21_API_TABLES = (
    "attachments",
    "private_objects",
    "download_grants",
    "staging_attempts",
    "upload_chunks",
)
B21_WORKER_FUNCTIONS = (
    "f01_b21_cleanup_claim(uuid,text,uuid,bigint,uuid,timestamptz,timestamptz)",
    "f01_b21_cleanup_finish(uuid,text,uuid,bigint,uuid)",
    "f01_b21_preflight_cleanup_claim(uuid,uuid,bigint,uuid,uuid,timestamptz)",
    "f01_b21_preflight_cleanup_finish(uuid,uuid,bigint,uuid,uuid)",
)


def _bootstrap_roles(admin, database):
    _bootstrap(admin, database)
    admin.execute(
        psycopg.sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
            psycopg.sql.Identifier(database),
            psycopg.sql.SQL(", ").join(map(psycopg.sql.Identifier, LOGINS)),
        )
    )


@pytest.fixture
def role_engine(role_engine, admin, empty_database, monkeypatch, request):
    _bootstrap_roles(admin, empty_database)

    def connect_as(role):
        original = role_engine(role)
        try:
            return create_engine(
                original.url.set(database=empty_database), hide_parameters=True
            )
        finally:
            original.dispose()

    if getattr(request, "param", "predecessor") == "fresh":
        yield connect_as
        return
    monkeypatch.setenv(
        "CP_POLICY_FILE", str(ROOT / "tests/fixtures/foundation-policy.json")
    )
    migration = connect_as("carepulse_migration")
    try:
        _upgrade(migration, PREDECESSOR)
        policy = _load_policy()
        with migration.begin() as connection:
            connection.execute(text("SET LOCAL ROLE carepulse_identity_owner"))
            connection.execute(
                text("""INSERT INTO f01_private.policy (signed_request_freshness_seconds,
                    signed_request_max_skew_seconds, session_idle_minutes)
                    VALUES (:freshness,:skew,:idle)"""),
                {
                    "freshness": policy.signed_request_freshness_seconds,
                    "skew": policy.signed_request_max_skew_seconds,
                    "idle": policy.session_idle_minutes,
                },
            )
            connection.execute(
                text("""INSERT INTO f01_private.keys (key_id,secret,status)
                        VALUES (:id,:secret,'ACTIVE')"""),
                {
                    "id": os.environ["CP_DB_IDENTITY_KEY_ID"],
                    "secret": bytes.fromhex(
                        Path("/run/secrets/db_identity_key").read_text().strip()
                    ),
                },
            )
        yield connect_as
    finally:
        migration.dispose()


def _head(connection):
    return connection.scalars(
        text("SELECT version_num FROM public.alembic_version")
    ).all()


def _assert_schema(connection):
    assert _head(connection) == [HEAD]
    assert connection.execute(
        text("""
            SELECT relname,relrowsecurity,relforcerowsecurity
            FROM pg_class WHERE relnamespace='public'::regnamespace
              AND relname=ANY(:tables) ORDER BY relname
        """),
        {"tables": list(TABLES)},
    ).all() == [(name, True, True) for name in sorted(TABLES)]
    constraints = connection.execute(
        text("""
            SELECT c.relname, k.contype, pg_get_constraintdef(k.oid)
            FROM pg_constraint k JOIN pg_class c ON k.conrelid=c.oid
            WHERE c.relnamespace='public'::regnamespace AND c.relname=ANY(:tables)
        """),
        {"tables": [*TABLES, "visits"]},
    ).all()
    assert ("visits", "u", "UNIQUE (organization_id, patient_id, id)") in constraints
    assert any(
        table == "attachments"
        and kind == "f"
        and definition.replace("public.", "")
        == "FOREIGN KEY (organization_id, patient_id, visit_id) "
        "REFERENCES visits(organization_id, patient_id, id)"
        for table, kind, definition in constraints
    )
    assert (
        "staging_attempts",
        "u",
        "UNIQUE (organization_id, attempt_id)",
    ) in constraints
    assert (
        "upload_chunks",
        "p",
        "PRIMARY KEY (organization_id, attachment_id, generation, chunk_offset)",
    ) in constraints
    assert any(
        table == "upload_chunks"
        and kind == "f"
        and "REFERENCES" in definition
        and "staging_attempts(" in definition
        and "attempt_id" in definition
        and "phase" in definition
        and "chunk_offset" in definition
        and "generation" in definition
        for table, kind, definition in constraints
    )
    for table in TABLES:
        assert connection.scalar(text(f"SELECT count(*) FROM public.{table}")) == 0


def _assert_catalog_grants(connection):
    assert (
        connection.scalar(
            text(
                "SELECT NOT rolcanlogin FROM pg_roles WHERE rolname='carepulse_runtime'"
            )
        )
        is True
    )
    violations = connection.execute(
        text("""
            SELECT role_name,table_name,privilege
            FROM unnest(CAST(:roles AS text[])) AS role_name
            CROSS JOIN unnest(CAST(:tables AS text[])) AS table_name
            CROSS JOIN (VALUES ('SELECT'),('INSERT'),('UPDATE'),('DELETE'),
                ('TRUNCATE'),('REFERENCES'),('TRIGGER')) p(privilege)
            WHERE has_table_privilege(role_name,'public.'||table_name,privilege)
               OR CASE WHEN privilege IN ('SELECT','INSERT','UPDATE','REFERENCES')
                  THEN has_any_column_privilege(role_name,'public.'||table_name,privilege)
                  ELSE false END
        """),
        {"roles": list(CATALOG_ROLES), "tables": list(TABLES)},
    ).all()
    assert violations == []
    for projection in PROJECTIONS:
        signature = f"public.{projection}()"
        assert connection.scalars(
            text("""
                SELECT role_name FROM unnest(CAST(:roles AS text[])) AS role_name
                WHERE has_function_privilege(role_name,:signature,'EXECUTE')
            """),
            {"roles": list(CATALOG_ROLES), "signature": signature},
        ).all() == ["carepulse_api"]
        assert connection.execute(
            text("""
                SELECT pg_get_userbyid(proowner),prosecdef,proconfig
                FROM pg_proc WHERE oid=to_regprocedure(:signature)
            """),
            {"signature": signature},
        ).one() == (
            "carepulse_identity_owner",
            True,
            ["search_path=pg_catalog, pg_temp"],
        )


def _assert_login_denials(connect_as):
    for role in LOGINS:
        engine = connect_as(role)
        try:
            with engine.connect() as connection:
                assert connection.scalar(text("SELECT session_user")) == role
                for table in TABLES:
                    with pytest.raises(DBAPIError) as denied, connection.begin_nested():
                        connection.execute(text(f"SELECT * FROM public.{table}"))
                    assert denied.value.orig.sqlstate == "42501", (role, table)
                for projection in PROJECTIONS:
                    statement = text(f"SELECT * FROM public.{projection}()")
                    if role == "carepulse_api":
                        assert connection.execute(statement).all() == []
                    else:
                        with (
                            pytest.raises(DBAPIError) as denied,
                            connection.begin_nested(),
                        ):
                            connection.execute(statement)
                        assert denied.value.orig.sqlstate == "42501", (role, projection)
        finally:
            engine.dispose()


def _assert_b21_schema(connection):
    assert _head(connection) == [B21_HEAD]
    assert connection.execute(
        text("""
        SELECT relrowsecurity,relforcerowsecurity FROM pg_class
        WHERE oid='public.b21_cleanup_claims'::regclass
    """)
    ).one() == (True, True)
    assert connection.execute(
        text("""
        SELECT attname,format_type(atttypid,atttypmod),attnotnull
        FROM pg_attribute WHERE attrelid='public.attachments'::regclass
        AND attname IN ('reserved_bytes','initiation_key') ORDER BY attname
    """)
    ).all() == [("initiation_key", "text", False), ("reserved_bytes", "bigint", False)]
    assert connection.scalar(
        text("""
        SELECT NOT has_function_privilege('carepulse_gate',
            'public.f01_register_proof_before_b21(bytea,text,bytea,bytea)','EXECUTE')
        AND has_function_privilege('carepulse_gate',
            'public.f01_register_proof(bytea,text,bytea,bytea)','EXECUTE')
        AND NOT has_schema_privilege('carepulse_identity_owner','public','CREATE')
        AND NOT has_schema_privilege('carepulse_api','f01_private','USAGE')
    """)
    )
    for signature in B21_WORKER_FUNCTIONS:
        assert connection.scalars(
            text("""
                SELECT role_name FROM unnest(CAST(:roles AS text[])) AS role_name
                WHERE has_function_privilege(role_name,:signature,'EXECUTE')
            """),
            {"roles": list(CATALOG_ROLES), "signature": f"public.{signature}"},
        ).all() == ["carepulse_worker"]
        assert connection.execute(
            text("""
                SELECT pg_get_userbyid(proowner),prosecdef,proconfig
                FROM pg_proc WHERE oid=to_regprocedure(:signature)
            """),
            {"signature": f"public.{signature}"},
        ).one() == ("carepulse_migration", True, ["search_path=pg_catalog, pg_temp"])
    assert (
        connection.execute(
            text("""
            SELECT role_name,table_name,privilege
            FROM unnest(CAST(:roles AS text[])) AS role_name
            CROSS JOIN unnest(CAST(:tables AS text[])) AS table_name
            CROSS JOIN (VALUES ('SELECT'),('INSERT'),('UPDATE'),('DELETE'),
                ('TRUNCATE'),('REFERENCES'),('TRIGGER')) p(privilege)
            WHERE (role_name<>'carepulse_api' OR table_name=ANY(:protected))
                AND (has_table_privilege(role_name,'public.'||table_name,privilege)
                    OR CASE WHEN privilege IN ('SELECT','INSERT','UPDATE','REFERENCES')
                        THEN has_any_column_privilege(role_name,'public.'||table_name,privilege)
                        ELSE false END)
        """),
            {
                "roles": list(CATALOG_ROLES),
                "tables": [*TABLES, "b21_cleanup_claims"],
                "protected": [
                    "patient_exports",
                    "export_artifacts",
                    "b21_cleanup_claims",
                ],
            },
        ).all()
        == []
    )
    assert (
        connection.execute(
            text("""
            SELECT table_name,privilege
            FROM unnest(CAST(:tables AS text[])) AS table_name
            CROSS JOIN (VALUES ('DELETE'),('TRUNCATE'),('REFERENCES'),('TRIGGER')) p(privilege)
            WHERE has_table_privilege('carepulse_api','public.'||table_name,privilege)
        """),
            {"tables": list(B21_API_TABLES)},
        ).all()
        == []
    )


def _assert_b21_login_denials(connect_as):
    for role in LOGINS:
        engine = connect_as(role)
        try:
            with engine.connect() as connection:
                assert connection.scalar(text("SELECT session_user")) == role
                for table in (*TABLES, "b21_cleanup_claims"):
                    statement = text(f"SELECT count(*) FROM public.{table}")
                    if role == "carepulse_api" and table in B21_API_TABLES:
                        assert connection.scalar(statement) == 0
                    else:
                        with (
                            pytest.raises(DBAPIError) as denied,
                            connection.begin_nested(),
                        ):
                            connection.execute(statement)
                        assert denied.value.orig.sqlstate == "42501", (role, table)
                if role == "carepulse_api":
                    assert (
                        connection.execute(
                            text("SELECT * FROM public.f01_b21_authority()")
                        ).all()
                        == []
                    )
                    with pytest.raises(DBAPIError) as denied, connection.begin_nested():
                        connection.execute(text("SELECT public.f01_b21_assert_live()"))
                    assert denied.value.orig.sqlstate == "42501"
        finally:
            engine.dispose()


def _install_and_verify(connect_as):
    migration = connect_as("carepulse_migration")
    try:
        _upgrade(migration, HEAD)
        with migration.connect() as connection:
            _assert_schema(connection)
            _assert_catalog_grants(connection)
            installed = _snapshot(connection)
        _upgrade(migration, HEAD)
        with migration.connect() as connection:
            assert _snapshot(connection) == installed
        _assert_login_denials(connect_as)
        _upgrade(migration, B21_HEAD)
        with migration.connect() as connection:
            _assert_b21_schema(connection)
            current = _snapshot(connection)
        _upgrade(migration, B21_HEAD)
        with migration.connect() as connection:
            assert _snapshot(connection) == current
        _assert_b21_login_denials(connect_as)
    finally:
        migration.dispose()


@pytest.mark.parametrize("role_engine", ["fresh"], indirect=True)
def test_fresh_repeat_upgrade_and_clean_redeploy(admin, empty_database, role_engine):
    _install_and_verify(role_engine)
    admin.execute(
        psycopg.sql.SQL("DROP DATABASE {} WITH (FORCE)").format(
            psycopg.sql.Identifier(empty_database)
        )
    )
    _bootstrap_roles(admin, empty_database)
    _install_and_verify(role_engine)


def _populate_predecessor(clinic):
    visit = admitted(clinic)
    key = str(uuid4())
    status, reply = visit_request(
        clinic,
        clinic.owner,
        visit,
        "clinical",
        {
            "expected_visit_revision": 0,
            "diagnosis": "Synthetic D10 retained clinical note",
        },
        key=key,
    )
    assert status == 200, reply
    status, completion = visit_request(
        clinic,
        clinic.owner,
        visit,
        "complete",
        terminal_body(detail(clinic, visit)),
    )
    assert status == 200, completion
    foreign_appointment = _foreign_appointment(clinic)
    with clinic.migration.begin() as connection:
        _patient(connection, clinic.tenant)
        _patient(connection, clinic.other)
        foreign_visit = connection.execute(
            text(
                "SELECT id,patient_id FROM public.visits WHERE appointment_id=:appointment"
            ),
            {"appointment": foreign_appointment},
        ).one()
        patient = connection.scalar(
            text("SELECT patient_id FROM public.visits WHERE id=:id"), {"id": visit}
        )
    return visit, patient, foreign_visit.id, key, reply


def _reject_corrupt_successor(migration, tmp_path, clinic, patient, foreign_visit):
    # A disposable script copy injects an invalid *new* attachment after the
    # actual successor DDL. There is no fictitious predecessor attachment data.
    scripts = tmp_path / "migrations"
    shutil.copytree(ROOT / "db/migrations", scripts)
    target = scripts / f"versions/{HEAD}.py"
    original = target.read_text(encoding="utf-8")
    marker = "\ndef downgrade() -> None:"
    assert original.count(marker) == 1
    invalid = f"""
    op.execute(\"\"\"
        INSERT INTO public.attachments
            (organization_id,patient_id,visit_id,attachment_class,uploader_id,
             uploader_role,original_filename,declared_mime,extension)
        VALUES ('{clinic.tenant}','{patient}','{foreign_visit}','clinical-report',
                '{clinic.owner.staff_id}','DOCTOR_OWNER','synthetic.pdf',
                'application/pdf','.pdf')
    \"\"\")
"""
    target.write_text(original.replace(marker, invalid + marker), encoding="utf-8")
    with pytest.raises(DBAPIError) as rejected:
        _upgrade(migration, HEAD, scripts)
    assert rejected.value.orig.sqlstate == "23503"


def _published_hashes():
    return {
        path.name: sha256(path.read_bytes()).hexdigest()
        for path in (ROOT / "db/migrations/versions").glob("*.py")
        if path.stem
        not in (
            HEAD,
            B21_HEAD,
            "0075_b22_snapshot",
            "0076_b22_exports",
            "0077_b23_notifications",
            "0078_b23_stream",
            "0079_b25_worker",
            "0080_b25_notification_due",
        )
    }


def test_populated_predecessor_atomic_rejection_and_upgrade(
    booking_clinic, tmp_path, role_engine
):
    clinic = booking_clinic
    migration = clinic.migration
    visit, patient, foreign_visit, key, reply = _populate_predecessor(clinic)
    hashes = _published_hashes()
    with migration.connect() as connection:
        assert _head(connection) == [PREDECESSOR]
        retained = _historic_rows(connection)
        before = _snapshot(connection)
        for table in (
            "patients",
            "visits",
            "appointment_history",
            "sensitive_audit",
            "idempotency_receipts",
        ):
            assert {row["organization_id"] for row in retained[table]} >= {
                str(clinic.tenant),
                str(clinic.other),
            }, table
        assert any(
            row["visit_id"] == str(visit) for row in retained["clinical_revisions"]
        )
        assert any(
            row["idempotency_key"] == key and row["result_projection"] == reply["data"]
            for row in retained["idempotency_receipts"]
        )
        assert (
            sum(
                row["organization_id"] == str(clinic.tenant)
                for row in retained["patients"]
            )
            >= 2
        )
        assert (
            sum(
                row["organization_id"] == str(clinic.other)
                for row in retained["patients"]
            )
            >= 2
        )

    _reject_corrupt_successor(migration, tmp_path, clinic, patient, foreign_visit)
    with migration.connect() as connection:
        assert _head(connection) == [PREDECESSOR]
        assert _snapshot(connection) == before
        assert _historic_rows(connection) == retained
        assert all(
            connection.scalar(
                text("SELECT to_regclass(:name)"), {"name": f"public.{name}"}
            )
            is None
            for name in TABLES
        )

    _upgrade(migration, HEAD)
    with migration.connect() as connection:
        _assert_schema(connection)
        _assert_catalog_grants(connection)
        assert _historic_rows(connection) == retained
        upgraded = _snapshot(connection)
        # Existing policies and effective table/column ACLs must not widen.
        for index in (1, 2, 3):
            assert [row for row in upgraded[index] if row[0] not in TABLES] == before[
                index
            ]
        assert upgraded[5:8] == before[5:8]
    _upgrade(migration, HEAD)
    with migration.connect() as connection:
        assert _snapshot(connection) == upgraded
        assert _historic_rows(connection) == retained
    assert _published_hashes() == hashes

    # Preserve the original D-10 proof above, then seed actual D-10 rows before
    # upgrading to B-21. Never backfill a reservation that D-10 did not record.
    with migration.begin() as connection:
        connection.execute(
            text("""
                INSERT INTO public.attachments
                    (organization_id,patient_id,visit_id,attachment_class,uploader_id,
                     uploader_role,original_filename,declared_mime,extension)
                VALUES (:tenant,:patient,:visit,'clinical-report',:actor,
                    'DOCTOR_OWNER','synthetic.pdf','application/pdf','.pdf'),
                    (:tenant,:patient,NULL,'preliminary-report',:actor,
                    'DOCTOR_OWNER','synthetic-preliminary.pdf','application/pdf','.pdf')
            """),
            {
                "tenant": clinic.tenant,
                "patient": patient,
                "visit": visit,
                "actor": clinic.owner.staff_id,
            },
        )
        d10_files = connection.scalars(
            text("SELECT to_jsonb(a) FROM public.attachments a ORDER BY a.id")
        ).all()
    assert len(d10_files) == 2
    with migration.connect() as connection:
        d10_snapshot = _snapshot(connection)
    d10_hash = sha256(
        (ROOT / "db/migrations/versions" / f"{HEAD}.py").read_bytes()
    ).hexdigest()
    scripts = tmp_path / "b21_migrations"
    shutil.copytree(ROOT / "db/migrations", scripts)
    target = scripts / f"versions/{B21_HEAD}.py"
    original = target.read_text(encoding="utf-8")
    marker = "\ndef downgrade() -> None:"
    assert original.count(marker) == 1
    target.write_text(
        original.replace(marker, '\n    op.execute("SELECT 1 / 0")\n' + marker),
        encoding="utf-8",
    )
    with pytest.raises(DBAPIError) as rejected:
        _upgrade(migration, B21_HEAD, scripts)
    assert rejected.value.orig.sqlstate == "22012"
    with migration.connect() as connection:
        assert _snapshot(connection) == d10_snapshot
        assert (
            connection.scalars(
                text("SELECT to_jsonb(a) FROM public.attachments a ORDER BY a.id")
            ).all()
            == d10_files
        )
    _upgrade(migration, B21_HEAD)
    with migration.connect() as connection:
        _assert_b21_schema(connection)
        assert _historic_rows(connection) == retained
        assert connection.scalars(
            text("SELECT to_jsonb(a) FROM public.attachments a ORDER BY a.id")
        ).all() == [
            row | {"reserved_bytes": None, "initiation_key": None} for row in d10_files
        ]
        current = _snapshot(connection)
    _upgrade(migration, B21_HEAD)
    with migration.connect() as connection:
        assert _snapshot(connection) == current
        assert _historic_rows(connection) == retained
    _assert_b21_login_denials(role_engine)
    assert (
        sha256(
            (ROOT / "db/migrations/versions" / f"{HEAD}.py").read_bytes()
        ).hexdigest()
        == d10_hash
    )
