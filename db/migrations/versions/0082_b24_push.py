"""B-24 Doctor device consent and actual-login fenced push handoffs."""

from alembic import op

revision = "0082_b24_push"
down_revision = "0081_b05_patient_archive"
branch_labels = None
depends_on = None


def _schema() -> None:
    op.execute("""
        CREATE TABLE public.doctor_device_subscriptions (
            id uuid PRIMARY KEY,
            organization_id uuid NOT NULL,
            doctor_id uuid NOT NULL,
            session_id text NOT NULL CHECK (session_id <> ''),
            security_revision bigint NOT NULL CHECK (security_revision >= 0),
            endpoint text NOT NULL CHECK (length(endpoint) BETWEEN 1 AND 4096),
            p256dh text NOT NULL CHECK (p256dh ~ '^[A-Za-z0-9_-]{87}$'),
            auth text NOT NULL CHECK (auth ~ '^[A-Za-z0-9_-]{22}$'),
            endpoint_fingerprint text NOT NULL CHECK (endpoint_fingerprint =
                encode(sha256(convert_to(endpoint,'UTF8')),'hex')),
            consent_at timestamptz NOT NULL,
            revision integer NOT NULL CHECK (revision > 0),
            name_consent boolean NOT NULL DEFAULT false,
            name_consent_at timestamptz NOT NULL,
            name_consent_revision integer NOT NULL CHECK (name_consent_revision BETWEEN 1 AND revision),
            name_consent_doctor_id uuid NOT NULL CHECK (name_consent_doctor_id = doctor_id),
            name_withdrawn_at timestamptz,
            revoked_at timestamptz,
            revoked_reason text CHECK (revoked_reason IN ('WITHDRAWN','AUTHORITY_LOST','PROVIDER_EXPIRED')),
            last_outcome text CHECK (last_outcome IN ('SENT','EXPIRED','FAILED','UNKNOWN','SUPPRESSED')),
            UNIQUE (organization_id,id),
            FOREIGN KEY (organization_id,doctor_id) REFERENCES public.staff_accounts(organization_id,id),
            CHECK ((revoked_at IS NULL) = (revoked_reason IS NULL)),
            CHECK (name_withdrawn_at IS NULL OR NOT name_consent)
        );
        CREATE UNIQUE INDEX b24_active_endpoint ON public.doctor_device_subscriptions
            (endpoint_fingerprint) WHERE revoked_at IS NULL;
        CREATE INDEX b24_device_owner ON public.doctor_device_subscriptions
            (organization_id,doctor_id,session_id);
        CREATE TABLE public.push_attempts (
            organization_id uuid NOT NULL,
            event_id uuid NOT NULL,
            device_subscription_id uuid NOT NULL,
            claimant_id uuid NOT NULL,
            generation bigint NOT NULL CHECK (generation > 0),
            attempt_count integer NOT NULL CHECK (attempt_count > 0 AND attempt_count = generation),
            lease_expires_at timestamptz,
            next_eligible_at timestamptz NOT NULL,
            outcome text NOT NULL CHECK (outcome IN ('CLAIMED','AUTHORIZED','HANDOFF',
                'RETRY','SENT','EXPIRED','FAILED','UNKNOWN','SUPPRESSED')),
            payload_ceiling text CHECK (payload_ceiling IN ('GENERIC','NAME_ONLY')),
            PRIMARY KEY (organization_id,event_id,device_subscription_id),
            FOREIGN KEY (organization_id,event_id) REFERENCES public.outbox_events(organization_id,id),
            FOREIGN KEY (organization_id,device_subscription_id)
                REFERENCES public.doctor_device_subscriptions(organization_id,id),
            CHECK ((outcome IN ('CLAIMED','AUTHORIZED','HANDOFF')) = (lease_expires_at IS NOT NULL)),
            CHECK (outcome NOT IN ('AUTHORIZED','HANDOFF','SENT','UNKNOWN','EXPIRED')
                OR payload_ceiling IS NOT NULL),
            CHECK (outcome NOT IN ('CLAIMED','RETRY') OR payload_ceiling IS NULL)
        );
    """)
    for table in ("doctor_device_subscriptions", "push_attempts"):
        op.execute(f"""
            ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY;
            ALTER TABLE public.{table} FORCE ROW LEVEL SECURITY;
            CREATE POLICY {table}_migration_access ON public.{table}
                FOR ALL TO carepulse_migration USING (true) WITH CHECK (true);
            REVOKE ALL ON public.{table} FROM PUBLIC,carepulse_runtime,carepulse_worker,
                carepulse_api,carepulse_web,carepulse_gate,carepulse_sender,carepulse_operator,carepulse_auth;
        """)


def _identity() -> None:
    op.execute("""
        GRANT CREATE ON SCHEMA public TO carepulse_identity_owner;
        SET LOCAL ROLE carepulse_identity_owner;
    """)
    bind = op.get_bind()
    definition = bind.exec_driver_sql(
        "SELECT pg_get_functiondef('f01_private.route_purpose(text,text)'::regprocedure)"
    ).scalar_one()
    if definition.count("RETURN CASE") != 1:
        raise RuntimeError("Unexpected F-01 route declaration")
    bind.exec_driver_sql(
        definition.replace(
            "RETURN CASE",
            """RETURN CASE
            WHEN p_method='POST' AND p_path='/v1/push/subscribe' THEN 'PUSH_SUBSCRIBE'
            WHEN p_method='POST' AND p_path='/v1/push/unsubscribe' THEN 'PUSH_UNSUBSCRIBE'
        """,
        ),
        execution_options={"no_parameters": True},
    )
    bind.exec_driver_sql(
        """
        ALTER FUNCTION public.f01_register_proof(bytea,text,bytea,bytea)
            RENAME TO f01_register_proof_before_b24;
        REVOKE ALL ON FUNCTION public.f01_register_proof_before_b24(bytea,text,bytea,bytea)
            FROM PUBLIC,carepulse_gate;

        CREATE FUNCTION public.f01_register_proof(payload bytea,key_id text,mac bytea,body bytea)
        RETURNS bigint LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE request_id bigint; req f01_private.requests%ROWTYPE; raw json;
            command jsonb; selectors jsonb; target uuid; signed_digest text;
        BEGIN
            request_id:=public.f01_register_proof_before_b24(payload,key_id,mac,body);
            SELECT * INTO STRICT req FROM f01_private.requests r WHERE r.id=request_id;
            IF req.purpose NOT IN ('PUSH_SUBSCRIBE','PUSH_UNSUBSCRIBE') THEN RETURN request_id; END IF;
            BEGIN
                IF req.query<>'' OR req.idempotency_key !~ '^[A-Za-z0-9._:-]{1,128}$' THEN
                    RAISE EXCEPTION 'Invalid push scope' USING ERRCODE='22023';
                END IF;
                raw:=convert_from(body,'UTF8')::json;
                PERFORM f01_private.canonical_intake_json(raw);
                command:=raw::jsonb;
                IF req.purpose='PUSH_SUBSCRIBE' AND NOT (command ? 'subscription_id') THEN
                    IF NOT f01_private.b21_exact_fields(command,ARRAY['endpoint','keys'],ARRAY['name_consent'])
                        OR NOT f01_private.b21_exact_fields(command->'keys',ARRAY['p256dh','auth'])
                        OR jsonb_typeof(command->'endpoint') IS DISTINCT FROM 'string'
                        OR length(command->>'endpoint') NOT BETWEEN 1 AND 4096
                        OR (command->>'endpoint') !~ '^https://'
                        OR jsonb_typeof(command->'keys'->'p256dh') IS DISTINCT FROM 'string'
                        OR jsonb_typeof(command->'keys'->'auth') IS DISTINCT FROM 'string'
                        OR (command->'keys'->>'p256dh') !~ '^[A-Za-z0-9_-]{87}$'
                        OR (command->'keys'->>'auth') !~ '^[A-Za-z0-9_-]{22}$'
                        OR (command ? 'name_consent' AND
                            jsonb_typeof(command->'name_consent') IS DISTINCT FROM 'boolean') THEN
                        RAISE EXCEPTION 'Invalid push subscription' USING ERRCODE='22023';
                    END IF;
                    selectors:=jsonb_build_object('name_consent',coalesce(command->'name_consent','false'::jsonb),
                        'material_digest',encode(sha256(convert_to(
                            jsonb_build_array(command->>'endpoint',command->'keys'->>'p256dh',
                                command->'keys'->>'auth')::text,'UTF8')),'hex'));
                ELSE
                    IF NOT f01_private.b21_exact_fields(command,
                        CASE WHEN req.purpose='PUSH_SUBSCRIBE' THEN
                            ARRAY['subscription_id','expected_revision','name_consent']
                        ELSE ARRAY['subscription_id','expected_revision'] END)
                        OR jsonb_typeof(command->'subscription_id') IS DISTINCT FROM 'string'
                        OR jsonb_typeof(command->'expected_revision') IS DISTINCT FROM 'number'
                        OR command->>'expected_revision' !~ '^[1-9][0-9]{0,9}$'
                        OR (command->>'expected_revision')::bigint>2147483647
                        OR (req.purpose='PUSH_SUBSCRIBE' AND
                            jsonb_typeof(command->'name_consent') IS DISTINCT FROM 'boolean') THEN
                        RAISE EXCEPTION 'Invalid push update' USING ERRCODE='22023';
                    END IF;
                    target:=(command->>'subscription_id')::uuid;
                    selectors:=command;
                END IF;
                signed_digest:=encode(sha256(convert_to(
                    jsonb_build_array(req.session_id,req.security_revision,selectors)::text,'UTF8')),'hex');
                UPDATE f01_private.requests SET target_id=target,b21_command=selectors,
                    b21_digest=signed_digest WHERE id=request_id;
            EXCEPTION WHEN data_exception THEN
                UPDATE f01_private.requests SET body_scope_valid=false WHERE id=request_id;
            END;
            RETURN request_id;
        END $$;

        CREATE FUNCTION public.f01_b24_scope()
        RETURNS TABLE(organization_id uuid,staff_id uuid,session_id text,security_revision bigint,
            purpose text,target_id uuid,command jsonb,idempotency_key text,digest text)
        LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
            SELECT r.organization_id,r.staff_id,r.session_id,r.security_revision,r.purpose,
                r.target_id,r.b21_command,r.idempotency_key,r.b21_digest
            FROM public.f01_context() c JOIN f01_private.requests r ON r.id=c.request_id
            WHERE session_user='carepulse_api' AND c.stage='PRIMARY' AND r.body_scope_valid
                AND r.b21_command IS NOT NULL AND r.role='DOCTOR_OWNER'
                AND r.purpose IN ('PUSH_SUBSCRIBE','PUSH_UNSUBSCRIBE');
        $$;

        CREATE FUNCTION public.b24_live_session(p_tenant uuid,p_doctor uuid,p_session text,
            p_revision bigint,p_idle integer) RETURNS boolean
        LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE staff record; native_session record; idle integer;
        BEGIN
            IF session_user NOT IN ('carepulse_api','carepulse_worker')
                OR current_setting('transaction_isolation')<>'read committed' THEN
                RAISE EXCEPTION 'Push scope denied' USING ERRCODE='42501';
            END IF;
            SELECT session_idle_minutes INTO STRICT idle FROM f01_private.policy WHERE singleton;
            IF p_idle IS NOT NULL AND (p_idle<1 OR p_idle<>idle) THEN
                RAISE EXCEPTION 'Push policy denied' USING ERRCODE='42501';
            END IF;
            PERFORM 1 FROM public.organizations o WHERE o.id=p_tenant AND o.state='ACTIVE' FOR UPDATE;
            IF NOT FOUND THEN RETURN false; END IF;
            SELECT s.auth_user_id,s.verified_email INTO staff FROM public.staff_accounts s
                WHERE s.organization_id=p_tenant AND s.id=p_doctor AND s.role='DOCTOR_OWNER'
                    AND s.enabled AND s.verified AND s.security_revision=p_revision
                    AND s.reset_block_operation_id IS NULL FOR UPDATE;
            IF NOT FOUND THEN RETURN false; END IF;
            PERFORM 1 FROM public."user" u WHERE u.id=staff.auth_user_id
                AND u."emailVerified" AND u.email=staff.verified_email FOR SHARE;
            IF NOT FOUND THEN RETURN false; END IF;
            SELECT s."expiresAt",s."absoluteDeadline",s."lastActivity" INTO native_session
                FROM public."session" s WHERE s.id=p_session AND s."userId"=staff.auth_user_id
                    AND s."securityRevision"=p_revision FOR SHARE;
            RETURN FOUND AND LEAST(native_session."expiresAt",native_session."absoluteDeadline",
                    native_session."lastActivity"+make_interval(mins=>idle))>clock_timestamp();
        END $$;

        REVOKE ALL ON FUNCTION public.f01_register_proof(bytea,text,bytea,bytea),
            public.f01_b24_scope(),public.b24_live_session(uuid,uuid,text,bigint,integer) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.f01_register_proof(bytea,text,bytea,bytea) TO carepulse_gate;
        GRANT EXECUTE ON FUNCTION public.f01_b24_scope(),
            public.b24_live_session(uuid,uuid,text,bigint,integer) TO carepulse_migration;
    """,
        execution_options={"no_parameters": True},
    )
    op.execute(
        "RESET ROLE; REVOKE CREATE ON SCHEMA public FROM carepulse_identity_owner"
    )


def _commands() -> None:
    op.execute("""
        CREATE FUNCTION public.b24_device_result(d public.doctor_device_subscriptions) RETURNS jsonb
        LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
            SELECT jsonb_build_object('subscription_id',d.id,'revision',d.revision,
                'revoked',d.revoked_at IS NOT NULL);
        $$;

        CREATE FUNCTION public.b24_device_command(p_purpose text,p_endpoint text,p_p256dh text,p_auth text)
        RETURNS jsonb LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
        DECLARE c record; d public.doctor_device_subscriptions; r public.idempotency_receipts;
            operation_name text; projection jsonb; fingerprint text; previous jsonb; action_name text;
        BEGIN
            SELECT * INTO c FROM public.f01_b24_scope() WHERE purpose=p_purpose;
            IF NOT FOUND THEN RAISE EXCEPTION 'Push scope denied' USING ERRCODE='42501'; END IF;
            IF NOT public.b24_live_session(c.organization_id,c.staff_id,c.session_id,
                c.security_revision,NULL) THEN
                RAISE EXCEPTION 'Push scope denied' USING ERRCODE='42501';
            END IF;
            operation_name:=CASE p_purpose WHEN 'PUSH_SUBSCRIBE' THEN 'push.subscribe' ELSE 'push.unsubscribe' END;
            IF c.target_id IS NOT NULL THEN
                SELECT * INTO d FROM public.doctor_device_subscriptions x
                    WHERE x.id=c.target_id AND x.organization_id=c.organization_id
                    AND x.doctor_id=c.staff_id AND x.session_id=c.session_id
                    AND x.security_revision=c.security_revision FOR UPDATE;
                IF NOT FOUND THEN RAISE EXCEPTION 'Push device unavailable' USING ERRCODE='P0002'; END IF;
            ELSIF p_purpose<>'PUSH_SUBSCRIBE' OR p_endpoint IS NULL OR p_p256dh IS NULL OR p_auth IS NULL
                OR encode(sha256(convert_to(jsonb_build_array(p_endpoint,p_p256dh,p_auth)::text,
                    'UTF8')),'hex') IS DISTINCT FROM c.command->>'material_digest' THEN
                RAISE EXCEPTION 'Push scope denied' USING ERRCODE='42501';
            END IF;
            SELECT * INTO r FROM public.idempotency_receipts x WHERE x.scope_kind='TENANT'
                AND x.scope_id=c.organization_id AND x.actor_kind='STAFF' AND x.actor_id=c.staff_id
                AND x.operation=operation_name AND x.idempotency_key=c.idempotency_key;
            IF FOUND THEN
                IF r.request_digest IS DISTINCT FROM c.digest THEN
                    RAISE EXCEPTION 'Push key conflict' USING ERRCODE='23505';
                END IF;
                IF p_purpose='PUSH_SUBSCRIBE' AND NOT EXISTS (
                    SELECT 1 FROM public.doctor_device_subscriptions x
                    WHERE x.id=(r.result_projection->>'subscription_id')::uuid
                        AND x.organization_id=c.organization_id AND x.doctor_id=c.staff_id
                        AND x.session_id=c.session_id AND x.security_revision=c.security_revision
                        AND x.revoked_at IS NULL) THEN
                    RAISE EXCEPTION 'Push device unavailable' USING ERRCODE='P0002';
                END IF;
                RETURN r.result_projection;
            END IF;
            IF c.target_id IS NULL THEN
                fingerprint:=encode(sha256(convert_to(p_endpoint,'UTF8')),'hex');
                SELECT * INTO d FROM public.doctor_device_subscriptions x
                    WHERE x.endpoint_fingerprint=fingerprint AND x.revoked_at IS NULL;
                IF FOUND THEN
                    IF d.organization_id<>c.organization_id OR d.doctor_id<>c.staff_id
                        OR (d.endpoint,d.p256dh,d.auth) IS DISTINCT FROM (p_endpoint,p_p256dh,p_auth) THEN
                        RAISE EXCEPTION 'Push device unavailable' USING ERRCODE='P0002';
                    END IF;
                    IF public.b24_live_session(d.organization_id,d.doctor_id,d.session_id,
                        d.security_revision,NULL) THEN
                        IF d.session_id<>c.session_id OR d.name_consent<>(c.command->>'name_consent')::boolean THEN
                            RAISE EXCEPTION 'Push device conflict' USING ERRCODE='23505';
                        END IF;
                        projection:=public.b24_device_result(d);
                    ELSE
                        UPDATE public.doctor_device_subscriptions SET revoked_at=clock_timestamp(),
                            revoked_reason='AUTHORITY_LOST',revision=revision+1 WHERE id=d.id;
                    END IF;
                END IF;
                IF projection IS NULL THEN
                    INSERT INTO public.doctor_device_subscriptions(id,organization_id,doctor_id,session_id,
                        security_revision,endpoint,p256dh,auth,endpoint_fingerprint,consent_at,revision,
                        name_consent,name_consent_at,name_consent_revision,name_consent_doctor_id)
                    VALUES(gen_random_uuid(),c.organization_id,c.staff_id,c.session_id,c.security_revision,
                        p_endpoint,p_p256dh,p_auth,fingerprint,clock_timestamp(),1,
                        (c.command->>'name_consent')::boolean,clock_timestamp(),1,c.staff_id)
                    ON CONFLICT (endpoint_fingerprint) WHERE revoked_at IS NULL DO NOTHING
                    RETURNING * INTO d;
                    IF NOT FOUND THEN
                        RAISE EXCEPTION 'Push device unavailable' USING ERRCODE='P0002';
                    END IF;
                    action_name:='push.subscribe';
                END IF;
            ELSE
                IF d.revoked_at IS NOT NULL THEN
                    RAISE EXCEPTION 'Push device unavailable' USING ERRCODE='P0002';
                END IF;
                IF d.revision<>(c.command->>'expected_revision')::integer THEN
                    RAISE EXCEPTION 'Push revision conflict' USING ERRCODE='23505';
                END IF;
                previous:=public.b24_device_result(d)||jsonb_build_object('name_consent',d.name_consent);
                IF p_purpose='PUSH_SUBSCRIBE' THEN
                    UPDATE public.doctor_device_subscriptions SET
                        name_consent=(c.command->>'name_consent')::boolean,
                        name_consent_revision=revision+1,revision=revision+1,
                        name_consent_at=clock_timestamp(),name_consent_doctor_id=c.staff_id,
                        name_withdrawn_at=CASE WHEN (c.command->>'name_consent')::boolean
                            THEN NULL ELSE clock_timestamp() END
                        WHERE id=d.id RETURNING * INTO d;
                    action_name:='push.name_consent';
                ELSE
                    UPDATE public.doctor_device_subscriptions SET revoked_at=clock_timestamp(),
                        revoked_reason='WITHDRAWN',revision=revision+1 WHERE id=d.id RETURNING * INTO d;
                    action_name:='push.unsubscribe';
                END IF;
            END IF;
            projection:=public.b24_device_result(d);
            IF action_name IS NOT NULL THEN
                INSERT INTO public.sensitive_audit(id,organization_id,actor_staff_id,actor_role,action,
                    before_state,after_state,correlation_id)
                VALUES(gen_random_uuid(),c.organization_id,c.staff_id,'DOCTOR_OWNER',action_name,
                    previous,projection||jsonb_build_object('name_consent',d.name_consent),d.id::text);
            END IF;
            INSERT INTO public.idempotency_receipts(id,scope_kind,scope_id,actor_kind,actor_id,
                organization_id,staff_id,operation,idempotency_key,request_digest,result_projection,result_revision)
            VALUES(gen_random_uuid(),'TENANT',c.organization_id,'STAFF',c.staff_id,
                c.organization_id,c.staff_id,operation_name,c.idempotency_key,c.digest,projection,d.revision);
            RETURN projection;
        END $$;

        CREATE FUNCTION public.f01_b24_subscribe(p_endpoint text,p_p256dh text,p_auth text) RETURNS jsonb
        LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
            SELECT public.b24_device_command('PUSH_SUBSCRIBE',p_endpoint,p_p256dh,p_auth);
        $$;
        CREATE FUNCTION public.f01_b24_unsubscribe() RETURNS jsonb
        LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
            SELECT public.b24_device_command('PUSH_UNSUBSCRIBE',NULL,NULL,NULL);
        $$;
        REVOKE ALL ON FUNCTION public.b24_device_result(public.doctor_device_subscriptions),
            public.b24_device_command(text,text,text,text),public.f01_b24_subscribe(text,text,text),
            public.f01_b24_unsubscribe() FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.f01_b24_subscribe(text,text,text),
            public.f01_b24_unsubscribe() TO carepulse_api;
    """)


def _worker_helpers() -> None:
    op.execute("""
        CREATE FUNCTION public.b24_worker_login() RETURNS void
        LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
        BEGIN
            IF session_user<>'carepulse_worker' OR current_user<>'carepulse_migration'
                OR current_setting('transaction_isolation')<>'read committed' THEN
                RAISE EXCEPTION 'Push scope denied' USING ERRCODE='42501';
            END IF;
        END $$;

        CREATE FUNCTION public.b24_worker_device(p_tenant uuid,p_device uuid,p_idle integer)
        RETURNS public.doctor_device_subscriptions
        LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
        DECLARE d public.doctor_device_subscriptions;
        BEGIN
            PERFORM public.b24_worker_login();
            PERFORM 1 FROM public.organizations o WHERE o.id=p_tenant FOR UPDATE;
            IF NOT FOUND THEN RETURN NULL; END IF;
            SELECT * INTO d FROM public.doctor_device_subscriptions x
                WHERE x.organization_id=p_tenant AND x.id=p_device;
            IF NOT FOUND THEN RETURN NULL; END IF;
            PERFORM public.b24_live_session(d.organization_id,d.doctor_id,d.session_id,
                d.security_revision,p_idle);
            SELECT * INTO STRICT d FROM public.doctor_device_subscriptions x
                WHERE x.organization_id=p_tenant AND x.id=p_device FOR UPDATE;
            RETURN d;
        END $$;

        CREATE FUNCTION public.b24_device_live(d public.doctor_device_subscriptions,p_idle integer)
        RETURNS boolean LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
        BEGIN
            IF d.revoked_at IS NOT NULL THEN RETURN false; END IF;
            IF public.b24_live_session(d.organization_id,d.doctor_id,d.session_id,
                d.security_revision,p_idle) THEN RETURN true; END IF;
            UPDATE public.doctor_device_subscriptions SET revoked_at=clock_timestamp(),
                revoked_reason='AUTHORITY_LOST',revision=revision+1 WHERE id=d.id;
            RETURN false;
        END $$;

        CREATE FUNCTION public.b24_attendance_patient(p_tenant uuid,p_event uuid,p_doctor uuid)
        RETURNS uuid LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
        DECLARE e public.outbox_events; projection jsonb; patient uuid;
        BEGIN
            SELECT * INTO e FROM public.outbox_events x
                WHERE x.organization_id=p_tenant AND x.id=p_event
                    AND x.event_type IN ('PATIENT_CHECKED_IN','APPOINTMENT_INTAKE') FOR SHARE;
            IF NOT FOUND THEN RETURN NULL; END IF;
            projection:=public.b23_source_projection(e);
            IF projection->>'status' IS DISTINCT FROM 'Waiting' THEN RETURN NULL; END IF;
            SELECT a.patient_id INTO patient FROM public.appointments a
                WHERE a.organization_id=p_tenant AND a.id=(projection->>'aggregate_id')::uuid
                    AND a.doctor_staff_id=p_doctor;
            RETURN patient;
        END $$;

        CREATE FUNCTION public.b24_material(d public.doctor_device_subscriptions) RETURNS jsonb
        LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
            SELECT jsonb_build_object('endpoint',d.endpoint,'p256dh',d.p256dh,'auth',d.auth);
        $$;

        CREATE FUNCTION public.b24_lock_attempt(p_tenant uuid,p_event uuid,p_device uuid,
            p_claimant uuid,p_generation bigint) RETURNS public.push_attempts
        LANGUAGE sql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
            SELECT x.* FROM public.push_attempts x WHERE x.organization_id=p_tenant
                AND x.event_id=p_event AND x.device_subscription_id=p_device
                AND x.claimant_id=p_claimant AND x.generation=p_generation FOR UPDATE;
        $$;

        CREATE FUNCTION public.b24_suppress(a public.push_attempts) RETURNS void
        LANGUAGE sql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
            UPDATE public.push_attempts SET outcome='SUPPRESSED',lease_expires_at=NULL
                WHERE organization_id=a.organization_id AND event_id=a.event_id
                    AND device_subscription_id=a.device_subscription_id
                    AND claimant_id=a.claimant_id AND generation=a.generation
                    AND outcome IN ('CLAIMED','AUTHORIZED');
            UPDATE public.doctor_device_subscriptions SET last_outcome='SUPPRESSED'
                WHERE organization_id=a.organization_id AND id=a.device_subscription_id;
        $$;
        REVOKE ALL ON FUNCTION public.b24_worker_login(),public.b24_worker_device(uuid,uuid,integer),
            public.b24_device_live(public.doctor_device_subscriptions,integer),
            public.b24_attendance_patient(uuid,uuid,uuid),
            public.b24_material(public.doctor_device_subscriptions),
            public.b24_lock_attempt(uuid,uuid,uuid,uuid,bigint),
            public.b24_suppress(public.push_attempts) FROM PUBLIC;
    """)


def _suspension() -> None:
    op.execute("""
        CREATE FUNCTION public.b24_revoke_suspended_devices() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        BEGIN
            UPDATE public.doctor_device_subscriptions
                SET revoked_at=clock_timestamp(),revoked_reason='AUTHORITY_LOST',
                    revision=revision+1
                WHERE organization_id=NEW.id AND revoked_at IS NULL;
            RETURN NEW;
        END $$;
        REVOKE ALL ON FUNCTION public.b24_revoke_suspended_devices() FROM PUBLIC;
        CREATE TRIGGER b24_revoke_suspended_devices
            AFTER UPDATE OF state ON public.organizations
            FOR EACH ROW WHEN (NEW.state='SUSPENDED' AND OLD.state IS DISTINCT FROM NEW.state)
            EXECUTE FUNCTION public.b24_revoke_suspended_devices();
    """)


def _worker_claim() -> None:
    op.execute("""
        CREATE FUNCTION public.f01_b24_claim(p_tenant uuid,p_event uuid,p_device uuid,
            p_claimant uuid,p_lease integer,p_attempts integer,p_idle integer) RETURNS jsonb
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE d public.doctor_device_subscriptions; a public.push_attempts;
        BEGIN
            IF p_claimant IS NULL OR p_lease IS NULL OR p_lease<1 OR p_attempts IS NULL
                OR p_attempts<1 OR p_idle IS NULL OR p_idle<1 THEN
                RAISE EXCEPTION 'Push policy denied' USING ERRCODE='42501';
            END IF;
            d:=public.b24_worker_device(p_tenant,p_device,p_idle);
            IF d.id IS NULL OR d.revoked_at IS NOT NULL
                OR public.b24_attendance_patient(p_tenant,p_event,d.doctor_id) IS NULL THEN
                RETURN NULL;
            END IF;
            SELECT * INTO a FROM public.push_attempts x WHERE x.organization_id=p_tenant
                AND x.event_id=p_event AND x.device_subscription_id=p_device FOR UPDATE;
            IF a.claimant_id IS NOT NULL AND NOT (
                (a.outcome='CLAIMED' AND a.lease_expires_at<=clock_timestamp())
                OR (a.outcome='RETRY' AND a.next_eligible_at<=clock_timestamp())) THEN
                RETURN NULL;
            END IF;
            IF NOT public.b24_device_live(d,p_idle) THEN RETURN NULL; END IF;
            IF a.claimant_id IS NULL THEN
                INSERT INTO public.push_attempts(organization_id,event_id,device_subscription_id,
                    claimant_id,generation,attempt_count,lease_expires_at,next_eligible_at,outcome)
                VALUES(p_tenant,p_event,p_device,p_claimant,1,1,
                    clock_timestamp()+make_interval(secs=>p_lease),clock_timestamp(),'CLAIMED')
                RETURNING * INTO a;
            ELSE
                IF a.attempt_count>=p_attempts THEN
                    UPDATE public.push_attempts SET outcome='FAILED',lease_expires_at=NULL
                        WHERE organization_id=p_tenant AND event_id=p_event
                            AND device_subscription_id=p_device;
                    RETURN NULL;
                END IF;
                UPDATE public.push_attempts SET claimant_id=p_claimant,generation=generation+1,
                    attempt_count=attempt_count+1,lease_expires_at=clock_timestamp()+make_interval(secs=>p_lease),
                    outcome='CLAIMED',payload_ceiling=NULL
                    WHERE organization_id=p_tenant AND event_id=p_event AND device_subscription_id=p_device
                    RETURNING * INTO a;
            END IF;
            RETURN jsonb_build_object('claimant_id',a.claimant_id,'generation',a.generation,
                'attempt_count',a.attempt_count,'lease_expires_at',a.lease_expires_at);
        END $$;

        CREATE FUNCTION public.f01_b24_prepare(p_tenant uuid,p_event uuid,p_device uuid,
            p_claimant uuid,p_generation bigint,p_attempts integer,p_idle integer) RETURNS jsonb
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE d public.doctor_device_subscriptions; a public.push_attempts; patient uuid;
        BEGIN
            IF p_attempts IS NULL OR p_attempts<1 OR p_idle IS NULL OR p_idle<1 THEN
                RAISE EXCEPTION 'Push policy denied' USING ERRCODE='42501';
            END IF;
            d:=public.b24_worker_device(p_tenant,p_device,p_idle);
            IF d.id IS NULL THEN RETURN NULL; END IF;
            patient:=public.b24_attendance_patient(p_tenant,p_event,d.doctor_id);
            a:=public.b24_lock_attempt(p_tenant,p_event,p_device,p_claimant,p_generation);
            IF a.outcome IS DISTINCT FROM 'CLAIMED' OR a.lease_expires_at<=clock_timestamp() THEN
                RETURN NULL;
            END IF;
            IF patient IS NULL OR a.attempt_count>p_attempts
                OR NOT public.b24_device_live(d,p_idle) THEN
                PERFORM public.b24_suppress(a);
                RETURN NULL;
            END IF;
            RETURN public.b24_material(d);
        END $$;
        REVOKE ALL ON FUNCTION public.f01_b24_claim(uuid,uuid,uuid,uuid,integer,integer,integer),
            public.f01_b24_prepare(uuid,uuid,uuid,uuid,bigint,integer,integer) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.f01_b24_claim(uuid,uuid,uuid,uuid,integer,integer,integer),
            public.f01_b24_prepare(uuid,uuid,uuid,uuid,bigint,integer,integer) TO carepulse_worker;
    """)


def _worker_handoff() -> None:
    op.execute("""
        CREATE FUNCTION public.f01_b24_authorize(p_tenant uuid,p_event uuid,p_device uuid,
            p_claimant uuid,p_generation bigint,p_attempts integer,p_idle integer,p_phase text) RETURNS jsonb
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE d public.doctor_device_subscriptions; a public.push_attempts;
            patient uuid; patient_name text; expected text; ceiling text;
        BEGIN
            IF p_attempts IS NULL OR p_attempts<1 OR p_idle IS NULL OR p_idle<1
                OR p_phase IS NULL OR p_phase NOT IN ('AUTHORIZE','HANDOFF') THEN
                RAISE EXCEPTION 'Push policy denied' USING ERRCODE='42501';
            END IF;
            d:=public.b24_worker_device(p_tenant,p_device,p_idle);
            IF d.id IS NULL THEN RETURN NULL; END IF;
            patient:=public.b24_attendance_patient(p_tenant,p_event,d.doctor_id);
            a:=public.b24_lock_attempt(p_tenant,p_event,p_device,p_claimant,p_generation);
            expected:=CASE p_phase WHEN 'AUTHORIZE' THEN 'CLAIMED' ELSE 'AUTHORIZED' END;
            IF a.outcome IS DISTINCT FROM expected OR a.lease_expires_at<=clock_timestamp() THEN
                RETURN NULL;
            END IF;
            IF patient IS NULL OR a.attempt_count>p_attempts
                OR NOT public.b24_device_live(d,p_idle) THEN
                PERFORM public.b24_suppress(a);
                RETURN NULL;
            END IF;
            ceiling:=CASE WHEN d.name_consent THEN 'NAME_ONLY' ELSE 'GENERIC' END;
            IF ceiling='NAME_ONLY' THEN
                SELECT array_to_string(p.name_parts,' ') INTO STRICT patient_name FROM public.patients p
                    WHERE p.organization_id=p_tenant AND p.id=patient;
            END IF;
            -- The authority rows are already locked; evaluate their time horizon again
            -- after waiting for the device and attempt locks.
            IF NOT public.b24_device_live(d,p_idle) THEN
                PERFORM public.b24_suppress(a);
                RETURN NULL;
            END IF;
            IF a.lease_expires_at<=clock_timestamp() THEN RETURN NULL; END IF;
            UPDATE public.push_attempts SET
                outcome=CASE p_phase WHEN 'AUTHORIZE' THEN 'AUTHORIZED' ELSE 'HANDOFF' END,
                payload_ceiling=ceiling WHERE organization_id=p_tenant AND event_id=p_event
                    AND device_subscription_id=p_device;
            RETURN public.b24_material(d)||jsonb_build_object(
                'name_consent',d.name_consent,'patient_name',patient_name);
        END $$;

        CREATE FUNCTION public.f01_b24_finish(p_tenant uuid,p_event uuid,p_device uuid,
            p_claimant uuid,p_generation bigint,p_outcome text,p_attempts integer,p_retry integer) RETURNS text
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE d public.doctor_device_subscriptions; a public.push_attempts; final_outcome text; live boolean;
        BEGIN
            IF p_attempts IS NULL OR p_attempts<1 OR p_retry IS NULL OR p_retry<1
                OR p_outcome IS NULL OR p_outcome NOT IN ('SENT','EXPIRED','FAILED','UNKNOWN') THEN
                RAISE EXCEPTION 'Push policy denied' USING ERRCODE='42501';
            END IF;
            d:=public.b24_worker_device(p_tenant,p_device,NULL);
            IF d.id IS NULL THEN RETURN 'UNKNOWN'; END IF;
            a:=public.b24_lock_attempt(p_tenant,p_event,p_device,p_claimant,p_generation);
            IF a.claimant_id IS NULL THEN RETURN 'UNKNOWN'; END IF;
            IF a.outcome<>'HANDOFF' AND NOT (a.outcome='CLAIMED'
                AND a.lease_expires_at>clock_timestamp() AND p_outcome='FAILED') THEN
                RETURN CASE WHEN a.outcome IN ('CLAIMED','AUTHORIZED','HANDOFF') THEN 'UNKNOWN'
                    ELSE a.outcome END;
            END IF;
            live:=public.b24_device_live(d,NULL);
            final_outcome:=CASE WHEN p_outcome='FAILED' AND a.attempt_count<p_attempts
                AND live THEN 'RETRY' ELSE p_outcome END;
            UPDATE public.push_attempts SET outcome=final_outcome,lease_expires_at=NULL,
                next_eligible_at=CASE WHEN final_outcome='RETRY'
                    THEN clock_timestamp()+make_interval(secs=>p_retry) ELSE next_eligible_at END,
                payload_ceiling=CASE WHEN final_outcome='RETRY' THEN NULL ELSE payload_ceiling END
                WHERE organization_id=p_tenant AND event_id=p_event AND device_subscription_id=p_device;
            IF p_outcome='EXPIRED' AND live THEN
                UPDATE public.doctor_device_subscriptions SET revoked_at=clock_timestamp(),
                    revoked_reason='PROVIDER_EXPIRED',revision=revision+1 WHERE id=d.id;
            END IF;
            UPDATE public.doctor_device_subscriptions SET last_outcome=p_outcome WHERE id=d.id;
            RETURN final_outcome;
        END $$;

        CREATE FUNCTION public.f01_b24_reconcile(p_tenant uuid,p_event uuid,p_device uuid,
            p_claimant uuid,p_generation bigint) RETURNS text
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE saved text;
        BEGIN
            PERFORM public.b24_worker_login();
            SELECT a.outcome INTO saved FROM public.push_attempts a WHERE a.organization_id=p_tenant
                AND a.event_id=p_event AND a.device_subscription_id=p_device
                AND a.claimant_id=p_claimant AND a.generation=p_generation;
            RETURN CASE WHEN saved IS NULL OR saved IN ('AUTHORIZED','HANDOFF')
                THEN 'UNKNOWN' ELSE saved END;
        END $$;
        REVOKE ALL ON FUNCTION public.f01_b24_authorize(uuid,uuid,uuid,uuid,bigint,integer,integer,text),
            public.f01_b24_finish(uuid,uuid,uuid,uuid,bigint,text,integer,integer),
            public.f01_b24_reconcile(uuid,uuid,uuid,uuid,bigint) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.f01_b24_authorize(uuid,uuid,uuid,uuid,bigint,integer,integer,text),
            public.f01_b24_finish(uuid,uuid,uuid,uuid,bigint,text,integer,integer),
            public.f01_b24_reconcile(uuid,uuid,uuid,uuid,bigint) TO carepulse_worker;
    """)


def _worker() -> None:
    _worker_helpers()
    _worker_claim()
    _worker_handoff()


def upgrade() -> None:
    _schema()
    _identity()
    _commands()
    _suspension()
    _worker()


def downgrade() -> None:
    raise RuntimeError("B-24 Doctor device push is forward-only")
