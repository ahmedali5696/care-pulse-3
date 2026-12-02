"""Exclude idle tenants from bounded B-23 notification discovery."""

from alembic import op

revision = "0080_b25_notification_due"
down_revision = "0079_b25_worker"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Discovery is advisory; the existing scoped claim rechecks under locks.
    op.execute("""
        CREATE OR REPLACE FUNCTION public.f01_b23_notification_tenants(p_after uuid,p_limit integer)
        RETURNS TABLE(organization_id uuid)
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE moment timestamptz := clock_timestamp();
        BEGIN
            IF session_user<>'carepulse_worker' OR p_limit IS NULL OR p_limit<1 OR p_limit>1000 THEN
                RAISE EXCEPTION 'Notification scope denied' USING ERRCODE='42501';
            END IF;
            RETURN QUERY SELECT o.id FROM public.organizations o
                WHERE o.state='ACTIVE' AND (p_after IS NULL OR o.id>p_after)
                  AND EXISTS (
                    SELECT 1 FROM public.outbox_events e
                    LEFT JOIN public.outbox_deliveries x ON x.organization_id=e.organization_id
                        AND x.event_id=e.id AND x.consumer='IN_APP'
                    WHERE e.organization_id=o.id AND public.b23_source_supported(e.event_type)
                      AND (x.event_id IS NULL
                        OR (x.outcome='RETRY' AND x.next_eligible_at<=moment)
                        OR (x.outcome='CLAIMED' AND x.lease_expires_at<=moment))
                  )
                ORDER BY o.id LIMIT p_limit;
        END $$;
    """)


def downgrade() -> None:
    raise RuntimeError("B-25 notification discovery migration is forward-only")
