"""Discover abandoned download preflights without disposing their retained owners."""

from alembic import op

revision = "0086_b27_preflight_discovery"
down_revision = "0085_b27_cleanup_recovery"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION public.f01_b27_preflight_selections(
            p_after_tenant uuid, p_after_attempt uuid, p_limit integer
        )
        RETURNS TABLE(organization_id uuid, owner_kind text, owner_id uuid,
            generation bigint, attempt_id uuid, claimant_id uuid)
        LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
        DECLARE moment timestamptz;
        BEGIN
            IF session_user <> 'carepulse_worker'
               OR current_user <> 'carepulse_migration'
               OR current_setting('transaction_isolation') <> 'read committed' THEN
                RAISE EXCEPTION 'Worker preflight discovery denied' USING ERRCODE='42501';
            END IF;
            IF (p_after_tenant IS NULL) <> (p_after_attempt IS NULL)
               OR p_limit IS NULL OR p_limit < 1 OR p_limit > 1000 THEN
                RAISE EXCEPTION 'Invalid preflight discovery parameters' USING ERRCODE='22023';
            END IF;
            moment := clock_timestamp();
            RETURN QUERY
            SELECT s.organization_id, s.owner_kind, s.owner_id, s.generation,
                s.attempt_id, c.claimant_id
            FROM public.staging_attempts s
            JOIN public.organizations o ON o.id=s.organization_id AND o.state='ACTIVE'
            LEFT JOIN public.b21_cleanup_claims c
                ON (c.organization_id,c.owner_kind,c.owner_id,c.generation)
                    = (s.organization_id,s.owner_kind || '_PREFLIGHT',s.attempt_id,s.generation)
            WHERE (p_after_tenant IS NULL
                   OR (s.organization_id,s.attempt_id) > (p_after_tenant,p_after_attempt))
              AND (
                  (s.owner_kind='ATTACHMENT' AND s.phase='ATTACHMENT_DOWNLOAD_PREFLIGHT'
                      AND EXISTS (SELECT 1 FROM public.attachments a
                          WHERE (a.organization_id,a.id,a.generation)
                              = (s.organization_id,s.owner_id,s.generation) AND a.state='CLEAN'))
                  OR (s.owner_kind='EXPORT' AND s.phase='EXPORT_DOWNLOAD_PREFLIGHT'
                      AND EXISTS (SELECT 1 FROM public.patient_exports e
                          WHERE (e.organization_id,e.id,e.generation)
                              = (s.organization_id,s.owner_id,s.generation) AND e.state='READY'))
              )
              AND s.relative_locator=s.attempt_id::text
              AND NOT EXISTS (SELECT 1 FROM public.private_objects po
                  WHERE po.relative_locator=s.relative_locator)
              AND (c.claimant_id IS NULL OR (NOT c.completed AND c.lease_expires_at <= moment))
              AND (
                  (c.claimant_id IS NULL AND s.state IN ('RESERVED','STAGED','FAILED')
                      AND coalesce(s.lease_expires_at,'-infinity'::timestamptz) <= moment)
                  OR (s.state='CLEANUP_CLAIMED' AND s.claimant_id=c.claimant_id
                      AND s.lease_expires_at <= moment)
                  OR (s.state='COMMITTED' AND EXISTS (
                      SELECT 1 FROM public.download_grants d
                      JOIN public.sensitive_audit a
                          ON (a.organization_id,a.id,a.actor_staff_id)
                              = (d.organization_id,d.redemption_audit_id,d.actor_id)
                      WHERE (d.organization_id,d.id,d.private_object_id,d.actor_id,d.session_id,
                             d.security_revision,d.resource_kind,d.resource_id,d.patient_id)
                          = (s.organization_id,s.grant_id,s.grant_object_id,s.actor_id,s.session_id,
                             s.security_revision,s.owner_kind,s.owner_id,s.patient_id)
                        AND d.state='CONSUMED' AND a.action='DOWNLOAD_GRANT_REDEEMED'
                        AND a.after_state->>'attempt_id'=s.attempt_id::text
                        AND a.after_state->>'grant_id'=d.id::text
                        AND a.after_state->>'patient_id'=d.patient_id::text
                        AND a.after_state->>'resource_id'=d.resource_id::text
                        AND a.after_state->>'private_object_id'=d.private_object_id::text))
              )
            ORDER BY s.organization_id,s.attempt_id
            LIMIT p_limit;
        END $$;
        REVOKE ALL ON FUNCTION public.f01_b27_preflight_selections(uuid, uuid, integer)
            FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.f01_b27_preflight_selections(uuid, uuid, integer)
            TO carepulse_worker;
    """)


def downgrade() -> None:
    raise RuntimeError("B-27 preflight discovery is forward-only")
