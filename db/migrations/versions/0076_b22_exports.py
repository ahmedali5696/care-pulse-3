"""B-22 signed one-patient export lifecycle and artifact capabilities."""

from alembic import op

revision = "0076_b22_exports"
down_revision = "0075_b22_snapshot"
branch_labels = None
depends_on = None


def _rewrite(signature: str, old: str, new: str) -> None:
    bind = op.get_bind()
    definition = bind.exec_driver_sql(
        f"SELECT pg_get_functiondef('{signature}'::regprocedure)"
    ).scalar_one()
    if definition.count(old) != 1:
        raise RuntimeError(f"Unexpected predecessor function: {signature}")
    bind.exec_driver_sql(
        definition.replace(old, new), execution_options={"no_parameters": True}
    )


def _identity() -> None:
    op.execute("""
        GRANT CREATE ON SCHEMA public TO carepulse_identity_owner;
        SET LOCAL ROLE carepulse_identity_owner;
    """)
    routes = (
        ("POST", "patients", "/exports/reserve", "EXPORT_RESERVE"),
        ("GET", "patients", "/exports/status", "EXPORT_STATUS"),
        ("POST", "exports", "/extract", "EXPORT_EXTRACT"),
        ("POST", "exports", "/publish", "EXPORT_PUBLISH"),
        ("POST", "exports", "/download-grants", "EXPORT_GRANT_ISSUE"),
        ("POST", "exports", "/download/preflight", "EXPORT_DOWNLOAD_PREFLIGHT"),
        ("POST", "exports", "/download/redeem", "EXPORT_DOWNLOAD_REDEEM"),
        ("GET", "exports", "/download/status", "EXPORT_DOWNLOAD_STATUS"),
    )
    additions = "\n".join(
        f"WHEN p_method='{method}' AND p_path ~ "
        f"('^/v1/{root}/' || uuid_pattern || '{suffix}$') THEN '{purpose}'"
        for method, root, suffix, purpose in routes
    )
    _rewrite(
        "f01_private.route_purpose(text,text)",
        "RETURN CASE",
        "RETURN CASE\n" + additions,
    )
    op.get_bind().exec_driver_sql(
        r"""
        ALTER FUNCTION public.f01_register_proof(bytea,text,bytea,bytea)
            RENAME TO f01_register_proof_before_b22;
        REVOKE ALL ON FUNCTION public.f01_register_proof_before_b22(bytea,text,bytea,bytea)
            FROM PUBLIC,carepulse_gate;

        CREATE FUNCTION public.f01_register_proof(payload bytea,key_id text,mac bytea,body bytea)
        RETURNS bigint LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE request_id bigint; req f01_private.requests%ROWTYPE; raw json;
            command jsonb; selectors jsonb; field text; target uuid; signed_digest text;
            phase_fields text[];
            logical_fields constant text[]:=ARRAY['patient_id','generation','expected_revision','request_digest'];
            field_whitespace constant text :=
                U&'\0009\000A\000B\000C\000D\001C\001D\001E\001F\0020\0085\00A0\1680'
                || U&'\2000\2001\2002\2003\2004\2005\2006\2007\2008\2009\200A\2028\2029\202F\205F\3000';
        BEGIN
            request_id:=public.f01_register_proof_before_b22(payload,key_id,mac,body);
            SELECT * INTO STRICT req FROM f01_private.requests r WHERE r.id=request_id;
            IF req.purpose NOT IN ('EXPORT_RESERVE','EXPORT_STATUS','EXPORT_EXTRACT','EXPORT_PUBLISH',
                'EXPORT_GRANT_ISSUE','EXPORT_DOWNLOAD_PREFLIGHT','EXPORT_DOWNLOAD_REDEEM',
                'EXPORT_DOWNLOAD_STATUS') THEN RETURN request_id; END IF;
            BEGIN
                selectors:=f01_private.b21_query(req.query);
                target:=split_part(req.path,'/',4)::uuid;
                IF req.method='GET' THEN
                    IF octet_length(body)<>0 THEN
                        RAISE EXCEPTION 'Invalid export status body' USING ERRCODE='22023';
                    END IF;
                    IF req.purpose='EXPORT_STATUS' THEN
                        IF NOT f01_private.b21_exact_fields(selectors,
                            ARRAY['request_digest','policy_digest'],ARRAY['generation']) THEN
                            RAISE EXCEPTION 'Invalid export status query' USING ERRCODE='22023';
                        END IF;
                    ELSIF NOT f01_private.b21_exact_fields(selectors,
                        ARRAY['artifact','attempt_id','policy_digest']) THEN
                        RAISE EXCEPTION 'Invalid export download status query' USING ERRCODE='22023';
                    END IF;
                    command:=selectors;
                ELSE
                    IF NOT f01_private.b21_exact_fields(selectors,ARRAY['policy_digest']) THEN
                        RAISE EXCEPTION 'Invalid export phase query' USING ERRCODE='22023';
                    END IF;
                    raw:=convert_from(body,'UTF8')::json;
                    PERFORM f01_private.canonical_intake_json(raw);
                    command:=raw::jsonb;
                    phase_fields:=CASE req.purpose
                        WHEN 'EXPORT_RESERVE' THEN ARRAY['format','purpose','recipient','verification']
                        WHEN 'EXPORT_EXTRACT' THEN logical_fields
                        WHEN 'EXPORT_PUBLISH' THEN logical_fields || ARRAY['attempt_id','snapshot_digest',
                            'record_object_id','manifest_object_id','record_digest','manifest_digest']
                        WHEN 'EXPORT_GRANT_ISSUE' THEN ARRAY['artifact','recipient','verification']
                        WHEN 'EXPORT_DOWNLOAD_PREFLIGHT' THEN ARRAY['artifact','bearer']
                        ELSE ARRAY['artifact','bearer','attempt_id'] END;
                    IF NOT f01_private.b21_exact_fields(command,phase_fields) THEN
                        RAISE EXCEPTION 'Invalid export command fields' USING ERRCODE='22023';
                    END IF;
                    FOREACH field IN ARRAY ARRAY['generation','expected_revision'] LOOP
                        IF command ? field AND (jsonb_typeof(command->field) IS DISTINCT FROM 'number'
                            OR NOT f01_private.b16_revision(raw->field)) THEN
                            RAISE EXCEPTION 'Invalid export counter' USING ERRCODE='22023';
                        END IF;
                    END LOOP;
                    FOREACH field IN ARRAY phase_fields LOOP
                        IF field NOT IN ('generation','expected_revision','verification')
                            AND jsonb_typeof(command->field) IS DISTINCT FROM 'string' THEN
                            RAISE EXCEPTION 'Invalid export command type' USING ERRCODE='22023';
                        END IF;
                    END LOOP;
                    IF command ? 'verification' AND (
                        NOT f01_private.b21_exact_fields(command->'verification',ARRAY['method','outcome'])
                        OR jsonb_typeof(command->'verification'->'method') IS DISTINCT FROM 'string'
                        OR jsonb_typeof(command->'verification'->'outcome') IS DISTINCT FROM 'string'
                        OR command->'verification'->>'outcome' IS DISTINCT FROM 'VERIFIED'
                        OR btrim(command->'verification'->>'method',field_whitespace)=''
                        OR btrim(command->'verification'->>'method',field_whitespace)<>command->'verification'->>'method'
                        OR command->'verification'->>'method' ~ ('['||chr(1)||'-'||chr(31)||']')
                    ) THEN RAISE EXCEPTION 'Invalid export verification' USING ERRCODE='22023'; END IF;
                    FOREACH field IN ARRAY ARRAY['purpose','recipient'] LOOP
                        IF command ? field AND (btrim(command->>field,field_whitespace)=''
                            OR btrim(command->>field,field_whitespace)<>command->>field
                            OR command->>field ~ ('['||chr(1)||'-'||chr(31)||']')) THEN
                            RAISE EXCEPTION 'Invalid export recipient or purpose' USING ERRCODE='22023';
                        END IF;
                    END LOOP;
                    IF req.purpose='EXPORT_RESERVE' THEN
                        IF command->>'format' NOT IN ('pdf','csv') THEN
                            RAISE EXCEPTION 'Invalid export format' USING ERRCODE='22023';
                        END IF;
                        signed_digest:=f01_private.b21_command_digest('exports.create',
                            jsonb_build_object('patient_id',target),command);
                    ELSIF command ? 'bearer' THEN
                        IF command->>'bearer' !~ '^[A-Za-z0-9_-]{43}$' THEN
                            RAISE EXCEPTION 'Invalid export grant' USING ERRCODE='22023';
                        END IF;
                        command:=(command-'bearer') || jsonb_build_object('bearer_digest',
                            encode(sha256(convert_to(command->>'bearer','UTF8')),'hex'));
                    END IF;
                    command:=command || selectors;
                END IF;
                FOREACH field IN ARRAY ARRAY['generation','expected_revision'] LOOP
                    IF command ? field AND ((command->>field) !~ '^(0|[1-9][0-9]{0,18})$'
                        OR (command->>field)::bigint>2147483647
                        OR (field='generation' AND (command->>field)::bigint<1)) THEN
                        RAISE EXCEPTION 'Invalid export counter' USING ERRCODE='22023';
                    END IF;
                END LOOP;
                FOREACH field IN ARRAY ARRAY['request_digest','snapshot_digest','record_digest','manifest_digest'] LOOP
                    IF command ? field AND (command->>field) !~ '^[0-9a-f]{64}$' THEN
                        RAISE EXCEPTION 'Invalid export digest' USING ERRCODE='22023';
                    END IF;
                END LOOP;
                FOREACH field IN ARRAY ARRAY['patient_id','attempt_id','record_object_id','manifest_object_id'] LOOP
                    IF command ? field THEN
                        command:=command || jsonb_build_object(field,(command->>field)::uuid);
                    END IF;
                END LOOP;
                IF command ? 'artifact' AND command->>'artifact' NOT IN ('record','manifest') THEN
                    RAISE EXCEPTION 'Invalid artifact selector' USING ERRCODE='22023';
                END IF;
                IF req.purpose IN ('EXPORT_RESERVE','EXPORT_STATUS','EXPORT_EXTRACT','EXPORT_PUBLISH') AND
                    coalesce(req.idempotency_key,'') !~ '^[A-Za-z0-9._:-]{1,128}$' THEN
                    RAISE EXCEPTION 'Invalid export key' USING ERRCODE='22023';
                END IF;
                IF command ? 'request_digest' THEN signed_digest:=command->>'request_digest'; END IF;
                UPDATE f01_private.requests SET target_id=target,b21_command=command,b21_digest=signed_digest
                    WHERE id=request_id;
            EXCEPTION WHEN data_exception THEN
                UPDATE f01_private.requests SET body_scope_valid=false WHERE id=request_id;
            END;
            RETURN request_id;
        END $$;
        REVOKE ALL ON FUNCTION public.f01_register_proof(bytea,text,bytea,bytea) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.f01_register_proof(bytea,text,bytea,bytea) TO carepulse_gate;
        """,
        execution_options={"no_parameters": True},
    )
    op.execute(
        "RESET ROLE; REVOKE CREATE ON SCHEMA public FROM carepulse_identity_owner"
    )


def _extraction_evidence() -> None:
    op.execute("""
        GRANT SELECT (snapshot_digest) ON public.patient_exports TO carepulse_identity_owner;
        GRANT CREATE ON SCHEMA public TO carepulse_identity_owner;
        SET LOCAL ROLE carepulse_identity_owner;
        ALTER TABLE f01_private.activations ADD COLUMN b22_snapshot_digest text,
            ADD COLUMN b22_snapshot_as_of timestamptz,
            ADD COLUMN b22_issued_grant_id uuid;
        ALTER FUNCTION public.f01_b22_snapshot() RENAME TO f01_b22_snapshot_projection;
        REVOKE ALL ON FUNCTION public.f01_b22_snapshot_projection() FROM PUBLIC,carepulse_api;

        CREATE FUNCTION public.f01_b22_snapshot() RETURNS jsonb
        LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE c record; snapshot jsonb; digest text;
        BEGIN
            SELECT * INTO c FROM public.f01_context();
            IF NOT FOUND OR c.stage<>'PRIMARY' OR c.purpose<>'EXPORT_EXTRACT' THEN RETURN NULL; END IF;
            snapshot:=public.f01_b22_snapshot_projection();
            IF snapshot IS NULL THEN RETURN NULL; END IF;
            digest:=encode(sha256(convert_to(f01_private.canonical_intake_json(snapshot::json),'UTF8')),'hex');
            UPDATE f01_private.activations a SET b22_snapshot_digest=digest,
                b22_snapshot_as_of=(snapshot->>'as_of')::timestamptz
                WHERE a.request_id=c.request_id AND a.stage=c.stage AND a.b22_snapshot_digest IS NULL;
            IF NOT FOUND THEN RAISE EXCEPTION 'Export snapshot already extracted' USING ERRCODE='42501'; END IF;
            RETURN snapshot;
        END $$;

        CREATE FUNCTION public.f01_b22_extraction_matches(captured_at timestamptz,digest text)
        RETURNS boolean LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
            SELECT EXISTS (SELECT 1 FROM public.f01_context() c
                JOIN f01_private.activations a ON a.request_id=c.request_id AND a.stage=c.stage
                WHERE c.stage='PRIMARY' AND c.purpose='EXPORT_EXTRACT'
                    AND a.b22_snapshot_digest=digest AND a.b22_snapshot_as_of=captured_at);
        $$;

        CREATE FUNCTION public.f01_b22_record_grant(g uuid,issued timestamptz)
        RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE c record;
        BEGIN
            SELECT * INTO c FROM public.f01_context();
            IF NOT FOUND OR c.stage<>'PRIMARY' OR c.purpose<>'EXPORT_GRANT_ISSUE' THEN RETURN false; END IF;
            UPDATE f01_private.activations a SET b22_issued_grant_id=g
                WHERE a.request_id=c.request_id AND a.stage=c.stage AND a.b22_issued_grant_id IS NULL
                    AND issued>=a.activated_at AND issued<=clock_timestamp();
            RETURN FOUND;
        END $$;

        CREATE FUNCTION public.f01_b22_grant_matches(g uuid)
        RETURNS boolean LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
            SELECT EXISTS (SELECT 1 FROM public.f01_context() c
                JOIN f01_private.activations a ON a.request_id=c.request_id AND a.stage=c.stage
                WHERE c.stage='PRIMARY' AND c.purpose='EXPORT_GRANT_ISSUE' AND a.b22_issued_grant_id=g);
        $$;

        CREATE FUNCTION f01_private.b22_assert_extraction() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM public.f01_context() c
                JOIN public.patient_exports e ON e.organization_id::text=c.organization_id AND e.id=c.target_id
                WHERE c.request_id=NEW.request_id AND c.stage=NEW.stage AND c.purpose='EXPORT_EXTRACT'
                    AND e.snapshot_digest=NEW.b22_snapshot_digest AND e.as_of=NEW.b22_snapshot_as_of)
            THEN RAISE EXCEPTION 'Export snapshot evidence missing' USING ERRCODE='23514'; END IF;
            RETURN NULL;
        END $$;
        CREATE CONSTRAINT TRIGGER b22_snapshot_evidence AFTER UPDATE ON f01_private.activations
            DEFERRABLE INITIALLY DEFERRED FOR EACH ROW
            WHEN (NEW.b22_snapshot_digest IS NOT NULL AND OLD.b22_snapshot_digest IS NULL)
            EXECUTE FUNCTION f01_private.b22_assert_extraction();

        CREATE OR REPLACE FUNCTION public.f01_d10_export_scope()
        RETURNS TABLE(id uuid, patient_id uuid, generation bigint, revision bigint)
        LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
            SELECT e.id,e.patient_id,e.generation,e.revision
            FROM f01_private.b22_snapshot_scope() s JOIN public.patient_exports e
                ON e.organization_id=s.organization_id AND e.patient_id=s.patient_id
            JOIN public.f01_context() c ON c.target_id=e.id
        $$;
        REVOKE ALL ON FUNCTION public.f01_b22_snapshot(),public.f01_b22_extraction_matches(timestamptz,text),
            public.f01_b22_record_grant(uuid,timestamptz),public.f01_b22_grant_matches(uuid),
            f01_private.b22_assert_extraction() FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.f01_b22_snapshot() TO carepulse_api;
        GRANT EXECUTE ON FUNCTION public.f01_b22_extraction_matches(timestamptz,text),
            public.f01_b22_record_grant(uuid,timestamptz),public.f01_b22_grant_matches(uuid)
            TO carepulse_migration;
        RESET ROLE;
        REVOKE CREATE ON SCHEMA public FROM carepulse_identity_owner;
    """)


def _export_acl() -> None:
    op.execute("""
        ALTER TABLE public.staging_attempts
            ADD COLUMN b22_manifest_locator uuid,
            ADD COLUMN b22_reserved_bytes bigint,
            ADD CONSTRAINT b22_reservation_pair CHECK ((
                (b22_manifest_locator IS NULL AND b22_reserved_bytes IS NULL) OR
                (phase='EXPORT_EXTRACT' AND b22_manifest_locator IS NOT NULL
                    AND b22_manifest_locator<>attempt_id AND b22_reserved_bytes>0)) IS TRUE);
        CREATE UNIQUE INDEX b22_manifest_locator_unique ON public.staging_attempts(b22_manifest_locator)
            WHERE b22_manifest_locator IS NOT NULL;
        CREATE UNIQUE INDEX b22_extraction_generation_unique
            ON public.staging_attempts(organization_id,export_id,generation)
            WHERE phase='EXPORT_EXTRACT' AND b22_manifest_locator IS NOT NULL;

        CREATE FUNCTION public.b22_generation_matches(e public.patient_exports)
        RETURNS boolean LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
            SELECT EXISTS (SELECT 1 FROM public.f01_b21_authority() c
                JOIN public.staging_attempts s ON s.organization_id=e.organization_id
                    AND s.export_id=e.id AND s.patient_id=e.patient_id AND s.generation=e.generation
                WHERE c.organization_id=e.organization_id AND c.staff_id=e.creator_id
                    AND s.phase='EXPORT_EXTRACT' AND s.actor_id=c.staff_id
                    AND s.session_id=c.session_id AND s.security_revision=c.security_revision
                    AND s.operation=e.operation AND s.idempotency_key=e.idempotency_key
                    AND s.request_digest=e.request_digest AND s.b22_manifest_locator IS NOT NULL);
        $$;

        CREATE FUNCTION public.b22_export_scope(e public.patient_exports)
        RETURNS boolean LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
            SELECT EXISTS (SELECT 1 FROM public.f01_b21_authority() c
                WHERE c.organization_id=e.organization_id AND e.operation='exports.create'
                    AND (
                    (c.purpose IN ('EXPORT_RESERVE','EXPORT_STATUS') AND c.target_id=e.patient_id
                        AND c.staff_id=e.creator_id AND c.idempotency_key=e.idempotency_key
                        AND (c.purpose='EXPORT_RESERVE' OR
                            (c.digest=e.request_digest AND
                                (NOT c.command ? 'generation' OR
                                 e.generation=(c.command->>'generation')::bigint)))
                        AND (e.state<>'PREPARING' OR public.b22_generation_matches(e)
                            OR (c.purpose='EXPORT_RESERVE' AND c.digest=e.request_digest
                                AND NOT EXISTS (SELECT 1 FROM public.staging_attempts s
                                    WHERE s.organization_id=e.organization_id AND s.export_id=e.id
                                        AND s.generation=e.generation AND s.phase='EXPORT_EXTRACT'))))
                    OR (c.purpose IN ('EXPORT_EXTRACT','EXPORT_PUBLISH') AND c.target_id=e.id
                        AND c.staff_id=e.creator_id AND c.digest=e.request_digest
                        AND e.patient_id=(c.command->>'patient_id')::uuid
                        AND e.generation=(c.command->>'generation')::bigint
                        AND c.idempotency_key=e.idempotency_key
                        AND public.b22_generation_matches(e))
                    OR (c.purpose IN ('EXPORT_GRANT_ISSUE','EXPORT_DOWNLOAD_PREFLIGHT',
                        'EXPORT_DOWNLOAD_REDEEM','EXPORT_DOWNLOAD_STATUS')
                        AND c.target_id=e.id AND e.state='READY')));
        $$;

        CREATE FUNCTION public.f01_b22_lock_patient() RETURNS void
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE c record; patient uuid; e public.patient_exports%ROWTYPE;
        BEGIN
            SELECT * INTO c FROM public.f01_b21_authority();
            IF NOT FOUND OR c.purpose NOT IN ('EXPORT_RESERVE','EXPORT_STATUS','EXPORT_EXTRACT',
                'EXPORT_PUBLISH','EXPORT_GRANT_ISSUE','EXPORT_DOWNLOAD_PREFLIGHT',
                'EXPORT_DOWNLOAD_REDEEM','EXPORT_DOWNLOAD_STATUS') THEN
                RAISE EXCEPTION 'Export scope denied' USING ERRCODE='42501';
            END IF;
            IF c.purpose IN ('EXPORT_RESERVE','EXPORT_STATUS') THEN
                patient:=c.target_id;
            ELSE
                SELECT * INTO e FROM public.patient_exports x
                    WHERE x.organization_id=c.organization_id AND x.id=c.target_id;
                IF NOT FOUND OR NOT public.b22_export_scope(e) THEN
                    RAISE EXCEPTION 'Export unavailable' USING ERRCODE='P0002';
                END IF;
                patient:=e.patient_id;
            END IF;
            PERFORM 1 FROM public.patients p WHERE p.organization_id=c.organization_id
                AND p.id=patient FOR UPDATE;
            IF NOT FOUND THEN RAISE EXCEPTION 'Patient unavailable' USING ERRCODE='P0002'; END IF;
            IF c.purpose IN ('EXPORT_RESERVE','EXPORT_STATUS') THEN
                SELECT * INTO e FROM public.patient_exports x WHERE x.organization_id=c.organization_id
                    AND x.creator_id=c.staff_id AND x.operation='exports.create'
                    AND x.idempotency_key=c.idempotency_key FOR UPDATE;
                IF FOUND AND (e.patient_id<>patient OR e.request_digest IS DISTINCT FROM c.digest) THEN
                    RAISE EXCEPTION 'Export command key conflict' USING ERRCODE='23505',
                        CONSTRAINT='b22_export_key_conflict';
                END IF;
                IF FOUND AND c.purpose='EXPORT_STATUS' AND c.command ? 'generation'
                    AND e.generation<>(c.command->>'generation')::bigint THEN
                    RAISE EXCEPTION 'Export generation conflict' USING ERRCODE='23505',
                        CONSTRAINT='b22_export_key_conflict';
                END IF;
                IF FOUND AND e.state='PREPARING' AND NOT public.b22_generation_matches(e) THEN
                    RAISE EXCEPTION 'Export generation authority denied' USING ERRCODE='42501';
                END IF;
            ELSE
                PERFORM 1 FROM public.patient_exports x WHERE x.organization_id=c.organization_id
                    AND x.patient_id=patient AND x.id=e.id FOR UPDATE;
            END IF;
            PERFORM public.f01_b21_assert_live();
        END $$;

        CREATE FUNCTION public.f01_b22_reprepare_allowed() RETURNS boolean
        LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
            SELECT EXISTS (SELECT 1 FROM public.f01_b21_authority() c
                JOIN public.patient_exports e ON e.organization_id=c.organization_id
                    AND e.patient_id=c.target_id AND e.creator_id=c.staff_id
                    AND e.idempotency_key=c.idempotency_key AND e.request_digest=c.digest
                JOIN public.b21_cleanup_claims x ON x.organization_id=e.organization_id
                    AND x.owner_kind='EXPORT' AND x.owner_id=e.id AND x.generation=e.generation
                WHERE c.purpose='EXPORT_RESERVE' AND e.state='FAILED' AND x.completed);
        $$;

        CREATE FUNCTION public.b22_guard_export_scope() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE c record;
        BEGIN
            IF session_user<>'carepulse_api' THEN RETURN NEW; END IF;
            SELECT * INTO c FROM public.f01_b21_authority();
            IF NOT FOUND OR c.organization_id<>NEW.organization_id OR c.staff_id<>NEW.creator_id
                OR c.role<>NEW.creator_role OR c.digest IS DISTINCT FROM NEW.request_digest
                OR NEW.operation<>'exports.create' OR NEW.schema_version<>'1' THEN
                RAISE EXCEPTION 'Export write denied' USING ERRCODE='42501';
            END IF;
            IF c.purpose='EXPORT_RESERVE' THEN
                IF NEW.patient_id<>c.target_id OR NEW.idempotency_key<>c.idempotency_key
                    OR (NEW.format,NEW.purpose,NEW.recipient_reference,NEW.verification_method,
                        NEW.verification_outcome,NEW.verifier_id) IS DISTINCT FROM
                        (c.command->>'format',c.command->>'purpose',c.command->>'recipient',
                         c.command->'verification'->>'method',c.command->'verification'->>'outcome',c.staff_id)
                    OR NEW.state<>'PREPARING' OR NEW.as_of IS NOT NULL
                    OR NEW.claimant_id IS NULL OR NEW.lease_expires_at<=clock_timestamp()
                    OR (TG_OP='UPDATE' AND NOT public.f01_b22_reprepare_allowed()) THEN
                    RAISE EXCEPTION 'Export reservation denied' USING ERRCODE='42501';
                END IF;
            ELSIF TG_OP<>'UPDATE' OR NOT public.b22_export_scope(OLD)
                OR OLD.revision<>(c.command->>'expected_revision')::bigint
                OR OLD.state<>'PREPARING' OR OLD.lease_expires_at<=clock_timestamp() THEN
                RAISE EXCEPTION 'Export phase denied' USING ERRCODE='42501';
            ELSIF c.purpose='EXPORT_EXTRACT' THEN
                IF OLD.as_of IS NOT NULL OR NEW.as_of IS NULL OR NEW.state<>'PREPARING'
                    OR NOT public.f01_b22_extraction_matches(NEW.as_of,NEW.snapshot_digest)
                    OR (NEW.generation,NEW.claimant_id,NEW.lease_expires_at) IS DISTINCT FROM
                       (OLD.generation,OLD.claimant_id,OLD.lease_expires_at) THEN
                    RAISE EXCEPTION 'Export extraction denied' USING ERRCODE='42501';
                END IF;
            ELSIF c.purpose='EXPORT_PUBLISH' THEN
                IF NEW.state<>'READY' OR OLD.snapshot_digest IS DISTINCT FROM c.command->>'snapshot_digest'
                    OR NEW.generation<>OLD.generation THEN
                    RAISE EXCEPTION 'Export publication denied' USING ERRCODE='42501';
                END IF;
            ELSE
                RAISE EXCEPTION 'Export write phase denied' USING ERRCODE='42501';
            END IF;
            RETURN NEW;
        END $$;

        CREATE TRIGGER b22_export_scope BEFORE INSERT OR UPDATE ON public.patient_exports
            FOR EACH ROW EXECUTE FUNCTION public.b22_guard_export_scope();
        REVOKE ALL ON FUNCTION public.b22_generation_matches(public.patient_exports),
            public.b22_export_scope(public.patient_exports),public.f01_b22_lock_patient(),
            public.f01_b22_reprepare_allowed(),public.b22_guard_export_scope() FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.b22_export_scope(public.patient_exports),
            public.f01_b22_lock_patient(),public.f01_b22_reprepare_allowed() TO carepulse_api;
        GRANT SELECT, INSERT ON public.patient_exports TO carepulse_api;
        GRANT UPDATE (as_of,snapshot_digest,state,revision,generation,claimant_id,lease_expires_at,
            success_audit_id,receipt_id) ON public.patient_exports TO carepulse_api;
        CREATE POLICY b22_export_read ON public.patient_exports FOR SELECT TO carepulse_api
            USING (public.b22_export_scope(patient_exports));
        CREATE POLICY b22_export_insert ON public.patient_exports FOR INSERT TO carepulse_api
            WITH CHECK (EXISTS (SELECT 1 FROM public.f01_b21_authority() c
                WHERE c.purpose='EXPORT_RESERVE' AND c.organization_id=patient_exports.organization_id
                    AND c.target_id=patient_exports.patient_id AND c.staff_id=patient_exports.creator_id
                    AND c.idempotency_key=patient_exports.idempotency_key AND c.digest=patient_exports.request_digest));
        CREATE POLICY b22_export_update ON public.patient_exports FOR UPDATE TO carepulse_api
            USING (public.b22_export_scope(patient_exports))
            WITH CHECK (EXISTS (SELECT 1 FROM public.f01_b21_authority() c
                WHERE c.organization_id=patient_exports.organization_id AND c.staff_id=patient_exports.creator_id
                    AND c.digest=patient_exports.request_digest AND (
                        (c.purpose='EXPORT_RESERVE' AND c.target_id=patient_exports.patient_id
                            AND c.idempotency_key=patient_exports.idempotency_key)
                        OR (c.purpose IN ('EXPORT_EXTRACT','EXPORT_PUBLISH') AND c.target_id=patient_exports.id
                            AND patient_exports.generation=(c.command->>'generation')::bigint))));
    """)


def _attempt_acl() -> None:
    op.execute("""
        CREATE FUNCTION public.b22_attempt_scope(s public.staging_attempts, write_scope boolean)
        RETURNS boolean LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
            SELECT EXISTS (SELECT 1 FROM public.f01_b21_authority() c
                JOIN public.patient_exports e ON e.organization_id=s.organization_id
                    AND e.id=s.export_id AND e.patient_id=s.patient_id
                WHERE s.owner_kind='EXPORT' AND s.generation=e.generation
                    AND c.organization_id=s.organization_id AND s.actor_id=c.staff_id
                    AND s.session_id=c.session_id AND s.security_revision=c.security_revision
                    AND (
                    (s.phase='EXPORT_EXTRACT' AND s.operation=e.operation
                        AND s.idempotency_key=e.idempotency_key AND s.request_digest=e.request_digest
                        AND s.input_digest=e.request_digest AND s.actor_id=e.creator_id
                        AND s.b22_manifest_locator IS NOT NULL AND s.b22_reserved_bytes>0
                        AND ((c.purpose='EXPORT_RESERVE' AND c.target_id=e.patient_id
                            AND c.idempotency_key=e.idempotency_key AND c.digest=e.request_digest
                            AND (NOT write_scope OR (s.state='RESERVED' AND e.state='PREPARING'
                                AND s.expected_revision=e.revision AND s.claimant_id=e.claimant_id
                                AND s.lease_expires_at=e.lease_expires_at)))
                        OR (c.purpose='EXPORT_STATUS' AND NOT write_scope AND c.target_id=e.patient_id
                            AND c.idempotency_key=e.idempotency_key AND c.digest=e.request_digest
                            AND (NOT c.command ? 'generation' OR e.generation=(c.command->>'generation')::bigint))
                        OR (c.purpose IN ('EXPORT_EXTRACT','EXPORT_PUBLISH') AND c.target_id=e.id
                            AND c.digest=e.request_digest AND e.patient_id=(c.command->>'patient_id')::uuid
                            AND e.generation=(c.command->>'generation')::bigint
                            AND c.idempotency_key=e.idempotency_key
                            AND (NOT write_scope OR (c.purpose='EXPORT_PUBLISH'
                                AND s.attempt_id=(c.command->>'attempt_id')::uuid
                                AND s.expected_revision+1=(c.command->>'expected_revision')::bigint
                                AND s.snapshot_digest=c.command->>'snapshot_digest'
                                AND s.candidate_digest=c.command->>'record_digest'
                                AND s.candidate_object_id=(c.command->>'record_object_id')::uuid
                                AND s.manifest_object_id=(c.command->>'manifest_object_id')::uuid
                                AND s.candidate_object_id=s.attempt_id
                                AND s.manifest_object_id=s.b22_manifest_locator
                                AND s.state IN ('STAGED','COMMITTED'))))))
                    OR (s.phase='EXPORT_DOWNLOAD_PREFLIGHT' AND s.operation='exports.download'
                        AND e.state='READY' AND c.target_id=e.id
                        AND EXISTS (SELECT 1 FROM public.download_grants g
                            JOIN public.export_artifacts a ON a.organization_id=g.organization_id
                                AND a.id=g.artifact_id AND a.export_id=e.id
                            JOIN public.private_objects o ON o.organization_id=a.organization_id
                                AND o.id=a.private_object_id
                            WHERE g.organization_id=s.organization_id AND g.id=s.grant_id
                                AND g.private_object_id=s.grant_object_id AND g.actor_id=c.staff_id
                                AND g.session_id=c.session_id AND g.security_revision=c.security_revision
                                AND g.resource_kind='EXPORT' AND g.export_id=e.id
                                AND lower(a.kind)=c.command->>'artifact'
                                AND s.input_digest=o.source_digest AND s.expected_revision=e.revision
                                AND (s.lease_expires_at IS NULL OR s.lease_expires_at<=g.expires_at)
                                AND (s.candidate_digest IS NULL OR s.candidate_digest=s.input_digest)
                                AND ((c.purpose='EXPORT_DOWNLOAD_STATUS' AND NOT write_scope
                                        AND s.attempt_id=(c.command->>'attempt_id')::uuid)
                                    OR (c.purpose='EXPORT_DOWNLOAD_PREFLIGHT'
                                        AND g.bearer_digest=c.command->>'bearer_digest'
                                        AND (NOT write_scope OR s.state='RESERVED'))
                                    OR (c.purpose='EXPORT_DOWNLOAD_REDEEM'
                                        AND g.bearer_digest=c.command->>'bearer_digest'
                                        AND s.attempt_id=(c.command->>'attempt_id')::uuid
                                        AND (NOT write_scope OR s.state IN ('STAGED','COMMITTED'))))))));
        $$;

        CREATE FUNCTION public.b22_guard_attempt_scope(s public.staging_attempts,
            previous public.staging_attempts, inserting boolean)
        RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE c record;
        BEGIN
            SELECT * INTO c FROM public.f01_b21_authority();
            IF NOT FOUND OR NOT public.b22_attempt_scope(s,true) THEN
                RAISE EXCEPTION 'Export attempt denied' USING ERRCODE='42501';
            END IF;
            IF inserting THEN
                IF s.state<>'RESERVED' OR s.relative_locator<>s.attempt_id::text
                    OR s.claimant_id<>s.attempt_id OR s.snapshot_digest IS NOT NULL
                    OR (s.phase='EXPORT_EXTRACT' AND c.purpose<>'EXPORT_RESERVE')
                    OR (s.phase='EXPORT_DOWNLOAD_PREFLIGHT' AND (
                        c.purpose<>'EXPORT_DOWNLOAD_PREFLIGHT' OR s.request_digest<>c.body_digest
                        OR s.idempotency_key<>s.attempt_id::text)) THEN
                    RAISE EXCEPTION 'Export attempt reservation denied' USING ERRCODE='42501';
                END IF;
            ELSIF NOT public.b22_attempt_scope(previous,false)
                OR (s.phase='EXPORT_EXTRACT' AND c.purpose<>'EXPORT_PUBLISH')
                OR (s.phase='EXPORT_DOWNLOAD_PREFLIGHT' AND c.purpose<>'EXPORT_DOWNLOAD_REDEEM') THEN
                RAISE EXCEPTION 'Export attempt transition denied' USING ERRCODE='42501';
            END IF;
        END $$;
        REVOKE ALL ON FUNCTION public.b22_attempt_scope(public.staging_attempts,boolean),
            public.b22_guard_attempt_scope(public.staging_attempts,public.staging_attempts,boolean)
            FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.b22_attempt_scope(public.staging_attempts,boolean) TO carepulse_api;
        GRANT UPDATE (snapshot_digest,manifest_object_id) ON public.staging_attempts TO carepulse_api;
        CREATE POLICY b22_attempt_read ON public.staging_attempts FOR SELECT TO carepulse_api
            USING (public.b22_attempt_scope(staging_attempts,false));
        CREATE POLICY b22_attempt_insert ON public.staging_attempts FOR INSERT TO carepulse_api
            WITH CHECK (public.b22_attempt_scope(staging_attempts,true));
        CREATE POLICY b22_attempt_update ON public.staging_attempts FOR UPDATE TO carepulse_api
            USING (public.b22_attempt_scope(staging_attempts,false))
            WITH CHECK (public.b22_attempt_scope(staging_attempts,true));
    """)
    _rewrite(
        "public.b21_guard_attempt_scope()",
        "IF session_user<>'carepulse_api' THEN RETURN NEW; END IF;",
        """IF session_user<>'carepulse_api' THEN RETURN NEW; END IF;
            IF NEW.owner_kind='EXPORT' THEN
                PERFORM public.b22_guard_attempt_scope(NEW,OLD,TG_OP='INSERT');
                RETURN NEW;
            END IF;""",
    )


def _objects_and_grants() -> None:
    op.execute("""
        CREATE FUNCTION public.b22_guard_grant_issue() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        BEGIN
            IF session_user='carepulse_api' AND NEW.resource_kind='EXPORT' AND (
                NEW.handoff_verified_at IS DISTINCT FROM NEW.issued_at OR
                NOT public.f01_b22_record_grant(NEW.id,NEW.issued_at)) THEN
                RAISE EXCEPTION 'Export grant issuance denied' USING ERRCODE='42501';
            END IF;
            RETURN NEW;
        END $$;
        REVOKE ALL ON FUNCTION public.b22_guard_grant_issue() FROM PUBLIC;
        CREATE TRIGGER b22_grant_issue BEFORE INSERT ON public.download_grants
            FOR EACH ROW EXECUTE FUNCTION public.b22_guard_grant_issue();

        CREATE FUNCTION public.b22_artifact_scope(a public.export_artifacts, write_scope boolean)
        RETURNS boolean LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
            SELECT EXISTS (SELECT 1 FROM public.f01_b21_authority() c
                JOIN public.patient_exports e ON e.organization_id=a.organization_id
                    AND e.patient_id=a.patient_id AND e.id=a.export_id AND e.generation=a.generation
                WHERE c.organization_id=e.organization_id AND public.b22_export_scope(e)
                    AND ((c.purpose='EXPORT_PUBLISH' AND c.target_id=e.id
                        AND a.private_object_id=CASE a.kind
                            WHEN 'RECORD' THEN (c.command->>'record_object_id')::uuid
                            ELSE (c.command->>'manifest_object_id')::uuid END
                        AND a.content_type=CASE WHEN a.kind='MANIFEST' THEN 'application/json; charset=utf-8'
                            WHEN e.format='pdf' THEN 'application/pdf' ELSE 'text/csv; charset=utf-8' END
                        AND (NOT write_scope OR e.state='PREPARING'))
                    OR (NOT write_scope AND e.state='READY' AND (
                        c.purpose IN ('EXPORT_RESERVE','EXPORT_STATUS')
                        OR (c.purpose IN ('EXPORT_GRANT_ISSUE','EXPORT_DOWNLOAD_PREFLIGHT',
                            'EXPORT_DOWNLOAD_REDEEM','EXPORT_DOWNLOAD_STATUS')
                            AND lower(a.kind)=c.command->>'artifact')))));
        $$;

        CREATE FUNCTION public.b22_object_scope(o public.private_objects, write_scope boolean)
        RETURNS boolean LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
            SELECT EXISTS (SELECT 1 FROM public.f01_b21_authority() c
                JOIN public.patient_exports e ON e.organization_id=o.organization_id
                    AND e.patient_id=o.patient_id AND e.id=o.export_id AND e.generation=o.generation
                WHERE o.owner_kind='EXPORT' AND c.organization_id=e.organization_id
                    AND public.b22_export_scope(e)
                    AND (
                        (c.purpose='EXPORT_PUBLISH' AND e.id=c.target_id AND e.state='PREPARING'
                            AND e.snapshot_digest=c.command->>'snapshot_digest'
                            AND o.id=CASE o.artifact_kind
                                WHEN 'RECORD' THEN (c.command->>'record_object_id')::uuid
                                ELSE (c.command->>'manifest_object_id')::uuid END
                            AND o.relative_locator=o.id::text
                            AND o.ciphertext_digest=CASE o.artifact_kind
                                WHEN 'RECORD' THEN c.command->>'record_digest'
                                ELSE c.command->>'manifest_digest' END
                            AND EXISTS (SELECT 1 FROM public.staging_attempts s
                                WHERE s.organization_id=e.organization_id AND s.export_id=e.id
                                    AND s.generation=e.generation AND s.phase='EXPORT_EXTRACT'
                                    AND s.attempt_id=(c.command->>'attempt_id')::uuid
                                    AND s.session_id=c.session_id AND s.security_revision=c.security_revision
                                    AND s.actor_id=c.staff_id AND s.request_digest=c.digest
                                    AND s.expected_revision+1=(c.command->>'expected_revision')::bigint
                                    AND s.lease_expires_at>clock_timestamp()
                                    AND o.id=CASE o.artifact_kind WHEN 'RECORD' THEN s.attempt_id
                                        ELSE s.b22_manifest_locator END
                                    AND ((o.state='CANDIDATE' AND s.state IN ('RESERVED','STAGED')
                                        AND (o.claimant_id,o.lease_expires_at)=(s.claimant_id,s.lease_expires_at))
                                    OR (o.state='COMMITTED' AND s.state='STAGED'))))
                        OR (NOT write_scope AND e.state='READY' AND o.state='COMMITTED'
                            AND c.purpose='EXPORT_PUBLISH' AND e.snapshot_digest=c.command->>'snapshot_digest'
                            AND o.id=CASE o.artifact_kind WHEN 'RECORD' THEN (c.command->>'record_object_id')::uuid
                                ELSE (c.command->>'manifest_object_id')::uuid END
                            AND o.ciphertext_digest=CASE o.artifact_kind WHEN 'RECORD' THEN c.command->>'record_digest'
                                ELSE c.command->>'manifest_digest' END)
                        OR (NOT write_scope AND e.state='READY' AND o.state='COMMITTED'
                            AND c.purpose IN ('EXPORT_GRANT_ISSUE','EXPORT_DOWNLOAD_PREFLIGHT',
                                'EXPORT_DOWNLOAD_REDEEM')
                            AND EXISTS (SELECT 1 FROM public.export_artifacts a
                                WHERE a.organization_id=e.organization_id AND a.export_id=e.id
                                    AND a.private_object_id=o.id AND lower(a.kind)=c.command->>'artifact'))));
        $$;

        CREATE FUNCTION public.b22_grant_scope(g public.download_grants, write_scope boolean)
        RETURNS boolean LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
            SELECT EXISTS (SELECT 1 FROM public.f01_b21_authority() c
                JOIN public.patient_exports e ON e.organization_id=g.organization_id
                    AND e.patient_id=g.patient_id AND e.id=g.export_id
                JOIN public.export_artifacts a ON a.organization_id=e.organization_id AND a.export_id=e.id
                    AND a.id=g.artifact_id AND a.private_object_id=g.private_object_id
                    AND a.kind=g.artifact_kind AND a.generation=e.generation
                WHERE c.organization_id=e.organization_id AND c.target_id=e.id
                    AND e.state='READY' AND g.resource_kind='EXPORT' AND lower(a.kind)=c.command->>'artifact'
                    AND (g.actor_id,g.session_id,g.security_revision)=(c.staff_id,c.session_id,c.security_revision)
                    AND g.handoff_recipient_reference=e.recipient_reference AND g.handoff_outcome='VERIFIED'
                    AND g.handoff_verifier_id=c.staff_id
                    AND (
                        (c.purpose='EXPORT_GRANT_ISSUE' AND g.state='ISSUED'
                            AND public.f01_b22_grant_matches(g.id)
                            AND g.handoff_recipient_reference=c.command->>'recipient'
                            AND g.handoff_method=c.command->'verification'->>'method'
                            AND g.handoff_outcome=c.command->'verification'->>'outcome')
                        OR (c.purpose='EXPORT_DOWNLOAD_PREFLIGHT' AND NOT write_scope
                            AND g.bearer_digest=c.command->>'bearer_digest')
                        OR (c.purpose='EXPORT_DOWNLOAD_REDEEM' AND g.bearer_digest=c.command->>'bearer_digest'
                            AND (NOT write_scope OR EXISTS (SELECT 1 FROM public.staging_attempts s
                                WHERE s.organization_id=g.organization_id AND s.grant_id=g.id
                                    AND s.attempt_id=(c.command->>'attempt_id')::uuid
                                    AND s.phase='EXPORT_DOWNLOAD_PREFLIGHT' AND s.state='STAGED'
                                    AND s.session_id=c.session_id AND s.security_revision=c.security_revision)))));
        $$;

        REVOKE ALL ON FUNCTION public.b22_artifact_scope(public.export_artifacts,boolean),
            public.b22_object_scope(public.private_objects,boolean),
            public.b22_grant_scope(public.download_grants,boolean) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.b22_artifact_scope(public.export_artifacts,boolean),
            public.b22_object_scope(public.private_objects,boolean),
            public.b22_grant_scope(public.download_grants,boolean) TO carepulse_api;
        GRANT SELECT, INSERT ON public.export_artifacts TO carepulse_api;
        CREATE POLICY b22_artifact_read ON public.export_artifacts FOR SELECT TO carepulse_api
            USING (public.b22_artifact_scope(export_artifacts,false));
        CREATE POLICY b22_artifact_insert ON public.export_artifacts FOR INSERT TO carepulse_api
            WITH CHECK (public.b22_artifact_scope(export_artifacts,true));
        CREATE POLICY b22_object_read ON public.private_objects FOR SELECT TO carepulse_api
            USING (public.b22_object_scope(private_objects,false));
        CREATE POLICY b22_object_insert ON public.private_objects FOR INSERT TO carepulse_api
            WITH CHECK (public.b22_object_scope(private_objects,true) AND state='CANDIDATE');
        CREATE POLICY b22_object_update ON public.private_objects FOR UPDATE TO carepulse_api
            USING (public.b22_object_scope(private_objects,true) AND state='CANDIDATE')
            WITH CHECK (public.b22_object_scope(private_objects,true) AND state='COMMITTED');
        CREATE POLICY b22_grant_read ON public.download_grants FOR SELECT TO carepulse_api
            USING (public.b22_grant_scope(download_grants,false));
        CREATE POLICY b22_grant_insert ON public.download_grants FOR INSERT TO carepulse_api
            WITH CHECK (public.b22_grant_scope(download_grants,true) AND state='ISSUED'
                AND EXISTS (SELECT 1 FROM public.f01_b21_authority() c WHERE c.purpose='EXPORT_GRANT_ISSUE'));
        CREATE POLICY b22_grant_update ON public.download_grants FOR UPDATE TO carepulse_api
            USING (public.b22_grant_scope(download_grants,false) AND state='ISSUED')
            WITH CHECK (public.b22_grant_scope(download_grants,true) AND state='CONSUMED'
                AND EXISTS (SELECT 1 FROM public.f01_b21_authority() c WHERE c.purpose='EXPORT_DOWNLOAD_REDEEM'));
    """)


def _evidence() -> None:
    op.execute("""
        CREATE FUNCTION public.b22_receipt_scope(r public.idempotency_receipts, write_scope boolean)
        RETURNS boolean LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
            SELECT EXISTS (SELECT 1 FROM public.f01_b21_authority() c
                JOIN public.patient_exports e ON e.organization_id=c.organization_id
                    AND e.id::text=r.result_projection->>'export_id'
                JOIN public.export_artifacts a ON a.organization_id=e.organization_id
                    AND a.export_id=e.id AND a.kind='RECORD'
                JOIN public.export_artifacts m ON m.organization_id=e.organization_id
                    AND m.export_id=e.id AND m.kind='MANIFEST'
                WHERE r.organization_id=e.organization_id AND r.scope_kind='TENANT'
                    AND r.scope_id=e.organization_id AND r.actor_kind='STAFF'
                    AND r.actor_id=e.creator_id AND r.staff_id=e.creator_id
                    AND r.operation=e.operation AND r.idempotency_key=e.idempotency_key
                    AND r.request_digest=e.request_digest AND public.b22_export_scope(e)
                    AND ((NOT write_scope AND e.state='READY' AND r.id=e.receipt_id
                        AND c.purpose IN ('EXPORT_RESERVE','EXPORT_STATUS','EXPORT_EXTRACT','EXPORT_PUBLISH'))
                    OR (c.purpose='EXPORT_PUBLISH' AND e.state='PREPARING'
                        AND r.result_revision=e.revision+1 AND r.request_digest=c.digest
                        AND r.result_projection=jsonb_build_object(
                            'export_id',e.id,'patient_id',e.patient_id,'generation',e.generation,
                            'revision',e.revision+1,'as_of',r.result_projection->>'as_of',
                            'record_artifact_id',a.id,'manifest_artifact_id',m.id,'state','READY')
                        AND (r.result_projection->>'as_of')::timestamptz=e.as_of)));
        $$;

        CREATE FUNCTION public.b22_audit_scope(a public.sensitive_audit)
        RETURNS boolean LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
            SELECT EXISTS (SELECT 1 FROM public.f01_b21_authority() c
                JOIN public.patient_exports e ON e.organization_id=c.organization_id
                    AND e.id::text=a.after_state->>'export_id'
                WHERE a.organization_id=e.organization_id AND a.actor_staff_id=c.staff_id
                    AND a.actor_role=c.role AND a.operator_id IS NULL
                    AND a.recovery_operation_id IS NULL AND a.before_state IS NULL
                    AND public.b22_export_scope(e)
                    AND a.after_state->>'patient_id'=e.patient_id::text
                    AND a.after_state->>'purpose'=e.purpose
                    AND a.after_state->>'recipient_reference'=e.recipient_reference
                    AND (
                        (c.purpose='EXPORT_PUBLISH' AND e.state='PREPARING'
                            AND a.action='PATIENT_EXPORT_READY' AND a.reason IS NULL
                            AND a.after_state=jsonb_build_object('patient_id',e.patient_id,
                                'export_id',e.id,'purpose',e.purpose,
                                'recipient_reference',e.recipient_reference,
                                'verification_method',e.verification_method,
                                'verification_outcome',e.verification_outcome,
                                'verifier_id',e.verifier_id,'verified_at',a.after_state->>'verified_at')
                            AND (a.after_state->>'verified_at')::timestamptz=e.verified_at)
                        OR EXISTS (SELECT 1 FROM public.download_grants g
                            JOIN public.export_artifacts x ON x.organization_id=g.organization_id
                                AND x.id=g.artifact_id AND x.export_id=e.id
                            WHERE g.organization_id=e.organization_id AND g.export_id=e.id
                                AND g.state='ISSUED' AND public.b22_grant_scope(g,false)
                                AND g.id::text=a.after_state->>'grant_id'
                                AND (a.after_state->>'verified_at')::timestamptz=g.handoff_verified_at
                                AND a.after_state - 'attempt_id'=jsonb_build_object(
                                    'patient_id',e.patient_id,'export_id',e.id,'resource_id',e.id,
                                    'grant_id',g.id,'artifact_id',x.id,'artifact_kind',x.kind,
                                    'private_object_id',g.private_object_id,'purpose',e.purpose,
                                    'recipient_reference',g.handoff_recipient_reference,
                                    'verification_method',g.handoff_method,
                                    'verification_outcome',g.handoff_outcome,
                                    'verifier_id',g.handoff_verifier_id,'verified_at',a.after_state->>'verified_at')
                                AND (
                                    (c.purpose='EXPORT_GRANT_ISSUE' AND a.action='PATIENT_EXPORT_GRANT_ISSUED'
                                        AND a.reason='AUTHORIZED_EXPORT_HANDOFF' AND NOT a.after_state ? 'attempt_id')
                                    OR (c.purpose='EXPORT_DOWNLOAD_REDEEM' AND a.action='DOWNLOAD_GRANT_REDEEMED'
                                        AND a.reason='AUTHORIZED_EXPORT_DISCLOSURE'
                                        AND a.after_state->>'attempt_id'=c.command->>'attempt_id'
                                        AND EXISTS (SELECT 1 FROM public.staging_attempts s
                                            WHERE s.organization_id=g.organization_id AND s.grant_id=g.id
                                                AND s.attempt_id=(c.command->>'attempt_id')::uuid
                                                AND s.state='STAGED' AND public.b22_attempt_scope(s,true)))))));
        $$;

        REVOKE ALL ON FUNCTION public.b22_receipt_scope(public.idempotency_receipts,boolean),
            public.b22_audit_scope(public.sensitive_audit) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.b22_receipt_scope(public.idempotency_receipts,boolean),
            public.b22_audit_scope(public.sensitive_audit) TO carepulse_api;
        CREATE POLICY b22_receipt_read ON public.idempotency_receipts FOR SELECT TO carepulse_api
            USING (public.b22_receipt_scope(idempotency_receipts,false));
        CREATE POLICY b22_receipt_insert ON public.idempotency_receipts FOR INSERT TO carepulse_api
            WITH CHECK (public.b22_receipt_scope(idempotency_receipts,true));
        CREATE POLICY b22_audit_insert ON public.sensitive_audit FOR INSERT TO carepulse_api
            WITH CHECK (public.b22_audit_scope(sensitive_audit));
        CREATE UNIQUE INDEX b22_export_ready_audit_unique ON public.sensitive_audit
            (organization_id,(after_state->>'export_id')) WHERE action='PATIENT_EXPORT_READY';
        CREATE UNIQUE INDEX b22_export_grant_audit_unique ON public.sensitive_audit
            (organization_id,(after_state->>'grant_id')) WHERE action='PATIENT_EXPORT_GRANT_ISSUED';

        CREATE FUNCTION public.b22_assert_export_evidence() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE c record; e public.patient_exports%ROWTYPE; s public.staging_attempts%ROWTYPE;
        BEGIN
            IF session_user<>'carepulse_api' THEN RETURN NULL; END IF;
            PERFORM public.f01_b21_assert_live();
            SELECT * INTO c FROM public.f01_b21_authority();
            IF TG_TABLE_NAME='patient_exports' THEN
                SELECT * INTO STRICT e FROM public.patient_exports x
                    WHERE x.organization_id=NEW.organization_id AND x.id=NEW.id;
                SELECT * INTO STRICT s FROM public.staging_attempts x
                    WHERE x.organization_id=e.organization_id AND x.export_id=e.id
                        AND x.generation=e.generation AND x.phase='EXPORT_EXTRACT'
                        AND x.b22_manifest_locator IS NOT NULL;
                IF c.purpose='EXPORT_RESERVE' AND (s.state<>'RESERVED'
                    OR (s.claimant_id,s.lease_expires_at,s.expected_revision)
                        IS DISTINCT FROM (e.claimant_id,e.lease_expires_at,e.revision)
                    OR s.session_id<>c.session_id OR s.security_revision<>c.security_revision)
                    OR c.purpose='EXPORT_EXTRACT' AND (e.as_of IS NULL OR e.snapshot_digest IS NULL
                        OR s.state<>'RESERVED' OR s.expected_revision+1<>e.revision)
                    OR c.purpose='EXPORT_PUBLISH' AND (e.state<>'READY' OR s.state<>'COMMITTED'
                        OR s.snapshot_digest IS DISTINCT FROM e.snapshot_digest
                        OR s.expected_revision+2<>e.revision
                        OR (SELECT coalesce(sum(o.ciphertext_length),0) FROM public.private_objects o
                            WHERE o.organization_id=e.organization_id AND o.export_id=e.id
                                AND o.generation=e.generation AND o.state='COMMITTED')>s.b22_reserved_bytes)
                    THEN RAISE EXCEPTION 'Export phase evidence missing' USING ERRCODE='23514';
                END IF;
            ELSIF TG_TABLE_NAME='download_grants' THEN
                IF NEW.resource_kind='EXPORT' AND TG_OP='INSERT' AND NOT EXISTS (
                    SELECT 1 FROM public.sensitive_audit a WHERE a.organization_id=NEW.organization_id
                        AND a.actor_staff_id=NEW.actor_id AND a.action='PATIENT_EXPORT_GRANT_ISSUED'
                        AND a.after_state->>'grant_id'=NEW.id::text
                        AND a.after_state->>'artifact_id'=NEW.artifact_id::text
                        AND a.after_state->>'export_id'=NEW.export_id::text)
                    THEN RAISE EXCEPTION 'Export grant handoff evidence missing' USING ERRCODE='23514';
                END IF;
            END IF;
            RETURN NULL;
        END $$;
        REVOKE ALL ON FUNCTION public.b22_assert_export_evidence() FROM PUBLIC;
        CREATE CONSTRAINT TRIGGER b22_export_evidence AFTER INSERT OR UPDATE ON public.patient_exports
            DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.b22_assert_export_evidence();
        CREATE CONSTRAINT TRIGGER b22_grant_evidence AFTER INSERT ON public.download_grants
            DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.b22_assert_export_evidence();
        CREATE CONSTRAINT TRIGGER b22_artifact_evidence AFTER INSERT ON public.export_artifacts
            DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.b22_assert_export_evidence();

        CREATE FUNCTION public.b22_assert_linked_evidence() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        BEGIN
            IF session_user<>'carepulse_api' THEN RETURN NULL; END IF;
            PERFORM public.f01_b21_assert_live();
            IF TG_TABLE_NAME='idempotency_receipts' THEN
                IF NOT EXISTS (SELECT 1 FROM public.patient_exports e
                    WHERE e.organization_id=NEW.organization_id AND e.state='READY'
                        AND e.receipt_id=NEW.id AND e.id::text=NEW.result_projection->>'export_id')
                THEN RAISE EXCEPTION 'Export receipt missing committed owner' USING ERRCODE='23514'; END IF;
            ELSIF NEW.action='PATIENT_EXPORT_READY' THEN
                IF NOT EXISTS (SELECT 1 FROM public.patient_exports e
                    WHERE e.organization_id=NEW.organization_id AND e.state='READY'
                        AND e.success_audit_id=NEW.id AND e.id::text=NEW.after_state->>'export_id')
                THEN RAISE EXCEPTION 'Export audit missing committed owner' USING ERRCODE='23514'; END IF;
            ELSIF NEW.action='PATIENT_EXPORT_GRANT_ISSUED' THEN
                IF NOT public.f01_b22_grant_matches((NEW.after_state->>'grant_id')::uuid)
                    OR NOT EXISTS (SELECT 1 FROM public.download_grants g
                        WHERE g.organization_id=NEW.organization_id AND g.id::text=NEW.after_state->>'grant_id'
                            AND g.state='ISSUED' AND g.export_id::text=NEW.after_state->>'export_id')
                THEN RAISE EXCEPTION 'Export handoff audit missing grant' USING ERRCODE='23514'; END IF;
            ELSIF NEW.action='DOWNLOAD_GRANT_REDEEMED' THEN
                IF NOT EXISTS (SELECT 1 FROM public.download_grants g
                    WHERE g.organization_id=NEW.organization_id AND g.state='CONSUMED'
                        AND g.redemption_audit_id=NEW.id AND g.export_id::text=NEW.after_state->>'export_id')
                THEN RAISE EXCEPTION 'Export redemption audit missing consumption' USING ERRCODE='23514'; END IF;
            END IF;
            RETURN NULL;
        END $$;
        REVOKE ALL ON FUNCTION public.b22_assert_linked_evidence() FROM PUBLIC;
        CREATE CONSTRAINT TRIGGER b22_receipt_evidence AFTER INSERT ON public.idempotency_receipts
            DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (NEW.operation='exports.create')
            EXECUTE FUNCTION public.b22_assert_linked_evidence();
        CREATE CONSTRAINT TRIGGER b22_audit_evidence AFTER INSERT ON public.sensitive_audit
            DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (
                NEW.action IN ('PATIENT_EXPORT_READY','PATIENT_EXPORT_GRANT_ISSUED') OR
                (NEW.action='DOWNLOAD_GRANT_REDEEMED' AND NEW.after_state ? 'export_id'))
            EXECUTE FUNCTION public.b22_assert_linked_evidence();
    """)


def _quota() -> None:
    op.execute("""
        CREATE FUNCTION public.b22_export_reservations(t uuid,p uuid)
        RETURNS TABLE(file_count bigint,total_bytes bigint)
        LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        BEGIN
            IF EXISTS (SELECT 1 FROM public.staging_attempts s WHERE s.organization_id=t AND s.patient_id=p
                AND s.phase='EXPORT_EXTRACT' AND s.state NOT IN ('COMMITTED','DISPOSED')
                AND s.b22_reserved_bytes IS NULL) THEN
                RAISE EXCEPTION 'Export reservation evidence unavailable' USING ERRCODE='23514';
            END IF;
            RETURN QUERY SELECT (count(*)*2)::bigint,coalesce(sum(CASE WHEN s.state='COMMITTED'
                THEN (SELECT coalesce(sum(a.byte_length),0) FROM public.export_artifacts a
                    WHERE a.organization_id=s.organization_id AND a.export_id=s.export_id
                        AND a.generation=s.generation)
                ELSE s.b22_reserved_bytes END),0)::bigint
            FROM public.staging_attempts s WHERE s.organization_id=t AND s.patient_id=p
                AND s.phase='EXPORT_EXTRACT' AND s.state<>'DISPOSED';
        END $$;
        REVOKE ALL ON FUNCTION public.b22_export_reservations(uuid,uuid) FROM PUBLIC;

        CREATE FUNCTION public.f01_b22_reservation_totals()
        RETURNS TABLE(file_count bigint,total_bytes bigint)
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE c record; patient uuid;
        BEGIN
            SELECT * INTO c FROM public.f01_b21_authority();
            IF NOT FOUND OR c.purpose NOT IN ('EXPORT_RESERVE','EXPORT_PUBLISH') THEN
                RAISE EXCEPTION 'Export reservation scope denied' USING ERRCODE='42501';
            END IF;
            PERFORM public.f01_b22_lock_patient();
            IF c.purpose='EXPORT_RESERVE' THEN patient:=c.target_id;
            ELSE SELECT e.patient_id INTO STRICT patient FROM public.patient_exports e
                WHERE e.organization_id=c.organization_id AND e.id=c.target_id; END IF;
            IF EXISTS (SELECT 1 FROM public.attachments a WHERE a.organization_id=c.organization_id
                AND a.patient_id=patient AND a.state<>'DISPOSED'
                AND coalesce(a.reserved_bytes,a.total_length) IS NULL) THEN
                RAISE EXCEPTION 'Reservation evidence unavailable' USING ERRCODE='23514';
            END IF;
            RETURN QUERY SELECT count(a.id)+x.file_count,
                coalesce(sum(coalesce(a.reserved_bytes,a.total_length)),0)::bigint+x.total_bytes
                FROM public.b22_export_reservations(c.organization_id,patient) x
                LEFT JOIN public.attachments a ON a.organization_id=c.organization_id
                    AND a.patient_id=patient AND a.state<>'DISPOSED'
                GROUP BY x.file_count,x.total_bytes;
        END $$;
        REVOKE ALL ON FUNCTION public.f01_b22_reservation_totals() FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.f01_b22_reservation_totals() TO carepulse_api;
    """)
    _rewrite(
        "public.f01_b21_reservation_totals()",
        """RETURN QUERY SELECT count(*),coalesce(sum(coalesce(a.reserved_bytes,a.total_length)),0)::bigint
                FROM public.attachments a WHERE a.organization_id=c.organization_id
                AND a.patient_id=patient AND a.state<>'DISPOSED';""",
        """RETURN QUERY SELECT count(a.id)+x.file_count,
                coalesce(sum(coalesce(a.reserved_bytes,a.total_length)),0)::bigint+x.total_bytes
                FROM public.b22_export_reservations(c.organization_id,patient) x
                LEFT JOIN public.attachments a ON a.organization_id=c.organization_id
                    AND a.patient_id=patient AND a.state<>'DISPOSED'
                GROUP BY x.file_count,x.total_bytes;""",
    )


def _locator_fences() -> None:
    op.execute("""
        CREATE FUNCTION public.b22_guard_locator() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE locator text; owner uuid;
        BEGIN
            IF session_user<>'carepulse_api' THEN RETURN NEW; END IF;
            owner:=coalesce(NEW.attachment_id,NEW.export_id);
            IF TG_TABLE_NAME='staging_attempts' THEN
                FOR locator IN SELECT v FROM (VALUES(NEW.relative_locator),
                    (NEW.b22_manifest_locator::text)) x(v) WHERE v IS NOT NULL ORDER BY v
                LOOP
                    PERFORM pg_advisory_xact_lock(hashtextextended(locator,22));
                    IF EXISTS (SELECT 1 FROM public.staging_attempts s
                        WHERE s.relative_locator=locator OR s.b22_manifest_locator::text=locator)
                        OR EXISTS (SELECT 1 FROM public.private_objects o WHERE o.relative_locator=locator)
                    THEN RAISE EXCEPTION 'Staging locator collision' USING ERRCODE='23514'; END IF;
                END LOOP;
            ELSE
                locator:=NEW.relative_locator;
                PERFORM pg_advisory_xact_lock(hashtextextended(locator,22));
                IF EXISTS (SELECT 1 FROM public.staging_attempts s
                    WHERE (s.relative_locator=locator OR s.b22_manifest_locator::text=locator)
                        AND ((s.organization_id,s.owner_kind,s.owner_id,s.generation) IS DISTINCT FROM
                            (NEW.organization_id,NEW.owner_kind,owner,NEW.generation)
                        OR s.state NOT IN ('RESERVED','STAGED')
                        OR (s.phase='EXPORT_EXTRACT' AND NOT (
                            NEW.artifact_kind='RECORD' AND s.relative_locator=locator
                            OR NEW.artifact_kind='MANIFEST' AND s.b22_manifest_locator::text=locator))
                        OR s.phase NOT IN ('ATTACHMENT_FINALIZE_PREPARE','EXPORT_EXTRACT')))
                THEN RAISE EXCEPTION 'Private locator collision' USING ERRCODE='23514'; END IF;
            END IF;
            RETURN NEW;
        END $$;
        REVOKE ALL ON FUNCTION public.b22_guard_locator() FROM PUBLIC;
        CREATE TRIGGER b22_locator_insert BEFORE INSERT ON public.staging_attempts
            FOR EACH ROW EXECUTE FUNCTION public.b22_guard_locator();
        CREATE TRIGGER b22_locator_insert BEFORE INSERT ON public.private_objects
            FOR EACH ROW EXECUTE FUNCTION public.b22_guard_locator();
    """)


def _cleanup() -> None:
    _rewrite(
        "public.f01_b21_cleanup_claim(uuid,text,uuid,bigint,uuid,timestamptz,timestamptz)",
        "ON o.relative_locator=s.relative_locator",
        "ON (o.relative_locator=s.relative_locator OR o.relative_locator=s.b22_manifest_locator::text)",
    )
    _rewrite(
        "public.f01_b21_cleanup_claim(uuid,text,uuid,bigint,uuid,timestamptz,timestamptz)",
        "OR (s.state='COMMITTED' AND s.phase='ATTACHMENT_UPLOAD'));",
        """OR (s.state='COMMITTED' AND s.phase='ATTACHMENT_UPLOAD'))
                UNION SELECT s.b22_manifest_locator::text FROM public.staging_attempts s
                WHERE (s.organization_id,s.owner_kind,s.owner_id,s.generation)=(t,k,i,g)
                    AND s.phase='EXPORT_EXTRACT' AND s.b22_manifest_locator IS NOT NULL
                    AND s.state='CLEANUP_CLAIMED' AND s.claimant_id=c;""",
    )
    op.execute("""
        ALTER TABLE public.b21_cleanup_claims DROP CONSTRAINT b21_cleanup_claims_owner_kind_check;
        ALTER TABLE public.b21_cleanup_claims ADD CONSTRAINT b21_cleanup_claims_owner_kind_check
            CHECK (owner_kind IN ('ATTACHMENT','EXPORT','ATTACHMENT_PREFLIGHT','EXPORT_PREFLIGHT'));
    """)
    for suffix, signature in (
        ("claim", "uuid,uuid,bigint,uuid,uuid,timestamptz"),
        ("finish", "uuid,uuid,bigint,uuid,uuid"),
    ):
        old = f"public.f01_b21_preflight_cleanup_{suffix}"
        new = f"public.f01_b22_preflight_cleanup_{suffix}"
        bind = op.get_bind()
        definition = bind.exec_driver_sql(
            f"SELECT pg_get_functiondef('{old}({signature})'::regprocedure)"
        ).scalar_one()
        definition = (
            definition.replace(old, new)
            .replace("'ATTACHMENT',i,g)<>'CLEAN'", "'EXPORT',i,g)<>'READY'")
            .replace("s.attachment_id=i", "s.export_id=i")
            .replace("'ATTACHMENT_DOWNLOAD_PREFLIGHT'", "'EXPORT_DOWNLOAD_PREFLIGHT'")
            .replace("'ATTACHMENT_PREFLIGHT'", "'EXPORT_PREFLIGHT'")
        )
        if (
            old in definition
            or "'ATTACHMENT'" in definition
            or "'ATTACHMENT_PREFLIGHT'" in definition
        ):
            raise RuntimeError("Unexpected preflight cleanup predecessor")
        bind.exec_driver_sql(definition, execution_options={"no_parameters": True})
        op.execute(f"REVOKE ALL ON FUNCTION {new}({signature}) FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {new}({signature}) TO carepulse_worker")


def upgrade() -> None:
    _identity()
    _extraction_evidence()
    _export_acl()
    _attempt_acl()
    _objects_and_grants()
    _evidence()
    _quota()
    _locator_fences()
    _cleanup()


def downgrade() -> None:
    raise RuntimeError("B-22 export capability migration is forward-only")
