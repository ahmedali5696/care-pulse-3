"""T051: current-head metadata privileges and pooled rollback isolation."""

from uuid import UUID, uuid4

import pytest
from carepulse.config import file_policy_digest
from carepulse.patients.contracts import CreatePatient
from carepulse.patients.service import register_patient
from runtime_identity_fixture import signed_test_transaction
from sqlalchemy import text
from test_database import admin as admin  # noqa: PLC0414
from test_database import disposable_project as disposable_project  # noqa: PLC0414
from test_database import empty_database as empty_database  # noqa: PLC0414
from test_f01_grants_migration import _upgrade
from test_patients import PATIENT
from test_patients import patient_backend as patient_backend  # noqa: PLC0414
from test_request_boundary import boundary_data as boundary_data  # noqa: PLC0414
from test_w3_boundary_security import _assert_unbound
from test_w3_queue_scope import _visible_ids
from test_w4_file_migration import role_engine as role_engine  # noqa: PLC0414
from test_w4_file_persistence import PROJECTIONS, TABLES, _attachment, _snapshot
from test_w4_file_persistence import file_clinic as file_clinic  # noqa: PLC0414


@pytest.fixture(autouse=True)
def current_head(role_engine):
    # Unrestricted RLS probes must run against the two-tenant fixture, not
    # expire their signed authority scanning unrelated accumulated suites.
    # Reuse the isolated actual-login database with its provisioned F-01 gate.
    migration = role_engine("carepulse_migration")
    try:
        _upgrade(migration, "head")
    finally:
        migration.dispose()


def test_current_metadata_force_rls_public_and_role_membership(role_engine):
    for role in ("carepulse_web", "carepulse_worker"):
        engine = role_engine(role)
        try:
            with engine.connect() as connection:
                assert connection.execute(
                    text("""SELECT session_user, current_user, rolsuper,
                        rolcreatedb, rolcreaterole, rolreplication, rolbypassrls,
                        rolinherit, rolcanlogin FROM pg_roles WHERE rolname=session_user""")
                ).one() == (role, role, *([False] * 6), True)
                assert (
                    connection.scalar(
                        text("""SELECT count(*) FROM pg_auth_members
                    WHERE member=(SELECT oid FROM pg_roles WHERE rolname=session_user)""")
                    )
                    == 0
                )
        finally:
            engine.dispose()

    engine = role_engine("carepulse_api")
    try:
        with engine.connect() as connection:
            assert connection.scalar(text("SELECT session_user")) == "carepulse_api"
            assert connection.execute(
                text("""SELECT relname, relrowsecurity, relforcerowsecurity
                FROM pg_class WHERE relnamespace='public'::regnamespace
                AND relname=ANY(:tables) ORDER BY relname"""),
                {"tables": list(TABLES)},
            ).all() == [(name, True, True) for name in sorted(TABLES)]
            assert (
                connection.execute(
                    text("""SELECT c.relname,p.privilege FROM pg_class c
                CROSS JOIN (VALUES ('SELECT'),('INSERT'),('UPDATE'),('DELETE'),
                ('TRUNCATE'),('REFERENCES'),('TRIGGER')) p(privilege)
                WHERE c.relnamespace='public'::regnamespace AND c.relname=ANY(:tables)
                AND (has_table_privilege('public',c.oid,p.privilege)
                    OR CASE WHEN p.privilege IN ('SELECT','INSERT','UPDATE','REFERENCES')
                        THEN has_any_column_privilege('public',c.oid,p.privilege) ELSE false END)"""),
                    {"tables": list(TABLES)},
                ).all()
                == []
            )
            for projection in PROJECTIONS:
                assert connection.execute(
                    text("""SELECT pg_get_userbyid(proowner),
                    prosecdef,proconfig,has_function_privilege('public',oid,'EXECUTE'),
                    has_function_privilege(session_user,oid,'EXECUTE')
                    FROM pg_proc WHERE oid=to_regprocedure(:signature)"""),
                    {"signature": f"public.{projection}()"},
                ).one() == (
                    "carepulse_identity_owner",
                    True,
                    ["search_path=pg_catalog, pg_temp"],
                    False,
                    True,
                )
    finally:
        engine.dispose()


def _metadata(clinic, actor, attachment, pid):
    with signed_test_transaction(
        clinic,
        actor,
        method="GET",
        path=f"/v1/attachments/{attachment}",
        purpose="ATTACHMENT_READ",
        query=f"policy_digest={file_policy_digest(clinic.config.policy)}",
    ) as (connection, _):
        assert connection.execute(
            text("SELECT pg_backend_pid(),session_user,public.f01_org()")
        ).one() == (pid, "carepulse_api", actor.organization_id)
        projection = connection.execute(
            text("SELECT * FROM public.f01_d10_attachment_metadata()")
        )
        assert set(projection.keys()) == {
            "id",
            "patient_id",
            "visit_id",
            "attachment_class",
            "state",
            "generation",
            "revision",
        }
        return projection.mappings().all()


def test_pool_rollback_preserves_two_tenant_metadata_and_domain(file_clinic):
    fixture = file_clinic
    clinic = fixture.clinic
    own = _attachment(fixture)
    foreign = _attachment(
        fixture,
        organization_id=clinic.other,
        patient_id=fixture.patients[clinic.other][0],
        uploader_id=UUID(fixture.foreign.staff_id),
    )
    before = _snapshot(fixture)
    with clinic.runtime.connect() as connection:
        pid = connection.scalar(text("SELECT pg_backend_pid()"))
        _assert_unbound(connection, pid)
    assert [row["id"] for row in _metadata(clinic, clinic.owner, own, pid)] == [own]
    assert _metadata(clinic, clinic.owner, foreign, pid) == []
    assert [row["id"] for row in _metadata(clinic, fixture.foreign, foreign, pid)] == [
        foreign
    ]
    with clinic.runtime.connect() as connection:
        _assert_unbound(connection, pid)

    key = str(uuid4())
    expected_foreign = {str(patient) for patient in fixture.patients[clinic.other]}
    with signed_test_transaction(
        clinic,
        fixture.foreign,
        method="GET",
        path="/v1/patients",
        purpose="PATIENT_REGISTRY",
    ) as (connection, _):
        assert connection.scalar(text("SELECT pg_backend_pid()")) == pid
        assert _visible_ids(connection, "patients") == expected_foreign
    with (
        pytest.raises(RuntimeError, match="Synthetic D12 rollback"),
        signed_test_transaction(
            clinic,
            fixture.foreign,
            method="POST",
            path="/v1/patients",
            purpose="PATIENT_REGISTRY",
            body=PATIENT,
            key=key,
        ) as (connection, actor),
    ):
        assert connection.scalar(text("SELECT pg_backend_pid()")) == pid
        assert _visible_ids(connection, "patients") == set()
        created = register_patient(
            connection, actor, CreatePatient.model_validate(PATIENT), key
        )
        visible = _visible_ids(connection, "patients")
        assert connection.scalar(text("SELECT public.f01_org()")) == (
            fixture.foreign.organization_id
        )
        assert visible == {created["id"]}
        assert _snapshot(fixture) == before
        raise RuntimeError("Synthetic D12 rollback")

    with clinic.runtime.connect() as connection:
        _assert_unbound(connection, pid)
    with signed_test_transaction(
        clinic,
        clinic.owner,
        method="GET",
        path="/v1/patients",
        purpose="PATIENT_REGISTRY",
    ) as (connection, _):
        assert connection.scalar(text("SELECT pg_backend_pid()")) == pid
        assert _visible_ids(connection, "patients") == {
            str(patient) for patient in fixture.patients[clinic.tenant]
        }
    assert [row["id"] for row in _metadata(clinic, clinic.owner, own, pid)] == [own]
    with clinic.runtime.connect() as connection:
        _assert_unbound(connection, pid)
    assert _snapshot(fixture) == before
