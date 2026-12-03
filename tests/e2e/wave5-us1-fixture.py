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


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("clear-source")
    expired = commands.add_parser("expired-invite")
    expired.add_argument("organization", type=UUID)
    expired.add_argument("owner", type=UUID)
    expired.add_argument("staff", type=UUID)
    expired.add_argument("recipient")
    args = parser.parse_args()
    verify_disposable_project()
    with psycopg.connect(
        host="db",
        dbname="carepulse",
        user="carepulse_migration",
        password=Path("/run/secrets/migration_password").read_text().strip(),
    ) as connection:
        if args.command == "clear-source":
            connection.execute(
                "DELETE FROM public.auth_login_attempts WHERE dimension='source'"
            )
            output = "SOURCE_RESET"
        else:
            output = expired_invite(connection, args)
    print(output)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, psycopg.Error):
        raise SystemExit("Synthetic U-01 fixture unavailable") from None
