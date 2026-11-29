"""B-25 worker cutoff/sender discovery and ordinary delivery handoff fencing."""

from alembic import op

revision = "0079_b25_worker"
down_revision = "0078_b23_stream"
branch_labels = None
depends_on = None


def _delivery_handoff_fence() -> None:
    op.execute("""
        ALTER TABLE public.delivery_jobs
            ADD COLUMN handoff_owner uuid,
            ADD COLUMN handoff_generation bigint,
            ADD COLUMN handoff_fenced_at timestamptz,
            ADD CONSTRAINT delivery_jobs_b25_handoff_fence_check CHECK ((
                (handoff_owner IS NULL AND handoff_generation IS NULL AND handoff_fenced_at IS NULL)
                OR (handoff_owner IS NOT NULL AND handoff_generation IS NOT NULL
                    AND handoff_generation >= 1 AND handoff_generation <= claim_generation
                    AND handoff_fenced_at IS NOT NULL AND state = 'CLAIMED')
            ) IS TRUE);
        CREATE INDEX b25_delivery_tenant_candidates
            ON public.delivery_jobs (organization_id, not_before, lease_expires_at)
            WHERE state IN ('READY', 'CLAIMED') AND handoff_generation IS NULL;
        GRANT SELECT (handoff_owner, handoff_generation, handoff_fenced_at)
            ON public.delivery_jobs TO carepulse_sender;
    """)
    op.execute("""
        CREATE OR REPLACE FUNCTION public.guard_delivery_job() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog AS $$
        DECLARE
            db_now timestamptz := clock_timestamp();
            current_owner text := current_setting('app.delivery_claim_owner', true);
            current_generation text := current_setting('app.delivery_claim_generation', true);
            owned_lease boolean;
            owned_handoff boolean;
            proof_usable boolean;
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'Delivery job deletion forbidden' USING ERRCODE = '23514';
            END IF;
            IF TG_OP = 'INSERT' THEN
                IF NEW.state <> 'READY' OR NEW.attempts <> 0 OR
                   NEW.claim_generation <> 0 OR NEW.claim_owner IS NOT NULL OR
                   NEW.last_outcome IS NOT NULL OR NEW.handoff_owner IS NOT NULL OR
                   NEW.handoff_generation IS NOT NULL OR NEW.handoff_fenced_at IS NOT NULL THEN
                    RAISE EXCEPTION 'Invalid initial delivery state' USING ERRCODE = '23514';
                END IF;
                RETURN NEW;
            END IF;
            IF (NEW.id, NEW.organization_id, NEW.staff_id, NEW.invitation_id,
                NEW.verification_id, NEW.recovery_operation_id, NEW.proof_reference,
                NEW.purpose, NEW.recipient, NEW.template, NEW.logical_key,
                NEW.proof_expires_at, NEW.created_at)
               IS DISTINCT FROM
               (OLD.id, OLD.organization_id, OLD.staff_id, OLD.invitation_id,
                OLD.verification_id, OLD.recovery_operation_id, OLD.proof_reference,
                OLD.purpose, OLD.recipient, OLD.template, OLD.logical_key,
                OLD.proof_expires_at, OLD.created_at) THEN
                RAISE EXCEPTION 'Immutable delivery issuance context' USING ERRCODE = '23514';
            END IF;
            IF OLD.state IN ('SENT', 'FAILED', 'CANCELLED') THEN
                RAISE EXCEPTION 'Delivery terminal state immutable' USING ERRCODE = '23514';
            END IF;
            IF NEW.state = 'CANCELLED' THEN
                IF OLD.handoff_generation IS NOT NULL THEN
                    RAISE EXCEPTION 'Cannot cancel uncertain delivery handoff'
                        USING ERRCODE = '23514';
                END IF;
                IF OLD.invitation_id IS NOT NULL THEN
                    SELECT EXISTS (
                        SELECT 1 FROM public.invitations i
                        JOIN public.organizations o ON o.id = i.organization_id
                        WHERE i.id = OLD.invitation_id
                          AND i.organization_id = OLD.organization_id
                          AND i.target_email = OLD.recipient
                          AND i.state = 'ISSUED' AND i.expires_at > db_now
                          AND o.state IN ('PROVISIONING', 'ACTIVE')
                    ) INTO proof_usable;
                ELSE
                    SELECT EXISTS (
                        SELECT 1 FROM public.verification v
                        JOIN public.staff_accounts s ON s.id = OLD.staff_id
                           AND s.organization_id = OLD.organization_id
                        JOIN public.organizations o ON o.id = s.organization_id
                        WHERE v.id = OLD.verification_id AND v."expiresAt" > db_now
                          AND s.enabled AND s.verified AND o.state = 'ACTIVE'
                          AND s.verified_email = OLD.recipient
                    ) INTO proof_usable;
                END IF;
                IF proof_usable AND OLD.proof_expires_at > db_now THEN
                    RAISE EXCEPTION 'Cannot cancel usable delivery proof'
                        USING ERRCODE = '23514';
                END IF;
            END IF;
            owned_lease := COALESCE(
                OLD.state = 'CLAIMED'
                AND OLD.lease_expires_at > db_now
                AND current_owner = OLD.claim_owner::text
                AND current_generation = OLD.claim_generation::text, false);
            owned_handoff := COALESCE(
                OLD.state = 'CLAIMED'
                AND OLD.handoff_generation IS NOT NULL
                AND OLD.handoff_generation = OLD.claim_generation
                AND current_owner = OLD.handoff_owner::text
                AND current_generation = OLD.handoff_generation::text, false);
            IF NEW.state = 'CLAIMED' THEN
                IF OLD.state = 'CLAIMED' AND owned_lease AND OLD.handoff_generation IS NULL
                   AND NEW.handoff_owner = OLD.claim_owner
                   AND NEW.handoff_generation = OLD.claim_generation
                   AND NEW.handoff_fenced_at IS NOT NULL
                   AND NEW.handoff_fenced_at >= OLD.claimed_at
                   AND NEW.handoff_fenced_at <= db_now
                   AND (NEW.claim_owner, NEW.claim_generation, NEW.attempts, NEW.claimed_at,
                        NEW.lease_expires_at, NEW.not_before, NEW.last_outcome)
                       IS NOT DISTINCT FROM
                       (OLD.claim_owner, OLD.claim_generation, OLD.attempts, OLD.claimed_at,
                        OLD.lease_expires_at, OLD.not_before, OLD.last_outcome) THEN
                    NEW.updated_at := db_now;
                    RETURN NEW;
                END IF;
                IF OLD.handoff_generation IS NOT NULL
                   OR NEW.handoff_owner IS NOT NULL
                   OR NEW.handoff_generation IS NOT NULL
                   OR NEW.handoff_fenced_at IS NOT NULL
                   OR NOT ((OLD.state = 'READY' AND OLD.not_before <= db_now) OR
                           (OLD.state = 'CLAIMED' AND OLD.lease_expires_at <= db_now))
                   OR NEW.claim_generation <> OLD.claim_generation + 1
                   OR NEW.attempts <> OLD.attempts + 1
                   OR NEW.claim_owner IS NULL OR
                   (OLD.state = 'CLAIMED' AND NEW.claim_owner = OLD.claim_owner)
                   OR NEW.claimed_at IS NULL OR NEW.claimed_at > db_now
                   OR NEW.lease_expires_at <= db_now OR
                   NEW.not_before IS DISTINCT FROM OLD.not_before OR
                   NEW.last_outcome IS DISTINCT FROM OLD.last_outcome THEN
                    RAISE EXCEPTION 'Invalid delivery claim or reclaim' USING ERRCODE = '23514';
                END IF;
            ELSIF NEW.state IN ('SENT', 'READY', 'FAILED', 'CANCELLED') THEN
                IF NEW.claim_owner IS NOT NULL OR NEW.claimed_at IS NOT NULL OR
                   NEW.lease_expires_at IS NOT NULL OR
                   NEW.handoff_owner IS NOT NULL OR NEW.handoff_generation IS NOT NULL OR
                   NEW.handoff_fenced_at IS NOT NULL OR
                   NEW.claim_generation <> OLD.claim_generation OR
                   NEW.attempts <> OLD.attempts OR
                   (OLD.handoff_generation IS NOT NULL
                    AND (NOT (owned_lease OR owned_handoff)
                         OR NEW.state NOT IN ('SENT', 'READY', 'FAILED'))) OR
                   (OLD.handoff_generation IS NULL AND OLD.state = 'CLAIMED'
                    AND NOT owned_lease AND NEW.state NOT IN ('CANCELLED', 'FAILED')) OR
                   (OLD.handoff_generation IS NULL AND OLD.state = 'READY'
                    AND NEW.state NOT IN ('CANCELLED', 'FAILED')) THEN
                    RAISE EXCEPTION 'Stale or invalid delivery outcome' USING ERRCODE = '23514';
                END IF;
            ELSE
                RAISE EXCEPTION 'Invalid delivery transition' USING ERRCODE = '23514';
            END IF;
            NEW.updated_at := db_now;
            RETURN NEW;
        END
        $$
    """)
    op.execute("REVOKE ALL ON FUNCTION public.guard_delivery_job() FROM PUBLIC")


def _worker_and_sender_discovery() -> None:
    op.execute("""
        CREATE FUNCTION public.f01_b25_sender_tenants(p_after uuid, p_limit integer)
        RETURNS TABLE(organization_id uuid)
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
        DECLARE
            moment timestamptz;
        BEGIN
            IF session_user <> 'carepulse_sender'
               OR current_user <> 'carepulse_migration'
               OR current_setting('transaction_isolation') <> 'read committed' THEN
                RAISE EXCEPTION 'Sender tenant scope denied' USING ERRCODE = '42501';
            END IF;
            IF p_limit IS NULL OR p_limit < 1 OR p_limit > 1000 THEN
                RAISE EXCEPTION 'Invalid sender tenant limit' USING ERRCODE = '22023';
            END IF;
            moment := clock_timestamp();
            RETURN QUERY
            SELECT o.id
            FROM public.organizations o
            WHERE o.state IN ('PROVISIONING', 'ACTIVE')
              AND (p_after IS NULL OR o.id > p_after)
              AND EXISTS (
                  SELECT 1 FROM public.delivery_jobs j
                  WHERE j.organization_id = o.id
                    AND j.handoff_generation IS NULL
                    AND ((j.state = 'READY' AND j.not_before <= moment)
                         OR (j.state = 'CLAIMED' AND j.lease_expires_at <= moment))
              )
            ORDER BY o.id
            LIMIT p_limit;
        END $$;
        REVOKE ALL ON FUNCTION public.f01_b25_sender_tenants(uuid, integer) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.f01_b25_sender_tenants(uuid, integer) TO carepulse_sender;

        CREATE FUNCTION public.f01_b25_cutoff_selections(
            p_after_tenant uuid, p_after_day date, p_limit integer
        )
        RETURNS TABLE(organization_id uuid, service_date date, policy_version bigint)
        LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
        DECLARE
            moment timestamptz;
        BEGIN
            IF session_user <> 'carepulse_worker'
               OR current_user <> 'carepulse_migration'
               OR current_setting('transaction_isolation') <> 'read committed' THEN
                RAISE EXCEPTION 'Worker cutoff discovery denied' USING ERRCODE = '42501';
            END IF;
            IF (p_after_tenant IS NULL) <> (p_after_day IS NULL)
               OR (p_after_day IS NOT NULL AND NOT isfinite(p_after_day))
               OR p_limit IS NULL OR p_limit < 1 OR p_limit > 1000 THEN
                RAISE EXCEPTION 'Invalid cutoff discovery parameters' USING ERRCODE = '22023';
            END IF;
            moment := clock_timestamp();
            RETURN QUERY
            WITH due_candidates AS (
                SELECT DISTINCT a.organization_id, a.service_date, h.current_version,
                    (v.payload->'no_show_cutoff'->>'local_time')::time AS cutoff_time
                FROM public.organizations o
                JOIN public.clinic_policy_heads h
                  ON h.organization_id = o.id AND h.kind = 'SCHEDULE'
                JOIN public.clinic_policy_versions v
                  ON v.organization_id = h.organization_id
                 AND v.kind = h.kind AND v.version = h.current_version
                JOIN public.appointments a
                  ON a.organization_id = o.id AND a.status = 'Booked'
                WHERE o.state = 'ACTIVE'
                  AND v.payload->'no_show_cutoff'->'enabled' = 'true'::jsonb
                  AND v.payload->'no_show_cutoff'->>'local_time' IS NOT NULL
                  AND (p_after_tenant IS NULL
                       OR (a.organization_id, a.service_date) > (p_after_tenant, p_after_day))
            )
            SELECT c.organization_id, c.service_date, c.current_version
            FROM due_candidates c
            WHERE public.b20_cutoff_instant(c.service_date, c.cutoff_time) <= moment
            ORDER BY c.organization_id, c.service_date, c.current_version
            LIMIT p_limit;
        END $$;
        REVOKE ALL ON FUNCTION public.f01_b25_cutoff_selections(uuid, date, integer) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.f01_b25_cutoff_selections(uuid, date, integer) TO carepulse_worker;
    """)


def upgrade() -> None:
    _delivery_handoff_fence()
    _worker_and_sender_discovery()


def downgrade() -> None:
    raise RuntimeError("B-25 worker migration is forward-only")
