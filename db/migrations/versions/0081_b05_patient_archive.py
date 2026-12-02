"""B-05: align signed Patient lifecycle authority with the approved staff roles."""

from alembic import op

revision = "0081_b05_patient_archive"
down_revision = "0080_b25_notification_due"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Preserve creation-receipt, PATCH and clinical-purpose visibility.
    op.execute("""
        CREATE POLICY f01_b05_archived_registry_read ON public.patients
        FOR SELECT TO carepulse_api USING (
            patients.archived AND EXISTS (
                SELECT 1 FROM public.f01_context() c
                WHERE c.organization_id = patients.organization_id::text
                  AND c.stage = 'PRIMARY' AND c.purpose = 'PATIENT_REGISTRY'
                  AND c.role = 'RECEPTIONIST'
                  AND ((c.method = 'GET' AND c.path = '/v1/patients')
                    OR (patients.id = c.target_id AND (
                        c.method = 'GET' OR (c.method = 'POST'
                          AND (c.path LIKE '%/archive' OR c.path LIKE '%/unarchive')))))
            ));

        ALTER POLICY f01_api_update ON public.patients WITH CHECK (EXISTS (
            SELECT 1 FROM public.f01_context() c
            WHERE c.organization_id = patients.organization_id::text
              AND c.stage = 'PRIMARY' AND c.purpose = 'PATIENT_REGISTRY'
              AND c.target_id = patients.id
              AND c.role IN ('DOCTOR_OWNER', 'RECEPTIONIST')
              AND ((c.method = 'PATCH' AND (c.role = 'DOCTOR_OWNER' OR NOT patients.archived))
                OR (c.method = 'POST' AND (
                    (c.path LIKE '%/archive' AND patients.archived)
                    OR (c.path LIKE '%/unarchive' AND NOT patients.archived))))
        ));

        CREATE OR REPLACE FUNCTION public.f01_guard_patient_operation() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog AS $$
        DECLARE ctx record;
        BEGIN
            IF session_user <> 'carepulse_api' THEN RETURN NEW; END IF;
            SELECT * INTO ctx FROM public.f01_context();
            IF NOT FOUND OR ctx.purpose <> 'PATIENT_REGISTRY' OR ctx.stage <> 'PRIMARY'
               OR ctx.organization_id IS DISTINCT FROM NEW.organization_id::text THEN
                RAISE EXCEPTION 'Patient operation scope denied' USING ERRCODE = '42501';
            END IF;
            IF TG_OP = 'INSERT' THEN
                IF ctx.method = 'POST' AND ctx.path = '/v1/patients'
                   AND NOT NEW.archived AND NEW.archived_at IS NULL
                   AND NEW.demographic_revision = 0 AND NEW.lifecycle_revision = 0
                   AND NEW.created_at = transaction_timestamp()
                   AND NEW.updated_at = NEW.created_at THEN RETURN NEW; END IF;
            ELSIF ctx.target_id = OLD.id AND ctx.target_id = NEW.id THEN
                IF ctx.method = 'PATCH' AND (ctx.role = 'DOCTOR_OWNER' OR NOT OLD.archived)
                   AND (NEW.archived,NEW.archived_at,NEW.lifecycle_revision,NEW.updated_at)
                       IS NOT DISTINCT FROM
                       (OLD.archived,OLD.archived_at,OLD.lifecycle_revision,OLD.updated_at)
                THEN RETURN NEW;
                ELSIF ctx.method = 'POST' AND ctx.role IN ('DOCTOR_OWNER', 'RECEPTIONIST')
                   AND ((ctx.path LIKE '%/archive' AND NOT OLD.archived AND NEW.archived)
                     OR (ctx.path LIKE '%/unarchive' AND OLD.archived AND NOT NEW.archived))
                   AND NEW.lifecycle_revision = OLD.lifecycle_revision + 1
                   AND (to_jsonb(NEW) - 'archived' - 'lifecycle_revision')
                       = (to_jsonb(OLD) - 'archived' - 'lifecycle_revision')
                THEN RETURN NEW;
                END IF;
            END IF;
            RAISE EXCEPTION 'Patient operation scope denied' USING ERRCODE = '42501';
        END $$;
    """)
    _lifecycle_audit()


def _lifecycle_audit() -> None:
    # The existing audit policy binds the actor; private evidence binds the
    # audit to the actual transition and requires it to commit atomically.
    op.execute("""
        GRANT TRIGGER ON public.patients, public.sensitive_audit TO carepulse_identity_owner;
        SET LOCAL ROLE carepulse_identity_owner;
        ALTER TABLE f01_private.activations
            ADD COLUMN patient_lifecycle_revision bigint,
            ADD COLUMN patient_lifecycle_audited boolean NOT NULL DEFAULT false;

        CREATE FUNCTION f01_private.capture_patient_lifecycle() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF session_user <> 'carepulse_api' THEN RETURN NULL; END IF;
            UPDATE f01_private.activations a SET patient_lifecycle_revision = NEW.lifecycle_revision
            FROM public.f01_context() c
            WHERE a.request_id = c.request_id AND a.stage = c.stage
              AND c.stage = 'PRIMARY' AND c.purpose = 'PATIENT_REGISTRY'
              AND c.method = 'POST' AND c.target_id = NEW.id
              AND c.organization_id = NEW.organization_id::text
              AND a.patient_lifecycle_revision IS NULL;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'Patient lifecycle evidence denied' USING ERRCODE = '42501';
            END IF;
            RETURN NULL;
        END $$;

        CREATE FUNCTION f01_private.guard_patient_lifecycle_audit() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
        DECLARE archived boolean := NEW.action = 'patients.archive';
        BEGIN
            IF session_user <> 'carepulse_api' THEN RETURN NEW; END IF;
            IF TG_WHEN = 'BEFORE' THEN
                NEW.occurred_at := date_trunc('second', clock_timestamp());
                RETURN NEW;
            END IF;
            UPDATE f01_private.activations a SET patient_lifecycle_audited = true
            FROM public.f01_context() c
            WHERE a.request_id = c.request_id AND a.stage = c.stage
              AND c.stage = 'PRIMARY' AND c.purpose = 'PATIENT_REGISTRY'
              AND c.method = 'POST'
              AND ((archived AND c.path LIKE '%/archive')
                OR (NOT archived AND c.path LIKE '%/unarchive'))
              AND c.organization_id = NEW.organization_id::text
              AND c.staff_id = NEW.actor_staff_id::text AND c.role = NEW.actor_role
              AND c.role IN ('DOCTOR_OWNER', 'RECEPTIONIST')
              AND NEW.operator_id IS NULL AND NEW.recovery_operation_id IS NULL
              AND NULLIF(btrim(NEW.reason), '') IS NOT NULL
              AND NOT a.patient_lifecycle_audited
              AND a.patient_lifecycle_revision IS NOT NULL
              AND NEW.before_state = jsonb_build_object('patient_id', c.target_id,
                'archived', NOT archived, 'lifecycle_revision', a.patient_lifecycle_revision - 1)
              AND NEW.after_state = jsonb_build_object('patient_id', c.target_id,
                'archived', archived, 'lifecycle_revision', a.patient_lifecycle_revision);
            IF NOT FOUND THEN
                RAISE EXCEPTION 'Patient lifecycle audit evidence denied' USING ERRCODE = '42501';
            END IF;
            RETURN NULL;
        END $$;

        CREATE FUNCTION f01_private.assert_patient_lifecycle_audit() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM f01_private.activations a
                WHERE a.request_id = NEW.request_id AND a.stage = NEW.stage
                  AND a.patient_lifecycle_revision = NEW.patient_lifecycle_revision
                  AND a.patient_lifecycle_audited) THEN
                RAISE EXCEPTION 'Patient lifecycle audit incomplete' USING ERRCODE = '42501';
            END IF;
            RETURN NULL;
        END $$;

        CREATE TRIGGER f01_capture_patient_lifecycle AFTER UPDATE ON public.patients
            FOR EACH ROW WHEN (OLD.archived IS DISTINCT FROM NEW.archived)
            EXECUTE FUNCTION f01_private.capture_patient_lifecycle();
        CREATE TRIGGER f01_stamp_patient_lifecycle_audit BEFORE INSERT ON public.sensitive_audit
            FOR EACH ROW WHEN (NEW.action IN ('patients.archive', 'patients.unarchive'))
            EXECUTE FUNCTION f01_private.guard_patient_lifecycle_audit();
        CREATE TRIGGER f01_guard_patient_lifecycle_audit AFTER INSERT ON public.sensitive_audit
            FOR EACH ROW WHEN (NEW.action IN ('patients.archive', 'patients.unarchive'))
            EXECUTE FUNCTION f01_private.guard_patient_lifecycle_audit();
        CREATE CONSTRAINT TRIGGER f01_patient_lifecycle_audit_committed
            AFTER UPDATE ON f01_private.activations DEFERRABLE INITIALLY DEFERRED
            FOR EACH ROW WHEN (OLD.patient_lifecycle_revision IS NULL
                AND NEW.patient_lifecycle_revision IS NOT NULL)
            EXECUTE FUNCTION f01_private.assert_patient_lifecycle_audit();
        REVOKE ALL ON FUNCTION f01_private.capture_patient_lifecycle(),
            f01_private.guard_patient_lifecycle_audit(),
            f01_private.assert_patient_lifecycle_audit() FROM PUBLIC;
        RESET ROLE;
        REVOKE TRIGGER ON public.patients, public.sensitive_audit FROM carepulse_identity_owner;
    """)


def downgrade() -> None:
    raise RuntimeError("B-05 Patient archive alignment is forward-only")
