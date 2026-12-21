"""U-05 proposed Doctor-only admission-confirmation discovery (UNAPPLIED CANDIDATE).

Status: PROPOSED, unapplied and unreviewed for execution. This file is a
reviewable candidate only. Do not apply it, and do not update the CI schema
pin, inventory or docs until the exact successor and its execution are
separately approved after independent review. Its presence makes
0088_u05_confirmation_discovery the static chain head, so no
migration-dependent run may be dispatched before that approval and the
required pin/test reconciliation.

Scope: one target-scoped B-14 read for the issuing Doctor. It deliberately
does not broaden public.f01_b14_usable(), which remains an admission handoff
filtered by admission mode and Pause. The existing revoke writer keeps its
locked issuer/state/control-revision checks.
"""

from alembic import op

revision = "0088_u05_confirmation_discovery"
down_revision = "0087_f7_collection_names"
branch_labels = None
depends_on = None


def _rewrite(signature: str, marker: str, replacement: str) -> None:
    connection = op.get_bind()
    definition = connection.exec_driver_sql(
        f"SELECT pg_get_functiondef('{signature}'::regprocedure)"
    ).scalar_one()
    if definition.count(marker) != 1:
        raise RuntimeError(f"Missing unique U-05 marker in {signature}")
    connection.exec_driver_sql(
        definition.replace(marker, replacement),
        execution_options={"no_parameters": True},
    )


def _identity() -> None:
    op.execute("GRANT CREATE ON SCHEMA public TO carepulse_identity_owner")
    op.execute("SET LOCAL ROLE carepulse_identity_owner")

    _rewrite(
        "f01_private.route_purpose(text,text)",
        "RETURN CASE",
        """RETURN CASE
            WHEN p_method='GET' AND p_path='/v1/queue/admission-confirmations/revocable'
                THEN 'QUEUE_CONFIRMATION_DISCOVERY'""",
    )
    _rewrite(
        "public.f01_b14_authority()",
        "OR (r.purpose = 'QUEUE_CONFIRMATION_USABLE' AND r.role IN ('DOCTOR_OWNER','RECEPTIONIST'))",
        """OR (r.purpose = 'QUEUE_CONFIRMATION_USABLE' AND r.role IN ('DOCTOR_OWNER','RECEPTIONIST'))
                  OR (r.purpose = 'QUEUE_CONFIRMATION_DISCOVERY' AND r.role = 'DOCTOR_OWNER')""",
    )

    op.execute("""
        ALTER FUNCTION public.f01_register_proof(bytea,text,bytea,bytea)
            RENAME TO f01_register_proof_before_u05;
        REVOKE ALL ON FUNCTION public.f01_register_proof_before_u05(bytea,text,bytea,bytea)
            FROM PUBLIC,carepulse_gate;

        CREATE FUNCTION public.f01_register_proof(payload bytea,key_id text,mac bytea,body bytea)
        RETURNS bigint LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE
            request_id bigint;
            req f01_private.requests%ROWTYPE;
            pair text;
            field text;
            p_appointment uuid;
            p_date date;
            p_lane text;
            p_limit integer := 50;
            p_offset integer := 0;
        BEGIN
            request_id := public.f01_register_proof_before_u05(payload,key_id,mac,body);
            SELECT * INTO STRICT req FROM f01_private.requests r WHERE r.id = request_id;
            IF req.purpose <> 'QUEUE_CONFIRMATION_DISCOVERY' THEN
                RETURN request_id;
            END IF;
            BEGIN
                IF req.method <> 'GET' OR octet_length(body) <> 0 OR req.idempotency_key <> '' THEN
                    RAISE EXCEPTION 'Invalid discovery scope' USING ERRCODE = '22023';
                END IF;
                -- The envelope query is already canonical (decoded, re-encoded and
                -- sorted by the shared signer); the signer itself is not changed.
                IF req.query !~ '^appointment_id=[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}&date=[0-9]{4}-[0-9]{2}-[0-9]{2}&lane=(MAIN|EMERGENCY)(&limit=([1-9][0-9]{0,2}))?(&offset=(0|[1-9][0-9]{0,9}))?$' THEN
                    RAISE EXCEPTION 'Invalid discovery query' USING ERRCODE = '22023';
                END IF;
                FOREACH pair IN ARRAY string_to_array(req.query,'&') LOOP
                    field := split_part(pair,'=',1);
                    IF field = 'appointment_id' THEN
                        p_appointment := split_part(pair,'=',2)::uuid;
                    ELSIF field = 'date' THEN
                        p_date := split_part(pair,'=',2)::date;
                    ELSIF field = 'lane' THEN
                        p_lane := split_part(pair,'=',2);
                    ELSIF field = 'limit' THEN
                        p_limit := split_part(pair,'=',2)::integer;
                    ELSIF field = 'offset' THEN
                        p_offset := split_part(pair,'=',2)::integer;
                    END IF;
                END LOOP;
                IF p_limit < 1 OR p_limit > 100 OR p_offset < 0 OR p_offset > 2147483647 THEN
                    RAISE EXCEPTION 'Invalid discovery bound' USING ERRCODE = '22023';
                END IF;
                UPDATE f01_private.requests r
                SET b14_body = jsonb_build_object(
                        'appointment_id',p_appointment,'date',p_date,'lane',p_lane,
                        'limit',p_limit,'offset',p_offset),
                    b14_target_id = p_appointment
                WHERE r.id = request_id;
            EXCEPTION WHEN data_exception THEN
                UPDATE f01_private.requests r
                SET body_scope_valid = false WHERE r.id = request_id;
            END;
            RETURN request_id;
        END $$;
        REVOKE ALL ON FUNCTION public.f01_register_proof(bytea,text,bytea,bytea) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.f01_register_proof(bytea,text,bytea,bytea)
            TO carepulse_gate;
    """)


def _read() -> None:
    op.execute("""
        CREATE FUNCTION public.f01_b14_revocable() RETURNS jsonb
        LANGUAGE plpgsql SECURITY DEFINER
        SET search_path = pg_catalog, pg_temp SET TimeZone = 'UTC' AS $$
        DECLARE
            a record;
            q public.queue_days%ROWTYPE;
            x public.appointments%ROWTYPE;
            control_revision bigint;
            p_limit integer;
            p_offset integer;
            total integer;
            items jsonb;
        BEGIN
            SELECT * INTO a FROM public.f01_b14_authority();
            IF NOT FOUND OR a.purpose <> 'QUEUE_CONFIRMATION_DISCOVERY'
                OR a.stage <> 'PRIMARY' THEN
                RAISE EXCEPTION 'B-14 discovery scope denied' USING ERRCODE = '42501';
            END IF;
            p_limit := (a.command->>'limit')::integer;
            p_offset := (a.command->>'offset')::integer;
            -- Never let a missing bound become PostgreSQL's unbounded LIMIT NULL.
            IF p_limit IS NULL OR p_limit < 1 OR p_limit > 100
                OR p_offset IS NULL OR p_offset < 0 OR p_offset > 2147483647 THEN
                RAISE EXCEPTION 'B-14 discovery bounds denied' USING ERRCODE = '42501';
            END IF;
            SELECT * INTO q FROM public.queue_days qd
            WHERE qd.organization_id = a.organization_id AND qd.doctor_staff_id = a.staff_id
                AND qd.service_date = (a.command->>'date')::date
                AND qd.lane = a.command->>'lane';
            IF NOT FOUND THEN
                RAISE EXCEPTION 'B-14 discovery case not found' USING ERRCODE = 'P0002';
            END IF;
            SELECT * INTO x FROM public.appointments ax
            WHERE ax.organization_id = a.organization_id AND ax.id = a.target_id
                AND ax.doctor_staff_id = a.staff_id AND ax.service_date = q.service_date
                AND ax.lane = q.lane AND ax.status = 'Waiting';
            IF NOT FOUND OR NOT EXISTS (
                SELECT 1 FROM public.queue_entries e
                WHERE e.organization_id = a.organization_id AND e.queue_day_id = q.id
                    AND e.appointment_id = x.id AND e.patient_id = x.patient_id
                    AND e.doctor_staff_id = a.staff_id AND e.service_date = q.service_date
                    AND e.lane = q.lane AND e.disposition = 'ACTIVE'
            ) THEN
                RAISE EXCEPTION 'B-14 discovery case not found' USING ERRCODE = 'P0002';
            END IF;
            -- A missing control row mirrors the operational read's revision 0 and
            -- truthfully disables revocation rather than inventing authority.
            SELECT COALESCE(max(dc.revision),0) INTO control_revision
            FROM public.doctor_controls dc
            WHERE dc.organization_id = a.organization_id AND dc.doctor_staff_id = a.staff_id;
            -- One statement, one READ COMMITTED snapshot: total and the page
            -- cannot disagree when an issue/revoke commits between them.
            WITH scoped AS MATERIALIZED (
                SELECT f.id, f.issued_at, f.expires_at
                FROM public.doctor_admission_confirmations f
                WHERE f.organization_id = a.organization_id AND f.appointment_id = x.id
                    AND f.patient_id = x.patient_id AND f.doctor_staff_id = a.staff_id
                    AND f.service_date = q.service_date AND f.lane = q.lane
                    AND f.issuing_doctor_staff_id = a.staff_id AND f.state = 'ISSUED'
            ), page AS (
                SELECT scoped.id, scoped.issued_at, scoped.expires_at
                FROM scoped
                ORDER BY scoped.issued_at DESC, scoped.id ASC
                LIMIT p_limit OFFSET p_offset
            )
            SELECT (SELECT count(*)::integer FROM scoped),
                   COALESCE((SELECT jsonb_agg(jsonb_build_object('id',page.id,
                       'issued_at',page.issued_at,'expires_at',page.expires_at)
                       ORDER BY page.issued_at DESC,page.id) FROM page),'[]'::jsonb)
            INTO total, items;
            RETURN jsonb_build_object(
                'projection', jsonb_build_object(
                    'appointment_id',x.id,'date',q.service_date,'lane',q.lane,
                    'control_revision',control_revision,'limit',p_limit,'offset',p_offset,
                    'total',total,'items',items),
                'revision',x.revision);
        END $$;
        REVOKE ALL ON FUNCTION public.f01_b14_revocable() FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.f01_b14_revocable() TO carepulse_api;
    """)


def upgrade() -> None:
    _identity()
    # The identity authority owns the F-01 context functions only. Operational
    # B-14 reads are migration-owned, so leave the temporary identity role and
    # schema CREATE grant before creating the discovery read.
    op.execute("RESET ROLE")
    op.execute("REVOKE CREATE ON SCHEMA public FROM carepulse_identity_owner")
    _read()


def downgrade() -> None:
    raise RuntimeError("U-05 confirmation discovery migration is forward-only")
