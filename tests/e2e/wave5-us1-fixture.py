"""Disposable U-01 fixtures: shared source throttle isolation and expired invitation."""

import argparse
import json
import os
import re
import secrets
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlencode
from uuid import UUID, uuid4

import psycopg


def verify_disposable_project():
    project = os.environ.get("CP_CI_PROJECT", "")
    if (
        os.environ.get("CI") != "true"
        or os.environ.get("CP_ENV") != "test"
        or os.environ.get("CP_SYNTHETIC_TEST_PROFILE") != "true"
        or not re.fullmatch(r"carepulse-ci-[0-9]+-[0-9]+", project)
        or os.environ.get("COMPOSE_PROJECT_NAME") != project
    ):
        raise ValueError("Unverified disposable CI environment")
    config = json.loads(Path(os.environ["CP_COMPOSE_CONFIG_PATH"]).read_text())
    services = config["services"]
    if (
        config["name"] != project
        or services["db"]["environment"]["POSTGRES_DB"] != "carepulse"
        or services["db"].get("ports")
        or services["api"].get("ports")
    ):
        raise ValueError("Unverified disposable network")


def expired_invite(connection, args):
    # The existing backend proof test seeds an already-expired invitation; no
    # live proof is altered and the actual BFF still performs rejection.
    authority = connection.execute(
        """SELECT count(*) FROM public.staff_accounts o
             JOIN public.staff_accounts r ON r.organization_id = o.organization_id
             WHERE o.id = %s AND o.organization_id = %s
               AND o.verified_email = 'wave5-owner@example.invalid'
               AND o.role = 'DOCTOR_OWNER' AND o.enabled AND o.verified
               AND r.id = %s AND r.verified_email = %s
               AND r.role = 'RECEPTIONIST' AND NOT r.verified""",
        (args.owner, args.organization, args.staff, args.recipient),
    ).fetchone()
    if authority != (1,) or args.recipient != "wave5-expired@example.invalid":
        raise ValueError("Unverified synthetic staff fixture")
    invitation, proof = uuid4(), secrets.token_urlsafe(32)
    connection.execute(
        """INSERT INTO public.invitations
             (id, organization_id, staff_id, purpose, target_email,
              proof_digest, issued_at, expires_at, issued_by_staff_id)
           VALUES (%s, %s, %s, 'RECEPTIONIST', %s, %s,
                   clock_timestamp() - interval '20 minutes',
                   clock_timestamp() - interval '1 minute', %s)""",
        (
            invitation,
            args.organization,
            args.staff,
            args.recipient,
            sha256(proof.encode()).hexdigest(),
            args.owner,
        ),
    )
    return "http://127.0.0.1:3000/auth/invite-accept#" + urlencode(
        {
            "organization_id": str(args.organization),
            "proof_reference": str(invitation),
            "proof": proof,
        }
    )


def enable_walk_in(connection, args):
    # Append one immutable SCHEDULE successor with walk-in enabled for the
    # independently provisioned U-04 clinic, mirroring the W3 intake fixture.
    # The upstream B-07 writer cannot toggle this flag (U-08 owns that surface).
    authority = connection.execute(
        """SELECT count(*) FROM public.staff_accounts s
           WHERE s.organization_id = %s AND s.verified_email = 'wave5-us4-owner@example.invalid'
             AND s.role = 'DOCTOR_OWNER' AND s.enabled AND s.verified""",
        (args.organization,),
    ).fetchone()
    if authority != (1,):
        raise ValueError("Unverified synthetic U-04 fixture")
    connection.execute(
        "SELECT set_config('app.organization_id', %s, true)", (str(args.organization),)
    )
    head = connection.execute(
        """SELECT h.current_version, v.payload FROM public.clinic_policy_heads h
           JOIN public.clinic_policy_versions v
             ON (v.organization_id, v.kind, v.version) = (h.organization_id, h.kind, h.current_version)
           WHERE h.organization_id = %s AND h.kind = 'SCHEDULE' FOR UPDATE OF h""",
        (args.organization,),
    ).fetchone()
    if head is None:
        raise ValueError("Unverified synthetic U-04 fixture")
    current_version, payload = head
    successor = dict(payload)
    successor["routine_walk_in_enabled"] = True
    connection.execute(
        """INSERT INTO public.clinic_policy_versions
             (organization_id, kind, version, payload, created_by_staff_id)
           VALUES (%s, 'SCHEDULE', %s, %s::jsonb, NULL)""",
        (args.organization, current_version + 1, json.dumps(successor)),
    )
    connection.execute(
        """INSERT INTO public.clinic_schedule_intervals
             (organization_id, policy_version, interval_kind, weekday, service_date, starts_at, ends_at)
           SELECT organization_id, %s, interval_kind, weekday, service_date, starts_at, ends_at
           FROM public.clinic_schedule_intervals
           WHERE organization_id = %s AND policy_kind = 'SCHEDULE' AND policy_version = %s""",
        (current_version + 1, args.organization, current_version),
    )
    connection.execute(
        """INSERT INTO public.clinic_schedule_holidays
             (organization_id, policy_version, service_date)
           SELECT organization_id, %s, service_date FROM public.clinic_schedule_holidays
           WHERE organization_id = %s AND policy_kind = 'SCHEDULE' AND policy_version = %s
           ON CONFLICT DO NOTHING""",
        (current_version + 1, args.organization, current_version),
    )
    connection.execute(
        """UPDATE public.clinic_policy_heads
           SET current_version = %s, revision = revision + 1
           WHERE organization_id = %s AND kind = 'SCHEDULE'""",
        (current_version + 1, args.organization),
    )
    return "WALK_IN_ENABLED"


def assert_booked_only(connection, args):
    # Scope the read-only persistence witness to the independently provisioned U-03 clinic.
    witness = connection.execute(
        """SELECT a.status,
                  (SELECT count(*) FROM public.visits v
                   WHERE v.organization_id = a.organization_id AND v.appointment_id = a.id),
                  (SELECT count(*) FROM public.queue_entries q
                   WHERE q.organization_id = a.organization_id AND q.appointment_id = a.id)
           FROM public.appointments a
           WHERE a.organization_id = %s AND a.id = %s
             AND EXISTS (SELECT 1 FROM public.staff_accounts s
                         WHERE s.organization_id = a.organization_id
                           AND s.verified_email = 'wave5-us3-owner@example.invalid'
                           AND s.role = 'DOCTOR_OWNER' AND s.enabled AND s.verified)""",
        (args.organization, args.appointment),
    ).fetchone()
    if witness != ("Booked", 0, 0):
        raise ValueError("Booking-only persistence witness failed")
    return "BOOKED_ONLY"


def observe_us3_patient_state(connection, args):
    # This later migration-role snapshot cannot establish the failed API transaction's RLS context.
    clinic = connection.execute(
        """SELECT count(*) FROM public.staff_accounts s
           WHERE s.organization_id = %s AND s.verified_email = 'wave5-us3-owner@example.invalid'
             AND s.role = 'DOCTOR_OWNER' AND s.enabled AND s.verified""",
        (args.organization,),
    ).fetchone()
    if clinic != (1,):
        raise ValueError("Unverified synthetic U-03 fixture")
    patient = connection.execute(
        """SELECT count(*) FILTER (WHERE id = %s),
                  count(*) FILTER (WHERE id = %s AND NOT archived),
                  count(*) FILTER (WHERE id = %s AND phone_normalized = '+201012345678'),
                  count(*) FILTER (WHERE NOT archived AND phone_normalized = '+201012345678')
           FROM public.patients WHERE organization_id = %s""",
        (args.patient, args.patient, args.patient, args.organization),
    ).fetchone()
    actor = connection.execute(
        """SELECT count(*) FILTER (WHERE s.id = %s),
                  count(*) FILTER (WHERE s.id = %s AND s.enabled AND s.verified
                    AND s.reset_block_operation_id IS NULL AND o.state = 'ACTIVE')
           FROM public.staff_accounts s JOIN public.organizations o ON o.id = s.organization_id
           WHERE s.organization_id = %s AND s.role = %s AND s.verified_email = %s""",
        (
            args.actor,
            args.actor,
            args.organization,
            args.role,
            "wave5-us3-owner@example.invalid"
            if args.role == "DOCTOR_OWNER"
            else "wave5-us3-receptionist@example.invalid",
        ),
    ).fetchone()
    return "US3_POST_FAILURE_DB exists={} active={} phone={} family={} actor={} enabled={}".format(
        *patient, *actor
    )


def observe_us6_clinical_audit(args):
    # Read-only durable-audit witness for U-06: clinical revision rows for
    # one synthetic visit (actor, role, exact revision and old/new values).
    with psycopg.connect(
        host="db",
        dbname="carepulse",
        user="carepulse_bootstrap",
        password=Path("/run/secrets/postgres_password").read_text().strip(),
    ) as connection:
        connection.execute("SET TRANSACTION READ ONLY")
        authority = connection.execute(
            """SELECT count(*) FROM public.staff_accounts s
               WHERE s.organization_id = %s AND s.verified_email =
                 'wave5-us6-owner@example.invalid'
                 AND s.role = 'DOCTOR_OWNER' AND s.enabled AND s.verified""",
            (args.organization,),
        ).fetchone()
        if authority != (1,):
            raise ValueError("Unverified synthetic U-06 fixture")
        rows = connection.execute(
            """SELECT revision, actor_staff_id, actor_role, old_values, new_values
               FROM public.clinical_revisions
               WHERE organization_id = %s AND visit_id = %s ORDER BY revision""",
            (args.organization, args.visit),
        ).fetchall()
    return json.dumps(
        [
            {
                "revision": revision,
                "actor_staff_id": str(actor),
                "actor_role": role,
                "old_values": old_values,
                "new_values": new_values,
            }
            for revision, actor, role, old_values, new_values in rows
        ]
    )


def marker_state(args):
    # Read-only watermark at the BFF boundary: denied marker requests must add no
    # private request row and no domain, receipt, audit or outbox effect.
    with psycopg.connect(
        host="db",
        dbname="carepulse",
        user="carepulse_bootstrap",
        password=Path("/run/secrets/postgres_password").read_text().strip(),
    ) as connection:
        connection.execute("SET TRANSACTION READ ONLY")
        authority = connection.execute(
            """SELECT count(*) FROM public.staff_accounts s
               WHERE s.organization_id = %s AND s.verified_email IN
                 ('wave5-us5-owner@example.invalid','wave5-us5-receptionist@example.invalid')""",
            (args.organization,),
        ).fetchone()
        if authority != (2,):
            raise ValueError("Unverified synthetic U-05 fixture")
        requests = connection.execute(
            "SELECT coalesce(max(id),0), count(*) FROM f01_private.requests WHERE organization_id=%s",
            (args.organization,),
        ).fetchone()
        effects = connection.execute(
            """SELECT (SELECT count(*) FROM public.queue_days WHERE organization_id=%s),
                      (SELECT count(*) FROM public.queue_entries WHERE organization_id=%s),
                      (SELECT count(*) FROM public.doctor_admission_confirmations WHERE organization_id=%s),
                      (SELECT count(*) FROM public.visits WHERE organization_id=%s),
                      (SELECT count(*) FROM public.idempotency_receipts WHERE organization_id=%s),
                      (SELECT count(*) FROM public.sensitive_audit WHERE organization_id=%s),
                      (SELECT count(*) FROM public.outbox_events WHERE organization_id=%s)""",
            (args.organization,) * 7,
        ).fetchone()
    return json.dumps(
        {"watermark": requests[0], "requests": requests[1], "effects": list(effects)}
    )


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("clear-source")
    expired = commands.add_parser("expired-invite")
    expired.add_argument("organization", type=UUID)
    expired.add_argument("owner", type=UUID)
    expired.add_argument("staff", type=UUID)
    expired.add_argument("recipient")
    booked = commands.add_parser("assert-booked-only")
    booked.add_argument("organization", type=UUID)
    booked.add_argument("appointment", type=UUID)
    observe = commands.add_parser("observe-us3-patient-state")
    observe.add_argument("organization", type=UUID)
    observe.add_argument("patient", type=UUID)
    observe.add_argument("actor", type=UUID)
    observe.add_argument("role", choices=("DOCTOR_OWNER", "RECEPTIONIST"))
    walk_in = commands.add_parser("enable-walk-in")
    walk_in.add_argument("organization", type=UUID)
    marker = commands.add_parser("marker-state")
    marker.add_argument("organization", type=UUID)
    audit = commands.add_parser("observe-us6-clinical-audit")
    audit.add_argument("organization", type=UUID)
    audit.add_argument("visit", type=UUID)
    args = parser.parse_args()
    verify_disposable_project()
    if args.command == "marker-state":
        print(marker_state(args))
        return
    if args.command == "observe-us6-clinical-audit":
        print(observe_us6_clinical_audit(args))
        return
    with psycopg.connect(
        host="db",
        dbname="carepulse",
        user="carepulse_migration",
        password=Path("/run/secrets/migration_password").read_text().strip(),
    ) as connection:
        if args.command == "clear-source":
            # Synthetic harness reset in the disposable CI database only:
            # both throttle dimensions, so repeated legitimate synthetic
            # logins in one long journey stay under the product limit.
            # Production throttle policy is unchanged.
            connection.execute(
                "DELETE FROM public.auth_login_attempts "
                "WHERE dimension IN ('source', 'identity')"
            )
            output = "SOURCE_RESET"
        elif args.command == "assert-booked-only":
            connection.execute("SET TRANSACTION READ ONLY")
            output = assert_booked_only(connection, args)
        elif args.command == "observe-us3-patient-state":
            connection.execute("SET TRANSACTION READ ONLY")
            output = observe_us3_patient_state(connection, args)
        elif args.command == "enable-walk-in":
            output = enable_walk_in(connection, args)
        else:
            output = expired_invite(connection, args)
    print(output)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, psycopg.Error):
        raise SystemExit("Synthetic U-01 fixture unavailable") from None
