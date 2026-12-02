"""B-27: bounded worker discovery of abandoned exports and due Doctor alerts."""

from alembic import op

revision = "0084_b27_worker_integrations"
down_revision = "0083_b26_metrics"
branch_labels = None
depends_on = None


def _worker_selections() -> None:
    op.execute("""
        CREATE FUNCTION public.f01_b27_cleanup_selections(
            p_after_tenant uuid, p_after_owner uuid, p_cutoff_seconds integer, p_limit integer
        )
        RETURNS TABLE(organization_id uuid, owner_kind text, owner_id uuid, generation bigint)
        LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
        DECLARE moment timestamptz; cutoff timestamptz;
        BEGIN
            IF session_user <> 'carepulse_worker'
               OR current_user <> 'carepulse_migration'
               OR current_setting('transaction_isolation') <> 'read committed' THEN
                RAISE EXCEPTION 'Worker cleanup discovery denied' USING ERRCODE='42501';
            END IF;
            IF (p_after_tenant IS NULL) <> (p_after_owner IS NULL)
               OR p_cutoff_seconds IS NULL OR p_cutoff_seconds < 1 OR p_cutoff_seconds > 86400
               OR p_limit IS NULL OR p_limit < 1 OR p_limit > 1000 THEN
                RAISE EXCEPTION 'Invalid cleanup discovery parameters' USING ERRCODE='22023';
            END IF;
            moment := clock_timestamp();
            cutoff := moment - make_interval(secs => p_cutoff_seconds);
            RETURN QUERY
            SELECT e.organization_id, 'EXPORT'::text, e.id, e.generation
            FROM public.patient_exports e
            JOIN public.organizations o ON o.id = e.organization_id
            WHERE o.state = 'ACTIVE'
              AND (e.state = 'FAILED'
                   OR (e.state = 'PREPARING'
                       AND e.lease_expires_at IS NOT NULL AND e.lease_expires_at <= moment))
              AND (e.lease_expires_at IS NULL OR e.lease_expires_at <= moment)
              AND e.created_at <= cutoff
              AND NOT EXISTS (
                  SELECT 1 FROM public.b21_cleanup_claims c
                  WHERE (c.organization_id, c.owner_kind, c.owner_id, c.generation)
                      = (e.organization_id, 'EXPORT', e.id, e.generation)
                    AND c.completed)
              AND NOT EXISTS (
                  SELECT 1 FROM public.private_objects po
                  WHERE (po.organization_id, po.owner_kind, po.owner_id, po.generation)
                      = (e.organization_id, 'EXPORT', e.id, e.generation)
                    AND (po.state IN ('COMMITTED', 'CLEANUP_CLAIMED')
                         OR po.lease_expires_at > moment))
              AND NOT EXISTS (
                  SELECT 1 FROM public.staging_attempts s
                  WHERE (s.organization_id, s.owner_kind, s.owner_id, s.generation)
                      = (e.organization_id, 'EXPORT', e.id, e.generation)
                    AND (s.state = 'CLEANUP_CLAIMED' OR s.lease_expires_at > moment
                         OR s.created_at > cutoff))
              AND (p_after_tenant IS NULL
                   OR (e.organization_id, e.id) > (p_after_tenant, p_after_owner))
            ORDER BY e.organization_id, e.id
            LIMIT p_limit;
        END $$;
        REVOKE ALL ON FUNCTION public.f01_b27_cleanup_selections(uuid, uuid, integer, integer)
            FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.f01_b27_cleanup_selections(uuid, uuid, integer, integer)
            TO carepulse_worker;

        CREATE FUNCTION public.f01_b27_push_selections(
            p_after_tenant uuid, p_after_owner uuid, p_limit integer
        )
        RETURNS TABLE(organization_id uuid, event_id uuid, device_subscription_id uuid)
        LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
        DECLARE moment timestamptz;
        BEGIN
            IF session_user <> 'carepulse_worker'
               OR current_user <> 'carepulse_migration'
               OR current_setting('transaction_isolation') <> 'read committed' THEN
                RAISE EXCEPTION 'Worker push discovery denied' USING ERRCODE='42501';
            END IF;
            IF (p_after_tenant IS NULL) <> (p_after_owner IS NULL)
               OR p_limit IS NULL OR p_limit < 1 OR p_limit > 1000 THEN
                RAISE EXCEPTION 'Invalid push discovery parameters' USING ERRCODE='22023';
            END IF;
            moment := clock_timestamp();
            RETURN QUERY
            SELECT d.organization_id, e.id, d.id
            FROM public.doctor_device_subscriptions d
            JOIN public.organizations o ON o.id = d.organization_id
            JOIN public.outbox_events e ON e.organization_id = d.organization_id
            WHERE o.state = 'ACTIVE'
              AND d.revoked_at IS NULL
              AND e.event_type IN ('PATIENT_CHECKED_IN', 'APPOINTMENT_INTAKE')
              AND public.b24_attendance_patient(d.organization_id, e.id, d.doctor_id) IS NOT NULL
              AND NOT EXISTS (
                  SELECT 1 FROM public.push_attempts a
                  WHERE (a.organization_id, a.event_id, a.device_subscription_id)
                      = (d.organization_id, e.id, d.id)
                    AND NOT ((a.outcome = 'CLAIMED' AND a.lease_expires_at <= moment)
                             OR (a.outcome = 'RETRY' AND a.next_eligible_at <= moment)))
              AND (p_after_tenant IS NULL
                   OR (d.organization_id, d.id) > (p_after_tenant, p_after_owner))
            ORDER BY d.organization_id, d.id
            LIMIT p_limit;
        END $$;
        REVOKE ALL ON FUNCTION public.f01_b27_push_selections(uuid, uuid, integer) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.f01_b27_push_selections(uuid, uuid, integer)
            TO carepulse_worker;
    """)


def upgrade() -> None:
    _worker_selections()


def downgrade() -> None:
    raise RuntimeError("B-27 worker integration discovery is forward-only")
