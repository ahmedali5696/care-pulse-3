-- Disposable Foundation CI only. Never use for a production database.
\set ON_ERROR_STOP on
\getenv key_id CP_DB_IDENTITY_KEY_ID
\getenv key_hex CP_F01_SYNTHETIC_KEY
\getenv freshness CP_F01_FRESHNESS
\getenv skew CP_F01_SKEW
\getenv idle CP_F01_IDLE
\getenv report_days CP_REPORT_TRENDS_MAX_DAYS
\getenv report_seconds CP_REPORT_THROUGHPUT_MAX_SECONDS
BEGIN;
SET LOCAL ROLE carepulse_identity_owner;
INSERT INTO f01_private.policy (signed_request_freshness_seconds,
    signed_request_max_skew_seconds, session_idle_minutes)
VALUES (:'freshness'::integer, :'skew'::integer, :'idle'::integer);
-- Preserve predecessor-only exercises; these columns belong to 0083.
SELECT EXISTS (SELECT 1 FROM information_schema.columns
    WHERE table_schema='f01_private' AND table_name='policy'
      AND column_name='report_trends_max_days') AS report_policy_available \gset
\if :report_policy_available
UPDATE f01_private.policy SET report_trends_max_days=:'report_days'::integer,
    report_throughput_max_seconds=:'report_seconds'::integer WHERE singleton;
\endif
INSERT INTO f01_private.keys (key_id, secret, status)
VALUES (:'key_id', decode(:'key_hex','hex'), 'ACTIVE');
COMMIT;
ALTER ROLE carepulse_runtime NOLOGIN;
