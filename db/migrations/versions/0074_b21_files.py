"""B-21 signed attachment phase registration and scoped file capabilities."""

from alembic import op

revision = "0074_b21_files"
down_revision = "0073_d10_files"
branch_labels = None
depends_on = None


_ROUTES = (
    ("POST", "/upload", "ATTACHMENT_UPLOAD"),
    ("POST", "/upload/publish", "ATTACHMENT_UPLOAD_PUBLISH"),
    ("GET", "/upload/status", "ATTACHMENT_UPLOAD_STATUS"),
    ("POST", "/finalize/prepare", "ATTACHMENT_FINALIZE_PREPARE"),
    ("POST", "/finalize/publish", "ATTACHMENT_FINALIZE_PUBLISH"),
    ("GET", "/finalize/status", "ATTACHMENT_FINALIZE_STATUS"),
    ("GET", "", "ATTACHMENT_READ"),
    ("POST", "/download-grants", "ATTACHMENT_GRANT_ISSUE"),
    ("POST", "/download/preflight", "ATTACHMENT_DOWNLOAD_PREFLIGHT"),
    ("POST", "/download/redeem", "ATTACHMENT_DOWNLOAD_REDEEM"),
    ("GET", "/download/status", "ATTACHMENT_DOWNLOAD_STATUS"),
)


def _identity() -> None:
    op.execute("""
        GRANT CREATE ON SCHEMA public TO carepulse_identity_owner;
        SET LOCAL ROLE carepulse_identity_owner;
        ALTER TABLE f01_private.requests ADD COLUMN b21_command jsonb,
            ADD COLUMN b21_digest text;
    """)
    bind = op.get_bind()
    definition = bind.exec_driver_sql(
        "SELECT pg_get_functiondef('f01_private.route_purpose(text,text)'::regprocedure)"
    ).scalar_one()
    if definition.count("RETURN CASE") != 1:
        raise RuntimeError("Unexpected F-01 route declaration")
    routes = "\n".join(
        f"WHEN p_method='{method}' AND p_path ~ "
        f"('^/v1/attachments/' || uuid_pattern || '{suffix}$') THEN '{purpose}'"
        for method, suffix, purpose in _ROUTES
    )
    bind.exec_driver_sql(
        definition.replace(
            "RETURN CASE",
            "RETURN CASE\nWHEN p_method='POST' AND p_path='/v1/attachments/initiate'"
            " THEN 'ATTACHMENT_INITIATE'\n" + routes,
        ),
        execution_options={"no_parameters": True},
    )
    bind.exec_driver_sql(
        r"""
        ALTER FUNCTION public.f01_register_proof(bytea,text,bytea,bytea)
            RENAME TO f01_register_proof_before_b21;
        REVOKE ALL ON FUNCTION public.f01_register_proof_before_b21(bytea,text,bytea,bytea)
            FROM PUBLIC,carepulse_gate;

        CREATE FUNCTION f01_private.b21_exact_fields(p_value jsonb,p_required text[],
            p_optional text[] DEFAULT ARRAY[]::text[]) RETURNS boolean
        LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,pg_temp AS $$
            SELECT jsonb_typeof(p_value)='object' AND p_value ?& p_required
                AND p_value - (p_required || p_optional) = '{}'::jsonb;
        $$;

        CREATE FUNCTION f01_private.b21_query(p_query text) RETURNS jsonb
        LANGUAGE plpgsql IMMUTABLE SET search_path=pg_catalog,pg_temp AS $$
        DECLARE query_value jsonb;
        BEGIN
            IF p_query !~ '^[a-z_]+=[A-Za-z0-9_-]+(&[a-z_]+=[A-Za-z0-9_-]+)*$'
                OR EXISTS (SELECT 1 FROM regexp_split_to_table(p_query,'&') p
                    GROUP BY split_part(p,'=',1) HAVING count(*)>1) THEN
                RAISE EXCEPTION 'Invalid attachment query' USING ERRCODE='22023';
            END IF;
            SELECT jsonb_object_agg(split_part(p,'=',1),split_part(p,'=',2))
                INTO query_value FROM regexp_split_to_table(p_query,'&') p;
            IF coalesce(query_value->>'policy_digest','') !~ '^[0-9a-f]{64}$' THEN
                RAISE EXCEPTION 'Invalid attachment policy selector' USING ERRCODE='22023';
            END IF;
            RETURN query_value;
        END $$;

        CREATE FUNCTION f01_private.b21_command_digest(p_operation text,p_target jsonb,
            p_body jsonb) RETURNS text
        LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,pg_temp AS $$
            SELECT encode(sha256(convert_to(f01_private.canonical_intake_json(
                jsonb_build_object('operation',p_operation,'target',p_target,'body',p_body)::json),
                'UTF8')),'hex');
        $$;

        CREATE FUNCTION public.f01_register_proof(payload bytea,key_id text,mac bytea,body bytea)
        RETURNS bigint LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE request_id bigint; req f01_private.requests%ROWTYPE; raw json;
            command jsonb; selectors jsonb; field text; target uuid; signed_digest text;
            chunk_fields constant text[]:=ARRAY['offset','chunk_length','chunk_digest','total_length','whole_digest'];
            phase_fields text[];
        BEGIN
            request_id:=public.f01_register_proof_before_b21(payload,key_id,mac,body);
            SELECT * INTO STRICT req FROM f01_private.requests r WHERE r.id=request_id;
            IF req.purpose NOT IN ('ATTACHMENT_INITIATE','ATTACHMENT_UPLOAD','ATTACHMENT_UPLOAD_PUBLISH',
                'ATTACHMENT_UPLOAD_STATUS','ATTACHMENT_FINALIZE_PREPARE','ATTACHMENT_FINALIZE_PUBLISH',
                'ATTACHMENT_FINALIZE_STATUS','ATTACHMENT_READ','ATTACHMENT_GRANT_ISSUE',
                'ATTACHMENT_DOWNLOAD_PREFLIGHT','ATTACHMENT_DOWNLOAD_REDEEM','ATTACHMENT_DOWNLOAD_STATUS') THEN
                RETURN request_id;
            END IF;
            BEGIN
                selectors:=f01_private.b21_query(req.query);
                IF req.purpose<>'ATTACHMENT_INITIATE' THEN
                    target:=split_part(req.path,'/',4)::uuid;
                END IF;
                IF req.purpose='ATTACHMENT_UPLOAD' THEN
                    IF NOT f01_private.b21_exact_fields(selectors,ARRAY['generation','offset',
                        'total_length','whole_digest','expected_revision','policy_digest'])
                        OR octet_length(body) NOT BETWEEN 1 AND 1048576 THEN
                        RAISE EXCEPTION 'Invalid chunk scope' USING ERRCODE='22023';
                    END IF;
                    command:=selectors || jsonb_build_object('chunk_length',octet_length(body),
                        'chunk_digest',req.body_sha256);
                ELSIF req.method='GET' THEN
                    IF octet_length(body)<>0 THEN
                        RAISE EXCEPTION 'Invalid attachment status body' USING ERRCODE='22023';
                    END IF;
                    phase_fields:=CASE req.purpose
                        WHEN 'ATTACHMENT_UPLOAD_STATUS' THEN ARRAY['generation','policy_digest']
                        WHEN 'ATTACHMENT_FINALIZE_STATUS' THEN ARRAY['generation','request_digest','policy_digest']
                        WHEN 'ATTACHMENT_DOWNLOAD_STATUS' THEN ARRAY['attempt_id','policy_digest']
                        ELSE ARRAY['policy_digest'] END;
                    IF NOT f01_private.b21_exact_fields(selectors,phase_fields)
                        AND NOT (req.purpose='ATTACHMENT_UPLOAD_STATUS'
                            AND f01_private.b21_exact_fields(selectors,phase_fields || chunk_fields)) THEN
                        RAISE EXCEPTION 'Invalid attachment status selectors' USING ERRCODE='22023';
                    END IF;
                    command:=selectors;
                ELSE
                    IF NOT f01_private.b21_exact_fields(selectors,ARRAY['policy_digest']) THEN
                        RAISE EXCEPTION 'Invalid attachment phase query' USING ERRCODE='22023';
                    END IF;
                    raw:=convert_from(body,'UTF8')::json;
                    PERFORM f01_private.canonical_intake_json(raw);
                    command:=raw::jsonb;
                    phase_fields:=CASE req.purpose
                        WHEN 'ATTACHMENT_INITIATE' THEN ARRAY['patient_id','class','filename','declared_mime','size_bytes']
                        WHEN 'ATTACHMENT_UPLOAD_PUBLISH' THEN ARRAY['attempt_id','generation','expected_revision'] || chunk_fields
                        WHEN 'ATTACHMENT_FINALIZE_PREPARE' THEN ARRAY['generation','expected_revision']
                        WHEN 'ATTACHMENT_FINALIZE_PUBLISH' THEN ARRAY['attempt_id','generation','expected_revision','source_digest','candidate_digest']
                        WHEN 'ATTACHMENT_DOWNLOAD_PREFLIGHT' THEN ARRAY['bearer']
                        WHEN 'ATTACHMENT_DOWNLOAD_REDEEM' THEN ARRAY['bearer','attempt_id']
                        ELSE ARRAY[]::text[] END;
                    IF NOT f01_private.b21_exact_fields(command,phase_fields,
                        CASE WHEN req.purpose='ATTACHMENT_INITIATE' THEN ARRAY['visit_id']
                            ELSE ARRAY[]::text[] END) THEN
                        RAISE EXCEPTION 'Invalid attachment command fields' USING ERRCODE='22023';
                    END IF;
                    FOREACH field IN ARRAY ARRAY['generation','expected_revision','offset','total_length','chunk_length','size_bytes'] LOOP
                        IF command ? field AND (jsonb_typeof(command->field)<>'number'
                            OR NOT f01_private.b16_revision(raw->field)) THEN
                            RAISE EXCEPTION 'Invalid attachment counter' USING ERRCODE='22023';
                        END IF;
                    END LOOP;
                    FOREACH field IN ARRAY ARRAY['patient_id','attempt_id','visit_id','class','filename',
                        'declared_mime','bearer','whole_digest','chunk_digest','source_digest','candidate_digest'] LOOP
                        IF command ? field AND NOT (field='visit_id' AND command->field='null'::jsonb)
                            AND jsonb_typeof(command->field)<>'string' THEN
                            RAISE EXCEPTION 'Invalid attachment field' USING ERRCODE='22023';
                        END IF;
                    END LOOP;
                    IF req.purpose='ATTACHMENT_INITIATE' THEN
                        target:=(command->>'patient_id')::uuid;
                        IF command->>'class' NOT IN ('preliminary-report','preliminary-test-image',
                            'clinical-report','handwritten-prescription')
                            OR (command->>'visit_id' IS NULL AND command->>'class' NOT IN
                                ('preliminary-report','preliminary-test-image'))
                            OR btrim(command->>'filename')='' OR btrim(command->>'declared_mime')='' THEN
                            RAISE EXCEPTION 'Invalid attachment initiation' USING ERRCODE='22023';
                        END IF;
                        PERFORM (command->>'visit_id')::uuid;
                        signed_digest:=f01_private.b21_command_digest('attachments.initiate',
                            jsonb_build_object('patient_id',target),
                            (command-'class'-'patient_id') || jsonb_build_object(
                                'attachment_class',command->>'class','patient_id',target)
                            || CASE WHEN command ? 'visit_id' THEN jsonb_build_object(
                                'visit_id',(command->>'visit_id')::uuid) ELSE '{}'::jsonb END);
                    ELSIF req.purpose IN ('ATTACHMENT_FINALIZE_PREPARE','ATTACHMENT_FINALIZE_PUBLISH') THEN
                        signed_digest:=f01_private.b21_command_digest('attachments.finalize',
                            jsonb_build_object('attachment_id',target),
                            jsonb_build_object('generation',(command->>'generation')::bigint,
                            'expected_revision',(command->>'expected_revision')::bigint
                                - CASE WHEN req.purpose='ATTACHMENT_FINALIZE_PUBLISH' THEN 1 ELSE 0 END));
                    ELSIF req.purpose IN ('ATTACHMENT_DOWNLOAD_PREFLIGHT','ATTACHMENT_DOWNLOAD_REDEEM') THEN
                        IF command->>'bearer' !~ '^[A-Za-z0-9_-]{43}$' THEN
                            RAISE EXCEPTION 'Invalid attachment grant' USING ERRCODE='22023';
                        END IF;
                        command:=(command-'bearer') || jsonb_build_object('bearer_digest',
                            encode(sha256(convert_to(command->>'bearer','UTF8')),'hex'));
                    END IF;
                    command:=command || selectors;
                END IF;
                FOREACH field IN ARRAY ARRAY['generation','expected_revision','offset','total_length','chunk_length','size_bytes'] LOOP
                    IF command ? field AND ((command->>field) !~ '^(0|[1-9][0-9]{0,18})$'
                        OR (command->>field)::bigint > 2147483647
                        OR (command->>field)::bigint < CASE WHEN field IN
                            ('generation','total_length','chunk_length','size_bytes') THEN 1 ELSE 0 END) THEN
                        RAISE EXCEPTION 'Invalid attachment counter' USING ERRCODE='22023';
                    END IF;
                END LOOP;
                FOREACH field IN ARRAY ARRAY['whole_digest','chunk_digest','source_digest','candidate_digest','request_digest'] LOOP
                    IF command ? field AND (command->>field) !~ '^[0-9a-f]{64}$' THEN
                        RAISE EXCEPTION 'Invalid attachment digest' USING ERRCODE='22023';
                    END IF;
                END LOOP;
                IF command ? 'attempt_id' THEN PERFORM (command->>'attempt_id')::uuid; END IF;
                IF command ? 'chunk_length' AND ((command->>'chunk_length')::bigint>1048576
                    OR (command->>'chunk_length')::bigint>(command->>'total_length')::bigint
                    OR (command->>'offset')::bigint>(command->>'total_length')::bigint-(command->>'chunk_length')::bigint) THEN
                    RAISE EXCEPTION 'Invalid attachment chunk extent' USING ERRCODE='22023';
                END IF;
                IF req.purpose IN ('ATTACHMENT_INITIATE','ATTACHMENT_FINALIZE_PREPARE',
                    'ATTACHMENT_FINALIZE_PUBLISH','ATTACHMENT_FINALIZE_STATUS')
                    AND (length(req.idempotency_key) NOT BETWEEN 1 AND 128
                        OR btrim(req.idempotency_key)<>req.idempotency_key) THEN
                    RAISE EXCEPTION 'Invalid attachment command key' USING ERRCODE='22023';
                END IF;
                IF req.purpose='ATTACHMENT_FINALIZE_STATUS' THEN
                    signed_digest:=command->>'request_digest';
                END IF;
                IF req.purpose IN ('ATTACHMENT_UPLOAD','ATTACHMENT_UPLOAD_PUBLISH')
                    AND req.idempotency_key IS DISTINCT FROM
                        'upload:'||(command->>'generation')||':'||(command->>'offset') THEN
                    RAISE EXCEPTION 'Upload command key denied' USING ERRCODE='22023';
                END IF;
                IF req.purpose='ATTACHMENT_UPLOAD_STATUS' AND req.idempotency_key IS DISTINCT FROM
                    (CASE WHEN command ? 'offset' THEN
                        'upload:'||(command->>'generation')||':'||(command->>'offset')
                    ELSE '' END) THEN
                    RAISE EXCEPTION 'Upload status key denied' USING ERRCODE='22023';
                END IF;
                UPDATE f01_private.requests SET target_id=target,b21_command=command,b21_digest=signed_digest
                    WHERE id=request_id;
            EXCEPTION WHEN data_exception THEN
                UPDATE f01_private.requests SET body_scope_valid=false WHERE id=request_id;
            END;
            RETURN request_id;
        END $$;

        CREATE FUNCTION public.f01_b21_authority()
        RETURNS TABLE(organization_id uuid,staff_id uuid,role text,purpose text,target_id uuid,
            session_id text,security_revision bigint,idempotency_key text,command jsonb,digest text,body_digest text)
        LANGUAGE sql VOLATILE SECURITY DEFINER ROWS 1 SET search_path=pg_catalog,pg_temp AS $$
            SELECT r.organization_id,r.staff_id,r.role,r.purpose,r.target_id,r.session_id,
                r.security_revision,r.idempotency_key,r.b21_command,r.b21_digest,r.body_sha256
            FROM public.f01_context() c JOIN f01_private.requests r ON r.id=c.request_id
            WHERE c.stage='PRIMARY' AND r.body_scope_valid AND r.b21_command IS NOT NULL
                AND r.target_id IS NOT NULL AND r.role IN ('DOCTOR_OWNER','RECEPTIONIST');
        $$;
        REVOKE ALL ON FUNCTION f01_private.b21_exact_fields(jsonb,text[],text[]),
            f01_private.b21_query(text),f01_private.b21_command_digest(text,jsonb,jsonb),
            public.f01_register_proof(bytea,text,bytea,bytea),public.f01_b21_authority() FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.f01_register_proof(bytea,text,bytea,bytea) TO carepulse_gate;
        GRANT EXECUTE ON FUNCTION public.f01_b21_authority() TO carepulse_migration,carepulse_api;
        """,
        execution_options={"no_parameters": True},
    )
    op.execute(
        "RESET ROLE; REVOKE CREATE ON SCHEMA public FROM carepulse_identity_owner"
    )


def _reservation_and_scope() -> None:
    op.execute("""
        ALTER TABLE public.attachments ADD COLUMN reserved_bytes bigint,
            ADD COLUMN initiation_key text,
            ADD CONSTRAINT b21_reservation_size CHECK (reserved_bytes IS NULL OR
                (reserved_bytes>0 AND (total_length IS NULL OR total_length=reserved_bytes))),
            ADD CONSTRAINT b21_reservation_key CHECK (initiation_key IS NULL OR
                (length(initiation_key) BETWEEN 1 AND 128 AND reserved_bytes IS NOT NULL));
        CREATE UNIQUE INDEX b21_attachment_initiation_unique ON public.attachments
            (organization_id,uploader_id,initiation_key) WHERE initiation_key IS NOT NULL;

        CREATE FUNCTION public.f01_b21_assert_live() RETURNS void
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM public.f01_b21_authority()) THEN
                RAISE EXCEPTION 'Attachment phase denied' USING ERRCODE='42501';
            END IF;
        END $$;

        CREATE FUNCTION public.b21_attachment_authorized(a public.attachments)
        RETURNS boolean LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
            SELECT EXISTS (SELECT 1 FROM public.f01_b21_authority() c
                WHERE c.organization_id=a.organization_id AND (
                (c.purpose='ATTACHMENT_INITIATE' AND c.target_id=a.patient_id
                    AND c.staff_id=a.uploader_id AND c.idempotency_key=a.initiation_key)
                OR (c.target_id=a.id AND (
                    (c.purpose='ATTACHMENT_READ' AND (c.role='DOCTOR_OWNER' OR
                        a.uploader_id=c.staff_id OR (a.attachment_class='preliminary-report' AND a.state='CLEAN')))
                    OR (c.purpose IN ('ATTACHMENT_UPLOAD','ATTACHMENT_UPLOAD_PUBLISH','ATTACHMENT_UPLOAD_STATUS',
                        'ATTACHMENT_FINALIZE_PREPARE','ATTACHMENT_FINALIZE_PUBLISH','ATTACHMENT_FINALIZE_STATUS')
                        AND a.uploader_id=c.staff_id)
                    OR (c.purpose IN ('ATTACHMENT_GRANT_ISSUE','ATTACHMENT_DOWNLOAD_PREFLIGHT',
                        'ATTACHMENT_DOWNLOAD_REDEEM','ATTACHMENT_DOWNLOAD_STATUS') AND a.state='CLEAN'
                        AND (c.role='DOCTOR_OWNER' OR a.attachment_class='preliminary-report'))))));
        $$;

        CREATE FUNCTION public.f01_b21_lock_patient() RETURNS void
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE c record; a public.attachments%ROWTYPE; patient uuid; visit uuid; appointment uuid;
        BEGIN
            SELECT * INTO c FROM public.f01_b21_authority();
            IF NOT FOUND THEN RAISE EXCEPTION 'Attachment scope denied' USING ERRCODE='42501'; END IF;
            IF c.purpose='ATTACHMENT_INITIATE' THEN
                patient:=c.target_id;
                visit:=(c.command->>'visit_id')::uuid;
            ELSE
                SELECT * INTO a FROM public.attachments x
                    WHERE x.organization_id=c.organization_id AND x.id=c.target_id;
                IF NOT FOUND THEN RAISE EXCEPTION 'Attachment unavailable' USING ERRCODE='P0002'; END IF;
                IF NOT public.b21_attachment_authorized(a) THEN
                    RAISE EXCEPTION 'Attachment scope denied' USING ERRCODE='42501';
                END IF;
                patient:=a.patient_id;
                visit:=a.visit_id;
            END IF;
            PERFORM 1 FROM public.patients p WHERE p.organization_id=c.organization_id AND p.id=patient FOR UPDATE;
            IF NOT FOUND THEN RAISE EXCEPTION 'Patient unavailable' USING ERRCODE='P0002'; END IF;
            IF visit IS NOT NULL THEN
                SELECT v.appointment_id INTO appointment FROM public.visits v
                    WHERE v.organization_id=c.organization_id AND v.patient_id=patient AND v.id=visit;
                IF NOT FOUND THEN RAISE EXCEPTION 'Visit unavailable' USING ERRCODE='P0002'; END IF;
                PERFORM 1 FROM public.appointments x WHERE x.organization_id=c.organization_id
                    AND x.id=appointment FOR UPDATE;
                IF NOT FOUND THEN RAISE EXCEPTION 'Visit unavailable' USING ERRCODE='P0002'; END IF;
                PERFORM 1 FROM public.visits v WHERE v.organization_id=c.organization_id
                    AND v.patient_id=patient AND v.id=visit AND v.appointment_id=appointment FOR UPDATE;
                IF NOT FOUND THEN RAISE EXCEPTION 'Visit unavailable' USING ERRCODE='P0002'; END IF;
            END IF;
            PERFORM public.f01_b21_assert_live();
        END $$;

        CREATE FUNCTION public.f01_b21_reservation_totals()
        RETURNS TABLE(file_count bigint,total_bytes bigint)
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE c record; patient uuid;
        BEGIN
            SELECT * INTO c FROM public.f01_b21_authority();
            IF NOT FOUND OR c.purpose NOT IN ('ATTACHMENT_INITIATE','ATTACHMENT_UPLOAD',
                'ATTACHMENT_UPLOAD_PUBLISH','ATTACHMENT_UPLOAD_STATUS','ATTACHMENT_FINALIZE_PREPARE','ATTACHMENT_FINALIZE_PUBLISH') THEN
                RAISE EXCEPTION 'Reservation scope denied' USING ERRCODE='42501';
            END IF;
            PERFORM public.f01_b21_lock_patient();
            IF c.purpose='ATTACHMENT_INITIATE' THEN patient:=c.target_id;
            ELSE SELECT a.patient_id INTO STRICT patient FROM public.attachments a
                WHERE a.organization_id=c.organization_id AND a.id=c.target_id; END IF;
            IF EXISTS (SELECT 1 FROM public.attachments a WHERE a.organization_id=c.organization_id
                AND a.patient_id=patient AND a.state<>'DISPOSED' AND
                coalesce(a.reserved_bytes,a.total_length) IS NULL) THEN
                RAISE EXCEPTION 'Reservation evidence unavailable' USING ERRCODE='23514';
            END IF;
            RETURN QUERY SELECT count(*),coalesce(sum(coalesce(a.reserved_bytes,a.total_length)),0)::bigint
                FROM public.attachments a WHERE a.organization_id=c.organization_id
                AND a.patient_id=patient AND a.state<>'DISPOSED';
        END $$;
        REVOKE ALL ON FUNCTION public.f01_b21_assert_live(),public.b21_attachment_authorized(public.attachments),
            public.f01_b21_lock_patient(),public.f01_b21_reservation_totals() FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.f01_b21_assert_live(),public.b21_attachment_authorized(public.attachments),
            public.f01_b21_lock_patient(),public.f01_b21_reservation_totals() TO carepulse_api;
    """)


def _attachment_acl() -> None:
    op.execute("""
        CREATE FUNCTION public.b21_guard_attachment_scope() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE c record;
        BEGIN
            IF TG_OP='UPDATE' AND (NEW.reserved_bytes,NEW.initiation_key) IS DISTINCT FROM
                (OLD.reserved_bytes,OLD.initiation_key) THEN
                RAISE EXCEPTION 'Reservation identity is immutable' USING ERRCODE='23514';
            END IF;
            IF session_user<>'carepulse_api' THEN RETURN NEW; END IF;
            SELECT * INTO c FROM public.f01_b21_authority();
            IF NOT FOUND OR c.organization_id<>NEW.organization_id OR c.staff_id<>NEW.uploader_id
                OR c.role<>NEW.uploader_role THEN
                RAISE EXCEPTION 'Attachment writer denied' USING ERRCODE='42501';
            END IF;
            IF TG_OP='INSERT' THEN
                IF c.purpose<>'ATTACHMENT_INITIATE' OR c.target_id<>NEW.patient_id
                    OR (c.command->>'visit_id')::uuid IS DISTINCT FROM NEW.visit_id
                    OR c.command->>'class' IS DISTINCT FROM NEW.attachment_class
                    OR c.command->>'filename' IS DISTINCT FROM NEW.original_filename
                    OR c.command->>'declared_mime' IS DISTINCT FROM NEW.declared_mime
                    OR (c.command->>'size_bytes')::bigint IS DISTINCT FROM NEW.reserved_bytes THEN
                    RAISE EXCEPTION 'Attachment reservation scope denied' USING ERRCODE='42501';
                END IF;
                NEW.initiation_key:=c.idempotency_key;
                RETURN NEW;
            END IF;
            IF c.target_id<>NEW.id OR (c.command->>'generation')::bigint IS DISTINCT FROM OLD.generation
                OR (c.command->>'expected_revision')::bigint IS DISTINCT FROM OLD.revision
                OR NEW.generation<>OLD.generation THEN
                RAISE EXCEPTION 'Attachment phase fence denied' USING ERRCODE='42501';
            END IF;
            IF c.purpose='ATTACHMENT_UPLOAD' THEN
                IF OLD.state NOT IN ('INITIATED','UPLOADING') OR NEW.state<>'UPLOADING'
                    OR NEW.committed_offset<>OLD.committed_offset
                    OR (NEW.total_length,NEW.whole_digest) IS DISTINCT FROM
                        ((c.command->>'total_length')::bigint,c.command->>'whole_digest') THEN
                    RAISE EXCEPTION 'Upload reservation denied' USING ERRCODE='42501';
                END IF;
            ELSIF c.purpose='ATTACHMENT_UPLOAD_PUBLISH' THEN
                IF OLD.state<>'UPLOADING' OR NEW.state NOT IN ('UPLOADING','STAGED')
                    OR OLD.committed_offset<>(c.command->>'offset')::bigint
                    OR NEW.committed_offset<>OLD.committed_offset+(c.command->>'chunk_length')::bigint THEN
                    RAISE EXCEPTION 'Upload publication denied' USING ERRCODE='42501';
                END IF;
            ELSIF c.purpose='ATTACHMENT_FINALIZE_PREPARE' THEN
                IF OLD.state<>'STAGED' OR NEW.state<>'SCANNING' THEN
                    RAISE EXCEPTION 'Finalize reservation denied' USING ERRCODE='42501';
                END IF;
            ELSIF c.purpose='ATTACHMENT_FINALIZE_PUBLISH' THEN
                IF OLD.state<>'SCANNING' OR NEW.state NOT IN ('CLEAN','FAILED','REJECTED','QUARANTINED')
                    OR OLD.source_digest IS DISTINCT FROM c.command->>'source_digest' THEN
                    RAISE EXCEPTION 'Finalize publication denied' USING ERRCODE='42501';
                END IF;
            ELSE
                RAISE EXCEPTION 'Attachment writer purpose denied' USING ERRCODE='42501';
            END IF;
            RETURN NEW;
        END $$;
        CREATE TRIGGER b21_attachment_scope BEFORE INSERT OR UPDATE ON public.attachments
            FOR EACH ROW EXECUTE FUNCTION public.b21_guard_attachment_scope();
        REVOKE ALL ON FUNCTION public.b21_guard_attachment_scope() FROM PUBLIC;

        GRANT SELECT ON public.attachments TO carepulse_api;
        GRANT INSERT (id,organization_id,patient_id,visit_id,attachment_class,uploader_id,uploader_role,
            original_filename,declared_mime,extension,reserved_bytes) ON public.attachments TO carepulse_api;
        GRANT UPDATE (state,revision,total_length,whole_digest,committed_offset,assembly_length,assembly_digest,
            byte_length,source_digest,detected_mime,scan_outcome,scan_engine,scan_engine_version,
            scan_source_digest,private_object_id,finalized_at,failure_category) ON public.attachments TO carepulse_api;
        CREATE POLICY b21_attachment_read ON public.attachments FOR SELECT TO carepulse_api USING (
            public.b21_attachment_authorized(attachments) AND EXISTS (
                SELECT 1 FROM public.f01_b21_authority() c WHERE c.purpose<>'ATTACHMENT_READ'));
        CREATE POLICY b21_attachment_insert ON public.attachments FOR INSERT TO carepulse_api WITH CHECK (
            public.b21_attachment_authorized(attachments) AND EXISTS (
                SELECT 1 FROM public.f01_b21_authority() c WHERE c.purpose='ATTACHMENT_INITIATE'));
        CREATE POLICY b21_attachment_write ON public.attachments FOR UPDATE TO carepulse_api USING (
            public.b21_attachment_authorized(attachments) AND EXISTS (
                SELECT 1 FROM public.f01_b21_authority() c WHERE c.purpose<>'ATTACHMENT_READ'))
            WITH CHECK (public.b21_attachment_authorized(attachments) AND EXISTS (
                SELECT 1 FROM public.f01_b21_authority() c WHERE c.purpose IN (
                    'ATTACHMENT_UPLOAD','ATTACHMENT_FINALIZE_PREPARE','ATTACHMENT_FINALIZE_PUBLISH')));
    """)


def _attempt_acl() -> None:
    op.execute("""
        CREATE FUNCTION public.b21_attempt_scope(s public.staging_attempts, write_scope boolean)
        RETURNS boolean LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
            SELECT EXISTS (SELECT 1 FROM public.f01_b21_authority() c
                JOIN public.attachments a ON a.organization_id=c.organization_id AND a.id=c.target_id
                WHERE s.owner_kind='ATTACHMENT' AND s.attachment_id=a.id AND s.organization_id=a.organization_id
                AND s.patient_id=a.patient_id AND s.generation=a.generation AND public.b21_attachment_authorized(a)
                AND s.actor_id=c.staff_id AND (
                    (NOT write_scope AND s.phase='ATTACHMENT_UPLOAD' AND c.purpose IN (
                        'ATTACHMENT_UPLOAD','ATTACHMENT_UPLOAD_PUBLISH','ATTACHMENT_UPLOAD_STATUS',
                        'ATTACHMENT_FINALIZE_PREPARE','ATTACHMENT_FINALIZE_PUBLISH'))
                    OR (NOT write_scope AND s.phase='ATTACHMENT_FINALIZE_PREPARE'
                        AND c.purpose IN ('ATTACHMENT_FINALIZE_PREPARE','ATTACHMENT_FINALIZE_PUBLISH','ATTACHMENT_FINALIZE_STATUS')
                        AND s.idempotency_key=c.idempotency_key)
                    OR (s.session_id=c.session_id AND s.security_revision=c.security_revision AND (
                        (s.phase='ATTACHMENT_DOWNLOAD_PREFLIGHT' AND c.purpose='ATTACHMENT_DOWNLOAD_STATUS'
                            AND s.attempt_id=(c.command->>'attempt_id')::uuid AND NOT write_scope)
                        OR (s.phase='ATTACHMENT_DOWNLOAD_PREFLIGHT' AND c.purpose IN (
                            'ATTACHMENT_DOWNLOAD_PREFLIGHT','ATTACHMENT_DOWNLOAD_REDEEM') AND EXISTS (
                            SELECT 1 FROM public.download_grants g
                            JOIN public.private_objects o ON o.organization_id=g.organization_id AND o.id=g.private_object_id
                            WHERE g.organization_id=s.organization_id AND g.id=s.grant_id
                            AND g.bearer_digest=c.command->>'bearer_digest'
                            AND s.input_digest=o.source_digest AND s.expected_revision=a.revision
                            AND (s.lease_expires_at IS NULL OR s.lease_expires_at<=g.expires_at)
                            AND (s.candidate_digest IS NULL OR s.candidate_digest=s.input_digest))
                            AND (c.purpose='ATTACHMENT_DOWNLOAD_PREFLIGHT' OR s.attempt_id=(c.command->>'attempt_id')::uuid))
                        OR (s.phase='ATTACHMENT_UPLOAD' AND c.purpose IN ('ATTACHMENT_UPLOAD','ATTACHMENT_UPLOAD_PUBLISH')
                            AND s.idempotency_key=c.idempotency_key AND s.generation=(c.command->>'generation')::bigint
                            AND (s.chunk_offset,s.chunk_length,s.chunk_digest,s.total_length,s.whole_digest)
                                = ((c.command->>'offset')::bigint,(c.command->>'chunk_length')::bigint,
                                    c.command->>'chunk_digest',(c.command->>'total_length')::bigint,c.command->>'whole_digest')
                            AND s.request_digest=s.chunk_digest AND s.input_digest=s.chunk_digest
                            AND ((c.purpose='ATTACHMENT_UPLOAD' AND s.expected_revision IN (
                                (c.command->>'expected_revision')::bigint,(c.command->>'expected_revision')::bigint+1))
                                OR (c.purpose='ATTACHMENT_UPLOAD_PUBLISH' AND s.attempt_id=(c.command->>'attempt_id')::uuid
                                    AND s.expected_revision=(c.command->>'expected_revision')::bigint)))
                        OR (s.phase='ATTACHMENT_FINALIZE_PREPARE' AND c.purpose IN (
                            'ATTACHMENT_FINALIZE_PREPARE','ATTACHMENT_FINALIZE_PUBLISH')
                            AND s.generation=(c.command->>'generation')::bigint AND s.idempotency_key=c.idempotency_key
                            AND s.request_digest=c.digest
                            AND ((c.purpose='ATTACHMENT_FINALIZE_PREPARE'
                                AND s.expected_revision=(c.command->>'expected_revision')::bigint+1)
                                OR (c.purpose='ATTACHMENT_FINALIZE_PUBLISH'
                                    AND s.attempt_id=(c.command->>'attempt_id')::uuid
                                    AND s.expected_revision=(c.command->>'expected_revision')::bigint
                                    AND s.input_digest=c.command->>'source_digest'
                                    AND (s.candidate_digest IS NULL OR s.candidate_digest=c.command->>'candidate_digest'))))
                    ))
                ));
        $$;
        CREATE FUNCTION public.b21_guard_attempt_scope() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE c record;
        BEGIN
            IF session_user<>'carepulse_api' THEN RETURN NEW; END IF;
            SELECT * INTO c FROM public.f01_b21_authority();
            IF NOT FOUND OR NOT public.b21_attempt_scope(NEW,true) THEN
                RAISE EXCEPTION 'Attempt scope denied' USING ERRCODE='42501';
            END IF;
            IF TG_OP='INSERT' THEN
                IF c.purpose<>NEW.phase OR NEW.relative_locator<>NEW.attempt_id::text
                    OR NEW.claimant_id<>NEW.attempt_id OR (NEW.phase='ATTACHMENT_DOWNLOAD_PREFLIGHT'
                        AND (NEW.request_digest<>c.body_digest OR NEW.idempotency_key<>NEW.attempt_id::text)) THEN
                    RAISE EXCEPTION 'Attempt reservation denied' USING ERRCODE='42501';
                END IF;
            ELSIF NOT public.b21_attempt_scope(OLD,true)
                OR c.purpose NOT IN ('ATTACHMENT_UPLOAD_PUBLISH','ATTACHMENT_FINALIZE_PUBLISH','ATTACHMENT_DOWNLOAD_REDEEM')
                OR NEW.state NOT IN ('STAGED','COMMITTED','FAILED')
                OR (NEW.state='FAILED' AND (c.purpose<>'ATTACHMENT_FINALIZE_PUBLISH'
                    OR NEW.candidate_digest IS DISTINCT FROM c.command->>'candidate_digest'
                    OR OLD.lease_expires_at<=clock_timestamp())) THEN
                RAISE EXCEPTION 'Attempt publication denied' USING ERRCODE='42501';
            END IF;
            RETURN NEW;
        END $$;
        CREATE TRIGGER b21_attempt_scope BEFORE INSERT OR UPDATE ON public.staging_attempts
            FOR EACH ROW EXECUTE FUNCTION public.b21_guard_attempt_scope();
        REVOKE ALL ON FUNCTION public.b21_guard_attempt_scope(),public.b21_attempt_scope(public.staging_attempts,boolean) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.b21_attempt_scope(public.staging_attempts,boolean) TO carepulse_api;
        GRANT SELECT,INSERT ON public.staging_attempts TO carepulse_api;
        GRANT UPDATE (state,claimant_id,lease_expires_at,candidate_digest,candidate_object_id,
            committed_offset,committed_revision,assembly_length,assembly_digest,assembly_outcome)
            ON public.staging_attempts TO carepulse_api;
        CREATE POLICY b21_attempt_read ON public.staging_attempts FOR SELECT TO carepulse_api
            USING (public.b21_attempt_scope(staging_attempts,false));
        CREATE POLICY b21_attempt_insert ON public.staging_attempts FOR INSERT TO carepulse_api
            WITH CHECK (public.b21_attempt_scope(staging_attempts,true));
        CREATE POLICY b21_attempt_update ON public.staging_attempts FOR UPDATE TO carepulse_api
            USING (public.b21_attempt_scope(staging_attempts,false))
            WITH CHECK (public.b21_attempt_scope(staging_attempts,true));

        GRANT SELECT,INSERT ON public.upload_chunks TO carepulse_api;
        CREATE POLICY b21_chunk_read ON public.upload_chunks FOR SELECT TO carepulse_api USING (
            EXISTS (SELECT 1 FROM public.f01_b21_authority() c
                JOIN public.attachments a ON a.organization_id=c.organization_id AND a.id=c.target_id
                WHERE upload_chunks.organization_id=a.organization_id AND upload_chunks.attachment_id=a.id
                AND upload_chunks.generation=a.generation AND a.uploader_id=c.staff_id AND c.purpose IN (
                    'ATTACHMENT_UPLOAD','ATTACHMENT_UPLOAD_PUBLISH','ATTACHMENT_UPLOAD_STATUS',
                    'ATTACHMENT_FINALIZE_PREPARE','ATTACHMENT_FINALIZE_PUBLISH')));
        CREATE POLICY b21_chunk_insert ON public.upload_chunks FOR INSERT TO carepulse_api WITH CHECK (
            EXISTS (SELECT 1 FROM public.staging_attempts s
                JOIN public.f01_b21_authority() c ON c.organization_id=s.organization_id
                WHERE s.attempt_id=upload_chunks.attempt_id AND c.purpose='ATTACHMENT_UPLOAD_PUBLISH'
                AND public.b21_attempt_scope(s,true) AND s.state='STAGED'
                AND upload_chunks.committed_revision=s.expected_revision+1));
    """)


def _object_grant_acl() -> None:
    op.execute("""
        CREATE FUNCTION public.b21_object_scope(o public.private_objects, write_scope boolean)
        RETURNS boolean LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
            SELECT EXISTS (SELECT 1 FROM public.f01_b21_authority() c
                JOIN public.attachments a ON a.organization_id=c.organization_id AND a.id=c.target_id
                WHERE o.organization_id=a.organization_id AND o.patient_id=a.patient_id AND o.attachment_id=a.id
                AND o.owner_kind='ATTACHMENT' AND o.generation=a.generation AND public.b21_attachment_authorized(a)
                AND ((NOT write_scope AND o.id=a.private_object_id AND o.state='COMMITTED'
                    AND c.purpose IN ('ATTACHMENT_GRANT_ISSUE','ATTACHMENT_DOWNLOAD_PREFLIGHT','ATTACHMENT_DOWNLOAD_REDEEM'))
                OR (c.purpose='ATTACHMENT_FINALIZE_PUBLISH' AND o.relative_locator=c.command->>'attempt_id'
                    AND o.id=(c.command->>'attempt_id')::uuid
                    AND o.ciphertext_digest=c.command->>'candidate_digest' AND o.source_digest=c.command->>'source_digest'
                    AND EXISTS (SELECT 1 FROM public.staging_attempts s
                        WHERE s.organization_id=o.organization_id AND s.attempt_id=(c.command->>'attempt_id')::uuid
                        AND public.b21_attempt_scope(s,true) AND (
                            (o.state='CANDIDATE' AND (o.claimant_id,o.lease_expires_at)=(s.claimant_id,s.lease_expires_at))
                            OR (o.state='COMMITTED' AND s.candidate_object_id=o.id))))));
        $$;
        CREATE FUNCTION public.b21_grant_scope(g public.download_grants, write_scope boolean)
        RETURNS boolean LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
            SELECT EXISTS (SELECT 1 FROM public.f01_b21_authority() c
                JOIN public.attachments a ON a.organization_id=c.organization_id AND a.id=c.target_id
                WHERE g.organization_id=a.organization_id AND g.patient_id=a.patient_id
                AND g.resource_kind='ATTACHMENT' AND g.attachment_id=a.id AND g.private_object_id=a.private_object_id
                AND public.b21_attachment_authorized(a)
                AND (g.actor_id,g.session_id,g.security_revision)=(c.staff_id,c.session_id,c.security_revision)
                AND (c.purpose='ATTACHMENT_GRANT_ISSUE' AND write_scope AND g.state='ISSUED'
                    OR c.purpose='ATTACHMENT_DOWNLOAD_PREFLIGHT' AND NOT write_scope
                        AND g.bearer_digest=c.command->>'bearer_digest'
                    OR c.purpose='ATTACHMENT_DOWNLOAD_REDEEM' AND g.bearer_digest=c.command->>'bearer_digest'
                        AND (NOT write_scope OR EXISTS (SELECT 1 FROM public.staging_attempts s
                            WHERE s.organization_id=g.organization_id AND s.grant_id=g.id
                            AND s.attempt_id=(c.command->>'attempt_id')::uuid AND public.b21_attempt_scope(s,true)
                            AND s.state='STAGED'))));
        $$;
        REVOKE ALL ON FUNCTION public.b21_object_scope(public.private_objects,boolean),
            public.b21_grant_scope(public.download_grants,boolean) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.b21_object_scope(public.private_objects,boolean),
            public.b21_grant_scope(public.download_grants,boolean) TO carepulse_api;
        GRANT SELECT,INSERT ON public.private_objects,public.download_grants TO carepulse_api;
        GRANT UPDATE (state,claimant_id,lease_expires_at) ON public.private_objects TO carepulse_api;
        GRANT UPDATE (state,consumed_at,redemption_audit_id) ON public.download_grants TO carepulse_api;
        CREATE POLICY b21_object_read ON public.private_objects FOR SELECT TO carepulse_api
            USING (public.b21_object_scope(private_objects,false));
        CREATE POLICY b21_object_insert ON public.private_objects FOR INSERT TO carepulse_api
            WITH CHECK (public.b21_object_scope(private_objects,true) AND state='CANDIDATE');
        CREATE POLICY b21_object_update ON public.private_objects FOR UPDATE TO carepulse_api
            USING (public.b21_object_scope(private_objects,true) AND state='CANDIDATE')
            WITH CHECK (public.b21_object_scope(private_objects,true) AND state='COMMITTED');
        CREATE POLICY b21_grant_read ON public.download_grants FOR SELECT TO carepulse_api
            USING (public.b21_grant_scope(download_grants,false));
        CREATE POLICY b21_grant_insert ON public.download_grants FOR INSERT TO carepulse_api
            WITH CHECK (public.b21_grant_scope(download_grants,true) AND state='ISSUED'
                AND EXISTS (SELECT 1 FROM public.f01_b21_authority() c WHERE c.purpose='ATTACHMENT_GRANT_ISSUE'));
        CREATE POLICY b21_grant_update ON public.download_grants FOR UPDATE TO carepulse_api
            USING (public.b21_grant_scope(download_grants,false))
            WITH CHECK (public.b21_grant_scope(download_grants,true) AND state='CONSUMED'
                AND EXISTS (SELECT 1 FROM public.f01_b21_authority() c WHERE c.purpose='ATTACHMENT_DOWNLOAD_REDEEM'));
    """)


def _evidence_acl() -> None:
    op.execute("""
        CREATE FUNCTION public.b21_receipt_scope(r public.idempotency_receipts, write_scope boolean)
        RETURNS boolean LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
            SELECT EXISTS (SELECT 1 FROM public.f01_b21_authority() c
                JOIN public.attachments a ON a.organization_id=c.organization_id
                    AND a.id::text=r.result_projection->>'attachment_id'
                WHERE r.organization_id=c.organization_id AND r.scope_kind='TENANT'
                AND r.actor_kind='STAFF' AND r.actor_id=c.staff_id AND r.staff_id=c.staff_id
                AND r.idempotency_key=c.idempotency_key AND public.b21_attachment_authorized(a)
                AND ((c.purpose='ATTACHMENT_INITIATE' AND r.operation='attachments.initiate'
                    AND a.initiation_key=c.idempotency_key AND r.result_revision=0)
                    OR (c.purpose IN ('ATTACHMENT_FINALIZE_PREPARE','ATTACHMENT_FINALIZE_PUBLISH','ATTACHMENT_FINALIZE_STATUS')
                        AND r.operation='attachments.finalize' AND a.state='CLEAN'
                        AND a.generation=(c.command->>'generation')::bigint AND r.result_revision=a.revision))
                AND (NOT write_scope OR (r.request_digest=c.digest
                    AND c.purpose IN ('ATTACHMENT_INITIATE','ATTACHMENT_FINALIZE_PUBLISH')
                    AND r.result_projection->>'state'=a.state
                    AND r.result_projection->>'generation'=a.generation::text
                    AND r.result_projection->>'revision'=a.revision::text
                    AND r.result_projection-ARRAY['attachment_id','patient_id','state','generation','revision','class','upload_route']='{}'::jsonb)));
        $$;
        CREATE FUNCTION public.b21_audit_scope(e public.sensitive_audit)
        RETURNS boolean LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
            SELECT EXISTS (SELECT 1 FROM public.f01_b21_authority() c
                JOIN public.attachments a ON a.organization_id=c.organization_id AND a.id::text=
                    coalesce(e.after_state->>'attachment_id',e.after_state->>'resource_id')
                WHERE e.organization_id=c.organization_id AND e.actor_staff_id=c.staff_id AND e.actor_role=c.role
                AND e.operator_id IS NULL AND e.recovery_operation_id IS NULL AND e.before_state IS NULL
                AND public.b21_attachment_authorized(a) AND e.after_state->>'patient_id'=a.patient_id::text
                AND (((c.purpose='ATTACHMENT_INITIATE' AND e.action='ATTACHMENT_INITIATED' AND a.state='INITIATED'
                    OR c.purpose='ATTACHMENT_FINALIZE_PUBLISH' AND e.action='ATTACHMENT_FINALIZED' AND a.state='CLEAN')
                    AND e.after_state=jsonb_build_object('patient_id',a.patient_id,'attachment_id',a.id,
                        'state',a.state,'generation',a.generation,'revision',a.revision))
                    OR (c.purpose='ATTACHMENT_DOWNLOAD_REDEEM' AND e.action='DOWNLOAD_GRANT_REDEEMED'
                        AND EXISTS (SELECT 1 FROM public.staging_attempts s JOIN public.download_grants g
                            ON g.organization_id=s.organization_id AND g.id=s.grant_id
                            WHERE s.organization_id=a.organization_id AND s.attachment_id=a.id
                            AND s.attempt_id=(c.command->>'attempt_id')::uuid AND public.b21_attempt_scope(s,true)
                            AND s.state='STAGED' AND g.id::text=e.after_state->>'grant_id'
                            AND s.attempt_id::text=e.after_state->>'attempt_id'
                            AND e.after_state=jsonb_build_object('grant_id',g.id,'patient_id',a.patient_id,
                                'attempt_id',s.attempt_id,'resource_id',a.id,'private_object_id',g.private_object_id)))));
        $$;
        REVOKE ALL ON FUNCTION public.b21_receipt_scope(public.idempotency_receipts,boolean),
            public.b21_audit_scope(public.sensitive_audit) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.b21_receipt_scope(public.idempotency_receipts,boolean),
            public.b21_audit_scope(public.sensitive_audit) TO carepulse_api;
        CREATE POLICY b21_receipt_read ON public.idempotency_receipts FOR SELECT TO carepulse_api
            USING (public.b21_receipt_scope(idempotency_receipts,false));
        CREATE POLICY b21_receipt_insert ON public.idempotency_receipts FOR INSERT TO carepulse_api
            WITH CHECK (public.b21_receipt_scope(idempotency_receipts,true));
        CREATE POLICY b21_audit_insert ON public.sensitive_audit FOR INSERT TO carepulse_api
            WITH CHECK (public.b21_audit_scope(sensitive_audit));
        CREATE UNIQUE INDEX b21_attachment_success_audit_unique ON public.sensitive_audit
            (organization_id,action,(after_state->>'attachment_id'))
            WHERE action IN ('ATTACHMENT_INITIATED','ATTACHMENT_FINALIZED');
        CREATE UNIQUE INDEX b21_download_redemption_audit_unique ON public.sensitive_audit
            (organization_id,(after_state->>'grant_id'))
            WHERE action='DOWNLOAD_GRANT_REDEEMED';

        CREATE FUNCTION public.b21_assert_write_evidence() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE c record; expected_action text; expected_operation text;
        BEGIN
            IF session_user<>'carepulse_api' THEN RETURN NULL; END IF;
            PERFORM public.f01_b21_assert_live();
            IF TG_TABLE_NAME<>'attachments' THEN RETURN NULL; END IF;
            IF TG_OP='INSERT' THEN
                expected_action:='ATTACHMENT_INITIATED'; expected_operation:='attachments.initiate';
            ELSIF NEW.state='CLEAN' THEN
                expected_action:='ATTACHMENT_FINALIZED'; expected_operation:='attachments.finalize';
            ELSE RETURN NULL; END IF;
            SELECT * INTO c FROM public.f01_b21_authority();
            IF NOT EXISTS (SELECT 1 FROM public.idempotency_receipts r
                WHERE r.organization_id=NEW.organization_id AND r.staff_id=NEW.uploader_id
                AND r.operation=expected_operation AND r.idempotency_key=c.idempotency_key
                AND r.request_digest=c.digest AND r.result_revision=NEW.revision
                AND r.result_projection->>'attachment_id'=NEW.id::text)
                OR NOT EXISTS (SELECT 1 FROM public.sensitive_audit e
                    WHERE e.organization_id=NEW.organization_id AND e.actor_staff_id=NEW.uploader_id
                    AND e.action=expected_action AND e.after_state->>'attachment_id'=NEW.id::text
                    AND e.after_state->>'patient_id'=NEW.patient_id::text) THEN
                RAISE EXCEPTION 'Attachment publication evidence missing' USING ERRCODE='23514';
            END IF;
            RETURN NULL;
        END $$;
        REVOKE ALL ON FUNCTION public.b21_assert_write_evidence() FROM PUBLIC;
    """)
    for table in (
        "attachments",
        "staging_attempts",
        "upload_chunks",
        "private_objects",
        "download_grants",
    ):
        op.execute(f"""
            CREATE CONSTRAINT TRIGGER b21_write_evidence AFTER INSERT OR UPDATE ON public.{table}
                DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.b21_assert_write_evidence()
        """)


def _cleanup_acl() -> None:
    op.execute("""
        CREATE TABLE public.b21_cleanup_claims (
            organization_id uuid NOT NULL REFERENCES public.organizations(id),
            owner_kind text NOT NULL CHECK (owner_kind IN ('ATTACHMENT','EXPORT','ATTACHMENT_PREFLIGHT')),
            owner_id uuid NOT NULL,
            generation bigint NOT NULL CHECK (generation>0),
            claimant_id uuid NOT NULL,
            lease_expires_at timestamptz NOT NULL CHECK (isfinite(lease_expires_at)),
            completed boolean NOT NULL DEFAULT false,
            PRIMARY KEY (organization_id,owner_kind,owner_id,generation)
        );
        ALTER TABLE public.b21_cleanup_claims ENABLE ROW LEVEL SECURITY;
        ALTER TABLE public.b21_cleanup_claims FORCE ROW LEVEL SECURITY;
        CREATE POLICY b21_cleanup_maintenance ON public.b21_cleanup_claims TO carepulse_migration
            USING (true) WITH CHECK (true);
        REVOKE ALL ON public.b21_cleanup_claims FROM PUBLIC,carepulse_api,carepulse_worker;
        CREATE FUNCTION public.b21_lock_cleanup_owner(t uuid,k text,i uuid,g bigint)
        RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE patient uuid; visit uuid; appointment uuid; owner_state text; actual_generation bigint;
        BEGIN
            IF session_user<>'carepulse_worker' OR t IS NULL OR i IS NULL OR g IS NULL
                OR k NOT IN ('ATTACHMENT','EXPORT') THEN
                RAISE EXCEPTION 'Cleanup authority denied' USING ERRCODE='42501';
            END IF;
            PERFORM 1 FROM public.organizations x WHERE x.id=t AND x.state='ACTIVE' FOR UPDATE;
            IF NOT FOUND THEN RAISE EXCEPTION 'Cleanup owner unavailable' USING ERRCODE='P0002'; END IF;
            IF k='ATTACHMENT' THEN
                SELECT a.patient_id,a.visit_id INTO patient,visit FROM public.attachments a
                    WHERE a.organization_id=t AND a.id=i;
            ELSE
                SELECT e.patient_id INTO patient FROM public.patient_exports e WHERE e.organization_id=t AND e.id=i;
            END IF;
            IF NOT FOUND THEN RAISE EXCEPTION 'Cleanup owner unavailable' USING ERRCODE='P0002'; END IF;
            PERFORM 1 FROM public.patients p WHERE p.organization_id=t AND p.id=patient FOR UPDATE;
            IF visit IS NOT NULL THEN
                SELECT v.appointment_id INTO appointment FROM public.visits v
                    WHERE v.organization_id=t AND v.patient_id=patient AND v.id=visit;
                PERFORM 1 FROM public.appointments a WHERE a.organization_id=t AND a.id=appointment FOR UPDATE;
                PERFORM 1 FROM public.visits v WHERE v.organization_id=t AND v.patient_id=patient AND v.id=visit FOR UPDATE;
            END IF;
            IF k='ATTACHMENT' THEN
                SELECT a.state,a.generation INTO owner_state,actual_generation FROM public.attachments a
                    WHERE a.organization_id=t AND a.id=i FOR UPDATE;
            ELSE
                SELECT e.state,e.generation INTO owner_state,actual_generation FROM public.patient_exports e
                    WHERE e.organization_id=t AND e.id=i FOR UPDATE;
            END IF;
            IF actual_generation IS DISTINCT FROM g THEN RAISE EXCEPTION 'Stale cleanup generation' USING ERRCODE='23514'; END IF;
            RETURN owner_state;
        END $$;
        CREATE FUNCTION public.f01_b21_cleanup_claim(t uuid,k text,i uuid,g bigint,c uuid,expiry timestamptz,cutoff timestamptz)
        RETURNS TABLE(relative_locator text)
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE owner_state text; claim public.b21_cleanup_claims%ROWTYPE;
        BEGIN
            owner_state:=public.b21_lock_cleanup_owner(t,k,i,g);
            IF c IS NULL OR expiry IS NULL OR NOT isfinite(expiry) OR expiry<=clock_timestamp()
                OR cutoff IS NULL OR NOT isfinite(cutoff) OR cutoff>=clock_timestamp() THEN
                RAISE EXCEPTION 'Cleanup claim denied' USING ERRCODE='23514';
            END IF;
            SELECT * INTO claim FROM public.b21_cleanup_claims x WHERE
                (x.organization_id,x.owner_kind,x.owner_id,x.generation)=(t,k,i,g) FOR UPDATE;
            IF FOUND THEN
                IF claim.claimant_id<>c THEN
                    RAISE EXCEPTION 'Cleanup claim unavailable' USING ERRCODE='23514';
                END IF;
                IF claim.completed THEN RETURN; END IF;
                IF claim.lease_expires_at<=clock_timestamp() THEN
                    UPDATE public.b21_cleanup_claims x SET lease_expires_at=expiry WHERE
                        (x.organization_id,x.owner_kind,x.owner_id,x.generation)=(t,k,i,g);
                END IF;
            ELSE
                IF owner_state IN ('CLEAN','READY','DISPOSED','CLEANUP_CLAIMED')
                    OR EXISTS (SELECT 1 FROM public.private_objects o WHERE
                    (o.organization_id,o.owner_kind,o.owner_id,o.generation)=(t,k,i,g)
                    AND (o.state IN ('COMMITTED','CLEANUP_CLAIMED') OR o.lease_expires_at>clock_timestamp()))
                    OR EXISTS (SELECT 1 FROM public.staging_attempts s WHERE
                        (s.organization_id,s.owner_kind,s.owner_id,s.generation)=(t,k,i,g)
                        AND (s.state='CLEANUP_CLAIMED' OR s.lease_expires_at>clock_timestamp()))
                    OR (owner_state NOT IN ('FAILED','REJECTED','QUARANTINED') AND (
                        EXISTS (SELECT 1 FROM public.staging_attempts s WHERE
                            (s.organization_id,s.owner_kind,s.owner_id,s.generation)=(t,k,i,g)
                            AND s.created_at>cutoff)
                        OR (k='ATTACHMENT' AND EXISTS (SELECT 1 FROM public.attachments a
                            WHERE a.organization_id=t AND a.id=i AND a.created_at>cutoff))
                        OR (k='EXPORT' AND EXISTS (SELECT 1 FROM public.patient_exports e
                            WHERE e.organization_id=t AND e.id=i AND e.created_at>cutoff))))
                    OR (k='EXPORT' AND EXISTS (SELECT 1 FROM public.patient_exports e
                        WHERE e.organization_id=t AND e.id=i AND e.lease_expires_at>clock_timestamp())) THEN
                    RAISE EXCEPTION 'Cleanup owner not abandoned' USING ERRCODE='23514';
                END IF;
                IF EXISTS (
                    SELECT 1 FROM public.staging_attempts s JOIN public.private_objects o
                        ON o.relative_locator=s.relative_locator
                    WHERE ((s.organization_id,s.owner_kind,s.owner_id,s.generation)=(t,k,i,g)
                        OR (o.organization_id,o.owner_kind,o.owner_id,o.generation)=(t,k,i,g))
                        AND ((s.organization_id,s.owner_kind,s.owner_id,s.generation) IS DISTINCT FROM
                            (o.organization_id,o.owner_kind,o.owner_id,o.generation)
                            OR o.state='COMMITTED')
                ) THEN
                    RAISE EXCEPTION 'Cleanup locator collision' USING ERRCODE='23514';
                END IF;
                INSERT INTO public.b21_cleanup_claims VALUES(t,k,i,g,c,expiry,false);
                IF k='ATTACHMENT' THEN
                    UPDATE public.attachments a SET state='CLEANUP_CLAIMED',revision=a.revision+1
                        WHERE a.organization_id=t AND a.id=i AND a.generation=g;
                ELSIF owner_state='PREPARING' THEN
                    UPDATE public.patient_exports e SET state='FAILED',revision=e.revision+1,
                        claimant_id=NULL,lease_expires_at=NULL WHERE e.organization_id=t AND e.id=i AND e.generation=g;
                END IF;
                UPDATE public.private_objects o SET state='CLEANUP_CLAIMED',claimant_id=c,lease_expires_at=expiry
                    WHERE (o.organization_id,o.owner_kind,o.owner_id,o.generation)=(t,k,i,g) AND o.state='CANDIDATE';
                UPDATE public.staging_attempts s SET state='CLEANUP_CLAIMED',claimant_id=c,lease_expires_at=expiry
                    WHERE (s.organization_id,s.owner_kind,s.owner_id,s.generation)=(t,k,i,g)
                    AND s.state IN ('RESERVED','STAGED','FAILED');
            END IF;
            RETURN QUERY SELECT o.relative_locator FROM public.private_objects o WHERE
                (o.organization_id,o.owner_kind,o.owner_id,o.generation)=(t,k,i,g)
                AND o.state='CLEANUP_CLAIMED' AND o.claimant_id=c
                UNION SELECT s.relative_locator FROM public.staging_attempts s WHERE
                (s.organization_id,s.owner_kind,s.owner_id,s.generation)=(t,k,i,g)
                AND ((s.state='CLEANUP_CLAIMED' AND s.claimant_id=c)
                    OR (s.state='COMMITTED' AND s.phase='ATTACHMENT_UPLOAD'));
        END $$;
        CREATE FUNCTION public.f01_b21_cleanup_finish(t uuid,k text,i uuid,g bigint,c uuid)
        RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE owner_state text; claim public.b21_cleanup_claims%ROWTYPE;
        BEGIN
            owner_state:=public.b21_lock_cleanup_owner(t,k,i,g);
            SELECT * INTO claim FROM public.b21_cleanup_claims x WHERE
                (x.organization_id,x.owner_kind,x.owner_id,x.generation)=(t,k,i,g) FOR UPDATE;
            IF NOT FOUND OR claim.claimant_id IS DISTINCT FROM c THEN
                RAISE EXCEPTION 'Cleanup fence denied' USING ERRCODE='23514';
            END IF;
            IF claim.completed THEN RETURN; END IF;
            IF claim.lease_expires_at<=clock_timestamp()
                OR (k='ATTACHMENT' AND owner_state<>'CLEANUP_CLAIMED')
                OR (k='EXPORT' AND owner_state<>'FAILED') THEN
                RAISE EXCEPTION 'Cleanup finish denied' USING ERRCODE='23514';
            END IF;
            UPDATE public.private_objects o SET state='DISPOSED',claimant_id=NULL,lease_expires_at=NULL
                WHERE (o.organization_id,o.owner_kind,o.owner_id,o.generation)=(t,k,i,g)
                AND o.state='CLEANUP_CLAIMED' AND o.claimant_id=c;
            UPDATE public.staging_attempts s SET state='DISPOSED',claimant_id=NULL,lease_expires_at=NULL
                WHERE (s.organization_id,s.owner_kind,s.owner_id,s.generation)=(t,k,i,g)
                AND s.state='CLEANUP_CLAIMED' AND s.claimant_id=c;
            IF EXISTS (SELECT 1 FROM public.private_objects o WHERE
                (o.organization_id,o.owner_kind,o.owner_id,o.generation)=(t,k,i,g) AND o.state<>'DISPOSED')
                OR EXISTS (SELECT 1 FROM public.staging_attempts s WHERE
                    (s.organization_id,s.owner_kind,s.owner_id,s.generation)=(t,k,i,g)
                    AND s.state NOT IN ('COMMITTED','DISPOSED')) THEN
                RAISE EXCEPTION 'Cleanup completion incomplete' USING ERRCODE='23514';
            END IF;
            IF k='ATTACHMENT' THEN
                UPDATE public.attachments a SET state='DISPOSED',revision=a.revision+1
                    WHERE a.organization_id=t AND a.id=i AND a.generation=g;
            END IF;
            UPDATE public.b21_cleanup_claims x SET completed=true WHERE
                (x.organization_id,x.owner_kind,x.owner_id,x.generation)=(t,k,i,g);
        END $$;
        REVOKE ALL ON FUNCTION public.b21_lock_cleanup_owner(uuid,text,uuid,bigint),
            public.f01_b21_cleanup_claim(uuid,text,uuid,bigint,uuid,timestamptz,timestamptz),
            public.f01_b21_cleanup_finish(uuid,text,uuid,bigint,uuid) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.f01_b21_cleanup_claim(uuid,text,uuid,bigint,uuid,timestamptz,timestamptz),
            public.f01_b21_cleanup_finish(uuid,text,uuid,bigint,uuid) TO carepulse_worker;

        CREATE FUNCTION public.f01_b21_preflight_cleanup_claim(t uuid,i uuid,g bigint,sid uuid,c uuid,expiry timestamptz)
        RETURNS TABLE(relative_locator text)
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE attempt public.staging_attempts%ROWTYPE; claim public.b21_cleanup_claims%ROWTYPE;
        BEGIN
            IF public.b21_lock_cleanup_owner(t,'ATTACHMENT',i,g)<>'CLEAN' OR c IS NULL
                OR expiry IS NULL OR NOT isfinite(expiry) OR expiry<=clock_timestamp() THEN
                RAISE EXCEPTION 'Preflight cleanup denied' USING ERRCODE='23514';
            END IF;
            SELECT * INTO attempt FROM public.staging_attempts s WHERE
                s.organization_id=t AND s.attachment_id=i AND s.generation=g AND s.attempt_id=sid
                AND s.phase='ATTACHMENT_DOWNLOAD_PREFLIGHT' FOR UPDATE;
            IF NOT FOUND OR attempt.relative_locator<>sid::text OR EXISTS (
                SELECT 1 FROM public.private_objects o WHERE o.relative_locator=attempt.relative_locator) THEN
                RAISE EXCEPTION 'Preflight cleanup target denied' USING ERRCODE='23514';
            END IF;
            SELECT * INTO claim FROM public.b21_cleanup_claims x WHERE
                (x.organization_id,x.owner_kind,x.owner_id,x.generation)=(t,'ATTACHMENT_PREFLIGHT',sid,g) FOR UPDATE;
            IF FOUND THEN
                IF claim.claimant_id<>c THEN
                    RAISE EXCEPTION 'Preflight cleanup fence denied' USING ERRCODE='23514';
                END IF;
                IF claim.completed THEN RETURN; END IF;
                IF claim.lease_expires_at<=clock_timestamp() THEN
                    UPDATE public.b21_cleanup_claims x SET lease_expires_at=expiry WHERE
                        (x.organization_id,x.owner_kind,x.owner_id,x.generation)=(t,'ATTACHMENT_PREFLIGHT',sid,g);
                END IF;
            ELSE
                IF attempt.state IN ('RESERVED','STAGED','FAILED')
                    AND coalesce(attempt.lease_expires_at,'-infinity'::timestamptz)<=clock_timestamp() THEN
                    UPDATE public.staging_attempts s SET state='CLEANUP_CLAIMED',claimant_id=c,lease_expires_at=expiry
                        WHERE s.organization_id=t AND s.attempt_id=sid;
                ELSIF attempt.state<>'COMMITTED' OR NOT EXISTS (
                    SELECT 1 FROM public.download_grants d
                    JOIN public.sensitive_audit a ON a.organization_id=d.organization_id AND a.id=d.redemption_audit_id
                    WHERE d.organization_id=t AND d.id=attempt.grant_id AND d.state='CONSUMED'
                    AND a.after_state->>'attempt_id'=sid::text) THEN
                    RAISE EXCEPTION 'Preflight cleanup unavailable' USING ERRCODE='23514';
                END IF;
                INSERT INTO public.b21_cleanup_claims VALUES(t,'ATTACHMENT_PREFLIGHT',sid,g,c,expiry,false);
            END IF;
            RETURN QUERY SELECT attempt.relative_locator;
        END $$;
        CREATE FUNCTION public.f01_b21_preflight_cleanup_finish(t uuid,i uuid,g bigint,sid uuid,c uuid)
        RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE claim public.b21_cleanup_claims%ROWTYPE; attempt public.staging_attempts%ROWTYPE;
        BEGIN
            IF public.b21_lock_cleanup_owner(t,'ATTACHMENT',i,g)<>'CLEAN' THEN
                RAISE EXCEPTION 'Preflight cleanup denied' USING ERRCODE='23514';
            END IF;
            SELECT * INTO attempt FROM public.staging_attempts s
                WHERE s.organization_id=t AND s.attachment_id=i AND s.generation=g AND s.attempt_id=sid
                AND s.phase='ATTACHMENT_DOWNLOAD_PREFLIGHT' FOR UPDATE;
            IF NOT FOUND THEN RAISE EXCEPTION 'Preflight cleanup target denied' USING ERRCODE='23514'; END IF;
            SELECT * INTO claim FROM public.b21_cleanup_claims x WHERE
                (x.organization_id,x.owner_kind,x.owner_id,x.generation)=(t,'ATTACHMENT_PREFLIGHT',sid,g) FOR UPDATE;
            IF NOT FOUND OR claim.claimant_id IS DISTINCT FROM c THEN
                RAISE EXCEPTION 'Preflight cleanup fence denied' USING ERRCODE='23514';
            END IF;
            IF claim.completed THEN RETURN; END IF;
            IF claim.lease_expires_at<=clock_timestamp() THEN
                RAISE EXCEPTION 'Preflight cleanup lease denied' USING ERRCODE='23514';
            END IF;
            IF attempt.state='CLEANUP_CLAIMED' AND attempt.claimant_id=c THEN
                UPDATE public.staging_attempts s SET state='DISPOSED',claimant_id=NULL,lease_expires_at=NULL
                    WHERE s.organization_id=t AND s.attempt_id=sid;
            ELSIF attempt.state<>'COMMITTED' THEN
                RAISE EXCEPTION 'Preflight cleanup outcome denied' USING ERRCODE='23514';
            END IF;
            UPDATE public.b21_cleanup_claims x SET completed=true WHERE
                (x.organization_id,x.owner_kind,x.owner_id,x.generation)=(t,'ATTACHMENT_PREFLIGHT',sid,g);
        END $$;
        REVOKE ALL ON FUNCTION public.f01_b21_preflight_cleanup_claim(uuid,uuid,bigint,uuid,uuid,timestamptz),
            public.f01_b21_preflight_cleanup_finish(uuid,uuid,bigint,uuid,uuid) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.f01_b21_preflight_cleanup_claim(uuid,uuid,bigint,uuid,uuid,timestamptz),
            public.f01_b21_preflight_cleanup_finish(uuid,uuid,bigint,uuid,uuid) TO carepulse_worker;
    """)


def upgrade() -> None:
    _identity()
    _reservation_and_scope()
    _attachment_acl()
    _attempt_acl()
    _object_grant_acl()
    _evidence_acl()
    _cleanup_acl()


def downgrade() -> None:
    raise RuntimeError("B-21 file capability migration is forward-only")
