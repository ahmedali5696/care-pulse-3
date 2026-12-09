"""Expose current Patient names only to the signed appointment collection."""

from alembic import op

revision = "0087_f7_collection_names"
down_revision = "0086_b27_preflight_discovery"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION public.f01_appointment_collection_patient_names(p_ids uuid[])
        RETURNS TABLE(appointment_id uuid, patient_name text)
        LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
        DECLARE
            authority record;
            tenant uuid;
            matched_ids uuid[];
            matched_names text[];
        BEGIN
            IF session_user <> 'carepulse_api' OR current_user <> 'carepulse_migration' THEN
                RAISE insufficient_privilege;
            END IF;
            -- Count the entire context, not just rows matching the intended scope.
            SELECT * INTO STRICT authority FROM public.f01_context();
            IF (authority.organization_id IS NOT NULL AND authority.staff_id IS NOT NULL
                AND authority.session_id <> '' AND authority.security_revision >= 0
                AND authority.request_id > 0 AND authority.stage = 'PRIMARY'
                AND authority.purpose = 'APPOINTMENT_BOOKING' AND authority.method = 'GET'
                AND authority.path = '/v1/appointments'
                AND authority.role IN ('DOCTOR_OWNER', 'RECEPTIONIST')) IS NOT TRUE THEN
                RAISE insufficient_privilege;
            END IF;
            tenant := authority.organization_id::uuid;
            PERFORM authority.staff_id::uuid;
            IF p_ids IS NULL OR cardinality(p_ids) > 100
                OR (cardinality(p_ids) > 0 AND array_ndims(p_ids) IS DISTINCT FROM 1) THEN
                RAISE insufficient_privilege;
            END IF;
            IF array_position(p_ids, NULL) IS NOT NULL THEN
                RAISE insufficient_privilege;
            END IF;

            -- The migration owner has broad maintenance policies; both joins must be tenant-bound.
            SELECT array_agg(a.id ORDER BY a.id),
                   array_agg(array_to_string(p.name_parts, ' ') ORDER BY a.id)
                INTO matched_ids, matched_names
            FROM public.appointments a
            JOIN public.patients p ON p.organization_id = a.organization_id AND p.id = a.patient_id
            WHERE a.organization_id = tenant AND p.organization_id = tenant AND a.id = ANY(p_ids);
            IF coalesce(cardinality(matched_ids), 0) <>
                (SELECT count(DISTINCT requested.id) FROM unnest(p_ids) AS requested(id)) THEN
                RAISE insufficient_privilege;
            END IF;
            -- f01_context rechecks the activation horizon against the live clock.
            IF (SELECT count(*) = 1 AND bool_and(to_jsonb(c) = to_jsonb(authority))
                FROM public.f01_context() c) IS NOT TRUE THEN
                RAISE insufficient_privilege;
            END IF;
            RETURN QUERY SELECT ids.id, ids.name FROM unnest(matched_ids, matched_names) AS ids(id, name);
        EXCEPTION
            WHEN insufficient_privilege OR no_data_found OR too_many_rows OR invalid_text_representation THEN
                RAISE EXCEPTION 'Appointment collection patient names denied' USING ERRCODE='42501';
        END $$;
        REVOKE ALL ON FUNCTION public.f01_appointment_collection_patient_names(uuid[]) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.f01_appointment_collection_patient_names(uuid[]) TO carepulse_api;
    """)


def downgrade() -> None:
    raise RuntimeError("F7 collection patient names migration is forward-only")
