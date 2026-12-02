"""B-23 signed recipient-only notification reads and commit-ordered recovery."""

from alembic import op

revision = "0078_b23_stream"
down_revision = "0077_b23_notifications"
branch_labels = None
depends_on = None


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
            WHEN p_method='GET' AND p_path='/v1/events/stream' THEN 'EVENT_STREAM_READ'
            WHEN p_method='GET' AND p_path='/v1/events/snapshot' THEN 'EVENT_SNAPSHOT_READ'
            WHEN p_method='GET' AND p_path='/v1/notifications' THEN 'NOTIFICATION_LIST'
            WHEN p_method='POST' AND p_path ~ ('^/v1/notifications/' || uuid_pattern || '/read$')
                THEN 'NOTIFICATION_MARK_READ'
            """,
        ),
        execution_options={"no_parameters": True},
    )
    bind.exec_driver_sql(
        r"""
        CREATE FUNCTION f01_private.b23_cursor_body(p_token text) RETURNS jsonb
        LANGUAGE plpgsql STABLE SET search_path=pg_catalog,pg_temp AS $$
        DECLARE encoded text; raw bytea; parsed jsonb; secret_key bytea;
        BEGIN
            IF length(p_token)>2048 OR p_token !~ '^[A-Za-z0-9_-]+\.[0-9a-f]{64}$' THEN
                RAISE EXCEPTION 'Invalid cursor' USING ERRCODE='22023';
            END IF;
            encoded:=split_part(p_token,'.',1);
            raw:=decode(translate(encoded,'-_','+/') || repeat('=',(4-length(encoded)%4)%4),'base64');
            parsed:=convert_from(raw,'UTF8')::jsonb;
            IF NOT f01_private.b21_exact_fields(parsed,ARRAY['key','tenant','recipient','role','version','position'])
                OR (parsed->>'position') !~ '^(0|[1-9][0-9]{0,18})$'
                OR (parsed->>'position')::numeric>9223372036854775807
                OR (parsed->>'version') !~ '^[1-9][0-9]{0,8}$' THEN
                RAISE EXCEPTION 'Invalid cursor' USING ERRCODE='22023';
            END IF;
            SELECT k.secret INTO secret_key FROM f01_private.keys k
                WHERE k.key_id=parsed->>'key' AND k.status IN ('ACTIVE','RETIRING');
            IF NOT FOUND OR encode(f01_crypto.hmac(
                convert_to('carepulse-notification-cursor-v1','UTF8') || decode('00','hex') || raw,
                secret_key,'sha256'),'hex') IS DISTINCT FROM split_part(p_token,'.',2) THEN
                RAISE EXCEPTION 'Invalid cursor' USING ERRCODE='22023';
            END IF;
            RETURN parsed;
        END $$;

        ALTER FUNCTION public.f01_register_proof(bytea,text,bytea,bytea)
            RENAME TO f01_register_proof_before_b23;
        REVOKE ALL ON FUNCTION public.f01_register_proof_before_b23(bytea,text,bytea,bytea)
            FROM PUBLIC,carepulse_gate;

        CREATE FUNCTION public.f01_register_proof(payload bytea,key_id text,mac bytea,body bytea)
        RETURNS bigint LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE request_id bigint; req f01_private.requests%ROWTYPE;
            selectors jsonb; cursor_body jsonb; target uuid; command_digest text;
            required_fields text[];
        BEGIN
            request_id:=public.f01_register_proof_before_b23(payload,key_id,mac,body);
            SELECT * INTO STRICT req FROM f01_private.requests r WHERE r.id=request_id;
            IF req.purpose NOT IN ('EVENT_STREAM_READ','EVENT_SNAPSHOT_READ','NOTIFICATION_LIST',
                'NOTIFICATION_MARK_READ') THEN RETURN request_id; END IF;
            BEGIN
                IF req.purpose='NOTIFICATION_MARK_READ' THEN
                    IF req.query<>'' OR convert_from(body,'UTF8')::jsonb IS DISTINCT FROM '{}'::jsonb
                        OR req.idempotency_key !~ '^[A-Za-z0-9._:-]{1,128}$' THEN
                        RAISE EXCEPTION 'Invalid notification command' USING ERRCODE='22023';
                    END IF;
                    target:=split_part(req.path,'/',4)::uuid;
                    selectors:='{}'::jsonb;
                    command_digest:=f01_private.b21_command_digest('notifications.mark_read',
                        jsonb_build_object('notification_id',target),'{}'::jsonb);
                ELSE
                    IF octet_length(body)<>0 OR req.idempotency_key<>'' OR
                        req.query !~ '^[a-z_]+=[A-Za-z0-9_.-]+(&[a-z_]+=[A-Za-z0-9_.-]+)*$'
                        OR EXISTS (SELECT 1 FROM regexp_split_to_table(req.query,'&') p
                            GROUP BY split_part(p,'=',1) HAVING count(*)>1) THEN
                        RAISE EXCEPTION 'Invalid notification query' USING ERRCODE='22023';
                    END IF;
                    SELECT jsonb_object_agg(split_part(p,'=',1),split_part(p,'=',2))
                        INTO selectors FROM regexp_split_to_table(req.query,'&') p;
                    required_fields:=CASE req.purpose
                        WHEN 'EVENT_STREAM_READ' THEN ARRAY['limit','policy_digest']
                        WHEN 'EVENT_SNAPSHOT_READ' THEN ARRAY['policy_digest']
                        ELSE ARRAY['limit'] END;
                    IF NOT f01_private.b21_exact_fields(selectors,required_fields,
                        CASE WHEN req.purpose='EVENT_SNAPSHOT_READ' THEN ARRAY[]::text[]
                            ELSE ARRAY['cursor'] END)
                        OR (selectors ? 'policy_digest' AND selectors->>'policy_digest' !~ '^[0-9a-f]{64}$')
                        OR (selectors ? 'limit' AND (selectors->>'limit' !~ '^[1-9][0-9]{0,9}$'
                            OR (selectors->>'limit')::bigint>2147483647)) THEN
                        RAISE EXCEPTION 'Invalid notification selectors' USING ERRCODE='22023';
                    END IF;
                    IF selectors ? 'cursor' THEN
                        cursor_body:=f01_private.b23_cursor_body(selectors->>'cursor');
                        IF cursor_body->>'tenant' IS DISTINCT FROM req.organization_id::text
                            OR cursor_body->>'recipient' IS DISTINCT FROM req.staff_id::text
                            OR cursor_body->>'role' IS DISTINCT FROM req.role THEN
                            RAISE EXCEPTION 'Invalid cursor scope' USING ERRCODE='22023';
                        END IF;
                        selectors:=selectors || jsonb_build_object('position',cursor_body->'position',
                            'version',cursor_body->'version');
                    ELSE
                        selectors:=selectors || '{"position":0,"version":1}'::jsonb;
                    END IF;
                END IF;
                UPDATE f01_private.requests SET target_id=target,b21_command=selectors,
                    b21_digest=command_digest WHERE id=request_id;
            EXCEPTION WHEN data_exception THEN
                UPDATE f01_private.requests SET body_scope_valid=false WHERE id=request_id;
            END;
            RETURN request_id;
        END $$;

        CREATE FUNCTION public.f01_b23_scope()
        RETURNS TABLE(organization_id uuid,staff_id uuid,role text,purpose text,target_id uuid,
            command jsonb,idempotency_key text,digest text)
        LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
            SELECT r.organization_id,r.staff_id,r.role,r.purpose,r.target_id,r.b21_command,
                r.idempotency_key,r.b21_digest
            FROM public.f01_context() c JOIN f01_private.requests r ON r.id=c.request_id
            WHERE c.stage='PRIMARY' AND r.body_scope_valid AND r.b21_command IS NOT NULL
                AND r.purpose IN ('EVENT_STREAM_READ','EVENT_SNAPSHOT_READ','NOTIFICATION_LIST',
                    'NOTIFICATION_MARK_READ') AND r.role IN ('DOCTOR_OWNER','RECEPTIONIST');
        $$;

        CREATE FUNCTION public.f01_b23_cursor(p_position bigint) RETURNS text
        LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE req f01_private.requests%ROWTYPE; raw bytea; secret_key bytea;
        BEGIN
            SELECT r.* INTO STRICT req FROM public.f01_context() c
                JOIN f01_private.requests r ON r.id=c.request_id
                WHERE c.stage='PRIMARY' AND r.purpose IN
                    ('EVENT_STREAM_READ','EVENT_SNAPSHOT_READ','NOTIFICATION_LIST');
            SELECT k.secret INTO STRICT secret_key FROM f01_private.keys k
                WHERE k.key_id=req.database_key_id AND k.status IN ('ACTIVE','RETIRING');
            raw:=convert_to(jsonb_build_object('key',req.database_key_id,'tenant',req.organization_id,
                'recipient',req.staff_id,'role',req.role,'version',1,'position',p_position)::text,'UTF8');
            RETURN translate(replace(encode(raw,'base64'),chr(10),''),'+/=','-_') || '.' ||
                encode(f01_crypto.hmac(convert_to('carepulse-notification-cursor-v1','UTF8')
                    || decode('00','hex') || raw,secret_key,'sha256'),'hex');
        END $$;
        REVOKE ALL ON FUNCTION f01_private.b23_cursor_body(text),public.f01_b23_scope(),
            public.f01_b23_cursor(bigint),public.f01_register_proof(bytea,text,bytea,bytea) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.f01_b23_scope(),public.f01_b23_cursor(bigint) TO carepulse_migration;
        GRANT EXECUTE ON FUNCTION public.f01_register_proof(bytea,text,bytea,bytea) TO carepulse_gate;
        """,
        execution_options={"no_parameters": True},
    )
    op.execute(
        "RESET ROLE; REVOKE CREATE ON SCHEMA public FROM carepulse_identity_owner"
    )


def _reads() -> None:
    op.execute("""
        CREATE FUNCTION public.b23_notification_item(n public.recipient_notifications)
        RETURNS jsonb LANGUAGE sql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
            SELECT n.payload || jsonb_build_object('notification_type',n.notification_type,
                'published_at',n.published_at,'read_at',n.read_at,
                'cursor',public.f01_b23_cursor(n.position));
        $$;

        CREATE FUNCTION public.f01_b23_batch() RETURNS jsonb
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
            WITH c AS MATERIALIZED (
                SELECT s.*, (s.command->>'position')::bigint AS pos,
                    (s.command->>'limit')::integer AS batch_limit
                FROM public.f01_b23_scope() s
                WHERE s.purpose IN ('EVENT_STREAM_READ','NOTIFICATION_LIST')
            ), watermark AS MATERIALIZED (
                SELECT c.*, coalesce(t.next_position-1,0) AS high
                FROM c LEFT JOIN public.tenant_stream_state t ON t.organization_id=c.organization_id
            ), checked AS MATERIALIZED (
                SELECT w.*, ((w.command->>'version')::integer<>1 OR w.pos>w.high
                    OR (SELECT count(*) FROM public.recipient_notifications n
                        WHERE n.organization_id=w.organization_id AND n.position>w.pos
                            AND n.position<=w.high)<>w.high-w.pos) AS gap
                FROM watermark w
            ), eligible AS MATERIALIZED (
                SELECT n.* FROM checked c JOIN public.recipient_notifications n
                    ON n.organization_id=c.organization_id AND n.recipient_id=c.staff_id
                    AND n.recipient_role=c.role AND n.position>c.pos AND n.position<=c.high
                WHERE NOT c.gap ORDER BY n.position LIMIT (SELECT batch_limit FROM c)
            )
            SELECT jsonb_build_object('items',coalesce((SELECT jsonb_agg(public.b23_notification_item(e)
                    ORDER BY e.position) FROM eligible e),'[]'::jsonb),
                'cursor',public.f01_b23_cursor(CASE WHEN c.gap THEN c.high
                    WHEN (SELECT count(*) FROM eligible)=c.batch_limit THEN
                        (SELECT max(position) FROM eligible) ELSE c.high END),
                'requires_snapshot',c.gap)
            FROM checked c;
        $$;

        CREATE FUNCTION public.f01_b23_snapshot() RETURNS jsonb
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
            WITH c AS MATERIALIZED (
                SELECT * FROM public.f01_b23_scope() WHERE purpose='EVENT_SNAPSHOT_READ'
            ), watermark AS MATERIALIZED (
                SELECT c.*,coalesce(s.next_position-1,0) AS high
                FROM c LEFT JOIN public.tenant_stream_state s ON s.organization_id=c.organization_id
            )
            SELECT jsonb_build_object('stream_projection_version',1,
                'cursor',public.f01_b23_cursor(w.high),
                'appointments',coalesce((SELECT jsonb_agg(jsonb_build_object(
                    'appointment_id',a.id,'service_date',a.service_date,'status',a.status,
                    'revision',a.revision) ORDER BY a.service_date,a.id)
                    FROM public.appointments a WHERE a.organization_id=w.organization_id
                        AND (w.role='RECEPTIONIST' OR a.doctor_staff_id=w.staff_id)),'[]'::jsonb),
                'queue_days',coalesce((SELECT jsonb_agg(jsonb_build_object(
                    'queue_day_id',q.id,'service_date',q.service_date,'lane',q.lane,
                    'revision',q.revision) ORDER BY q.service_date,q.id)
                    FROM public.queue_days q WHERE q.organization_id=w.organization_id
                        AND (w.role='RECEPTIONIST' OR q.doctor_staff_id=w.staff_id)),'[]'::jsonb),
                'doctor_controls',coalesce((SELECT jsonb_agg(jsonb_build_object(
                    'doctor_staff_id',d.doctor_staff_id,'paused',v.payload->'paused',
                    'revision',d.revision) ORDER BY d.doctor_staff_id)
                    FROM public.doctor_controls d JOIN public.clinic_policy_versions v
                        ON v.organization_id=d.organization_id AND v.kind='CAPACITY'
                        AND v.version=d.capacity_policy_version
                    WHERE d.organization_id=w.organization_id
                        AND (w.role='RECEPTIONIST' OR d.doctor_staff_id=w.staff_id)),'[]'::jsonb),
                'items',coalesce((SELECT jsonb_agg(public.b23_notification_item(n) ORDER BY n.position)
                    FROM public.recipient_notifications n WHERE n.organization_id=w.organization_id
                        AND n.recipient_id=w.staff_id AND n.recipient_role=w.role
                        AND n.position<=w.high),'[]'::jsonb))
            FROM watermark w;
        $$;

        CREATE FUNCTION public.f01_b23_mark_read() RETURNS jsonb
        LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE c record; n public.recipient_notifications; r public.idempotency_receipts; result jsonb;
        BEGIN
            SELECT * INTO c FROM public.f01_b23_scope() WHERE purpose='NOTIFICATION_MARK_READ';
            IF NOT FOUND THEN RAISE EXCEPTION 'Notification scope denied' USING ERRCODE='42501'; END IF;
            SELECT * INTO n FROM public.recipient_notifications x
                WHERE x.organization_id=c.organization_id AND x.id=c.target_id
                    AND x.recipient_id=c.staff_id AND x.recipient_role=c.role FOR UPDATE;
            IF NOT FOUND THEN RAISE EXCEPTION 'Notification unavailable' USING ERRCODE='P0002'; END IF;
            SELECT * INTO r FROM public.idempotency_receipts x WHERE x.scope_kind='TENANT'
                AND x.scope_id=c.organization_id AND x.actor_kind='STAFF' AND x.actor_id=c.staff_id
                AND x.operation='notifications.mark_read' AND x.idempotency_key=c.idempotency_key;
            IF FOUND THEN
                IF r.request_digest IS DISTINCT FROM c.digest THEN
                    RAISE EXCEPTION 'Notification key conflict' USING ERRCODE='23505';
                END IF;
                RETURN r.result_projection;
            END IF;
            IF n.read_at IS NULL THEN
                UPDATE public.recipient_notifications SET read_at=clock_timestamp() WHERE id=n.id
                    RETURNING * INTO n;
            END IF;
            result:=jsonb_build_object('notification_id',n.id,'read_at',n.read_at);
            INSERT INTO public.idempotency_receipts(id,scope_kind,scope_id,actor_kind,actor_id,
                organization_id,staff_id,operation,idempotency_key,request_digest,result_projection,result_revision)
                VALUES(gen_random_uuid(),'TENANT',c.organization_id,'STAFF',c.staff_id,
                    c.organization_id,c.staff_id,'notifications.mark_read',c.idempotency_key,c.digest,result,1);
            RETURN result;
        END $$;
        REVOKE ALL ON FUNCTION public.b23_notification_item(public.recipient_notifications),
            public.f01_b23_batch(),public.f01_b23_snapshot(),public.f01_b23_mark_read() FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.f01_b23_batch(),public.f01_b23_snapshot(),
            public.f01_b23_mark_read() TO carepulse_api;
    """)


def upgrade() -> None:
    _identity()
    _reads()


def downgrade() -> None:
    raise RuntimeError("B-23 notification stream migration is forward-only")
