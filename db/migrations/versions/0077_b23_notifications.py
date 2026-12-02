"""B-23 tenant-qualified notification delivery and actual-worker capabilities."""

from alembic import op

revision = "0077_b23_notifications"
down_revision = "0076_b22_exports"
branch_labels = None
depends_on = None


def _schema() -> None:
    op.execute("""
        ALTER TABLE public.outbox_events ADD CONSTRAINT outbox_events_tenant_id
            UNIQUE (organization_id,id);
        CREATE TABLE public.outbox_deliveries (
            organization_id uuid NOT NULL,
            event_id uuid NOT NULL,
            consumer text NOT NULL CHECK (consumer='IN_APP'),
            claimant_id uuid NOT NULL,
            generation bigint NOT NULL CHECK (generation>0),
            lease_expires_at timestamptz,
            attempt_count integer NOT NULL CHECK (attempt_count>0),
            next_eligible_at timestamptz NOT NULL,
            outcome text NOT NULL CHECK (outcome IN ('CLAIMED','RETRY','PUBLISHED','FAILED')),
            failure_category text CHECK (failure_category IN
                ('PUBLICATION_FAILED','INVALID_SOURCE','LEASE_EXPIRED')),
            attempt_reference uuid NOT NULL,
            published_count integer CHECK (published_count>=0),
            PRIMARY KEY (organization_id,event_id,consumer),
            FOREIGN KEY (organization_id,event_id)
                REFERENCES public.outbox_events(organization_id,id),
            CHECK (generation=attempt_count AND claimant_id=attempt_reference),
            CHECK ((outcome='CLAIMED')=(lease_expires_at IS NOT NULL)),
            CHECK ((outcome IN ('RETRY','FAILED'))=(failure_category IS NOT NULL)),
            CHECK ((outcome='PUBLISHED')=(published_count IS NOT NULL))
        );
        CREATE INDEX b23_delivery_claim ON public.outbox_deliveries
            (organization_id,consumer,next_eligible_at,lease_expires_at,event_id)
            WHERE outcome IN ('CLAIMED','RETRY');
        CREATE INDEX b23_source_candidates ON public.outbox_events
            (organization_id,occurred_at,id);
        CREATE TABLE public.tenant_stream_state (
            organization_id uuid PRIMARY KEY REFERENCES public.organizations(id),
            next_position bigint NOT NULL CHECK (next_position>0)
        );
        CREATE TABLE public.recipient_notifications (
            id uuid PRIMARY KEY,
            organization_id uuid NOT NULL,
            event_id uuid NOT NULL,
            consumer text NOT NULL DEFAULT 'IN_APP' CHECK (consumer='IN_APP'),
            recipient_id uuid NOT NULL,
            recipient_role text NOT NULL CHECK (recipient_role IN ('DOCTOR_OWNER','RECEPTIONIST')),
            notification_type text NOT NULL CHECK (notification_type IN
                ('DOCTOR_ATTENDANCE','RECEPTIONIST_ADMISSION','RECEPTIONIST_REVIEW','OPERATIONAL_UPDATE')),
            payload jsonb NOT NULL,
            origin_role text NOT NULL CHECK (origin_role IN ('DOCTOR_OWNER','RECEPTIONIST','SYSTEM')),
            position bigint NOT NULL CHECK (position>0),
            published_at timestamptz NOT NULL,
            read_at timestamptz CHECK (read_at>=published_at),
            UNIQUE (organization_id,event_id,recipient_id,notification_type),
            UNIQUE (organization_id,position),
            FOREIGN KEY (organization_id,event_id,consumer)
                REFERENCES public.outbox_deliveries(organization_id,event_id,consumer),
            FOREIGN KEY (organization_id,recipient_id)
                REFERENCES public.staff_accounts(organization_id,id),
            CHECK ((notification_type<>'DOCTOR_ATTENDANCE' OR recipient_role='DOCTOR_OWNER')
                AND (notification_type NOT IN ('RECEPTIONIST_ADMISSION','RECEPTIONIST_REVIEW')
                    OR recipient_role='RECEPTIONIST')
                AND (notification_type<>'RECEPTIONIST_REVIEW' OR origin_role='DOCTOR_OWNER')),
            CHECK ((jsonb_typeof(payload)='object'
                AND payload ?& ARRAY['event_id','notification_id','type','aggregate_type','aggregate_id','revision','origin_role']
                AND payload-ARRAY['event_id','notification_id','type','aggregate_type','aggregate_id',
                    'service_date','status','revision','origin_role']='{}'::jsonb
                AND payload->>'event_id'=event_id::text
                AND payload->>'notification_id'=id::text
                AND payload->>'origin_role'=origin_role
                AND payload->>'aggregate_id' ~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
                AND jsonb_typeof(payload->'revision')='number'
                AND payload->>'revision' ~ '^[0-9]+$'
                AND ((payload->>'type'='DOCTOR_PAUSE_CHANGED' AND payload->>'aggregate_type'='DOCTOR_CONTROL'
                    AND payload->>'status' IN ('PAUSED','AVAILABLE') AND NOT (payload ? 'service_date'))
                    OR (payload->>'type' IN ('PATIENT_CHECKED_IN','APPOINTMENT_INTAKE','APPOINTMENT_ADMITTED',
                        'APPOINTMENT_CANCELLED','DOCTOR_CANCELLED_APPOINTMENT','APPOINTMENT_RESCHEDULED',
                        'DOCTOR_RESCHEDULED_APPOINTMENT','VISIT_EXAMINATION_CANCELLED','VISIT_EXAMINATION_COMPLETED',
                        'APPOINTMENT_MARKED_NO_SHOW')
                        AND payload->>'aggregate_type'='APPOINTMENT'
                        AND payload->>'service_date' ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'
                        AND payload->>'status' IN ('Booked','Waiting','In Examination','Completed','Cancelled','No-show')))) IS TRUE)
        );
        CREATE INDEX b23_recipient_replay ON public.recipient_notifications
            (organization_id,recipient_id,position);
    """)
    for table in (
        "outbox_deliveries",
        "tenant_stream_state",
        "recipient_notifications",
    ):
        op.execute(f"""
            ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY;
            ALTER TABLE public.{table} FORCE ROW LEVEL SECURITY;
            CREATE POLICY {table}_migration_access ON public.{table}
                FOR ALL TO carepulse_migration USING (true) WITH CHECK (true);
            REVOKE ALL ON public.{table} FROM PUBLIC,carepulse_runtime,carepulse_worker,
                carepulse_api,carepulse_web,carepulse_gate,carepulse_sender,carepulse_operator,carepulse_auth;
        """)


def _authority() -> None:
    op.execute("""
        CREATE FUNCTION public.b23_worker_authority(p_tenant uuid,p_consumer text)
        RETURNS void LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
        BEGIN
            IF session_user<>'carepulse_worker' OR current_user<>'carepulse_migration'
                OR current_setting('transaction_isolation')<>'read committed'
                OR p_tenant IS NULL OR p_consumer IS DISTINCT FROM 'IN_APP' THEN
                RAISE EXCEPTION 'Notification scope denied' USING ERRCODE='42501';
            END IF;
            PERFORM 1 FROM public.organizations o WHERE o.id=p_tenant AND o.state='ACTIVE'
                FOR UPDATE;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'Notification scope denied' USING ERRCODE='42501';
            END IF;
        END $$;

        CREATE FUNCTION public.f01_b23_notification_tenants(p_after uuid,p_limit integer)
        RETURNS TABLE(organization_id uuid)
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        BEGIN
            IF session_user<>'carepulse_worker' OR p_limit IS NULL OR p_limit<1 OR p_limit>1000 THEN
                RAISE EXCEPTION 'Notification scope denied' USING ERRCODE='42501';
            END IF;
            RETURN QUERY SELECT o.id FROM public.organizations o
                WHERE o.state='ACTIVE' AND (p_after IS NULL OR o.id>p_after)
                ORDER BY o.id LIMIT p_limit;
        END $$;

        CREATE FUNCTION public.b23_source_supported(p_type text)
        RETURNS boolean LANGUAGE sql IMMUTABLE STRICT SET search_path=pg_catalog,pg_temp AS $$
            SELECT p_type IN ('PATIENT_CHECKED_IN','APPOINTMENT_INTAKE','APPOINTMENT_ADMITTED',
                'DOCTOR_PAUSE_CHANGED','APPOINTMENT_CANCELLED','DOCTOR_CANCELLED_APPOINTMENT',
                'APPOINTMENT_RESCHEDULED','DOCTOR_RESCHEDULED_APPOINTMENT',
                'VISIT_EXAMINATION_CANCELLED','VISIT_EXAMINATION_COMPLETED',
                'APPOINTMENT_MARKED_NO_SHOW')
        $$;
        REVOKE ALL ON FUNCTION public.b23_worker_authority(uuid,text),
            public.b23_source_supported(text),public.f01_b23_notification_tenants(uuid,integer) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.f01_b23_notification_tenants(uuid,integer) TO carepulse_worker;
    """)


def _projection() -> None:
    op.execute("""
        CREATE FUNCTION public.b23_source_projection(e public.outbox_events)
        RETURNS jsonb LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
        DECLARE h public.appointment_history; a public.sensitive_audit;
            rev bigint; origin text; status text; service_day date; visit_id uuid;
            target uuid; base jsonb;
        BEGIN
            target:=e.aggregate_id::uuid;
            IF e.event_type='DOCTOR_PAUSE_CHANGED' THEN
                IF e.aggregate_type<>'DOCTOR_CONTROL'
                    OR jsonb_typeof(e.payload->'paused') IS DISTINCT FROM 'boolean' THEN
                    RAISE EXCEPTION 'Invalid notification source' USING ERRCODE='23514';
                END IF;
                SELECT * INTO STRICT a FROM public.sensitive_audit sa
                    WHERE sa.organization_id=e.organization_id AND sa.actor_staff_id=target
                        AND sa.actor_role='DOCTOR_OWNER' AND sa.action='queue.pause' AND sa.after_state=e.payload
                        AND sa.correlation_id=e.organization_id::text;
                rev:=(e.payload->>'control_revision')::bigint;
                origin:=a.actor_role;
                status:=CASE WHEN (e.payload->>'paused')::boolean THEN 'PAUSED' ELSE 'AVAILABLE' END;
            ELSE
                IF e.aggregate_type<>'APPOINTMENT' OR e.payload->>'appointment_id' IS DISTINCT FROM target::text THEN
                    RAISE EXCEPTION 'Invalid notification source' USING ERRCODE='23514';
                END IF;
                IF e.event_type IN ('PATIENT_CHECKED_IN','APPOINTMENT_INTAKE') THEN
                    SELECT * INTO STRICT a FROM public.sensitive_audit sa
                        WHERE sa.organization_id=e.organization_id AND sa.correlation_id=target::text
                            AND sa.after_state->>'queue_entry_id'=e.payload->>'queue_entry_id'
                            AND sa.after_state->>'status'='Waiting'
                            AND ((e.event_type='PATIENT_CHECKED_IN' AND sa.action='appointments.check_in')
                                OR (e.event_type='APPOINTMENT_INTAKE' AND sa.action IN
                                    ('appointments.intake_routine','appointments.intake_emergency','appointments.intake_urgent')));
                    rev:=(a.after_state->>'revision')::bigint;
                ELSE
                    rev:=(e.payload->>'appointment_revision')::bigint;
                END IF;
                SELECT * INTO STRICT h FROM public.appointment_history ah
                    WHERE ah.organization_id=e.organization_id AND ah.appointment_id=target
                        AND ah.appointment_revision=rev;
                origin:=h.actor_role;
                status:=h.new_status;
                service_day:=h.new_service_date;
                IF (e.payload ? 'actor_role' AND e.payload->>'actor_role' IS DISTINCT FROM origin)
                    OR (e.payload ? 'actor_staff_id' AND e.payload->>'actor_staff_id' IS DISTINCT FROM h.actor_staff_id::text)
                    OR (e.payload ? 'status' AND e.payload->>'status' IS DISTINCT FROM status)
                    OR (e.payload ? 'service_date' AND e.payload->>'service_date' IS DISTINCT FROM service_day::text)
                    OR (e.event_type='PATIENT_CHECKED_IN' AND
                        (h.old_status IS DISTINCT FROM 'Booked' OR status<>'Waiting' OR a.actor_role<>origin
                            OR a.actor_staff_id IS DISTINCT FROM h.actor_staff_id))
                    OR (e.event_type='APPOINTMENT_INTAKE' AND
                        (h.action<>'CREATED' OR status<>'Waiting' OR a.actor_role<>origin
                            OR a.actor_staff_id IS DISTINCT FROM h.actor_staff_id))
                    OR (e.event_type='APPOINTMENT_ADMITTED' AND
                        (h.old_status IS DISTINCT FROM 'Waiting' OR status<>'In Examination'))
                    OR (e.event_type IN ('APPOINTMENT_CANCELLED','DOCTOR_CANCELLED_APPOINTMENT') AND
                        (h.old_status IS NULL OR h.old_status NOT IN ('Booked','Waiting') OR status<>'Cancelled'))
                    OR (e.event_type IN ('APPOINTMENT_RESCHEDULED','DOCTOR_RESCHEDULED_APPOINTMENT') AND
                        (h.action<>'RESCHEDULE' OR status NOT IN ('Booked','Waiting')))
                    OR (e.event_type='VISIT_EXAMINATION_CANCELLED' AND
                        (h.old_status IS DISTINCT FROM 'In Examination' OR status<>'Cancelled'))
                    OR (e.event_type='VISIT_EXAMINATION_COMPLETED' AND
                        (h.old_status IS DISTINCT FROM 'In Examination' OR status<>'Completed'))
                    OR (e.event_type='APPOINTMENT_MARKED_NO_SHOW' AND
                        (h.old_status IS DISTINCT FROM 'Booked' OR status<>'No-show'))
                    OR (e.event_type IN ('DOCTOR_CANCELLED_APPOINTMENT','DOCTOR_RESCHEDULED_APPOINTMENT',
                        'VISIT_EXAMINATION_CANCELLED') AND origin<>'DOCTOR_OWNER') THEN
                    RAISE EXCEPTION 'Invalid notification source' USING ERRCODE='23514';
                END IF;
                IF e.event_type IN ('APPOINTMENT_ADMITTED','VISIT_EXAMINATION_CANCELLED','VISIT_EXAMINATION_COMPLETED') THEN
                    visit_id:=(e.payload->>'visit_id')::uuid;
                    IF NOT EXISTS (SELECT 1 FROM public.visits v WHERE v.organization_id=e.organization_id
                        AND v.id=visit_id AND v.appointment_id=target) THEN
                        RAISE EXCEPTION 'Invalid notification source' USING ERRCODE='23514';
                    END IF;
                END IF;
            END IF;
            IF rev IS NULL OR rev<0 OR origin NOT IN ('DOCTOR_OWNER','RECEPTIONIST','SYSTEM') THEN
                RAISE EXCEPTION 'Invalid notification source' USING ERRCODE='23514';
            END IF;
            base:=jsonb_strip_nulls(jsonb_build_object('event_id',e.id,'type',e.event_type,
                'aggregate_type',e.aggregate_type,'aggregate_id',target,'service_date',service_day,
                'status',status,'revision',rev,'origin_role',origin));
            RETURN base;
        END $$;

        CREATE FUNCTION public.b23_recipient_type(p_type text,p_origin text,p_role text)
        RETURNS text LANGUAGE sql IMMUTABLE STRICT SET search_path=pg_catalog,pg_temp AS $$
            SELECT CASE
                WHEN p_type IN ('DOCTOR_CANCELLED_APPOINTMENT','DOCTOR_RESCHEDULED_APPOINTMENT',
                    'VISIT_EXAMINATION_CANCELLED') THEN
                    CASE WHEN p_role='RECEPTIONIST' AND p_origin='DOCTOR_OWNER' THEN 'RECEPTIONIST_REVIEW' END
                WHEN p_type IN ('APPOINTMENT_CANCELLED','APPOINTMENT_RESCHEDULED')
                    AND p_origin='DOCTOR_OWNER' THEN NULL
                WHEN p_type IN ('PATIENT_CHECKED_IN','APPOINTMENT_INTAKE') AND p_role='DOCTOR_OWNER'
                    THEN 'DOCTOR_ATTENDANCE'
                WHEN p_type='APPOINTMENT_ADMITTED' AND p_role='RECEPTIONIST' THEN 'RECEPTIONIST_ADMISSION'
                ELSE 'OPERATIONAL_UPDATE' END
        $$;
        REVOKE ALL ON FUNCTION public.b23_source_projection(public.outbox_events),
            public.b23_recipient_type(text,text,text) FROM PUBLIC;
    """)


def _claim() -> None:
    op.execute("""
        CREATE FUNCTION public.f01_b23_claim(p_tenant uuid,p_event uuid,p_consumer text,
            p_claimant uuid,p_lease_seconds integer,p_max_attempts integer)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE selected uuid; d public.outbox_deliveries; moment timestamptz;
        BEGIN
            PERFORM public.b23_worker_authority(p_tenant,p_consumer);
            IF p_claimant IS NULL OR p_lease_seconds IS NULL OR p_lease_seconds<1
                OR p_max_attempts IS NULL OR p_max_attempts<1 THEN
                RAISE EXCEPTION 'Invalid notification claim' USING ERRCODE='22023';
            END IF;
            IF p_event IS NOT NULL AND NOT EXISTS (SELECT 1 FROM public.outbox_events e
                WHERE e.organization_id=p_tenant AND e.id=p_event AND public.b23_source_supported(e.event_type)) THEN
                RAISE EXCEPTION 'Notification source unavailable' USING ERRCODE='42501';
            END IF;
            SELECT e.id INTO selected FROM public.outbox_events e
                LEFT JOIN public.outbox_deliveries x ON x.organization_id=e.organization_id
                    AND x.event_id=e.id AND x.consumer=p_consumer
                WHERE e.organization_id=p_tenant AND (p_event IS NULL OR e.id=p_event)
                    AND public.b23_source_supported(e.event_type)
                    AND (x.event_id IS NULL OR (x.outcome='RETRY' AND x.next_eligible_at<=clock_timestamp())
                        OR (x.outcome='CLAIMED' AND x.lease_expires_at<=clock_timestamp()))
                ORDER BY e.occurred_at,e.id LIMIT 1 FOR UPDATE OF e SKIP LOCKED;
            IF NOT FOUND THEN RETURN NULL; END IF;
            SELECT * INTO d FROM public.outbox_deliveries x WHERE x.organization_id=p_tenant
                AND x.event_id=selected AND x.consumer=p_consumer FOR UPDATE;
            moment:=clock_timestamp();
            IF FOUND THEN
                IF EXISTS (SELECT 1 FROM public.recipient_notifications n WHERE n.organization_id=p_tenant
                    AND n.event_id=selected AND n.consumer=p_consumer) THEN
                    RAISE EXCEPTION 'Notification outcome unavailable' USING ERRCODE='23514';
                END IF;
                IF d.attempt_count>=p_max_attempts THEN
                    UPDATE public.outbox_deliveries x SET outcome='FAILED',lease_expires_at=NULL,
                        failure_category=coalesce(d.failure_category,'LEASE_EXPIRED')
                        WHERE x.organization_id=p_tenant AND x.event_id=selected AND x.consumer=p_consumer;
                    RETURN NULL;
                END IF;
                UPDATE public.outbox_deliveries x SET claimant_id=p_claimant,attempt_reference=p_claimant,
                    generation=d.generation+1,attempt_count=d.attempt_count+1,outcome='CLAIMED',
                    failure_category=NULL,lease_expires_at=moment+make_interval(secs=>p_lease_seconds),
                    next_eligible_at=moment
                    WHERE x.organization_id=p_tenant AND x.event_id=selected AND x.consumer=p_consumer
                    RETURNING * INTO d;
            ELSE
                INSERT INTO public.outbox_deliveries(organization_id,event_id,consumer,claimant_id,
                    generation,lease_expires_at,attempt_count,next_eligible_at,outcome,attempt_reference)
                VALUES(p_tenant,selected,p_consumer,p_claimant,1,moment+make_interval(secs=>p_lease_seconds),
                    1,moment,'CLAIMED',p_claimant) RETURNING * INTO d;
            END IF;
            RETURN jsonb_build_object('organization_id',p_tenant,'event_id',selected,'consumer',p_consumer,
                'claimant_id',d.claimant_id,'generation',d.generation,'attempt_count',d.attempt_count,
                'lease_expires_at',d.lease_expires_at);
        END $$;

        CREATE FUNCTION public.b23_lock_delivery(p_tenant uuid,p_event uuid,p_consumer text,
            p_claimant uuid,p_generation bigint) RETURNS public.outbox_deliveries
        LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
        DECLARE d public.outbox_deliveries;
        BEGIN
            IF p_event IS NULL OR p_claimant IS NULL OR p_generation IS NULL OR p_generation<1 THEN
                RAISE EXCEPTION 'Notification claim denied' USING ERRCODE='42501';
            END IF;
            PERFORM 1 FROM public.outbox_events e WHERE e.organization_id=p_tenant AND e.id=p_event FOR UPDATE;
            IF NOT FOUND THEN RAISE EXCEPTION 'Notification claim denied' USING ERRCODE='42501'; END IF;
            SELECT * INTO d FROM public.outbox_deliveries x WHERE x.organization_id=p_tenant AND x.event_id=p_event
                AND x.consumer=p_consumer AND x.claimant_id=p_claimant AND x.generation=p_generation FOR UPDATE;
            IF NOT FOUND THEN RAISE EXCEPTION 'Notification claim denied' USING ERRCODE='42501'; END IF;
            RETURN d;
        END $$;

        CREATE FUNCTION public.b23_delivery_result(d public.outbox_deliveries) RETURNS jsonb
        LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,pg_temp AS $$
            SELECT jsonb_build_object('organization_id',d.organization_id,'event_id',d.event_id,
                'consumer',d.consumer,'generation',d.generation,'attempt_reference',d.attempt_reference,
                'outcome',d.outcome,'failure_category',d.failure_category,'published_count',d.published_count)
        $$;
        REVOKE ALL ON FUNCTION public.f01_b23_claim(uuid,uuid,text,uuid,integer,integer),
            public.b23_lock_delivery(uuid,uuid,text,uuid,bigint),
            public.b23_delivery_result(public.outbox_deliveries) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.f01_b23_claim(uuid,uuid,text,uuid,integer,integer) TO carepulse_worker;
    """)


def _publication() -> None:
    op.execute("""
        CREATE FUNCTION public.f01_b23_publish(p_tenant uuid,p_event uuid,p_consumer text,
            p_claimant uuid,p_generation bigint) RETURNS jsonb
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE d public.outbox_deliveries; e public.outbox_events; recipient record;
            projection jsonb; kind text; notification uuid; pos bigint; published integer:=0;
        BEGIN
            PERFORM public.b23_worker_authority(p_tenant,p_consumer);
            -- Staff and native identity authority precede the claim and stream locks.
            FOR recipient IN SELECT s.id,s.auth_user_id FROM public.staff_accounts s
                WHERE s.organization_id=p_tenant ORDER BY s.id FOR UPDATE OF s LOOP
                PERFORM 1 FROM public."user" u WHERE u.id=recipient.auth_user_id FOR SHARE;
            END LOOP;
            d:=public.b23_lock_delivery(p_tenant,p_event,p_consumer,p_claimant,p_generation);
            IF d.outcome='PUBLISHED' THEN RETURN public.b23_delivery_result(d); END IF;
            IF d.outcome<>'CLAIMED' OR d.lease_expires_at<=clock_timestamp() THEN
                RAISE EXCEPTION 'Notification claim inactive' USING ERRCODE='42501';
            END IF;
            SELECT * INTO STRICT e FROM public.outbox_events x
                WHERE x.organization_id=p_tenant AND x.id=p_event;
            projection:=public.b23_source_projection(e);
            INSERT INTO public.tenant_stream_state(organization_id,next_position)
                VALUES(p_tenant,1) ON CONFLICT (organization_id) DO NOTHING;
            SELECT s.next_position INTO STRICT pos FROM public.tenant_stream_state s
                WHERE s.organization_id=p_tenant FOR UPDATE;
            IF d.lease_expires_at<=clock_timestamp() THEN
                RAISE EXCEPTION 'Notification claim inactive' USING ERRCODE='42501';
            END IF;
            FOR recipient IN SELECT s.id,s.role FROM public.staff_accounts s
                JOIN public."user" u ON u.id=s.auth_user_id
                WHERE s.organization_id=p_tenant AND s.enabled AND s.verified
                    AND s.reset_block_operation_id IS NULL AND u."emailVerified" AND u.email=s.verified_email
                ORDER BY s.id LOOP
                kind:=public.b23_recipient_type(e.event_type,projection->>'origin_role',recipient.role);
                IF kind IS NULL THEN CONTINUE; END IF;
                notification:=gen_random_uuid();
                INSERT INTO public.recipient_notifications(id,organization_id,event_id,consumer,
                    recipient_id,recipient_role,notification_type,payload,origin_role,position,published_at)
                VALUES(notification,p_tenant,p_event,p_consumer,recipient.id,recipient.role,kind,
                    projection||jsonb_build_object('notification_id',notification),
                    projection->>'origin_role',pos,clock_timestamp());
                pos:=pos+1;
                published:=published+1;
            END LOOP;
            UPDATE public.tenant_stream_state s SET next_position=pos WHERE s.organization_id=p_tenant;
            IF d.lease_expires_at<=clock_timestamp() THEN
                RAISE EXCEPTION 'Notification claim inactive' USING ERRCODE='42501';
            END IF;
            UPDATE public.outbox_deliveries x SET outcome='PUBLISHED',lease_expires_at=NULL,published_count=published
                WHERE x.organization_id=p_tenant AND x.event_id=p_event AND x.consumer=p_consumer RETURNING * INTO d;
            RETURN public.b23_delivery_result(d);
        END $$;

        CREATE FUNCTION public.f01_b23_reconcile(p_tenant uuid,p_event uuid,p_consumer text,
            p_claimant uuid,p_generation bigint) RETURNS jsonb
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE d public.outbox_deliveries; saved integer;
        BEGIN
            PERFORM public.b23_worker_authority(p_tenant,p_consumer);
            d:=public.b23_lock_delivery(p_tenant,p_event,p_consumer,p_claimant,p_generation);
            SELECT count(*) INTO saved FROM public.recipient_notifications n
                WHERE n.organization_id=p_tenant AND n.event_id=p_event AND n.consumer=p_consumer;
            IF (d.outcome='PUBLISHED' AND saved IS DISTINCT FROM d.published_count)
                OR (d.outcome<>'PUBLISHED' AND saved<>0) THEN
                RAISE EXCEPTION 'Notification outcome unavailable' USING ERRCODE='23514';
            END IF;
            RETURN public.b23_delivery_result(d);
        END $$;

        CREATE FUNCTION public.f01_b23_fail(p_tenant uuid,p_event uuid,p_consumer text,
            p_claimant uuid,p_generation bigint,p_category text,p_max_attempts integer,p_retry_seconds integer)
        RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE d public.outbox_deliveries;
        BEGIN
            PERFORM public.b23_worker_authority(p_tenant,p_consumer);
            IF p_category IS NULL OR p_category NOT IN ('PUBLICATION_FAILED','INVALID_SOURCE')
                OR p_max_attempts IS NULL OR p_max_attempts<1 OR p_retry_seconds IS NULL OR p_retry_seconds<1 THEN
                RAISE EXCEPTION 'Invalid notification failure policy' USING ERRCODE='22023';
            END IF;
            d:=public.b23_lock_delivery(p_tenant,p_event,p_consumer,p_claimant,p_generation);
            IF d.outcome='PUBLISHED' THEN RETURN public.b23_delivery_result(d); END IF;
            IF d.outcome<>'CLAIMED' OR d.lease_expires_at<=clock_timestamp() THEN
                RAISE EXCEPTION 'Notification claim inactive' USING ERRCODE='42501';
            END IF;
            IF EXISTS (SELECT 1 FROM public.recipient_notifications n WHERE n.organization_id=p_tenant
                AND n.event_id=p_event AND n.consumer=p_consumer) THEN
                RAISE EXCEPTION 'Notification outcome unavailable' USING ERRCODE='23514';
            END IF;
            UPDATE public.outbox_deliveries x SET outcome=CASE WHEN d.attempt_count>=p_max_attempts
                THEN 'FAILED' ELSE 'RETRY' END,lease_expires_at=NULL,failure_category=p_category,
                next_eligible_at=clock_timestamp()+make_interval(secs=>p_retry_seconds)
                WHERE x.organization_id=p_tenant AND x.event_id=p_event AND x.consumer=p_consumer RETURNING * INTO d;
            RETURN public.b23_delivery_result(d);
        END $$;
        REVOKE ALL ON FUNCTION public.f01_b23_publish(uuid,uuid,text,uuid,bigint),
            public.f01_b23_reconcile(uuid,uuid,text,uuid,bigint),
            public.f01_b23_fail(uuid,uuid,text,uuid,bigint,text,integer,integer) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.f01_b23_publish(uuid,uuid,text,uuid,bigint),
            public.f01_b23_reconcile(uuid,uuid,text,uuid,bigint),
            public.f01_b23_fail(uuid,uuid,text,uuid,bigint,text,integer,integer) TO carepulse_worker;
    """)


def upgrade() -> None:
    _schema()
    _authority()
    _projection()
    _claim()
    _publication()


def downgrade() -> None:
    raise RuntimeError("B-23 notification migration is forward-only")
