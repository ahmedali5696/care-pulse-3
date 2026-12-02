"""B-26: signed tenant aggregate reads and Cairo calendar buckets."""

from alembic import op

revision = "0083_b26_metrics"
down_revision = "0082_b24_push"
branch_labels = None
depends_on = None


def _selectors() -> None:
    op.execute("""
        ALTER TABLE f01_private.policy
            ADD COLUMN report_trends_max_days integer CHECK (report_trends_max_days > 0),
            ADD COLUMN report_throughput_max_seconds integer CHECK (report_throughput_max_seconds > 0);

        CREATE FUNCTION f01_private.b26_date(p_value text) RETURNS date
        LANGUAGE plpgsql IMMUTABLE STRICT SET search_path=pg_catalog,pg_temp AS $$
        DECLARE selected date;
        BEGIN
            IF p_value !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' THEN
                RAISE EXCEPTION 'Invalid report date' USING ERRCODE='22023';
            END IF;
            selected:=p_value::date;
            IF to_char(selected,'YYYY-MM-DD')<>p_value THEN
                RAISE EXCEPTION 'Invalid report date' USING ERRCODE='22023';
            END IF;
            RETURN selected;
        END $$;

        CREATE FUNCTION f01_private.b26_instant(p_value text) RETURNS timestamptz
        LANGUAGE plpgsql IMMUTABLE STRICT SET search_path=pg_catalog,pg_temp AS $$
        BEGIN
            -- F-01 uses RFC3986 encoding: only the two UTC time separators are escaped.
            IF p_value !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}T([01][0-9]|2[0-3])%3A[0-5][0-9]%3A[0-5][0-9]Z$' THEN
                RAISE EXCEPTION 'Invalid report instant' USING ERRCODE='22023';
            END IF;
            PERFORM f01_private.b26_date(left(p_value,10));
            RETURN replace(p_value,'%3A',':')::timestamptz;
        END $$;

        CREATE FUNCTION f01_private.b26_selectors(p_purpose text,p_query text) RETURNS jsonb
        LANGUAGE plpgsql STABLE SET search_path=pg_catalog,pg_temp AS $$
        DECLARE selectors jsonb; expected text[]; canonical text;
            maximum integer; span numeric;
        BEGIN
            IF p_purpose='METRIC_DICTIONARY_READ' AND p_query='' THEN RETURN '{}'::jsonb; END IF;
            expected:=CASE p_purpose
                WHEN 'DASHBOARD_READ' THEN ARRAY['service_date']
                WHEN 'REPORT_TRENDS_READ' THEN ARRAY['start_date','end_date','metric','bucket']
                WHEN 'REPORT_THROUGHPUT_READ' THEN ARRAY['start_at','end_at','bucket']
                ELSE NULL END;
            IF expected IS NULL OR p_query IS NULL
                OR p_query !~ '^[a-z_]+=[A-Za-z0-9_%.-]+(&[a-z_]+=[A-Za-z0-9_%.-]+)*$'
                OR EXISTS (SELECT 1 FROM regexp_split_to_table(p_query,'&') p
                    GROUP BY split_part(p,'=',1) HAVING count(*)>1) THEN
                RAISE EXCEPTION 'Invalid report selectors' USING ERRCODE='22023';
            END IF;
            SELECT jsonb_object_agg(split_part(p,'=',1),split_part(p,'=',2)),
                string_agg(p,'&' ORDER BY p COLLATE "C")
                INTO selectors,canonical FROM regexp_split_to_table(p_query,'&') p;
            IF canonical IS DISTINCT FROM p_query OR NOT f01_private.b21_exact_fields(selectors,expected) THEN
                RAISE EXCEPTION 'Invalid report selectors' USING ERRCODE='22023';
            END IF;
            IF p_purpose='DASHBOARD_READ' THEN
                PERFORM f01_private.b26_date(selectors->>'service_date');
                RETURN selectors;
            ELSIF p_purpose='REPORT_TRENDS_READ' THEN
                IF selectors->>'bucket' NOT IN ('day','week','month') OR selectors->>'metric' NOT IN (
                    'TODAY_BOOKINGS_TOTAL','TODAY_BOOKED_CURRENT','TODAY_WAITING','TODAY_IN_EXAMINATION',
                    'TODAY_COMPLETED','TODAY_CANCELLED_SERVICE','TODAY_NO_SHOW',
                    'GROSS_SCHEDULED_APPOINTMENTS','CANCELLATION_EVENTS','COMPLETED_EXAMINATION_VALUE_EGP',
                    'PATIENT_FLOW','UNIQUE_PATIENTS_SERVED') THEN
                    RAISE EXCEPTION 'Invalid report selectors' USING ERRCODE='22023';
                END IF;
                SELECT report_trends_max_days INTO maximum FROM f01_private.policy WHERE singleton;
                span:=f01_private.b26_date(selectors->>'end_date')
                    - f01_private.b26_date(selectors->>'start_date');
            ELSE
                IF selectors->>'bucket'<>'day' THEN
                    RAISE EXCEPTION 'Invalid report selectors' USING ERRCODE='22023';
                END IF;
                SELECT report_throughput_max_seconds INTO maximum FROM f01_private.policy WHERE singleton;
                span:=extract(epoch FROM (f01_private.b26_instant(selectors->>'end_at')
                    - f01_private.b26_instant(selectors->>'start_at')));
                selectors:=jsonb_build_object('bucket','day',
                    'start_at',replace(selectors->>'start_at','%3A',':'),
                    'end_at',replace(selectors->>'end_at','%3A',':'));
            END IF;
            IF maximum IS NULL OR maximum<1 OR span IS NULL OR span<=0 OR span>maximum THEN
                RAISE EXCEPTION 'Invalid report range' USING ERRCODE='22023';
            END IF;
            RETURN selectors;
        END $$;
        REVOKE ALL ON FUNCTION f01_private.b26_date(text),f01_private.b26_instant(text),
            f01_private.b26_selectors(text,text) FROM PUBLIC;
    """)


def _identity() -> None:
    op.execute("""
        GRANT CREATE ON SCHEMA public TO carepulse_identity_owner;
        SET LOCAL ROLE carepulse_identity_owner;
    """)
    _selectors()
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
            WHEN p_method='GET' AND p_path='/v1/metrics/dictionary' THEN 'METRIC_DICTIONARY_READ'
            WHEN p_method='GET' AND p_path='/v1/dashboard' THEN 'DASHBOARD_READ'
            WHEN p_method='GET' AND p_path='/v1/reports/trends' THEN 'REPORT_TRENDS_READ'
            WHEN p_method='GET' AND p_path='/v1/reports/throughput' THEN 'REPORT_THROUGHPUT_READ'
        """,
        ),
        execution_options={"no_parameters": True},
    )
    bind.exec_driver_sql(
        """
        ALTER FUNCTION public.f01_register_proof(bytea,text,bytea,bytea)
            RENAME TO f01_register_proof_before_b26;
        REVOKE ALL ON FUNCTION public.f01_register_proof_before_b26(bytea,text,bytea,bytea)
            FROM PUBLIC,carepulse_gate;

        CREATE FUNCTION public.f01_register_proof(payload bytea,key_id text,mac bytea,body bytea)
        RETURNS bigint LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE request_id bigint; req f01_private.requests%ROWTYPE;
        BEGIN
            request_id:=public.f01_register_proof_before_b26(payload,key_id,mac,body);
            SELECT * INTO STRICT req FROM f01_private.requests r WHERE r.id=request_id;
            IF req.purpose NOT IN ('METRIC_DICTIONARY_READ','DASHBOARD_READ',
                'REPORT_TRENDS_READ','REPORT_THROUGHPUT_READ') THEN RETURN request_id; END IF;
            BEGIN
                IF octet_length(body)<>0 OR req.idempotency_key<>'' THEN
                    RAISE EXCEPTION 'Invalid report scope' USING ERRCODE='22023';
                END IF;
                PERFORM f01_private.b26_selectors(req.purpose,req.query);
            EXCEPTION WHEN data_exception THEN
                UPDATE f01_private.requests SET body_scope_valid=false WHERE id=request_id;
            END;
            RETURN request_id;
        END $$;

        CREATE FUNCTION public.f01_b26_scope()
        RETURNS TABLE(organization_id uuid,purpose text,selectors jsonb)
        LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
        DECLARE req f01_private.requests%ROWTYPE; selected jsonb;
        BEGIN
            SELECT r.* INTO req FROM public.f01_context() c
            JOIN f01_private.requests r ON r.id=c.request_id
            WHERE session_user='carepulse_api' AND current_setting('transaction_isolation')='read committed'
                AND c.stage='PRIMARY' AND r.body_scope_valid AND r.method='GET'
                AND r.role IN ('DOCTOR_OWNER','RECEPTIONIST')
                AND r.purpose IN ('METRIC_DICTIONARY_READ','DASHBOARD_READ',
                    'REPORT_TRENDS_READ','REPORT_THROUGHPUT_READ')
                AND f01_private.route_purpose(r.method,r.path)=r.purpose
                AND r.body_sha256=encode(sha256(''::bytea),'hex') AND r.idempotency_key='';
            IF NOT FOUND THEN RAISE EXCEPTION 'Report scope denied' USING ERRCODE='42501'; END IF;
            BEGIN
                selected:=f01_private.b26_selectors(req.purpose,req.query);
            EXCEPTION WHEN data_exception THEN
                RAISE EXCEPTION 'Report scope denied' USING ERRCODE='42501';
            END;
            RETURN QUERY SELECT req.organization_id,req.purpose,selected;
        END $$;

        REVOKE ALL ON FUNCTION public.f01_register_proof(bytea,text,bytea,bytea),
            public.f01_b26_scope() FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.f01_register_proof(bytea,text,bytea,bytea) TO carepulse_gate;
        GRANT EXECUTE ON FUNCTION public.f01_b26_scope() TO carepulse_migration;
        """,
        execution_options={"no_parameters": True},
    )
    op.execute(
        "RESET ROLE; REVOKE CREATE ON SCHEMA public FROM carepulse_identity_owner"
    )


def _projection() -> None:
    op.execute("""
        CREATE FUNCTION public.b26_bucket(p_date date,p_bucket text) RETURNS date
        LANGUAGE sql IMMUTABLE STRICT SET search_path=pg_catalog,pg_temp AS $$
            SELECT CASE p_bucket
                WHEN 'week' THEN p_date-((extract(dow FROM p_date)::integer+1)%7)
                WHEN 'month' THEN date_trunc('month',p_date::timestamp)::date
                ELSE p_date END;
        $$;

        CREATE FUNCTION public.f01_b26_report() RETURNS jsonb
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
            WITH scope AS MATERIALIZED (
                SELECT s.*,CASE WHEN s.purpose='REPORT_THROUGHPUT_READ' THEN 'PATIENT_FLOW'
                    ELSE s.selectors->>'metric' END AS metric,
                    coalesce(s.selectors->>'bucket','day') AS bucket,
                    (s.selectors->>'start_at')::timestamptz AS start_at,
                    (s.selectors->>'end_at')::timestamptz AS end_at
                FROM public.f01_b26_scope() s
            ), dates AS MATERIALIZED (
                SELECT s.*,
                    CASE s.purpose WHEN 'DASHBOARD_READ' THEN (s.selectors->>'service_date')::date
                        WHEN 'REPORT_THROUGHPUT_READ' THEN (s.start_at AT TIME ZONE 'Africa/Cairo')::date
                        ELSE (s.selectors->>'start_date')::date END AS date_start,
                    CASE s.purpose WHEN 'DASHBOARD_READ' THEN (s.selectors->>'service_date')::date+1
                        WHEN 'REPORT_THROUGHPUT_READ' THEN
                            ((s.end_at-interval '1 microsecond') AT TIME ZONE 'Africa/Cairo')::date+1
                        ELSE (s.selectors->>'end_date')::date END AS date_end
                FROM scope s
            ), bounds AS MATERIALIZED (
                SELECT d.*,
                    -- The widened indexed filter never changes local-date membership, including
                    -- historical offset changes around a local midnight.
                    coalesce(d.start_at,(d.date_start::timestamp AT TIME ZONE 'UTC')-interval '1 day') AS event_start,
                    coalesce(d.end_at,(d.date_end::timestamp AT TIME ZONE 'UTC')+interval '1 day') AS event_end
                FROM dates d
            ), buckets AS (
                SELECT series.day::date AS day
                FROM bounds b CROSS JOIN LATERAL generate_series(
                    public.b26_bucket(b.date_start,b.bucket)::timestamp,
                    public.b26_bucket(b.date_end-1,b.bucket)::timestamp,
                    CASE b.bucket WHEN 'week' THEN interval '7 days'
                        WHEN 'month' THEN interval '1 month' ELSE interval '1 day' END
                ) series(day)
            ), current_counts AS (
                SELECT public.b26_bucket(a.service_date,b.bucket) AS day,
                    count(*) AS gross,
                    count(*) FILTER (WHERE a.status='Booked') AS booked,
                    count(*) FILTER (WHERE a.status='Waiting') AS waiting,
                    count(*) FILTER (WHERE a.status='In Examination') AS examination,
                    count(*) FILTER (WHERE a.status='Completed') AS completed,
                    count(*) FILTER (WHERE a.status='Cancelled') AS cancelled,
                    count(*) FILTER (WHERE a.status='No-show') AS no_show
                FROM bounds b JOIN public.appointments a ON a.organization_id=b.organization_id
                    AND a.service_date>=b.date_start AND a.service_date<b.date_end
                WHERE b.purpose='DASHBOARD_READ' OR b.metric IN (
                    'TODAY_BOOKINGS_TOTAL','TODAY_BOOKED_CURRENT','TODAY_WAITING','TODAY_IN_EXAMINATION',
                    'TODAY_COMPLETED','TODAY_CANCELLED_SERVICE','TODAY_NO_SHOW')
                GROUP BY 1
            ), completed_services AS (
                SELECT public.b26_bucket(a.service_date,b.bucket) AS day,
                    sum(p.net_egp) AS net, count(DISTINCT a.patient_id) AS unique_patients
                FROM bounds b JOIN public.appointments a ON a.organization_id=b.organization_id
                    AND a.service_date>=b.date_start AND a.service_date<b.date_end
                JOIN public.appointment_price_snapshots p ON p.organization_id=a.organization_id
                    AND p.appointment_id=a.id AND p.service_type=a.service_type
                WHERE a.status='Completed' AND a.service_type IN ('NEW_EXAMINATION','FOLLOW_UP')
                    AND (b.purpose='DASHBOARD_READ' OR b.metric IN (
                        'COMPLETED_EXAMINATION_VALUE_EGP','UNIQUE_PATIENTS_SERVED'))
                GROUP BY 1
            ), historical AS (
                SELECT public.b26_bucket(n.service_date,b.bucket) AS day,
                    count(DISTINCT n.appointment_id) AS assigned
                FROM bounds b JOIN public.appointment_number_assignments n
                    ON n.organization_id=b.organization_id
                    AND n.service_date>=b.date_start AND n.service_date<b.date_end
                WHERE b.purpose='DASHBOARD_READ' OR b.metric='GROSS_SCHEDULED_APPOINTMENTS'
                GROUP BY 1
            ), cancellations AS (
                SELECT public.b26_bucket((au.occurred_at AT TIME ZONE 'Africa/Cairo')::date,b.bucket) AS day,
                    count(DISTINCT h.id) AS events
                FROM bounds b JOIN public.appointment_history h ON h.organization_id=b.organization_id
                    AND h.occurred_at>=b.event_start AND h.occurred_at<b.event_end
                JOIN public.sensitive_audit au ON au.organization_id=h.organization_id
                    AND au.correlation_id=h.id::text AND au.occurred_at=h.occurred_at
                WHERE h.new_status='Cancelled'
                    AND au.action IN ('APPOINTMENT_CANCELLED','VISIT_EXAMINATION_CANCELLED')
                    AND (au.occurred_at AT TIME ZONE 'Africa/Cairo')::date>=b.date_start
                    AND (au.occurred_at AT TIME ZONE 'Africa/Cairo')::date<b.date_end
                    AND (b.purpose='DASHBOARD_READ' OR b.metric='CANCELLATION_EVENTS')
                GROUP BY 1
            ), admissions AS (
                SELECT public.b26_bucket((v.admitted_at AT TIME ZONE 'Africa/Cairo')::date,b.bucket) AS day,
                    count(DISTINCT v.id) AS flow
                FROM bounds b JOIN public.visits v ON v.organization_id=b.organization_id
                    AND v.admitted_at>=b.event_start AND v.admitted_at<b.event_end
                WHERE (b.purpose='DASHBOARD_READ' OR b.metric='PATIENT_FLOW')
                    AND (b.purpose='REPORT_THROUGHPUT_READ' OR (
                        (v.admitted_at AT TIME ZONE 'Africa/Cairo')::date>=b.date_start
                        AND (v.admitted_at AT TIME ZONE 'Africa/Cairo')::date<b.date_end))
                GROUP BY 1
            ), metric_values AS (
                SELECT d.day,jsonb_build_object(
                    'TODAY_BOOKINGS_TOTAL',coalesce(c.gross,0),
                    'TODAY_BOOKED_CURRENT',coalesce(c.booked,0),
                    'TODAY_WAITING',coalesce(c.waiting,0),
                    'TODAY_IN_EXAMINATION',coalesce(c.examination,0),
                    'TODAY_COMPLETED',coalesce(c.completed,0),
                    'TODAY_CANCELLED_SERVICE',coalesce(c.cancelled,0),
                    'TODAY_NO_SHOW',coalesce(c.no_show,0),
                    'GROSS_SCHEDULED_APPOINTMENTS',coalesce(h.assigned,0),
                    'CANCELLATION_EVENTS',coalesce(e.events,0),
                    'COMPLETED_EXAMINATION_VALUE_EGP',round(coalesce(s.net,0),2)::text,
                    'PATIENT_FLOW',coalesce(v.flow,0),
                    'UNIQUE_PATIENTS_SERVED',coalesce(s.unique_patients,0)
                ) AS metrics
                FROM buckets d
                LEFT JOIN current_counts c USING(day)
                LEFT JOIN completed_services s USING(day)
                LEFT JOIN historical h USING(day)
                LEFT JOIN cancellations e USING(day)
                LEFT JOIN admissions v USING(day)
            )
            SELECT jsonb_build_object('organization_id',b.organization_id,
                'dictionary_version',1,'as_of',
                to_char(statement_timestamp() AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.US"Z"'))
                || CASE b.purpose
                    WHEN 'METRIC_DICTIONARY_READ' THEN '{}'::jsonb
                    WHEN 'DASHBOARD_READ' THEN b.selectors || jsonb_build_object(
                        'metrics',(SELECT m.metrics FROM metric_values m))
                    ELSE b.selectors || jsonb_build_object('metric',b.metric,
                        'basis',CASE b.metric
                            WHEN 'GROSS_SCHEDULED_APPOINTMENTS' THEN 'CAIRO_HISTORICAL_SERVICE_DATE'
                            WHEN 'CANCELLATION_EVENTS' THEN 'CAIRO_EVENT_DATE'
                            WHEN 'PATIENT_FLOW' THEN 'CAIRO_ADMISSION_EVENT_DATE'
                            ELSE 'CAIRO_SERVICE_DATE' END,
                        'buckets',coalesce((SELECT jsonb_agg(jsonb_build_object(
                            'date',to_char(m.day,'YYYY-MM-DD'),'value',m.metrics->b.metric)
                            ORDER BY m.day) FROM metric_values m),'[]'::jsonb)) END
            FROM bounds b;
        $$;
        REVOKE ALL ON FUNCTION public.b26_bucket(date,text),public.f01_b26_report() FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.f01_b26_report() TO carepulse_api;
    """)


def upgrade() -> None:
    _identity()
    _projection()


def downgrade() -> None:
    raise RuntimeError("B-26 metric reports are forward-only")
