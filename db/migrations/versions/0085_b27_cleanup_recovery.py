"""Resume B-21 cleanup using the durable generation claimant."""

from alembic import op

revision = "0085_b27_cleanup_recovery"
down_revision = "0084_b27_worker_integrations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        DROP FUNCTION public.f01_b27_cleanup_selections(uuid, uuid, integer, integer);
        CREATE FUNCTION public.f01_b27_cleanup_selections(
            p_after_tenant uuid, p_after_owner uuid, p_cutoff_seconds integer, p_limit integer
        )
        RETURNS TABLE(organization_id uuid, owner_kind text, owner_id uuid,
            generation bigint, claimant_id uuid)
        LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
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
            WITH owners AS (
                SELECT a.organization_id, 'ATTACHMENT'::text AS kind, a.id,
                    a.generation, a.state, a.created_at, NULL::timestamptz AS owner_expiry
                FROM public.attachments a WHERE a.state NOT IN ('CLEAN','DISPOSED')
                UNION ALL
                SELECT e.organization_id, 'EXPORT'::text, e.id, e.generation,
                    e.state, e.created_at, e.lease_expires_at
                FROM public.patient_exports e WHERE e.state <> 'READY'
            )
            SELECT x.organization_id, x.kind, x.id, x.generation, c.claimant_id
            FROM owners x
            JOIN public.organizations o ON o.id = x.organization_id AND o.state = 'ACTIVE'
            LEFT JOIN public.b21_cleanup_claims c
                ON (c.organization_id,c.owner_kind,c.owner_id,c.generation)
                    = (x.organization_id,x.kind,x.id,x.generation)
            WHERE (p_after_tenant IS NULL
                   OR (x.organization_id,x.id) > (p_after_tenant,p_after_owner))
              AND (
                  (c.claimant_id IS NOT NULL AND NOT c.completed AND c.lease_expires_at <= moment)
                  OR (
                      c.claimant_id IS NULL AND x.state <> 'CLEANUP_CLAIMED'
                      AND (x.owner_expiry IS NULL OR x.owner_expiry <= moment)
                      AND (x.state IN ('FAILED','REJECTED','QUARANTINED') OR x.created_at <= cutoff)
                      AND NOT EXISTS (
                          SELECT 1 FROM public.private_objects po
                          WHERE (po.organization_id,po.owner_kind,po.owner_id,po.generation)
                              = (x.organization_id,x.kind,x.id,x.generation)
                            AND (po.state IN ('COMMITTED','CLEANUP_CLAIMED')
                                 OR po.lease_expires_at > moment))
                      AND NOT EXISTS (
                          SELECT 1 FROM public.staging_attempts s
                          WHERE (s.organization_id,s.owner_kind,s.owner_id,s.generation)
                              = (x.organization_id,x.kind,x.id,x.generation)
                            AND (s.state = 'CLEANUP_CLAIMED' OR s.lease_expires_at > moment
                                 OR (x.state NOT IN ('FAILED','REJECTED','QUARANTINED')
                                     AND s.created_at > cutoff)))
                  )
              )
            ORDER BY x.organization_id,x.id,x.kind
            LIMIT p_limit;
        END $$;
        REVOKE ALL ON FUNCTION public.f01_b27_cleanup_selections(uuid, uuid, integer, integer)
            FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.f01_b27_cleanup_selections(uuid, uuid, integer, integer)
            TO carepulse_worker;
    """)


def downgrade() -> None:
    raise RuntimeError("B-27 cleanup recovery is forward-only")
