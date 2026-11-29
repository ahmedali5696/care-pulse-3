"""B-22 explicit, export-only record and attachment manifest snapshot."""

from alembic import op

revision = "0075_b22_snapshot"
down_revision = "0074_b21_files"
branch_labels = None
depends_on = None


def _scope() -> None:
    op.execute("""
        GRANT SELECT (creator_role, schema_version, request_digest, as_of, operation,
            idempotency_key, lease_expires_at)
            ON public.patient_exports TO carepulse_identity_owner;
        GRANT SELECT (organization_id, patient_id, export_id, owner_kind, operation,
            idempotency_key, request_digest, phase, actor_id, session_id, security_revision,
            generation, expected_revision, lease_expires_at, snapshot_digest, state)
            ON public.staging_attempts TO carepulse_identity_owner;
        CREATE POLICY b22_snapshot_attempt ON public.staging_attempts
            FOR SELECT TO carepulse_identity_owner USING (EXISTS (
                SELECT 1 FROM public.f01_b21_authority() c
                WHERE c.purpose='EXPORT_EXTRACT' AND staging_attempts.owner_kind='EXPORT'
                    AND staging_attempts.phase='EXPORT_EXTRACT'
                    AND staging_attempts.organization_id=c.organization_id
                    AND staging_attempts.export_id=c.target_id
                    AND staging_attempts.actor_id=c.staff_id
                    AND staging_attempts.session_id=c.session_id
                    AND staging_attempts.security_revision=c.security_revision
                    AND staging_attempts.generation=(c.command->>'generation')::bigint
                    AND staging_attempts.request_digest=c.digest
            ));
        GRANT CREATE ON SCHEMA public TO carepulse_identity_owner;
        SET LOCAL ROLE carepulse_identity_owner;
        CREATE FUNCTION f01_private.b22_snapshot_scope()
        RETURNS TABLE(organization_id uuid, patient_id uuid, schema_version text)
        LANGUAGE sql STABLE SECURITY DEFINER ROWS 1 SET search_path=pg_catalog,pg_temp AS $$
            SELECT e.organization_id, e.patient_id, e.schema_version
            FROM public.f01_b21_authority() c
            JOIN public.patient_exports e ON e.organization_id=c.organization_id AND e.id=c.target_id
            WHERE c.purpose='EXPORT_EXTRACT' AND c.staff_id=e.creator_id AND c.role=e.creator_role
                AND e.state='PREPARING' AND e.as_of IS NULL AND e.schema_version='1'
                AND e.operation='exports.create' AND e.lease_expires_at>statement_timestamp()
                AND e.patient_id=(c.command->>'patient_id')::uuid
                AND e.generation=(c.command->>'generation')::bigint
                AND e.revision=(c.command->>'expected_revision')::bigint
                AND e.request_digest=c.command->>'request_digest' AND e.request_digest=c.digest
                AND EXISTS (SELECT 1 FROM public.staging_attempts a
                    WHERE (a.organization_id,a.patient_id,a.export_id,a.generation,
                           a.operation,a.idempotency_key,a.request_digest,a.actor_id)
                        = (e.organization_id,e.patient_id,e.id,e.generation,
                           e.operation,e.idempotency_key,e.request_digest,e.creator_id)
                      AND a.owner_kind='EXPORT' AND a.phase='EXPORT_EXTRACT'
                      AND a.session_id=c.session_id AND a.security_revision=c.security_revision
                      AND a.expected_revision=e.revision AND a.state='RESERVED'
                      AND a.snapshot_digest IS NULL AND a.lease_expires_at>statement_timestamp())
        $$;
        REVOKE ALL ON FUNCTION f01_private.b22_snapshot_scope() FROM PUBLIC;
        GRANT USAGE ON SCHEMA f01_private TO carepulse_migration;
        GRANT EXECUTE ON FUNCTION f01_private.b22_snapshot_scope() TO carepulse_migration;
        RESET ROLE;
    """)


def _source_permissions() -> None:
    op.execute("""
        GRANT SELECT (organization_id, id, name_parts, phone_raw, phone_normalized,
            date_of_birth, declared_age, age_reference_date, preliminary_medical_history,
            chronic_illnesses, drug_allergies, food_allergies, prior_examination_notes,
            preliminary_test_information, archived, archived_at, demographic_revision,
            lifecycle_revision, created_at, updated_at)
            ON public.patients TO carepulse_identity_owner;
        GRANT SELECT (organization_id, id, patient_id, doctor_staff_id, service_date, status,
            service_type, classification, lane, booking_mode, starts_at, ends_at,
            current_assignment_id, current_number, revision, created_at, updated_at)
            ON public.appointments TO carepulse_identity_owner;
        GRANT SELECT (organization_id, id, appointment_id, appointment_revision, action,
            old_status, new_status, old_service_date, new_service_date, old_number, new_number,
            actor_staff_id, actor_role, occurred_at, reason, price_snapshot_appointment_id,
            replacement_appointment_id)
            ON public.appointment_history TO carepulse_identity_owner;
        GRANT SELECT (organization_id, appointment_id, service_type, classification, base_egp,
            discount_type, discount_value, discount_percent_text, discount_reason, is_free,
            net_egp, pricing_kind, pricing_version, creation_standard_base_egp,
            entitlement_provenance, created_at)
            ON public.appointment_price_snapshots TO carepulse_identity_owner;
        GRANT SELECT (organization_id, id, appointment_id, patient_id, doctor_staff_id,
            service_date, admission_history_revision, admitted_at, clinical_revision, examination,
            findings, diagnosis, medical_notes, treatment, tests, recommendation, followup_decision)
            ON public.visits TO carepulse_identity_owner;
        GRANT SELECT (organization_id, id, visit_id, revision, change_kind, old_values,
            new_values, actor_staff_id, actor_role, occurred_at, reason)
            ON public.clinical_revisions TO carepulse_identity_owner;
        GRANT SELECT (organization_id, id, appointment_id, visit_id, completion_history_revision,
            examination_occurred, actor_staff_id, actor_role, completed_at, sensitive_audit_id)
            ON public.completion_attestations TO carepulse_identity_owner;
        GRANT SELECT (organization_id, visit_id, appointment_id, patient_id, doctor_staff_id,
            source_revision, provenance_state, baseline_clinical_revision, baseline_decision,
            baseline_actor_staff_id, baseline_actor_role, decision, decision_actor_staff_id,
            decision_actor_role)
            ON public.followup_source_state TO carepulse_identity_owner;
        GRANT SELECT (organization_id, id, source_visit_id, source_revision, clinical_revision,
            policy_version, before_decision, before_actor_staff_id, before_actor_role,
            decision, actor_staff_id, actor_role, reason, occurred_at, sensitive_audit_id)
            ON public.followup_source_decision_events TO carepulse_identity_owner;
        GRANT SELECT (organization_id, id, patient_id, visit_id, attachment_class, created_at, state, scan_outcome)
            ON public.attachments TO carepulse_identity_owner;
        CREATE POLICY b22_snapshot_read ON public.patients
            FOR SELECT TO carepulse_identity_owner USING (EXISTS (
                SELECT 1 FROM f01_private.b22_snapshot_scope() s
                WHERE patients.organization_id = s.organization_id AND patients.id = s.patient_id
            ));
        CREATE POLICY b22_snapshot_read ON public.appointments
            FOR SELECT TO carepulse_identity_owner USING (EXISTS (
                SELECT 1 FROM f01_private.b22_snapshot_scope() s
                WHERE appointments.organization_id = s.organization_id AND appointments.patient_id = s.patient_id
            ));
        CREATE POLICY b22_snapshot_read ON public.appointment_history
            FOR SELECT TO carepulse_identity_owner USING (EXISTS (
                SELECT 1 FROM f01_private.b22_snapshot_scope() s
                WHERE appointment_history.organization_id = s.organization_id AND EXISTS (SELECT 1 FROM public.appointments parent
                    WHERE parent.organization_id = appointment_history.organization_id
                      AND parent.id = appointment_history.appointment_id AND parent.patient_id = s.patient_id)
            ));
        CREATE POLICY b22_snapshot_read ON public.appointment_price_snapshots
            FOR SELECT TO carepulse_identity_owner USING (EXISTS (
                SELECT 1 FROM f01_private.b22_snapshot_scope() s
                WHERE appointment_price_snapshots.organization_id = s.organization_id AND EXISTS (SELECT 1 FROM public.appointments parent
                    WHERE parent.organization_id = appointment_price_snapshots.organization_id
                      AND parent.id = appointment_price_snapshots.appointment_id AND parent.patient_id = s.patient_id)
            ));
        CREATE POLICY b22_snapshot_read ON public.visits
            FOR SELECT TO carepulse_identity_owner USING (EXISTS (
                SELECT 1 FROM f01_private.b22_snapshot_scope() s
                WHERE visits.organization_id = s.organization_id AND visits.patient_id = s.patient_id
            ));
        CREATE POLICY b22_snapshot_read ON public.clinical_revisions
            FOR SELECT TO carepulse_identity_owner USING (EXISTS (
                SELECT 1 FROM f01_private.b22_snapshot_scope() s
                WHERE clinical_revisions.organization_id = s.organization_id AND EXISTS (SELECT 1 FROM public.visits parent
                    WHERE parent.organization_id = clinical_revisions.organization_id
                      AND parent.id = clinical_revisions.visit_id AND parent.patient_id = s.patient_id)
            ));
        CREATE POLICY b22_snapshot_read ON public.completion_attestations
            FOR SELECT TO carepulse_identity_owner USING (EXISTS (
                SELECT 1 FROM f01_private.b22_snapshot_scope() s
                WHERE completion_attestations.organization_id = s.organization_id AND EXISTS (SELECT 1 FROM public.visits parent
                    WHERE parent.organization_id = completion_attestations.organization_id
                      AND parent.id = completion_attestations.visit_id AND parent.patient_id = s.patient_id)
            ));
        CREATE POLICY b22_snapshot_read ON public.followup_source_state
            FOR SELECT TO carepulse_identity_owner USING (EXISTS (
                SELECT 1 FROM f01_private.b22_snapshot_scope() s
                WHERE followup_source_state.organization_id = s.organization_id AND followup_source_state.patient_id = s.patient_id
            ));
        CREATE POLICY b22_snapshot_read ON public.followup_source_decision_events
            FOR SELECT TO carepulse_identity_owner USING (EXISTS (
                SELECT 1 FROM f01_private.b22_snapshot_scope() s
                WHERE followup_source_decision_events.organization_id=s.organization_id
                    AND EXISTS (SELECT 1 FROM public.visits v
                        WHERE v.organization_id=s.organization_id
                            AND v.id=followup_source_decision_events.source_visit_id
                            AND v.patient_id=s.patient_id)
            ));
        CREATE POLICY b22_snapshot_read ON public.attachments
            FOR SELECT TO carepulse_identity_owner USING (EXISTS (
                SELECT 1 FROM f01_private.b22_snapshot_scope() s
                WHERE attachments.organization_id = s.organization_id AND attachments.patient_id = s.patient_id
            ));
    """)


def _snapshot() -> None:
    op.execute("""
        SET LOCAL ROLE carepulse_identity_owner;
        CREATE FUNCTION public.f01_b22_snapshot()
        RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER
        SET search_path=pg_catalog,pg_temp SET timezone='UTC' AS $$
            SELECT jsonb_build_object(
                'schema_version', s.schema_version,
                'as_of', statement_timestamp(),
                'patient_id', s.patient_id,
                'patient', (SELECT to_jsonb(projected)
                    FROM (SELECT p.id, p.name_parts, p.phone_raw, p.phone_normalized,
                                 p.date_of_birth, p.declared_age::text AS declared_age,
                                 p.age_reference_date, p.preliminary_medical_history,
                                 p.chronic_illnesses, p.drug_allergies, p.food_allergies,
                                 p.prior_examination_notes, p.preliminary_test_information,
                                 p.archived, p.archived_at, p.demographic_revision,
                                 p.lifecycle_revision, p.created_at, p.updated_at
                          FROM public.patients p
                          WHERE p.organization_id = s.organization_id AND p.id = s.patient_id) projected),
                'appointments', (SELECT COALESCE(jsonb_agg(to_jsonb(projected)
                    ORDER BY projected.service_date, projected.id), '[]'::jsonb)
                    FROM (SELECT a.id, a.patient_id, a.doctor_staff_id, a.service_date, a.status,
                                 a.service_type, a.classification, a.lane, a.booking_mode,
                                 a.starts_at, a.ends_at, a.current_assignment_id, a.current_number,
                                 a.revision, a.created_at, a.updated_at
                          FROM public.appointments a
                          WHERE a.organization_id = s.organization_id AND a.patient_id = s.patient_id) projected),
                'appointment_history', (SELECT COALESCE(jsonb_agg(to_jsonb(projected)
                    ORDER BY projected.appointment_id, projected.appointment_revision, projected.id), '[]'::jsonb)
                    FROM (SELECT h.id, h.appointment_id, h.appointment_revision, h.action,
                                 h.old_status, h.new_status, h.old_service_date, h.new_service_date,
                                 h.old_number, h.new_number, h.actor_staff_id, h.actor_role,
                                 h.occurred_at, h.reason, h.price_snapshot_appointment_id,
                                 h.replacement_appointment_id
                          FROM public.appointment_history h
                          WHERE h.organization_id = s.organization_id AND EXISTS (SELECT 1 FROM public.appointments parent
                    WHERE parent.organization_id = h.organization_id
                      AND parent.id = h.appointment_id AND parent.patient_id = s.patient_id)) projected),
                'appointment_price_snapshots', (SELECT COALESCE(jsonb_agg(to_jsonb(projected)
                    ORDER BY projected.appointment_id), '[]'::jsonb)
                    FROM (SELECT p.appointment_id, p.service_type, p.classification,
                                 p.base_egp::text AS base_egp, p.discount_type,
                                 p.discount_value::text AS discount_value, p.discount_percent_text,
                                 p.discount_reason, p.is_free, p.net_egp::text AS net_egp,
                                 p.pricing_kind, p.pricing_version,
                                 p.creation_standard_base_egp::text AS creation_standard_base_egp,
                                 p.entitlement_provenance, p.created_at
                          FROM public.appointment_price_snapshots p
                          WHERE p.organization_id = s.organization_id AND EXISTS (SELECT 1 FROM public.appointments parent
                    WHERE parent.organization_id = p.organization_id
                      AND parent.id = p.appointment_id AND parent.patient_id = s.patient_id)) projected),
                'visits', (SELECT COALESCE(jsonb_agg(to_jsonb(projected)
                    ORDER BY projected.service_date, projected.id), '[]'::jsonb)
                    FROM (SELECT v.id, v.appointment_id, v.patient_id, v.doctor_staff_id,
                                 v.service_date, v.admission_history_revision, v.admitted_at,
                                 v.clinical_revision, v.examination, v.findings, v.diagnosis,
                                 v.medical_notes, v.treatment, v.tests, v.recommendation,
                                 v.followup_decision
                          FROM public.visits v
                          WHERE v.organization_id = s.organization_id AND v.patient_id = s.patient_id) projected),
                'clinical_revisions', (SELECT COALESCE(jsonb_agg(to_jsonb(projected)
                    ORDER BY projected.visit_id, projected.revision, projected.id), '[]'::jsonb)
                    FROM (SELECT r.id, r.visit_id, r.revision, r.change_kind, r.old_values,
                                 r.new_values, r.actor_staff_id, r.actor_role, r.occurred_at, r.reason
                          FROM public.clinical_revisions r
                          WHERE r.organization_id = s.organization_id AND EXISTS (SELECT 1 FROM public.visits parent
                    WHERE parent.organization_id = r.organization_id
                      AND parent.id = r.visit_id AND parent.patient_id = s.patient_id)) projected),
                'completion_attestations', (SELECT COALESCE(jsonb_agg(to_jsonb(projected)
                    ORDER BY projected.appointment_id, projected.id), '[]'::jsonb)
                    FROM (SELECT c.id, c.appointment_id, c.visit_id, c.completion_history_revision,
                                 c.examination_occurred, c.actor_staff_id, c.actor_role,
                                 c.completed_at, c.sensitive_audit_id
                          FROM public.completion_attestations c
                          WHERE c.organization_id = s.organization_id AND EXISTS (SELECT 1 FROM public.visits parent
                    WHERE parent.organization_id = c.organization_id
                      AND parent.id = c.visit_id AND parent.patient_id = s.patient_id)) projected),
                'followup_source_state', (SELECT COALESCE(jsonb_agg(to_jsonb(projected)
                    ORDER BY projected.visit_id), '[]'::jsonb)
                    FROM (SELECT f.visit_id, f.appointment_id, f.patient_id, f.doctor_staff_id,
                                 f.source_revision, f.provenance_state, f.baseline_clinical_revision,
                                 f.baseline_decision, f.baseline_actor_staff_id, f.baseline_actor_role,
                                 f.decision, f.decision_actor_staff_id, f.decision_actor_role
                          FROM public.followup_source_state f
                          WHERE f.organization_id = s.organization_id AND f.patient_id = s.patient_id) projected),
                'followup_source_decision_events', (SELECT COALESCE(jsonb_agg(to_jsonb(projected)
                    ORDER BY projected.source_visit_id, projected.source_revision, projected.id), '[]'::jsonb)
                    FROM (SELECT f.id, f.source_visit_id, f.source_revision, f.clinical_revision,
                                 f.policy_version, f.before_decision, f.before_actor_staff_id,
                                 f.before_actor_role, f.decision, f.actor_staff_id, f.actor_role,
                                 f.reason, f.occurred_at, f.sensitive_audit_id
                          FROM public.followup_source_decision_events f
                          WHERE f.organization_id=s.organization_id AND EXISTS (SELECT 1 FROM public.visits v
                              WHERE v.organization_id=s.organization_id AND v.id=f.source_visit_id
                                  AND v.patient_id=s.patient_id)) projected),
                'manifest', jsonb_build_object(
                    'schema_version', s.schema_version, 'as_of', statement_timestamp(),
                    'patient_id', s.patient_id,
                    'attachments', (SELECT COALESCE(jsonb_agg(jsonb_build_object(
                        'attachment_id', a.id, 'class', a.attachment_class,
                        'visit_id', a.visit_id, 'created_at', a.created_at,
                        'state', a.state, 'scan_outcome', a.scan_outcome,
                        'scan_available', a.state='CLEAN',
                        'independent_access_required', true,
                        'original_read_scope', CASE WHEN a.attachment_class='preliminary-report'
                            THEN 'DOCTOR_OR_RECEPTIONIST' ELSE 'DOCTOR_ONLY' END
                    ) ORDER BY a.created_at, a.id), '[]'::jsonb)
                    FROM public.attachments a
                    WHERE a.organization_id=s.organization_id AND a.patient_id=s.patient_id)
                )
            )
            FROM f01_private.b22_snapshot_scope() s
        $$;
        REVOKE ALL ON FUNCTION public.f01_b22_snapshot() FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.f01_b22_snapshot() TO carepulse_api;
        REVOKE EXECUTE ON FUNCTION f01_private.b22_snapshot_scope() FROM carepulse_migration;
        REVOKE USAGE ON SCHEMA f01_private FROM carepulse_migration;
        RESET ROLE;
        REVOKE CREATE ON SCHEMA public FROM carepulse_identity_owner;
    """)


def upgrade() -> None:
    _scope()
    _source_permissions()
    _snapshot()


def downgrade() -> None:
    raise RuntimeError("B-22 export snapshot migration is forward-only")
