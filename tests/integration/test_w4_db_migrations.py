"""T052: current-head redeploy and populated upgrade, including Issue #13."""

import shutil
from uuid import uuid4

import psycopg
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from test_booking import booking_clinic as booking_clinic  # noqa: PLC0414
from test_database import ROOT
from test_database import admin as admin  # noqa: PLC0414
from test_database import disposable_project as disposable_project  # noqa: PLC0414
from test_database import empty_database as empty_database  # noqa: PLC0414
from test_f01_grants_migration import _downgrade, _historic_rows, _snapshot, _upgrade
from test_f01_runtime_identity import _assert_f7_malformed_context
from test_followups_races import followup_clinic as followup_clinic  # noqa: PLC0414
from test_patients import patient_backend as patient_backend  # noqa: PLC0414
from test_request_boundary import boundary_data as boundary_data  # noqa: PLC0414
from test_w3_admission import admit_body, admit_request, waiting_case
from test_w3_admission_confirmations import _issue
from test_w3_admission_controls import _capacity_body, _success
from test_w3_checkin import queue_request
from test_w3_visit_races import _claimed_visit
from test_w3_visits import visit_request
from test_w4_file_migration import _bootstrap_roles
from test_w4_file_migration import role_engine as role_engine  # noqa: PLC0414

HEAD = "0088_u05_confirmation_discovery"
F7_HEAD = "0087_f7_collection_names"
PREFLIGHT_HEAD = "0086_b27_preflight_discovery"
F7_SIGNATURE = "f01_appointment_collection_patient_names(uuid[])"
METRICS_HEAD = "0083_b26_metrics"
PUSH_HEAD = "0082_b24_push"
ARCHIVE_HEAD = "0081_b05_patient_archive"
NOTIFICATION_HEAD = "0080_b25_notification_due"
PREDECESSOR = "0079_b25_worker"
PATIENT_SOURCE = "0014_patients"


def _version(connection):
    return connection.scalars(
        text("SELECT version_num FROM public.alembic_version")
    ).all()


def _patient_catalog(connection):
    return connection.execute(
        text("""
        SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity, c.relacl::text,
               k.conname, pg_get_constraintdef(k.oid)
        FROM pg_class c JOIN pg_constraint k ON k.conrelid=c.oid
        WHERE c.oid='public.patients'::regclass ORDER BY k.conname
    """)
    ).all()


def _patient_schema(connection):
    return (
        _patient_catalog(connection),
        connection.execute(
            text("""
            SELECT t.tgname,t.tgenabled,pg_get_triggerdef(t.oid),pg_get_functiondef(t.tgfoid)
            FROM pg_trigger t WHERE t.tgrelid='public.patients'::regclass
            ORDER BY t.tgname
        """)
        ).all(),
        connection.execute(
            text("""
            SELECT policyname,permissive,roles::text,cmd,qual,with_check
            FROM pg_policies WHERE schemaname='public' AND tablename='patients'
            ORDER BY policyname
        """)
        ).all(),
        connection.execute(
            text("""
            SELECT indexname,indexdef FROM pg_indexes
            WHERE schemaname='public' AND tablename='patients' ORDER BY indexname
        """)
        ).all(),
    )


def _patients(connection):
    return connection.execute(
        text("""
        SELECT to_jsonb(p), p.name_parts::text
        FROM public.patients p ORDER BY p.id
    """)
    ).all()


def _seed_historical_patients(migration, name_parts):
    with migration.begin() as connection:
        operator = uuid4()
        connection.execute(
            text("""
            INSERT INTO public.operator_identities
                (id, credential_digest, issued_by_reference, issued_at)
            VALUES (:id, :digest, 'synthetic-ci', clock_timestamp())
        """),
            {"id": operator, "digest": f"synthetic:{operator}"},
        )
        for names in ("{Synthetic,Valid,Patient}", name_parts):
            tenant = uuid4()
            connection.execute(
                text("""
                INSERT INTO public.organizations (id, branch, created_by_operator_id)
                VALUES (:tenant, 'Synthetic D12', :operator)
            """),
                {"tenant": tenant, "operator": operator},
            )
            connection.execute(
                text("""
                INSERT INTO public.patients
                    (id,organization_id,name_parts,date_of_birth)
                VALUES (:id,:tenant,CAST(:names AS text[]),DATE '2000-01-01')
            """),
                {"id": uuid4(), "tenant": tenant, "names": names},
            )


@pytest.mark.parametrize("role_engine", ["fresh"], indirect=True)
@pytest.mark.parametrize(
    ("name_parts", "target", "constraint"),
    [
        (
            '{Synthetic,"\t",Patient}',
            "0015_d03_patient_initial_state",
            "patients_name_parts_valid",
        ),
        (
            "[0:3]={Synthetic,Valid,Other,Patient}",
            "0016_d03_patient_name_bounds",
            "patients_name_array_starts_at_one",
        ),
    ],
    ids=["whitespace", "array-bounds"],
)
def test_issue13_incompatible_patient_upgrade_preserves_predecessor(
    role_engine, name_parts, target, constraint
):
    migration = role_engine("carepulse_migration")
    try:
        _upgrade(migration, PATIENT_SOURCE)
        _seed_historical_patients(migration, name_parts)
        with migration.connect() as connection:
            assert _version(connection) == [PATIENT_SOURCE]
            retained = _patients(connection)
            catalog = _patient_schema(connection)
        with pytest.raises(DBAPIError) as rejected:
            _upgrade(migration, target)
        assert rejected.value.orig.sqlstate == "23514"
        assert rejected.value.orig.diag.constraint_name == constraint
        with migration.connect() as connection:
            assert _version(connection) == [PATIENT_SOURCE]
            assert _patients(connection) == retained
            assert _patient_schema(connection) == catalog
    finally:
        migration.dispose()


@pytest.mark.parametrize("role_engine", ["fresh"], indirect=True)
def test_issue13_compatible_patient_upgrade_retains_identifiers(role_engine):
    migration = role_engine("carepulse_migration")
    try:
        _upgrade(migration, PATIENT_SOURCE)
        _seed_historical_patients(migration, "{Synthetic,Other,Patient}")
        with migration.connect() as connection:
            retained = _patients(connection)
            assert len(retained) == 2
        _upgrade(migration, HEAD)
        with migration.connect() as connection:
            assert _version(connection) == [HEAD]
            assert _patients(connection) == retained
            catalog = _patient_catalog(connection)
            assert all(row[1:3] == (True, True) for row in catalog)
            assert {
                "patients_name_parts_valid",
                "patients_name_array_starts_at_one",
            } <= {row[4] for row in catalog}
    finally:
        migration.dispose()


INDEX_COLUMNS = {
    "attachments_lookup_1": ("organization_id", "patient_id", "created_at"),
    "attachments_lookup_2": ("organization_id", "patient_id", "visit_id"),
    "attachments_lookup_3": ("organization_id", "state", "generation"),
    "patient_exports_lookup_1": ("organization_id", "patient_id", "created_at"),
    "patient_exports_lookup_2": ("organization_id", "state", "generation"),
    "private_objects_lookup_1": (
        "organization_id",
        "patient_id",
        "owner_kind",
        "owner_id",
        "generation",
    ),
    "private_objects_lookup_2": ("organization_id", "state", "lease_expires_at"),
    "export_artifacts_lookup_1": ("organization_id", "patient_id", "export_id"),
    "download_grants_lookup_1": ("organization_id", "actor_id", "state", "expires_at"),
    "download_grants_lookup_2": (
        "organization_id",
        "patient_id",
        "resource_kind",
        "resource_id",
    ),
    "staging_attempts_lookup_1": (
        "organization_id",
        "patient_id",
        "owner_kind",
        "owner_id",
        "generation",
        "phase",
    ),
    "staging_attempts_lookup_2": ("organization_id", "state", "lease_expires_at"),
    "d10_committed_grant_attempt_unique": ("organization_id", "grant_id"),
    "d10_committed_publication_attempt_unique": (
        "organization_id",
        "owner_kind",
        "owner_id",
        "generation",
        "phase",
    ),
}


def _assert_current_indexes(connection):
    indexes = connection.execute(
        text("""
        SELECT c.relname, i.indisvalid, i.indisready, i.indisunique,
               pg_get_expr(i.indpred, i.indrelid),
               ARRAY(SELECT pg_get_indexdef(i.indexrelid, k, true)
                     FROM generate_series(1, i.indnkeyatts::integer) AS k)
        FROM pg_index i JOIN pg_class c ON c.oid=i.indexrelid
        WHERE c.relnamespace='public'::regnamespace AND c.relname=ANY(:names)
    """),
        {"names": list(INDEX_COLUMNS)},
    ).all()
    assert {row[0] for row in indexes} == set(INDEX_COLUMNS)
    for name, valid, ready, unique, predicate, columns in indexes:
        assert valid and ready and tuple(columns) == INDEX_COLUMNS[name], name
        assert unique is name.endswith("_unique"), name
        if unique:
            assert "'COMMITTED'" in predicate, name
            if "grant_attempt" in name:
                assert "grant_id IS NOT NULL" in predicate, name
            else:
                assert "ATTACHMENT_FINALIZE_PREPARE" in predicate, name
                assert "EXPORT_EXTRACT" in predicate, name
        else:
            assert predicate is None, name


def _verify_head_install(connect_as):
    migration = connect_as("carepulse_migration")
    try:
        _upgrade(migration, HEAD)
        with migration.connect() as connection:
            assert _version(connection) == [HEAD]
            _assert_current_indexes(connection)
            _assert_f7_catalog(connection)
            _assert_u05_catalog(connection)
            assert not any(_retained_rows(connection).values())
            snapshot = _snapshot(connection)
        _upgrade(migration, HEAD)
        with migration.connect() as connection:
            assert _snapshot(connection) == snapshot
            _assert_current_indexes(connection)
    finally:
        migration.dispose()


@pytest.mark.parametrize("role_engine", ["fresh"], indirect=True)
def test_current_empty_repeat_upgrade_and_clean_redeploy(
    admin, empty_database, role_engine
):
    _verify_head_install(role_engine)
    admin.execute(
        psycopg.sql.SQL("DROP DATABASE {} WITH (FORCE)").format(
            psycopg.sql.Identifier(empty_database)
        )
    )
    _bootstrap_roles(admin, empty_database)
    _verify_head_install(role_engine)
    migration, api = role_engine("carepulse_migration"), role_engine("carepulse_api")
    try:
        _assert_f7_malformed_context(migration, api)
    finally:
        api.dispose()
        migration.dispose()


def _retained_rows(connection):
    return _historic_rows(connection) | {
        table: connection.scalars(
            text(f"SELECT to_jsonb(r) FROM public.{table} r ORDER BY to_jsonb(r)::text")
        ).all()
        for table in ("attachments", "outbox_deliveries", "recipient_notifications")
    }


def test_populated_current_predecessor_preserves_claim_and_metadata(
    followup_clinic, tmp_path
):
    clinic = followup_clinic
    migration = clinic.migration
    _, visit = _claimed_visit(clinic)
    status, reply = visit_request(
        clinic,
        clinic.owner,
        visit,
        "clinical",
        {"expected_visit_revision": 0, "diagnosis": "Synthetic D12 retained note"},
    )
    assert status == 200, reply
    _upgrade(migration, "0073_d10_files")
    with migration.begin() as connection:
        connection.execute(
            text("""
            INSERT INTO public.attachments
                (organization_id,patient_id,visit_id,attachment_class,uploader_id,
                 uploader_role,original_filename,declared_mime,extension)
            SELECT organization_id,patient_id,id,'clinical-report',:actor,
                   'DOCTOR_OWNER','synthetic.pdf','application/pdf','.pdf'
            FROM public.visits WHERE id=:visit
        """),
            {"actor": clinic.owner.staff_id, "visit": visit},
        )
    _upgrade(migration, PREDECESSOR)
    with migration.connect() as connection:
        assert _version(connection) == [PREDECESSOR]
        retained = _retained_rows(connection)
        for table in (
            "organizations",
            "staff_accounts",
            '"session"',
            "patients",
            "appointments",
            "appointment_day_counters",
            "appointment_number_assignments",
            "appointment_price_snapshots",
            "queue_entries",
            "visits",
            "followup_claims",
            "clinical_revisions",
            "clinical_audit",
            "appointment_history",
            "sensitive_audit",
            "outbox_events",
            "idempotency_receipts",
            "attachments",
        ):
            assert retained[table], table
        assert len(retained["attachments"]) == 1
        assert retained["attachments"][0]["visit_id"] == str(visit)
        assert any(
            row["visit_id"] == str(visit) for row in retained["clinical_revisions"]
        )
        before = _snapshot(connection)
    # 0080 changes a discovery function, not a data constraint. Inject a fault
    # after the real DDL in a disposable copy to prove atomic rejection.
    scripts = tmp_path / "migrations"
    shutil.copytree(ROOT / "db/migrations", scripts)
    target = scripts / "versions" / f"{NOTIFICATION_HEAD}.py"
    original = target.read_text(encoding="utf-8")
    marker = "\ndef downgrade() -> None:"
    assert original.count(marker) == 1
    target.write_text(
        original.replace(marker, '\n    op.execute("SELECT 1 / 0")\n' + marker),
        encoding="utf-8",
    )
    with pytest.raises(DBAPIError) as rejected:
        _upgrade(migration, NOTIFICATION_HEAD, scripts)
    assert rejected.value.orig.sqlstate == "22012"
    with migration.connect() as connection:
        assert _snapshot(connection) == before
        assert _retained_rows(connection) == retained
    _upgrade(migration, NOTIFICATION_HEAD)
    with migration.connect() as connection:
        assert _version(connection) == [NOTIFICATION_HEAD]
        assert _retained_rows(connection) == retained
        _assert_current_indexes(connection)
        upgraded = _snapshot(connection)
        assert upgraded[1:4] == before[1:4]
        assert upgraded[5:] == before[5:]
        old_functions = {row[0]: row[1:] for row in before[4]}
        new_functions = {row[0]: row[1:] for row in upgraded[4]}
        assert old_functions.keys() == new_functions.keys()
        changed = [
            name for name in old_functions if old_functions[name] != new_functions[name]
        ]
        assert changed == ["f01_b23_notification_tenants(uuid,integer)"]
        assert old_functions[changed[0]][:-1] == new_functions[changed[0]][:-1]
    _upgrade(migration, NOTIFICATION_HEAD)
    with migration.connect() as connection:
        assert _snapshot(connection) == upgraded
        assert _retained_rows(connection) == retained
    _assert_archive_successor(migration, scripts, upgraded, retained, clinic)


def _assert_archive_successor(migration, scripts, before, retained, clinic):
    target = scripts / "versions" / f"{ARCHIVE_HEAD}.py"
    original = target.read_text(encoding="utf-8")
    marker = "\ndef downgrade() -> None:"
    assert original.count(marker) == 1
    target.write_text(
        original.replace(marker, '\n    op.execute("SELECT 1 / 0")\n' + marker),
        encoding="utf-8",
    )
    with pytest.raises(DBAPIError) as rejected:
        _upgrade(migration, ARCHIVE_HEAD, scripts)
    assert rejected.value.orig.sqlstate == "22012"
    with migration.connect() as connection:
        assert _snapshot(connection) == before
        assert _retained_rows(connection) == retained
    _upgrade(migration, ARCHIVE_HEAD)
    with migration.connect() as connection:
        assert _version(connection) == [ARCHIVE_HEAD]
        assert _retained_rows(connection) == retained
        _assert_current_indexes(connection)
        upgraded = _snapshot(connection)
        _assert_archive_catalog(before, upgraded)
    _upgrade(migration, ARCHIVE_HEAD)
    with migration.connect() as connection:
        assert _snapshot(connection) == upgraded
        assert _retained_rows(connection) == retained
    _assert_push_successor(migration, scripts, upgraded, retained, clinic)


def _assert_push_successor(migration, scripts, before, retained, clinic):
    target = scripts / "versions" / f"{PUSH_HEAD}.py"
    original = target.read_text(encoding="utf-8")
    marker = "\ndef downgrade() -> None:"
    assert original.count(marker) == 1
    target.write_text(
        original.replace(marker, '\n    op.execute("SELECT 1 / 0")\n' + marker),
        encoding="utf-8",
    )
    with pytest.raises(DBAPIError) as rejected:
        _upgrade(migration, PUSH_HEAD, scripts)
    assert rejected.value.orig.sqlstate == "22012"
    with migration.connect() as connection:
        assert _snapshot(connection) == before
        assert _retained_rows(connection) == retained
    _upgrade(migration, PUSH_HEAD)
    with migration.connect() as connection:
        assert _version(connection) == [PUSH_HEAD]
        assert _retained_rows(connection) == retained
        assert connection.scalar(text("SELECT count(*) FROM public.push_attempts")) == 0
        assert (
            connection.scalar(
                text("SELECT count(*) FROM public.doctor_device_subscriptions")
            )
            == 0
        )
        _assert_current_indexes(connection)
        upgraded = _snapshot(connection)
        for index in (1, 2, 8, 9, 10):
            assert set(before[index]) <= set(upgraded[index])
        for index in (3, 5, 6):
            assert before[index] == upgraded[index]
        assert {
            row[0]
            for row in set(upgraded[8]) - set(before[8])
            if not row[0].startswith("RI_ConstraintTrigger_")
        } == {"b24_revoke_suspended_devices"}
        assert before[11:] == upgraded[11:]
        old_funcs = {r[0]: r[1:] for r in before[4]}
        new_funcs = {r[0]: r[1:] for r in upgraded[4]}
        assert old_funcs.keys() <= new_funcs.keys()
        assert [name for name in old_funcs if old_funcs[name] != new_funcs[name]] == [
            "f01_register_proof(bytea,text,bytea,bytea)"
        ]
        assert {
            name
            for name in new_funcs.keys() - old_funcs.keys()
            if not name.startswith(("b24_", "f01_b24_"))
        } == {"f01_register_proof_before_b24(bytea,text,bytea,bytea)"}
        old_private = {r[0]: r[1:] for r in before[7]}
        new_private = {r[0]: r[1:] for r in upgraded[7]}
        assert old_private.keys() == new_private.keys()
        assert [
            name for name in old_private if old_private[name] != new_private[name]
        ] == ["route_purpose"]
    _upgrade(migration, PUSH_HEAD)
    with migration.connect() as connection:
        assert _snapshot(connection) == upgraded
        assert _retained_rows(connection) == retained
    _assert_metrics_successor(migration, scripts, upgraded, retained, clinic)


def _assert_metrics_successor(migration, scripts, before, retained, clinic):
    target = scripts / "versions" / f"{METRICS_HEAD}.py"
    original = target.read_text(encoding="utf-8")
    marker = "\ndef downgrade() -> None:"
    assert original.count(marker) == 1
    target.write_text(
        original.replace(marker, '\n    op.execute("SELECT 1 / 0")\n' + marker),
        encoding="utf-8",
    )
    with pytest.raises(DBAPIError) as rejected:
        _upgrade(migration, METRICS_HEAD, scripts)
    assert rejected.value.orig.sqlstate == "22012"
    with migration.connect() as connection:
        assert _snapshot(connection) == before
        assert _retained_rows(connection) == retained
    _upgrade(migration, METRICS_HEAD)
    with migration.connect() as connection:
        assert _version(connection) == [METRICS_HEAD]
        assert _retained_rows(connection) == retained
        _assert_current_indexes(connection)
        upgraded = _snapshot(connection)
        _assert_metrics_catalog(before, upgraded)
    _upgrade(migration, METRICS_HEAD)
    with migration.connect() as connection:
        assert _snapshot(connection) == upgraded
        assert _retained_rows(connection) == retained
    _assert_worker_successors(migration, scripts, upgraded, retained, clinic)


def _assert_worker_successors(migration, scripts, before, retained, clinic):
    discovery_head = "0084_b27_worker_integrations"
    _upgrade(migration, discovery_head)
    with migration.connect() as connection:
        discovery = _snapshot(connection)
        assert _retained_rows(connection) == retained
    cleanup = "f01_b27_cleanup_selections(uuid,uuid,integer,integer)"
    push = "f01_b27_push_selections(uuid,uuid,integer)"

    # Function identity output includes spaces between argument types.
    def functions(snapshot):
        return {row[0].replace(" ", ""): row[1:] for row in snapshot[4]}

    assert before[1:4] == discovery[1:4]
    assert before[5:] == discovery[5:]
    old, added = functions(before), functions(discovery)
    assert added.keys() - old.keys() == {cleanup, push}
    assert all(added[name] == value for name, value in old.items())

    recovery_head = "0085_b27_cleanup_recovery"
    target = scripts / "versions" / f"{recovery_head}.py"
    original = target.read_text(encoding="utf-8")
    marker = "\ndef downgrade() -> None:"
    assert original.count(marker) == 1
    target.write_text(
        original.replace(marker, '\n    op.execute("SELECT 1 / 0")\n' + marker),
        encoding="utf-8",
    )
    with pytest.raises(DBAPIError) as rejected:
        _upgrade(migration, recovery_head, scripts)
    assert rejected.value.orig.sqlstate == "22012"
    with migration.connect() as connection:
        assert _snapshot(connection) == discovery
        assert _retained_rows(connection) == retained
    _upgrade(migration, recovery_head)
    with migration.connect() as connection:
        assert _version(connection) == [recovery_head]
        assert _retained_rows(connection) == retained
        recovered = _snapshot(connection)
        assert discovery[1:4] == recovered[1:4]
        assert discovery[5:] == recovered[5:]
        new = functions(recovered)
        assert new.keys() == added.keys()
        assert [name for name in added if added[name] != new[name]] == [cleanup]
        assert new[cleanup][:-1] == added[cleanup][:-1]
        assert "claimant_id uuid" in new[cleanup][-1]
    _upgrade(migration, recovery_head)
    with migration.connect() as connection:
        assert _snapshot(connection) == recovered
        assert _retained_rows(connection) == retained
    target = scripts / "versions" / f"{PREFLIGHT_HEAD}.py"
    original = target.read_text(encoding="utf-8")
    assert original.count(marker) == 1
    target.write_text(
        original.replace(marker, '\n    op.execute("SELECT 1 / 0")\n' + marker),
        encoding="utf-8",
    )
    with pytest.raises(DBAPIError) as rejected:
        _upgrade(migration, PREFLIGHT_HEAD, scripts)
    assert rejected.value.orig.sqlstate == "22012"
    with migration.connect() as connection:
        assert _snapshot(connection) == recovered
        assert _retained_rows(connection) == retained
    _upgrade(migration, PREFLIGHT_HEAD)
    with migration.connect() as connection:
        assert _version(connection) == [PREFLIGHT_HEAD]
        assert _retained_rows(connection) == retained
        preflight = _snapshot(connection)
        assert recovered[1:4] == preflight[1:4]
        assert recovered[5:] == preflight[5:]
        final = functions(preflight)
        assert final.keys() - new.keys() == {
            "f01_b27_preflight_selections(uuid,uuid,integer)"
        }
        assert all(final[name] == value for name, value in new.items())
    _upgrade(migration, PREFLIGHT_HEAD)
    with migration.connect() as connection:
        assert _snapshot(connection) == preflight
        assert _retained_rows(connection) == retained
    _assert_f7_successor(migration, scripts, preflight, retained)
    # A genuine signed admission receipt created at 0087 must replay at 0088.
    _success(clinic, clinic.owner, "capacity", body=_capacity_body(clinic, 10))
    # Admission only accepts today's or an earlier case; a future queue date is
    # rejected by the presence guard.
    waiting = waiting_case(clinic)
    status, lane_reply = queue_request(
        clinic,
        clinic.owner,
        method="GET",
        path="/v1/queue",
        purpose="QUEUE_READ",
        query={"date": waiting["service_date"], "lane": waiting["lane"]},
    )
    assert status == 200, lane_reply
    admit = admit_body(clinic, waiting, physical_presence_confirmed=True)
    # Adapt to the live clinic state: an occupied examination slot needs a
    # fresh case-specific Doctor confirmation, and a non-head case a reason.
    if lane_reply["data"]["active_in_examination_count"] > 0:
        admit["confirmation_id"] = _issue(clinic, waiting)["id"]
    if admit["expected_head_appointment_id"] != waiting["appointment_id"]:
        admit["non_head_reason"] = "Synthetic migration replay case"
    admit_key = str(uuid4())
    status, admitted = admit_request(clinic, clinic.owner, admit, admit_key)
    assert status == 200, admitted
    with migration.connect() as connection:
        f7 = _snapshot(connection)
        retained_now = _retained_rows(connection)
    _assert_u05_successor(migration, scripts, f7, retained_now)
    assert admit_request(clinic, clinic.owner, admit, admit_key) == (200, admitted)


def _f7_security_catalog(connection):
    return (
        connection.execute(
            text("""
            SELECT rolname, rolsuper, rolinherit, rolcreaterole, rolcreatedb,
                   rolcanlogin, rolreplication, rolbypassrls, rolconnlimit,
                   rolvaliduntil, rolconfig
            FROM pg_roles ORDER BY rolname
        """)
        ).all(),
        connection.execute(
            text("""
            SELECT roleid, member, grantor, admin_option, inherit_option, set_option
            FROM pg_auth_members ORDER BY roleid, member, grantor
        """)
        ).all(),
        connection.execute(
            text("""
            SELECT tablename, policyname, permissive, roles::text, cmd, qual, with_check
            FROM pg_policies WHERE schemaname='f01_private' ORDER BY tablename, policyname
        """)
        ).all(),
    )


def _assert_f7_catalog(connection):
    assert connection.execute(
        text("""
        SELECT r.rolname, r.rolsuper, r.rolbypassrls, p.prosecdef,
               p.proconfig, pg_get_function_result(p.oid)
        FROM pg_proc p JOIN pg_roles r ON r.oid=p.proowner
        WHERE p.oid='public.f01_appointment_collection_patient_names(uuid[])'::regprocedure
    """)
    ).one() == (
        "carepulse_migration",
        False,
        False,
        True,
        ["search_path=pg_catalog, pg_temp"],
        "TABLE(appointment_id uuid, patient_name text)",
    )
    assert connection.execute(
        text("""
        SELECT r.rolname, acl.privilege_type, acl.is_grantable
        FROM pg_proc p CROSS JOIN LATERAL aclexplode(p.proacl) acl
        LEFT JOIN pg_roles r ON r.oid=acl.grantee
        WHERE p.oid='public.f01_appointment_collection_patient_names(uuid[])'::regprocedure
        ORDER BY r.rolname
    """)
    ).all() == [
        ("carepulse_api", "EXECUTE", False),
        ("carepulse_migration", "EXECUTE", False),
    ]
    assert connection.scalars(
        text("""
        SELECT r.rolname FROM pg_roles r
        WHERE NOT r.rolsuper AND has_function_privilege(
            r.oid, 'public.f01_appointment_collection_patient_names(uuid[])', 'EXECUTE'
        )
        ORDER BY r.rolname
    """)
    ).all() == ["carepulse_api", "carepulse_migration"]
    assert connection.execute(
        text("""
        SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity,
               has_table_privilege('carepulse_migration', c.oid, 'SELECT'),
               EXISTS (
                   SELECT 1 FROM pg_policies p
                   WHERE p.schemaname='public' AND p.tablename=c.relname
                   AND 'carepulse_migration' = ANY(p.roles)
                   AND p.cmd IN ('ALL', 'SELECT') AND p.qual='true'
               )
        FROM pg_class c WHERE c.oid IN (
            'public.appointments'::regclass, 'public.patients'::regclass
        ) ORDER BY c.relname
    """)
    ).all() == [
        ("appointments", True, True, True, True),
        ("patients", True, True, True, True),
    ]


def _assert_f7_successor(migration, scripts, before, retained):
    with migration.connect() as connection:
        security = _f7_security_catalog(connection)
    target = scripts / "versions" / f"{F7_HEAD}.py"
    original = target.read_text(encoding="utf-8")
    marker = "\ndef downgrade() -> None:"
    assert original.count(marker) == 1
    target.write_text(
        original.replace(marker, '\n    op.execute("SELECT 1 / 0")\n' + marker),
        encoding="utf-8",
    )
    with pytest.raises(DBAPIError) as rejected:
        _upgrade(migration, F7_HEAD, scripts)
    assert rejected.value.orig.sqlstate == "22012"
    with migration.connect() as connection:
        assert _snapshot(connection) == before
        assert _retained_rows(connection) == retained
        assert _f7_security_catalog(connection) == security
    _upgrade(migration, F7_HEAD)
    with migration.connect() as connection:
        assert _version(connection) == [F7_HEAD]
        assert _retained_rows(connection) == retained
        assert _f7_security_catalog(connection) == security
        after = _snapshot(connection)
        assert after[1:4] == before[1:4]
        assert after[5:] == before[5:]
        assert {row[0] for row in after[4]} - {row[0] for row in before[4]} == {
            F7_SIGNATURE,
        }
        assert [row for row in after[4] if row[0] != F7_SIGNATURE] == before[4]
        _assert_f7_catalog(connection)
    _upgrade(migration, F7_HEAD)
    with migration.connect() as connection:
        assert _snapshot(connection) == after
        assert _retained_rows(connection) == retained
        assert _f7_security_catalog(connection) == security
        _assert_f7_catalog(connection)


def _assert_u05_catalog(connection):
    assert connection.execute(
        text("""
        SELECT r.rolname, r.rolsuper, r.rolbypassrls, p.prosecdef,
               p.proconfig, pg_get_function_result(p.oid)
        FROM pg_proc p JOIN pg_roles r ON r.oid=p.proowner
        WHERE p.oid='public.f01_b14_revocable()'::regprocedure
    """)
    ).one() == (
        "carepulse_migration",
        False,
        False,
        True,
        ["search_path=pg_catalog, pg_temp", "TimeZone=UTC"],
        "jsonb",
    )
    assert connection.execute(
        text("""
        SELECT r.rolname, acl.privilege_type, acl.is_grantable
        FROM pg_proc p CROSS JOIN LATERAL aclexplode(p.proacl) acl
        LEFT JOIN pg_roles r ON r.oid=acl.grantee
        WHERE p.oid='public.f01_b14_revocable()'::regprocedure
        ORDER BY r.rolname
    """)
    ).all() == [
        ("carepulse_api", "EXECUTE", False),
        ("carepulse_migration", "EXECUTE", False),
    ]
    assert connection.scalars(
        text("""
        SELECT r.rolname FROM pg_roles r
        WHERE NOT r.rolsuper AND has_function_privilege(
            r.oid, 'public.f01_b14_revocable()', 'EXECUTE'
        ) ORDER BY r.rolname
    """)
    ).all() == ["carepulse_api", "carepulse_migration"]
    wrapper = "public.f01_register_proof(bytea,text,bytea,bytea)"
    assert connection.execute(
        text("""
        SELECT r.rolname, p.prosecdef, p.proconfig
        FROM pg_proc p JOIN pg_roles r ON r.oid=p.proowner
        WHERE p.oid=to_regprocedure(:signature)
    """),
        {"signature": wrapper},
    ).one() == (
        "carepulse_identity_owner",
        True,
        ["search_path=pg_catalog, pg_temp"],
    )
    assert connection.execute(
        text("""
        SELECT r.rolname, acl.privilege_type, acl.is_grantable
        FROM pg_proc p CROSS JOIN LATERAL aclexplode(p.proacl) acl
        LEFT JOIN pg_roles r ON r.oid=acl.grantee
        WHERE p.oid=to_regprocedure(:signature) ORDER BY r.rolname
    """),
        {"signature": wrapper},
    ).all() == [
        ("carepulse_gate", "EXECUTE", False),
        ("carepulse_identity_owner", "EXECUTE", False),
    ]
    assert connection.scalars(
        text("""
        SELECT r.rolname FROM pg_roles r
        WHERE NOT r.rolsuper AND has_function_privilege(r.oid, :signature, 'EXECUTE')
        ORDER BY r.rolname
    """),
        {"signature": wrapper},
    ).all() == ["carepulse_gate", "carepulse_identity_owner"]
    predecessor = "public.f01_register_proof_before_u05(bytea,text,bytea,bytea)"
    assert connection.scalars(
        text("""
        SELECT r.rolname FROM pg_roles r
        WHERE NOT r.rolsuper AND has_function_privilege(r.oid, :signature, 'EXECUTE')
        ORDER BY r.rolname
    """),
        {"signature": predecessor},
    ).all() == ["carepulse_identity_owner"]
    route = connection.scalar(
        text("""
        SELECT pg_get_functiondef(p.oid) FROM pg_proc p
        JOIN pg_namespace n ON n.oid=p.pronamespace
        WHERE n.nspname='f01_private' AND p.proname='route_purpose' AND p.pronargs=2
    """)
    )
    assert (
        "WHEN p_method='GET' AND p_path='/v1/queue/admission-confirmations/revocable' "
        "THEN 'QUEUE_CONFIRMATION_DISCOVERY'" in " ".join(route.split())
    )
    authority = connection.scalar(
        text("SELECT pg_get_functiondef('public.f01_b14_authority()'::regprocedure)")
    )
    assert (
        "OR (r.purpose = 'QUEUE_CONFIRMATION_DISCOVERY' AND r.role = 'DOCTOR_OWNER')"
        in " ".join(authority.split())
    )


def _assert_u05_snapshot(before, after):
    assert after[1:4] == before[1:4]
    assert after[5] == before[5]
    assert after[6] == before[6]
    assert after[8:] == before[8:]
    old = {row[0]: row[1:] for row in before[4]}
    new = {row[0]: row[1:] for row in after[4]}
    assert old.keys() <= new.keys()
    assert new.keys() - old.keys() == {
        "f01_b14_revocable()",
        "f01_register_proof_before_u05(bytea,text,bytea,bytea)",
    }
    assert [name for name in old if old[name] != new[name]] == [
        "f01_b14_authority()",
        "f01_register_proof(bytea,text,bytea,bytea)",
    ]
    old_private = {row[0]: row[1:] for row in before[7]}
    new_private = {row[0]: row[1:] for row in after[7]}
    assert old_private.keys() == new_private.keys()
    assert [name for name in old_private if old_private[name] != new_private[name]] == [
        "route_purpose"
    ]
    assert old_private["route_purpose"][:2] == new_private["route_purpose"][:2]


def _assert_u05_successor(migration, scripts, before, retained):
    target = scripts / "versions" / f"{HEAD}.py"
    original = target.read_text(encoding="utf-8")
    marker = "\ndef downgrade() -> None:"
    assert original.count(marker) == 1
    target.write_text(
        original.replace(marker, '\n    op.execute("SELECT 1 / 0")\n' + marker),
        encoding="utf-8",
    )
    with pytest.raises(DBAPIError) as rejected:
        _upgrade(migration, HEAD, scripts)
    assert rejected.value.orig.sqlstate == "22012"
    with migration.connect() as connection:
        assert _version(connection) == [F7_HEAD]
        assert _snapshot(connection) == before
        assert _retained_rows(connection) == retained
        assert (
            connection.scalar(
                text("SELECT to_regprocedure('public.f01_b14_revocable()')")
            )
            is None
        )
    _upgrade(migration, HEAD)
    with migration.connect() as connection:
        assert _version(connection) == [HEAD]
        assert _retained_rows(connection) == retained
        _assert_u05_catalog(connection)
        upgraded = _snapshot(connection)
        _assert_u05_snapshot(before, upgraded)
    _upgrade(migration, HEAD)
    with migration.connect() as connection:
        assert _snapshot(connection) == upgraded
        assert _retained_rows(connection) == retained
    # Forward-only: the successor refuses a downgrade and leaves no partial DDL.
    with pytest.raises(RuntimeError, match="forward-only"):
        _downgrade(migration, F7_HEAD)
    with migration.connect() as connection:
        assert _version(connection) == [HEAD]
        assert _snapshot(connection) == upgraded
        assert _retained_rows(connection) == retained


def _assert_metrics_catalog(before, after):
    for index in (1, 2, 3, 5, 8, 10):
        assert before[index] == after[index]
    assert before[11:] == after[11:]
    for index, expected in (
        (6, {"report_trends_max_days", "report_throughput_max_seconds"}),
        (
            9,
            {
                "policy_report_trends_max_days_check",
                "policy_report_throughput_max_seconds_check",
            },
        ),
    ):
        assert set(before[index]) <= set(after[index])
        name_index = 1 if index == 6 else 2
        assert {
            row[name_index] for row in set(after[index]) - set(before[index])
        } == expected
    old_public = {row[0]: row[1:] for row in before[4]}
    new_public = {row[0]: row[1:] for row in after[4]}
    assert old_public.keys() <= new_public.keys()
    assert new_public.keys() - old_public.keys() == {
        "f01_register_proof_before_b26(bytea,text,bytea,bytea)",
        "f01_b26_scope()",
        "b26_bucket(date,text)",
        "f01_b26_report()",
    }
    assert [key for key in old_public if old_public[key] != new_public[key]] == [
        "f01_register_proof(bytea,text,bytea,bytea)"
    ]
    old_private = {row[0]: row[1:] for row in before[7]}
    new_private = {row[0]: row[1:] for row in after[7]}
    assert old_private.keys() <= new_private.keys()
    assert new_private.keys() - old_private.keys() == {
        "b26_date",
        "b26_instant",
        "b26_selectors",
    }
    assert [key for key in old_private if old_private[key] != new_private[key]] == [
        "route_purpose"
    ]


def _assert_archive_catalog(before, after):
    assert after[2:4] == before[2:4]
    assert after[5] == before[5]
    assert after[10:] == before[10:]
    old = {(r[0], r[1]): r[2:] for r in before[1]}
    new = {(r[0], r[1]): r[2:] for r in after[1]}
    added = ("patients", "f01_b05_archived_registry_read")
    updated = ("patients", "f01_api_update")
    assert new.keys() - old.keys() == {added}
    assert old.keys() <= new.keys()
    assert [key for key in old if old[key] != new[key]] == [updated]
    assert old[updated][:-1] == new[updated][:-1]
    old_funcs = {r[0]: r[1:] for r in before[4]}
    new_funcs = {r[0]: r[1:] for r in after[4]}
    assert old_funcs.keys() == new_funcs.keys()
    changed = [name for name in old_funcs if old_funcs[name] != new_funcs[name]]
    assert changed == ["f01_guard_patient_operation()"]
    assert old_funcs[changed[0]][:-1] == new_funcs[changed[0]][:-1]
    for index, names, name_index in (
        (6, {"patient_lifecycle_revision", "patient_lifecycle_audited"}, 1),
        (
            7,
            {
                "capture_patient_lifecycle",
                "guard_patient_lifecycle_audit",
                "assert_patient_lifecycle_audit",
            },
            0,
        ),
        (
            8,
            {
                "f01_capture_patient_lifecycle",
                "f01_stamp_patient_lifecycle_audit",
                "f01_guard_patient_lifecycle_audit",
                "f01_patient_lifecycle_audit_committed",
            },
            0,
        ),
        (9, {"f01_patient_lifecycle_audit_committed"}, 2),
    ):
        assert set(before[index]) <= set(after[index])
        assert {r[name_index] for r in set(after[index]) - set(before[index])} == names
