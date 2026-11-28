"""D-10 tenant-qualified attachment, export and private-file metadata."""

from alembic import op

revision = "0073_d10_files"
down_revision = "0072_b20_worker"
branch_labels = None
depends_on = None


def _prerequisite_keys() -> None:
    op.execute("""
        ALTER TABLE public.visits ADD CONSTRAINT visits_patient_identity_unique
            UNIQUE (organization_id, patient_id, id);
        ALTER TABLE public.idempotency_receipts ADD CONSTRAINT receipts_tenant_identity_unique
            UNIQUE (organization_id, id);
    """)


def _attachments() -> None:
    op.execute("""
        CREATE TABLE public.attachments (
            id uuid DEFAULT gen_random_uuid() NOT NULL,
            organization_id uuid NOT NULL,
            patient_id uuid NOT NULL,
            visit_id uuid,
            attachment_class text NOT NULL,
            uploader_id uuid NOT NULL,
            uploader_role text NOT NULL,
            created_at timestamptz DEFAULT clock_timestamp() NOT NULL,
            original_filename text NOT NULL,
            declared_mime text NOT NULL,
            detected_mime text,
            extension text NOT NULL,
            byte_length bigint,
            source_digest text,
            state text DEFAULT 'INITIATED' NOT NULL,
            revision bigint DEFAULT 0 NOT NULL,
            generation bigint DEFAULT 1 NOT NULL,
            total_length bigint,
            whole_digest text,
            committed_offset bigint DEFAULT 0 NOT NULL,
            assembly_length bigint,
            assembly_digest text,
            scan_outcome text,
            scan_engine text,
            scan_engine_version text,
            scan_source_digest text,
            private_object_id uuid,
            object_state text GENERATED ALWAYS AS ('COMMITTED'::text) STORED NOT NULL,
            finalized_at timestamptz,
            failure_category text,
            PRIMARY KEY (id),
            UNIQUE (organization_id, id),
            UNIQUE (organization_id, patient_id, id),
            UNIQUE (organization_id, patient_id, id, private_object_id),
            FOREIGN KEY (organization_id, patient_id) REFERENCES public.patients (organization_id, id),
            FOREIGN KEY (organization_id, uploader_id) REFERENCES public.staff_accounts
            (organization_id, id),
            FOREIGN KEY (organization_id, patient_id, visit_id) REFERENCES public.visits
            (organization_id, patient_id, id),
            CONSTRAINT attachment_class_visit CHECK (attachment_class IN ('preliminary-report',
            'preliminary-test-image', 'clinical-report', 'handwritten-prescription') AND (visit_id IS
            NOT NULL OR attachment_class IN ('preliminary-report', 'preliminary-test-image'))),
            CONSTRAINT attachment_attribution CHECK (uploader_role IN ('DOCTOR_OWNER', 'RECEPTIONIST')
            AND isfinite(created_at) AND btrim(original_filename) <> '' AND btrim(declared_mime) <> ''
            AND btrim(extension) <> ''),
            CONSTRAINT attachment_state CHECK (state IN
            ('INITIATED','UPLOADING','STAGED','SCANNING','CLEAN','REJECTED','QUARANTINED','FAILED','CLEANUP_CLAIMED','DISPOSED')
            AND revision >= 0 AND generation > 0),
            CONSTRAINT attachment_upload_identity CHECK (((total_length IS NULL AND whole_digest IS
            NULL AND committed_offset = 0) OR (total_length > 0 AND whole_digest ~ '^[0-9a-f]{64}$'
            AND committed_offset BETWEEN 0 AND total_length)) IS TRUE),
            CONSTRAINT attachment_assembly CHECK (((assembly_length IS NULL AND assembly_digest IS
            NULL) OR (assembly_length = total_length AND assembly_digest = whole_digest AND
            committed_offset = total_length)) IS TRUE AND (state NOT IN ('STAGED','SCANNING','CLEAN')
            OR (assembly_length IS NOT NULL AND byte_length = assembly_length AND source_digest =
            assembly_digest) IS TRUE)),
            CONSTRAINT attachment_source CHECK (((byte_length IS NULL AND source_digest IS NULL) OR
            (byte_length > 0 AND source_digest ~ '^[0-9a-f]{64}$')) IS TRUE),
            CONSTRAINT attachment_clean CHECK (((state = 'CLEAN' AND private_object_id IS NOT NULL AND
            finalized_at IS NOT NULL AND isfinite(finalized_at) AND finalized_at >= created_at AND
            detected_mime IS NOT NULL AND btrim(detected_mime) <> '' AND scan_outcome = 'CLEAN' AND
            scan_engine IS NOT NULL AND btrim(scan_engine) <> '' AND scan_engine_version IS NOT NULL
            AND btrim(scan_engine_version) <> '' AND scan_source_digest = source_digest AND
            failure_category IS NULL) OR (state <> 'CLEAN' AND private_object_id IS NULL AND
            finalized_at IS NULL)) IS TRUE),
            CONSTRAINT attachment_failure CHECK (failure_category IS NULL OR failure_category ~
            '^[A-Z][A-Z0-9_]{0,63}$'),
            CONSTRAINT attachment_scan CHECK (scan_outcome IS NULL OR scan_outcome IN
            ('CLEAN','REJECTED','ERROR'))
        );
        CREATE INDEX attachments_lookup_1 ON public.attachments (organization_id, patient_id, created_at);
        CREATE INDEX attachments_lookup_2 ON public.attachments (organization_id, patient_id, visit_id);
        CREATE INDEX attachments_lookup_3 ON public.attachments (organization_id, state, generation);
    """)


def _patient_exports() -> None:
    op.execute("""
        CREATE TABLE public.patient_exports (
            id uuid DEFAULT gen_random_uuid() NOT NULL,
            organization_id uuid NOT NULL,
            patient_id uuid NOT NULL,
            creator_id uuid NOT NULL,
            creator_role text NOT NULL,
            format text NOT NULL,
            as_of timestamptz,
            schema_version text NOT NULL,
            purpose text NOT NULL,
            recipient_reference text NOT NULL,
            verification_method text NOT NULL,
            verification_outcome text NOT NULL,
            verifier_id uuid NOT NULL,
            verified_at timestamptz NOT NULL,
            created_at timestamptz DEFAULT clock_timestamp() NOT NULL,
            operation text NOT NULL,
            idempotency_key text NOT NULL,
            request_digest text NOT NULL,
            state text DEFAULT 'PREPARING' NOT NULL,
            revision bigint DEFAULT 0 NOT NULL,
            generation bigint DEFAULT 1 NOT NULL,
            claimant_id uuid,
            lease_expires_at timestamptz,
            snapshot_digest text,
            success_audit_id uuid,
            receipt_id uuid,
            PRIMARY KEY (id),
            UNIQUE (organization_id, id),
            UNIQUE (organization_id, patient_id, id),
            UNIQUE (organization_id, patient_id, id, recipient_reference),
            UNIQUE (organization_id, creator_id, operation, idempotency_key),
            UNIQUE (organization_id, success_audit_id),
            UNIQUE (organization_id, receipt_id),
            FOREIGN KEY (organization_id, patient_id) REFERENCES public.patients (organization_id, id),
            FOREIGN KEY (organization_id, creator_id) REFERENCES public.staff_accounts
            (organization_id, id),
            FOREIGN KEY (organization_id, verifier_id) REFERENCES public.staff_accounts
            (organization_id, id),
            FOREIGN KEY (organization_id, success_audit_id) REFERENCES public.sensitive_audit
            (organization_id, id),
            FOREIGN KEY (organization_id, receipt_id) REFERENCES public.idempotency_receipts
            (organization_id, id),
            CONSTRAINT export_identity CHECK (creator_role IN ('DOCTOR_OWNER', 'RECEPTIONIST') AND
            format IN ('pdf','csv') AND btrim(schema_version) <> '' AND btrim(purpose) <> '' AND
            btrim(recipient_reference) <> '' AND btrim(verification_method) <> '' AND btrim(operation)
            <> '' AND btrim(idempotency_key) <> '' AND verification_outcome = 'VERIFIED' AND
            verifier_id = creator_id AND request_digest ~ '^[0-9a-f]{64}$' AND isfinite(created_at)
            AND isfinite(verified_at) AND verified_at <= created_at),
            CONSTRAINT export_state CHECK (state IN ('PREPARING','READY','FAILED') AND revision >= 0
            AND generation > 0),
            CONSTRAINT export_claim CHECK (((claimant_id IS NULL AND lease_expires_at IS NULL) OR
            (claimant_id IS NOT NULL AND lease_expires_at IS NOT NULL AND
            isfinite(lease_expires_at)))),
            CONSTRAINT export_snapshot CHECK (((as_of IS NULL AND snapshot_digest IS NULL) OR (as_of
            IS NOT NULL AND isfinite(as_of) AND as_of >= created_at AND snapshot_digest ~
            '^[0-9a-f]{64}$')) IS TRUE),
            CONSTRAINT export_ready CHECK (((state = 'READY' AND as_of IS NOT NULL AND snapshot_digest
            IS NOT NULL AND success_audit_id IS NOT NULL AND receipt_id IS NOT NULL AND claimant_id IS
            NULL AND lease_expires_at IS NULL) OR (state <> 'READY' AND success_audit_id IS NULL AND
            receipt_id IS NULL)) IS TRUE)
        );
        CREATE INDEX patient_exports_lookup_1 ON public.patient_exports (organization_id, patient_id, created_at);
        CREATE INDEX patient_exports_lookup_2 ON public.patient_exports (organization_id, state, generation);
    """)


def _private_objects() -> None:
    op.execute("""
        CREATE TABLE public.private_objects (
            id uuid DEFAULT gen_random_uuid() NOT NULL,
            organization_id uuid NOT NULL,
            patient_id uuid NOT NULL,
            owner_kind text NOT NULL,
            attachment_id uuid,
            export_id uuid,
            owner_id uuid GENERATED ALWAYS AS (coalesce(attachment_id, export_id)) STORED NOT NULL,
            artifact_kind text NOT NULL,
            generation bigint DEFAULT 1 NOT NULL,
            relative_locator text DEFAULT gen_random_uuid()::text NOT NULL,
            ciphertext_digest text NOT NULL,
            ciphertext_length bigint NOT NULL,
            algorithm text DEFAULT 'AES-256-GCM' NOT NULL,
            format_version bigint NOT NULL,
            key_version text NOT NULL,
            nonce bytea NOT NULL,
            authentication_tag bytea NOT NULL,
            source_digest text NOT NULL,
            claimant_id uuid,
            lease_expires_at timestamptz,
            created_at timestamptz DEFAULT clock_timestamp() NOT NULL,
            state text DEFAULT 'CANDIDATE' NOT NULL,
            PRIMARY KEY (id),
            UNIQUE (organization_id, id),
            UNIQUE (relative_locator),
            UNIQUE (key_version, nonce),
            UNIQUE (organization_id, patient_id, owner_kind, owner_id, generation, id),
            UNIQUE (organization_id, patient_id, attachment_id, generation, id, state, source_digest,
            ciphertext_length),
            UNIQUE (organization_id, patient_id, export_id, generation, artifact_kind, id, state,
            source_digest, ciphertext_length),
            FOREIGN KEY (organization_id, patient_id) REFERENCES public.patients (organization_id, id),
            CONSTRAINT object_owner CHECK (((owner_kind = 'ATTACHMENT' AND attachment_id IS NOT NULL
            AND export_id IS NULL) OR (owner_kind = 'EXPORT' AND export_id IS NOT NULL AND
            attachment_id IS NULL)) IS TRUE),
            FOREIGN KEY (organization_id, patient_id, attachment_id) REFERENCES public.attachments
            (organization_id, patient_id, id),
            FOREIGN KEY (organization_id, patient_id, export_id) REFERENCES public.patient_exports
            (organization_id, patient_id, id),
            CONSTRAINT object_artifact CHECK ((owner_kind = 'ATTACHMENT' AND artifact_kind =
            'ORIGINAL') OR (owner_kind = 'EXPORT' AND artifact_kind IN ('RECORD','MANIFEST'))),
            CONSTRAINT object_identity CHECK (generation > 0 AND relative_locator ~
            '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$' AND ciphertext_digest ~
            '^[0-9a-f]{64}$' AND ciphertext_length > 0 AND algorithm = 'AES-256-GCM' AND
            format_version > 0 AND btrim(key_version) <> '' AND octet_length(nonce) = 12 AND
            octet_length(authentication_tag) = 16 AND source_digest ~ '^[0-9a-f]{64}$' AND
            isfinite(created_at)),
            CONSTRAINT object_state CHECK (state IN
            ('CANDIDATE','COMMITTED','CLEANUP_CLAIMED','DISPOSED') AND (state NOT IN
            ('COMMITTED','DISPOSED') OR claimant_id IS NULL) AND (state <> 'CLEANUP_CLAIMED' OR
            claimant_id IS NOT NULL)),
            CONSTRAINT object_claim CHECK (((claimant_id IS NULL AND lease_expires_at IS NULL) OR
            (claimant_id IS NOT NULL AND lease_expires_at IS NOT NULL AND
            isfinite(lease_expires_at))))
        );
        CREATE INDEX private_objects_lookup_1 ON public.private_objects (organization_id, patient_id, owner_kind, owner_id, generation);
        CREATE INDEX private_objects_lookup_2 ON public.private_objects (organization_id, state, lease_expires_at);
    """)


def _export_artifacts() -> None:
    op.execute("""
        CREATE TABLE public.export_artifacts (
            id uuid DEFAULT gen_random_uuid() NOT NULL,
            organization_id uuid NOT NULL,
            patient_id uuid NOT NULL,
            export_id uuid NOT NULL,
            generation bigint DEFAULT 1 NOT NULL,
            kind text NOT NULL,
            private_object_id uuid NOT NULL,
            object_state text GENERATED ALWAYS AS ('COMMITTED'::text) STORED NOT NULL,
            content_type text NOT NULL,
            content_digest text NOT NULL,
            byte_length bigint NOT NULL,
            PRIMARY KEY (id),
            UNIQUE (organization_id, id),
            UNIQUE (organization_id, export_id, kind),
            UNIQUE (organization_id, patient_id, export_id, id, kind, private_object_id),
            UNIQUE (private_object_id),
            FOREIGN KEY (organization_id, patient_id) REFERENCES public.patients (organization_id, id),
            FOREIGN KEY (organization_id, patient_id, export_id) REFERENCES public.patient_exports
            (organization_id, patient_id, id),
            FOREIGN KEY (organization_id, patient_id, export_id, generation, kind, private_object_id,
            object_state, content_digest, byte_length) REFERENCES public.private_objects
            (organization_id, patient_id, export_id, generation, artifact_kind, id, state,
            source_digest, ciphertext_length),
            CONSTRAINT export_artifact_identity CHECK (kind IN ('RECORD','MANIFEST') AND generation >
            0 AND btrim(content_type) <> '' AND content_digest ~ '^[0-9a-f]{64}$' AND byte_length > 0)
        );
        CREATE INDEX export_artifacts_lookup_1 ON public.export_artifacts (organization_id, patient_id, export_id);
    """)


def _download_grants() -> None:
    op.execute("""
        CREATE TABLE public.download_grants (
            id uuid DEFAULT gen_random_uuid() NOT NULL,
            organization_id uuid NOT NULL,
            patient_id uuid NOT NULL,
            bearer_digest text NOT NULL,
            actor_id uuid NOT NULL,
            session_id text NOT NULL,
            security_revision bigint NOT NULL,
            resource_kind text NOT NULL,
            attachment_id uuid,
            export_id uuid,
            resource_id uuid GENERATED ALWAYS AS (coalesce(attachment_id, export_id)) STORED NOT NULL,
            artifact_id uuid,
            artifact_kind text,
            private_object_id uuid NOT NULL,
            issued_at timestamptz NOT NULL,
            expires_at timestamptz NOT NULL,
            consumed_at timestamptz,
            state text DEFAULT 'ISSUED' NOT NULL,
            redemption_audit_id uuid,
            handoff_recipient_reference text,
            handoff_method text,
            handoff_outcome text,
            handoff_verifier_id uuid,
            handoff_verified_at timestamptz,
            PRIMARY KEY (id),
            UNIQUE (organization_id, id),
            UNIQUE (bearer_digest),
            UNIQUE (organization_id, patient_id, resource_kind, resource_id, id, private_object_id),
            UNIQUE (organization_id, redemption_audit_id),
            FOREIGN KEY (organization_id, patient_id) REFERENCES public.patients (organization_id, id),
            FOREIGN KEY (organization_id, actor_id) REFERENCES public.staff_accounts (organization_id,
            id),
            FOREIGN KEY (organization_id, handoff_verifier_id) REFERENCES public.staff_accounts
            (organization_id, id),
            FOREIGN KEY (organization_id, redemption_audit_id) REFERENCES public.sensitive_audit
            (organization_id, id),
            FOREIGN KEY (organization_id, patient_id, attachment_id, private_object_id) REFERENCES
            public.attachments (organization_id, patient_id, id, private_object_id),
            FOREIGN KEY (organization_id, patient_id, export_id, artifact_id, artifact_kind,
            private_object_id) REFERENCES public.export_artifacts (organization_id, patient_id,
            export_id, id, kind, private_object_id),
            FOREIGN KEY (organization_id, patient_id, export_id, handoff_recipient_reference)
            REFERENCES public.patient_exports (organization_id, patient_id, id, recipient_reference),
            CONSTRAINT grant_target CHECK (((resource_kind = 'ATTACHMENT' AND attachment_id IS NOT
            NULL AND export_id IS NULL AND artifact_id IS NULL AND artifact_kind IS NULL AND
            handoff_recipient_reference IS NULL AND handoff_method IS NULL AND handoff_outcome IS NULL
            AND handoff_verifier_id IS NULL AND handoff_verified_at IS NULL) OR (resource_kind =
            'EXPORT' AND attachment_id IS NULL AND export_id IS NOT NULL AND artifact_id IS NOT NULL
            AND artifact_kind IN ('RECORD','MANIFEST') AND handoff_recipient_reference IS NOT NULL AND
            btrim(handoff_recipient_reference) <> '' AND handoff_method IS NOT NULL AND
            btrim(handoff_method) <> '' AND handoff_outcome = 'VERIFIED' AND handoff_verifier_id =
            actor_id AND handoff_verified_at IS NOT NULL AND isfinite(handoff_verified_at) AND
            handoff_verified_at <= issued_at)) IS TRUE),
            CONSTRAINT grant_identity CHECK (bearer_digest ~ '^[0-9a-f]{64}$' AND btrim(session_id) <>
            '' AND security_revision >= 0 AND isfinite(issued_at) AND isfinite(expires_at) AND
            issued_at < expires_at),
            CONSTRAINT grant_consumption CHECK (((state = 'CONSUMED' AND consumed_at IS NOT NULL AND
            isfinite(consumed_at) AND consumed_at >= issued_at AND consumed_at < expires_at AND
            redemption_audit_id IS NOT NULL) OR (state IN ('ISSUED','EXPIRED','REVOKED') AND
            consumed_at IS NULL AND redemption_audit_id IS NULL)) IS TRUE)
        );
        CREATE INDEX download_grants_lookup_1 ON public.download_grants (organization_id, actor_id, state, expires_at);
        CREATE INDEX download_grants_lookup_2 ON public.download_grants (organization_id, patient_id, resource_kind, resource_id);
    """)


def _staging_attempts() -> None:
    op.execute("""
        CREATE TABLE public.staging_attempts (
            attempt_id uuid DEFAULT gen_random_uuid() NOT NULL,
            organization_id uuid NOT NULL,
            patient_id uuid NOT NULL,
            owner_kind text NOT NULL,
            attachment_id uuid,
            export_id uuid,
            owner_id uuid GENERATED ALWAYS AS (coalesce(attachment_id, export_id)) STORED NOT NULL,
            operation text NOT NULL,
            idempotency_key text NOT NULL,
            request_digest text NOT NULL,
            phase text NOT NULL,
            actor_id uuid NOT NULL,
            session_id text NOT NULL,
            security_revision bigint NOT NULL,
            expected_revision bigint NOT NULL,
            generation bigint DEFAULT 1 NOT NULL,
            claimant_id uuid,
            lease_expires_at timestamptz,
            created_at timestamptz DEFAULT clock_timestamp() NOT NULL,
            relative_locator text DEFAULT gen_random_uuid()::text NOT NULL,
            snapshot_digest text,
            input_digest text NOT NULL,
            candidate_digest text,
            candidate_object_id uuid,
            manifest_object_id uuid,
            grant_id uuid,
            grant_object_id uuid,
            chunk_offset bigint,
            chunk_length bigint,
            chunk_digest text,
            total_length bigint,
            whole_digest text,
            committed_offset bigint,
            committed_revision bigint,
            assembly_length bigint,
            assembly_digest text,
            assembly_outcome text,
            state text DEFAULT 'RESERVED' NOT NULL,
            PRIMARY KEY (attempt_id),
            UNIQUE (organization_id, attempt_id),
            UNIQUE (relative_locator),
            UNIQUE (organization_id, patient_id, attachment_id, generation, phase, attempt_id,
            chunk_offset, chunk_length, chunk_digest, total_length, whole_digest),
            FOREIGN KEY (organization_id, patient_id) REFERENCES public.patients (organization_id, id),
            FOREIGN KEY (organization_id, actor_id) REFERENCES public.staff_accounts (organization_id,
            id),
            CONSTRAINT attempt_owner CHECK (((owner_kind = 'ATTACHMENT' AND attachment_id IS NOT NULL
            AND export_id IS NULL) OR (owner_kind = 'EXPORT' AND export_id IS NOT NULL AND
            attachment_id IS NULL)) IS TRUE),
            FOREIGN KEY (organization_id, patient_id, attachment_id) REFERENCES public.attachments
            (organization_id, patient_id, id),
            FOREIGN KEY (organization_id, patient_id, export_id) REFERENCES public.patient_exports
            (organization_id, patient_id, id),
            FOREIGN KEY (organization_id, patient_id, owner_kind, owner_id, generation,
            candidate_object_id) REFERENCES public.private_objects (organization_id, patient_id,
            owner_kind, owner_id, generation, id),
            FOREIGN KEY (organization_id, patient_id, owner_kind, owner_id, generation,
            manifest_object_id) REFERENCES public.private_objects (organization_id, patient_id,
            owner_kind, owner_id, generation, id),
            FOREIGN KEY (organization_id, patient_id, owner_kind, owner_id, grant_id, grant_object_id)
            REFERENCES public.download_grants (organization_id, patient_id, resource_kind,
            resource_id, id, private_object_id),
            CONSTRAINT attempt_identity CHECK (btrim(operation) <> '' AND btrim(idempotency_key) <> ''
            AND btrim(session_id) <> '' AND request_digest ~ '^[0-9a-f]{64}$' AND input_digest ~
            '^[0-9a-f]{64}$' AND security_revision >= 0 AND expected_revision >= 0 AND generation > 0
            AND isfinite(created_at) AND relative_locator ~
            '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$' AND (snapshot_digest IS
            NULL OR snapshot_digest ~ '^[0-9a-f]{64}$') AND (candidate_digest IS NULL OR
            candidate_digest ~ '^[0-9a-f]{64}$')),
            CONSTRAINT attempt_phase CHECK (((owner_kind = 'ATTACHMENT' AND phase =
            'ATTACHMENT_UPLOAD' AND operation = 'attachments.upload') OR (owner_kind = 'ATTACHMENT'
            AND phase = 'ATTACHMENT_FINALIZE_PREPARE' AND operation = 'attachments.finalize') OR
            (owner_kind = 'EXPORT' AND phase = 'EXPORT_EXTRACT' AND operation = 'exports.create') OR
            (owner_kind = 'ATTACHMENT' AND phase = 'ATTACHMENT_DOWNLOAD_PREFLIGHT' AND operation =
            'attachments.download') OR (owner_kind = 'EXPORT' AND phase = 'EXPORT_DOWNLOAD_PREFLIGHT'
            AND operation = 'exports.download'))),
            CONSTRAINT attempt_grant CHECK (((phase IN
            ('ATTACHMENT_DOWNLOAD_PREFLIGHT','EXPORT_DOWNLOAD_PREFLIGHT') AND grant_id IS NOT NULL AND
            grant_object_id IS NOT NULL) OR (phase NOT IN
            ('ATTACHMENT_DOWNLOAD_PREFLIGHT','EXPORT_DOWNLOAD_PREFLIGHT') AND grant_id IS NULL AND
            grant_object_id IS NULL)) IS TRUE),
            CONSTRAINT attempt_chunk CHECK (((phase = 'ATTACHMENT_UPLOAD' AND chunk_offset >= 0 AND
            chunk_length BETWEEN 1 AND 1048576 AND total_length > 0 AND chunk_length <= total_length
            AND chunk_offset <= total_length - chunk_length AND chunk_digest ~ '^[0-9a-f]{64}$' AND
            whole_digest ~ '^[0-9a-f]{64}$') OR (phase <> 'ATTACHMENT_UPLOAD' AND chunk_offset IS NULL
            AND chunk_length IS NULL AND chunk_digest IS NULL AND total_length IS NULL AND
            whole_digest IS NULL AND committed_offset IS NULL AND committed_revision IS NULL AND
            assembly_length IS NULL AND assembly_digest IS NULL AND assembly_outcome IS NULL)) IS
            TRUE),
            CONSTRAINT attempt_assembly CHECK (((assembly_length IS NULL AND assembly_digest IS NULL
            AND assembly_outcome IS NULL) OR (phase = 'ATTACHMENT_UPLOAD' AND assembly_length =
            total_length AND assembly_digest = whole_digest AND assembly_outcome = 'VERIFIED' AND
            chunk_offset = total_length - chunk_length)) IS TRUE),
            CONSTRAINT attempt_progress CHECK (((committed_offset IS NULL AND committed_revision IS
            NULL AND (phase <> 'ATTACHMENT_UPLOAD' OR state <> 'COMMITTED')) OR (phase =
            'ATTACHMENT_UPLOAD' AND state = 'COMMITTED' AND committed_offset = chunk_offset +
            chunk_length AND committed_revision > expected_revision)) IS TRUE),
            CONSTRAINT attempt_state CHECK (state IN
            ('RESERVED','STAGED','COMMITTED','FAILED','CLEANUP_CLAIMED','DISPOSED') AND (state NOT IN
            ('COMMITTED','DISPOSED') OR claimant_id IS NULL) AND (state NOT IN
            ('RESERVED','STAGED','CLEANUP_CLAIMED') OR claimant_id IS NOT NULL) AND (state NOT IN
            ('STAGED','COMMITTED') OR candidate_digest IS NOT NULL)),
            CONSTRAINT attempt_claim CHECK (((claimant_id IS NULL AND lease_expires_at IS NULL) OR
            (claimant_id IS NOT NULL AND lease_expires_at IS NOT NULL AND
            isfinite(lease_expires_at)))),
            CONSTRAINT attempt_candidates CHECK ((candidate_object_id IS NULL OR phase IN
            ('ATTACHMENT_FINALIZE_PREPARE','EXPORT_EXTRACT')) AND (manifest_object_id IS NULL OR
            (phase = 'EXPORT_EXTRACT' AND candidate_object_id IS NOT NULL AND manifest_object_id <>
            candidate_object_id)))
        );
        CREATE INDEX staging_attempts_lookup_1 ON public.staging_attempts (organization_id, patient_id, owner_kind, owner_id, generation, phase);
        CREATE INDEX staging_attempts_lookup_2 ON public.staging_attempts (organization_id, state, lease_expires_at);
        CREATE UNIQUE INDEX d10_committed_grant_attempt_unique
            ON public.staging_attempts (organization_id, grant_id)
            WHERE state = 'COMMITTED' AND grant_id IS NOT NULL;
        CREATE UNIQUE INDEX d10_committed_publication_attempt_unique
            ON public.staging_attempts (organization_id, owner_kind, owner_id, generation, phase)
            WHERE state = 'COMMITTED' AND phase IN ('ATTACHMENT_FINALIZE_PREPARE','EXPORT_EXTRACT');
    """)


def _upload_chunks() -> None:
    op.execute("""
        CREATE TABLE public.upload_chunks (
            organization_id uuid NOT NULL,
            patient_id uuid NOT NULL,
            attachment_id uuid NOT NULL,
            generation bigint DEFAULT 1 NOT NULL,
            phase text GENERATED ALWAYS AS ('ATTACHMENT_UPLOAD'::text) STORED NOT NULL,
            chunk_offset bigint NOT NULL,
            chunk_length bigint NOT NULL,
            chunk_digest text NOT NULL,
            total_length bigint NOT NULL,
            whole_digest text NOT NULL,
            attempt_id uuid NOT NULL,
            committed_offset bigint NOT NULL,
            committed_revision bigint NOT NULL,
            PRIMARY KEY (organization_id, attachment_id, generation, chunk_offset),
            UNIQUE (organization_id, attempt_id),
            FOREIGN KEY (organization_id, patient_id) REFERENCES public.patients (organization_id, id),
            FOREIGN KEY (organization_id, patient_id, attachment_id) REFERENCES public.attachments
            (organization_id, patient_id, id),
            FOREIGN KEY (organization_id, patient_id, attachment_id, generation, phase, attempt_id,
            chunk_offset, chunk_length, chunk_digest, total_length, whole_digest) REFERENCES
            public.staging_attempts (organization_id, patient_id, attachment_id, generation, phase,
            attempt_id, chunk_offset, chunk_length, chunk_digest, total_length, whole_digest),
            CONSTRAINT chunk_identity CHECK (generation > 0 AND chunk_offset >= 0 AND chunk_length
            BETWEEN 1 AND 1048576 AND total_length >= chunk_length AND chunk_offset <= total_length -
            chunk_length AND chunk_digest ~ '^[0-9a-f]{64}$' AND whole_digest ~ '^[0-9a-f]{64}$' AND
            committed_offset = chunk_offset + chunk_length AND committed_revision > 0)
        );

    """)


def _committed_attachment_reference() -> None:
    op.execute("""
        ALTER TABLE public.attachments ADD CONSTRAINT attachment_committed_object_fk
            FOREIGN KEY (organization_id, patient_id, id, generation, private_object_id, object_state, source_digest, byte_length) REFERENCES public.private_objects (organization_id, patient_id, attachment_id, generation, id, state, source_digest, ciphertext_length);
    """)


def _attachment_guard() -> None:
    op.execute("""
        CREATE FUNCTION public.d10_guard_attachment() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'Attachment history is immutable' USING ERRCODE = '23514';
            END IF;
            IF TG_OP = 'INSERT' THEN
                IF NEW.state <> 'INITIATED' OR NEW.revision <> 0 OR NEW.generation <> 1
                   OR NEW.committed_offset <> 0 OR NEW.total_length IS NOT NULL
                   OR NEW.byte_length IS NOT NULL OR NEW.scan_outcome IS NOT NULL
                   OR NEW.failure_category IS NOT NULL OR NEW.detected_mime IS NOT NULL
                   OR NOT EXISTS (
                       SELECT 1 FROM public.staff_accounts s
                       WHERE (s.organization_id,s.id,s.role) =
                             (NEW.organization_id,NEW.uploader_id,NEW.uploader_role)
                   ) THEN
                    RAISE EXCEPTION 'Invalid attachment reservation' USING ERRCODE = '23514';
                END IF;
                RETURN NEW;
            END IF;
            IF (NEW.id,NEW.organization_id,NEW.patient_id,NEW.visit_id,NEW.attachment_class,
                NEW.uploader_id,NEW.uploader_role,NEW.created_at,NEW.original_filename,
                NEW.declared_mime,NEW.extension) IS DISTINCT FROM
               (OLD.id,OLD.organization_id,OLD.patient_id,OLD.visit_id,OLD.attachment_class,
                OLD.uploader_id,OLD.uploader_role,OLD.created_at,OLD.original_filename,
                OLD.declared_mime,OLD.extension)
               OR NEW.revision <> OLD.revision+1 OR OLD.state = 'CLEAN' THEN
                RAISE EXCEPTION 'Attachment identity or revision is immutable' USING ERRCODE = '23514';
            END IF;
            IF NEW.generation <> OLD.generation THEN
                IF NEW.generation <> OLD.generation+1 OR OLD.state <> 'DISPOSED'
                   OR NEW.state <> 'INITIATED' OR NEW.committed_offset <> 0
                   OR NEW.total_length IS NOT NULL OR NEW.byte_length IS NOT NULL
                   OR NEW.assembly_length IS NOT NULL OR NEW.scan_outcome IS NOT NULL
                   OR NEW.scan_engine IS NOT NULL OR NEW.scan_engine_version IS NOT NULL
                   OR NEW.scan_source_digest IS NOT NULL OR NEW.detected_mime IS NOT NULL
                   OR NEW.failure_category IS NOT NULL THEN
                    RAISE EXCEPTION 'Invalid attachment generation replacement' USING ERRCODE = '23514';
                END IF;
                RETURN NEW;
            END IF;
            IF NOT (
                (OLD.state = 'INITIATED' AND NEW.state IN ('UPLOADING','FAILED','REJECTED','CLEANUP_CLAIMED'))
                OR (OLD.state = 'UPLOADING' AND NEW.state IN ('UPLOADING','STAGED','FAILED','REJECTED','CLEANUP_CLAIMED'))
                OR (OLD.state = 'STAGED' AND NEW.state IN ('SCANNING','FAILED','REJECTED','CLEANUP_CLAIMED'))
                OR (OLD.state = 'SCANNING' AND NEW.state IN ('CLEAN','FAILED','REJECTED','QUARANTINED','CLEANUP_CLAIMED'))
                OR (OLD.state IN ('FAILED','REJECTED','QUARANTINED') AND NEW.state = 'CLEANUP_CLAIMED')
                OR (OLD.state = 'CLEANUP_CLAIMED' AND NEW.state = 'DISPOSED')
            ) THEN
                RAISE EXCEPTION 'Invalid attachment state transition' USING ERRCODE = '23514';
            END IF;
            IF (OLD.total_length IS NOT NULL AND
                (NEW.total_length,NEW.whole_digest) IS DISTINCT FROM (OLD.total_length,OLD.whole_digest))
               OR (OLD.assembly_length IS NOT NULL AND
                (NEW.assembly_length,NEW.assembly_digest,NEW.byte_length,NEW.source_digest)
                IS DISTINCT FROM (OLD.assembly_length,OLD.assembly_digest,OLD.byte_length,OLD.source_digest))
               OR NEW.committed_offset < OLD.committed_offset
               OR (NEW.committed_offset <> OLD.committed_offset AND NOT EXISTS (
                   SELECT 1 FROM public.upload_chunks c
                   WHERE (c.organization_id,c.attachment_id,c.generation,c.chunk_offset,
                          c.committed_offset,c.committed_revision,c.total_length,c.whole_digest) =
                         (NEW.organization_id,NEW.id,NEW.generation,OLD.committed_offset,
                          NEW.committed_offset,NEW.revision,NEW.total_length,NEW.whole_digest)
               )) THEN
                RAISE EXCEPTION 'Invalid upload progress' USING ERRCODE = '23514';
            END IF;
            IF NEW.state = 'DISPOSED' AND EXISTS (
                SELECT 1 FROM public.private_objects o
                WHERE (o.organization_id,o.attachment_id,o.generation) =
                      (NEW.organization_id,NEW.id,NEW.generation) AND o.state <> 'DISPOSED'
            ) OR NEW.state = 'DISPOSED' AND EXISTS (
                SELECT 1 FROM public.staging_attempts s
                WHERE (s.organization_id,s.attachment_id,s.generation) =
                      (NEW.organization_id,NEW.id,NEW.generation)
                  AND s.state NOT IN ('COMMITTED','DISPOSED')
            ) THEN
                RAISE EXCEPTION 'Generation still owns private objects' USING ERRCODE = '23514';
            END IF;
            IF NEW.state = 'CLEANUP_CLAIMED' AND EXISTS (
                SELECT 1 FROM public.staging_attempts s
                WHERE (s.organization_id,s.attachment_id,s.generation) =
                      (NEW.organization_id,NEW.id,NEW.generation)
                  AND s.state IN ('RESERVED','STAGED')
                  AND s.lease_expires_at > clock_timestamp()
            ) THEN
                RAISE EXCEPTION 'Attachment generation is actively owned' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END $$;
        CREATE TRIGGER d10_attachment_guard BEFORE INSERT OR UPDATE OR DELETE
            ON public.attachments FOR EACH ROW EXECUTE FUNCTION public.d10_guard_attachment();
        REVOKE ALL ON FUNCTION public.d10_guard_attachment() FROM PUBLIC;
    """)


def _private_object_guard() -> None:
    op.execute("""
        CREATE FUNCTION public.d10_guard_private_object() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
        DECLARE
            owner_generation bigint;
            owner_state text;
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'Private object identity is retained' USING ERRCODE = '23514';
            END IF;
            IF TG_OP = 'UPDATE' AND (
                (to_jsonb(NEW) - ARRAY['owner_id','state','claimant_id','lease_expires_at'])
                IS DISTINCT FROM
                (to_jsonb(OLD) - ARRAY['owner_id','state','claimant_id','lease_expires_at'])
                OR NOT (
                    (OLD.state = 'CANDIDATE' AND NEW.state IN ('COMMITTED','CLEANUP_CLAIMED'))
                    OR (OLD.state = 'CLEANUP_CLAIMED' AND NEW.state = 'DISPOSED')
                )
            ) THEN
                RAISE EXCEPTION 'Invalid private object transition' USING ERRCODE = '23514';
            END IF;
            IF TG_OP = 'UPDATE' AND NEW.state = 'CLEANUP_CLAIMED'
               AND (OLD.lease_expires_at > clock_timestamp()
                    OR NEW.lease_expires_at <= clock_timestamp()) THEN
                RAISE EXCEPTION 'Private object cleanup lease invalid' USING ERRCODE = '23514';
            END IF;
            IF TG_OP = 'INSERT' OR NEW.state = 'COMMITTED' THEN
                IF NEW.owner_kind = 'ATTACHMENT' THEN
                    SELECT a.generation,a.state INTO owner_generation,owner_state
                    FROM public.attachments a
                    WHERE (a.organization_id,a.patient_id,a.id) =
                          (NEW.organization_id,NEW.patient_id,NEW.attachment_id) FOR SHARE;
                ELSE
                    SELECT e.generation,e.state INTO owner_generation,owner_state
                    FROM public.patient_exports e
                    WHERE (e.organization_id,e.patient_id,e.id) =
                          (NEW.organization_id,NEW.patient_id,NEW.export_id) FOR SHARE;
                END IF;
                IF owner_generation IS DISTINCT FROM NEW.generation
                   OR (NEW.owner_kind = 'ATTACHMENT' AND owner_state <> 'SCANNING')
                   OR (NEW.owner_kind = 'EXPORT' AND owner_state <> 'PREPARING') THEN
                    RAISE EXCEPTION 'Invalid private object owner generation' USING ERRCODE = '23514';
                END IF;
                IF TG_OP = 'INSERT' THEN
                    IF NEW.state <> 'CANDIDATE' OR NEW.claimant_id IS NULL
                       OR NEW.lease_expires_at <= clock_timestamp() THEN
                        RAISE EXCEPTION 'Invalid private candidate reservation' USING ERRCODE = '23514';
                    END IF;
                ELSIF OLD.claimant_id IS NULL OR OLD.lease_expires_at <= clock_timestamp()
                   OR NOT EXISTS (
                       SELECT 1 FROM public.staging_attempts s
                       WHERE (s.organization_id,s.patient_id,s.owner_kind,s.owner_id,s.generation,
                              s.claimant_id,s.lease_expires_at) =
                             (OLD.organization_id,OLD.patient_id,OLD.owner_kind,OLD.owner_id,OLD.generation,
                              OLD.claimant_id,OLD.lease_expires_at)
                         AND s.state = 'STAGED'
                         AND (
                             (OLD.owner_kind = 'ATTACHMENT'
                              AND s.phase = 'ATTACHMENT_FINALIZE_PREPARE' AND s.candidate_object_id = OLD.id)
                             OR (OLD.owner_kind = 'EXPORT' AND s.phase = 'EXPORT_EXTRACT'
                                 AND OLD.id IN (s.candidate_object_id,s.manifest_object_id))
                         )
                   ) THEN
                    RAISE EXCEPTION 'Private candidate lease expired' USING ERRCODE = '23514';
                END IF;
            END IF;
            RETURN NEW;
        END $$;
        CREATE TRIGGER d10_private_object_guard BEFORE INSERT OR UPDATE OR DELETE
            ON public.private_objects FOR EACH ROW EXECUTE FUNCTION public.d10_guard_private_object();
        REVOKE ALL ON FUNCTION public.d10_guard_private_object() FROM PUBLIC;

        CREATE FUNCTION public.d10_assert_committed_object() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF EXISTS (SELECT 1 FROM public.private_objects o
                       WHERE o.id = NEW.id AND o.state = 'COMMITTED'
                         AND NOT (
                             (o.owner_kind = 'ATTACHMENT' AND EXISTS (
                                 SELECT 1 FROM public.attachments a
                                 WHERE (a.organization_id,a.patient_id,a.id,a.generation,a.private_object_id) =
                                       (o.organization_id,o.patient_id,o.attachment_id,o.generation,o.id)
                                   AND a.state = 'CLEAN'
                                   AND EXISTS (
                                       SELECT 1 FROM public.staging_attempts s
                                       WHERE (s.organization_id,s.patient_id,s.attachment_id,s.generation,
                                              s.candidate_object_id,s.actor_id,s.input_digest,s.candidate_digest) =
                                             (a.organization_id,a.patient_id,a.id,a.generation,
                                              o.id,a.uploader_id,a.source_digest,o.ciphertext_digest)
                                         AND s.phase = 'ATTACHMENT_FINALIZE_PREPARE' AND s.state = 'COMMITTED'
                                         AND s.expected_revision = a.revision-1
                                   )
                             )) OR (o.owner_kind = 'EXPORT' AND EXISTS (
                                 SELECT 1 FROM public.export_artifacts a
                                 JOIN public.patient_exports e ON
                                    (e.organization_id,e.patient_id,e.id,e.generation) =
                                    (a.organization_id,a.patient_id,a.export_id,a.generation)
                                 WHERE a.private_object_id = o.id AND e.state = 'READY'
                             ))
                         )) THEN
                RAISE EXCEPTION 'Committed object requires published owner' USING ERRCODE = '23514';
            END IF;
            RETURN NULL;
        END $$;
        CREATE CONSTRAINT TRIGGER d10_committed_object_guard
            AFTER INSERT OR UPDATE ON public.private_objects DEFERRABLE INITIALLY DEFERRED
            FOR EACH ROW EXECUTE FUNCTION public.d10_assert_committed_object();
        REVOKE ALL ON FUNCTION public.d10_assert_committed_object() FROM PUBLIC;
    """)


def _export_guards() -> None:
    op.execute("""
        CREATE FUNCTION public.d10_guard_export() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'Export identity is retained' USING ERRCODE = '23514';
            END IF;
            IF TG_OP = 'INSERT' THEN
                IF NEW.state <> 'PREPARING' OR NEW.revision <> 0 OR NEW.generation <> 1
                   OR NEW.as_of IS NOT NULL OR NEW.operation <> 'exports.create'
                   OR NOT EXISTS (SELECT 1 FROM public.staff_accounts s
                                  WHERE (s.organization_id,s.id,s.role) =
                                        (NEW.organization_id,NEW.creator_id,NEW.creator_role)) THEN
                    RAISE EXCEPTION 'Invalid export reservation' USING ERRCODE = '23514';
                END IF;
                RETURN NEW;
            END IF;
            IF (to_jsonb(NEW) - ARRAY['as_of','snapshot_digest','state','revision','generation',
                    'claimant_id','lease_expires_at','success_audit_id','receipt_id'])
               IS DISTINCT FROM
               (to_jsonb(OLD) - ARRAY['as_of','snapshot_digest','state','revision','generation',
                    'claimant_id','lease_expires_at','success_audit_id','receipt_id'])
               OR NEW.revision <> OLD.revision+1 OR OLD.state = 'READY' THEN
                RAISE EXCEPTION 'Export identity or revision is immutable' USING ERRCODE = '23514';
            END IF;
            IF NEW.generation <> OLD.generation THEN
                IF NEW.generation <> OLD.generation+1 OR OLD.state <> 'FAILED'
                   OR NEW.state <> 'PREPARING' OR NEW.as_of IS NOT NULL
                   OR EXISTS (SELECT 1 FROM public.private_objects o
                              WHERE (o.organization_id,o.export_id,o.generation) =
                                    (OLD.organization_id,OLD.id,OLD.generation)
                                AND o.state <> 'DISPOSED')
                   OR EXISTS (SELECT 1 FROM public.staging_attempts s
                              WHERE (s.organization_id,s.export_id,s.generation) =
                                    (OLD.organization_id,OLD.id,OLD.generation)
                                AND s.state NOT IN ('COMMITTED','DISPOSED'))
                   OR OLD.lease_expires_at > clock_timestamp() THEN
                    RAISE EXCEPTION 'Invalid export generation replacement' USING ERRCODE = '23514';
                END IF;
                RETURN NEW;
            END IF;
            IF OLD.state <> 'PREPARING' OR NEW.state NOT IN ('PREPARING','READY','FAILED')
               OR (OLD.as_of IS NOT NULL AND
                   (NEW.as_of,NEW.snapshot_digest) IS DISTINCT FROM (OLD.as_of,OLD.snapshot_digest)) THEN
                RAISE EXCEPTION 'Invalid export state transition' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END $$;
        CREATE TRIGGER d10_export_guard BEFORE INSERT OR UPDATE OR DELETE
            ON public.patient_exports FOR EACH ROW EXECUTE FUNCTION public.d10_guard_export();
        REVOKE ALL ON FUNCTION public.d10_guard_export() FROM PUBLIC;

        CREATE TRIGGER d10_export_artifact_immutable BEFORE UPDATE OR DELETE
            ON public.export_artifacts FOR EACH ROW EXECUTE FUNCTION public.guard_immutable_evidence();

        CREATE FUNCTION public.d10_assert_export_ready() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
        DECLARE
            export_id uuid;
            export_row public.patient_exports%ROWTYPE;
            artifact_count bigint;
        BEGIN
            export_id := COALESCE((to_jsonb(NEW)->>'export_id')::uuid,NEW.id);
            SELECT * INTO STRICT export_row FROM public.patient_exports e
                WHERE e.organization_id = NEW.organization_id AND e.id = export_id;
            SELECT count(*) INTO artifact_count FROM public.export_artifacts a
                WHERE a.organization_id = export_row.organization_id AND a.export_id = export_row.id;
            IF export_row.state = 'READY' THEN
                IF artifact_count <> 2 OR EXISTS (
                    SELECT 1 FROM public.export_artifacts a
                    WHERE a.organization_id = export_row.organization_id AND a.export_id = export_row.id
                      AND a.generation <> export_row.generation
                ) OR NOT EXISTS (
                    SELECT 1 FROM public.staging_attempts s
                    JOIN public.export_artifacts record_artifact ON
                        (record_artifact.organization_id,record_artifact.patient_id,record_artifact.export_id,
                         record_artifact.generation,record_artifact.private_object_id,record_artifact.kind) =
                        (s.organization_id,s.patient_id,s.export_id,s.generation,
                         s.candidate_object_id,'RECORD'::text)
                    JOIN public.export_artifacts manifest_artifact ON
                        (manifest_artifact.organization_id,manifest_artifact.patient_id,manifest_artifact.export_id,
                         manifest_artifact.generation,manifest_artifact.private_object_id,manifest_artifact.kind) =
                        (s.organization_id,s.patient_id,s.export_id,s.generation,
                         s.manifest_object_id,'MANIFEST'::text)
                    WHERE (s.organization_id,s.patient_id,s.export_id,s.generation,s.actor_id,
                           s.operation,s.idempotency_key,s.request_digest,s.snapshot_digest) =
                          (export_row.organization_id,export_row.patient_id,export_row.id,
                           export_row.generation,export_row.creator_id,export_row.operation,
                           export_row.idempotency_key,export_row.request_digest,export_row.snapshot_digest)
                      AND s.phase = 'EXPORT_EXTRACT' AND s.state = 'COMMITTED'
                      AND s.expected_revision IN (export_row.revision-1,export_row.revision-2)
                ) OR NOT EXISTS (
                    SELECT 1 FROM public.sensitive_audit a
                    WHERE (a.organization_id,a.id,a.actor_staff_id,a.actor_role) =
                          (export_row.organization_id,export_row.success_audit_id,
                           export_row.creator_id,export_row.creator_role)
                      AND a.action = 'PATIENT_EXPORT_READY'
                      AND a.after_state->>'patient_id' = export_row.patient_id::text
                      AND a.after_state->>'export_id' = export_row.id::text
                      AND a.after_state->>'purpose' = export_row.purpose
                      AND a.after_state->>'recipient_reference' = export_row.recipient_reference
                      AND a.after_state->>'verification_method' = export_row.verification_method
                      AND a.after_state->>'verification_outcome' = export_row.verification_outcome
                ) OR NOT EXISTS (
                    SELECT 1 FROM public.idempotency_receipts r
                    WHERE (r.organization_id,r.id,r.actor_id,r.operation,r.idempotency_key,r.request_digest,
                           r.result_revision) =
                          (export_row.organization_id,export_row.receipt_id,export_row.creator_id,
                           export_row.operation,export_row.idempotency_key,export_row.request_digest,
                           export_row.revision)
                      AND r.actor_kind = 'STAFF' AND r.scope_kind = 'TENANT'
                      AND r.result_projection->>'export_id' = export_row.id::text
                ) THEN
                    RAISE EXCEPTION 'READY requires exact artifacts and success evidence' USING ERRCODE = '23514';
                END IF;
            ELSIF artifact_count <> 0 THEN
                RAISE EXCEPTION 'Export artifacts require READY publication' USING ERRCODE = '23514';
            END IF;
            RETURN NULL;
        END $$;
        CREATE CONSTRAINT TRIGGER d10_export_ready_guard
            AFTER INSERT OR UPDATE ON public.patient_exports DEFERRABLE INITIALLY DEFERRED
            FOR EACH ROW EXECUTE FUNCTION public.d10_assert_export_ready();
        CREATE CONSTRAINT TRIGGER d10_artifact_ready_guard
            AFTER INSERT ON public.export_artifacts DEFERRABLE INITIALLY DEFERRED
            FOR EACH ROW EXECUTE FUNCTION public.d10_assert_export_ready();
        REVOKE ALL ON FUNCTION public.d10_assert_export_ready() FROM PUBLIC;
    """)


def _grant_guard() -> None:
    op.execute("""
        CREATE FUNCTION public.d10_guard_grant() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'Download grant identity is retained' USING ERRCODE = '23514';
            END IF;
            IF TG_OP = 'INSERT' THEN
                IF NEW.state <> 'ISSUED' OR NEW.expires_at <= clock_timestamp()
                   OR NOT EXISTS (
                       SELECT 1 FROM public.staff_accounts s JOIN public."session" x
                         ON x."userId" = s.auth_user_id
                       WHERE (s.organization_id,s.id,s.security_revision,x.id,x."securityRevision"::bigint) =
                             (NEW.organization_id,NEW.actor_id,NEW.security_revision,NEW.session_id,NEW.security_revision)
                   )
                   OR (NEW.resource_kind = 'EXPORT' AND NOT EXISTS (
                       SELECT 1 FROM public.patient_exports e
                       WHERE (e.organization_id,e.patient_id,e.id,e.recipient_reference) =
                             (NEW.organization_id,NEW.patient_id,NEW.export_id,NEW.handoff_recipient_reference)
                         AND e.state = 'READY' AND NEW.handoff_verified_at >= e.as_of
                   )) THEN
                    RAISE EXCEPTION 'Grant target is not ready' USING ERRCODE = '23514';
                END IF;
                RETURN NEW;
            END IF;
            IF (to_jsonb(NEW) - ARRAY['resource_id','state','consumed_at','redemption_audit_id'])
                IS DISTINCT FROM
               (to_jsonb(OLD) - ARRAY['resource_id','state','consumed_at','redemption_audit_id'])
               OR OLD.state <> 'ISSUED' OR NEW.state NOT IN ('CONSUMED','EXPIRED','REVOKED') THEN
                RAISE EXCEPTION 'Grant identity or consumption is immutable' USING ERRCODE = '23514';
            END IF;
            IF (NEW.state = 'EXPIRED' AND OLD.expires_at > clock_timestamp())
               OR (NEW.state = 'CONSUMED' AND (
                   OLD.expires_at <= clock_timestamp()
                   OR NOT EXISTS (
                       SELECT 1 FROM public.sensitive_audit a
                       JOIN public.staging_attempts s
                         ON (s.organization_id,s.grant_id,s.grant_object_id,s.actor_id,s.session_id,
                             s.security_revision,s.owner_kind,s.owner_id,s.patient_id) =
                            (NEW.organization_id,NEW.id,NEW.private_object_id,NEW.actor_id,NEW.session_id,
                             NEW.security_revision,NEW.resource_kind,
                             coalesce(NEW.attachment_id,NEW.export_id),NEW.patient_id)
                       WHERE (a.organization_id,a.id,a.actor_staff_id) =
                             (NEW.organization_id,NEW.redemption_audit_id,NEW.actor_id)
                         AND a.action = 'DOWNLOAD_GRANT_REDEEMED'
                         AND a.after_state->>'grant_id' = NEW.id::text
                         AND a.after_state->>'patient_id' = NEW.patient_id::text
                         AND a.after_state->>'attempt_id' = s.attempt_id::text
                         AND a.after_state->>'resource_id' = coalesce(NEW.attachment_id,NEW.export_id)::text
                         AND a.after_state->>'private_object_id' = NEW.private_object_id::text
                         AND s.state = 'STAGED' AND s.lease_expires_at > clock_timestamp()
                   )
               )) THEN
                RAISE EXCEPTION 'Grant cannot be consumed or expired' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END $$;
        CREATE TRIGGER d10_grant_guard BEFORE INSERT OR UPDATE OR DELETE
            ON public.download_grants FOR EACH ROW EXECUTE FUNCTION public.d10_guard_grant();
        REVOKE ALL ON FUNCTION public.d10_guard_grant() FROM PUBLIC;

        CREATE FUNCTION public.d10_assert_grant_consumption() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM public.download_grants g
                WHERE g.id = NEW.id AND g.state = 'CONSUMED'
                  AND NOT EXISTS (
                      SELECT 1 FROM public.staging_attempts s
                      JOIN public.sensitive_audit a
                        ON (a.organization_id,a.id) = (g.organization_id,g.redemption_audit_id)
                      WHERE (s.organization_id,s.grant_id,s.grant_object_id,s.actor_id,s.session_id,
                             s.security_revision,s.owner_kind,s.owner_id,s.patient_id) =
                            (g.organization_id,g.id,g.private_object_id,g.actor_id,g.session_id,
                             g.security_revision,g.resource_kind,g.resource_id,g.patient_id)
                        AND s.state = 'COMMITTED' AND a.after_state->>'attempt_id' = s.attempt_id::text
                  )
            ) THEN
                RAISE EXCEPTION 'Consumed grant requires exact committed preflight' USING ERRCODE = '23514';
            END IF;
            RETURN NULL;
        END $$;
        CREATE CONSTRAINT TRIGGER d10_grant_consumption_guard
            AFTER INSERT OR UPDATE ON public.download_grants DEFERRABLE INITIALLY DEFERRED
            FOR EACH ROW EXECUTE FUNCTION public.d10_assert_grant_consumption();
        REVOKE ALL ON FUNCTION public.d10_assert_grant_consumption() FROM PUBLIC;
    """)


def _attempt_guard() -> None:
    op.execute("""
        CREATE FUNCTION public.d10_guard_attempt() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
        DECLARE
            attachment_row public.attachments%ROWTYPE;
            export_row public.patient_exports%ROWTYPE;
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'Staging attempt identity is retained' USING ERRCODE = '23514';
            END IF;
            IF TG_OP = 'UPDATE' THEN
                IF (to_jsonb(NEW) - ARRAY['owner_id','state','claimant_id','lease_expires_at',
                        'snapshot_digest','candidate_digest','candidate_object_id','manifest_object_id',
                        'committed_offset','committed_revision','assembly_length','assembly_digest','assembly_outcome'])
                   IS DISTINCT FROM
                   (to_jsonb(OLD) - ARRAY['owner_id','state','claimant_id','lease_expires_at',
                        'snapshot_digest','candidate_digest','candidate_object_id','manifest_object_id',
                        'committed_offset','committed_revision','assembly_length','assembly_digest','assembly_outcome'])
                   OR (OLD.snapshot_digest IS NOT NULL AND NEW.snapshot_digest IS DISTINCT FROM OLD.snapshot_digest)
                   OR (OLD.candidate_digest IS NOT NULL AND NEW.candidate_digest IS DISTINCT FROM OLD.candidate_digest)
                   OR (OLD.candidate_object_id IS NOT NULL AND NEW.candidate_object_id IS DISTINCT FROM OLD.candidate_object_id)
                   OR (OLD.manifest_object_id IS NOT NULL AND NEW.manifest_object_id IS DISTINCT FROM OLD.manifest_object_id)
                   OR (OLD.assembly_outcome IS NOT NULL AND
                       (NEW.assembly_length,NEW.assembly_digest,NEW.assembly_outcome) IS DISTINCT FROM
                       (OLD.assembly_length,OLD.assembly_digest,OLD.assembly_outcome))
                   OR NOT (
                       (OLD.state = 'RESERVED' AND NEW.state IN ('STAGED','FAILED','CLEANUP_CLAIMED'))
                       OR (OLD.state = 'STAGED' AND NEW.state IN ('COMMITTED','FAILED','CLEANUP_CLAIMED'))
                       OR (OLD.state = 'FAILED' AND NEW.state = 'CLEANUP_CLAIMED')
                       OR (OLD.state = 'CLEANUP_CLAIMED' AND NEW.state = 'DISPOSED')
                   ) THEN
                    RAISE EXCEPTION 'Invalid staging attempt transition' USING ERRCODE = '23514';
                END IF;
                IF NEW.state IN ('STAGED','COMMITTED') AND (
                    OLD.lease_expires_at <= clock_timestamp()
                    OR (NEW.state = 'STAGED' AND
                        (NEW.claimant_id,NEW.lease_expires_at) IS DISTINCT FROM
                        (OLD.claimant_id,OLD.lease_expires_at))
                ) THEN
                    RAISE EXCEPTION 'Staging attempt lease invalid' USING ERRCODE = '23514';
                END IF;
                IF NEW.state NOT IN ('STAGED','COMMITTED') THEN
                    IF NEW.state = 'CLEANUP_CLAIMED' AND (
                        OLD.lease_expires_at > clock_timestamp()
                        OR NEW.lease_expires_at <= clock_timestamp()
                    ) THEN
                        RAISE EXCEPTION 'Staging cleanup lease invalid' USING ERRCODE = '23514';
                    END IF;
                    RETURN NEW;
                END IF;
            ELSIF NEW.state <> 'RESERVED' OR NEW.lease_expires_at <= clock_timestamp()
                  OR NEW.candidate_digest IS NOT NULL OR NEW.committed_offset IS NOT NULL
                  OR NEW.candidate_object_id IS NOT NULL OR NEW.manifest_object_id IS NOT NULL
                  OR NEW.assembly_outcome IS NOT NULL
                  OR NOT EXISTS (
                      SELECT 1 FROM public.staff_accounts s JOIN public."session" x
                        ON x."userId" = s.auth_user_id
                      WHERE (s.organization_id,s.id,s.security_revision,x.id,x."securityRevision"::bigint) =
                            (NEW.organization_id,NEW.actor_id,NEW.security_revision,NEW.session_id,NEW.security_revision)
                  ) THEN
                RAISE EXCEPTION 'Invalid staging reservation' USING ERRCODE = '23514';
            END IF;
            IF NEW.owner_kind = 'ATTACHMENT' THEN
                SELECT * INTO STRICT attachment_row FROM public.attachments a
                WHERE (a.organization_id,a.patient_id,a.id) =
                      (NEW.organization_id,NEW.patient_id,NEW.attachment_id) FOR SHARE;
                IF attachment_row.generation <> NEW.generation
                   OR (TG_OP = 'INSERT' AND attachment_row.revision <> NEW.expected_revision)
                   OR (NEW.phase = 'ATTACHMENT_UPLOAD' AND
                       (attachment_row.state <> 'UPLOADING' OR attachment_row.uploader_id <> NEW.actor_id
                        OR (attachment_row.total_length,attachment_row.whole_digest,attachment_row.committed_offset)
                          IS DISTINCT FROM (NEW.total_length,NEW.whole_digest,NEW.chunk_offset)))
                   OR (NEW.phase = 'ATTACHMENT_FINALIZE_PREPARE' AND
                       (attachment_row.uploader_id <> NEW.actor_id
                        OR NEW.input_digest IS DISTINCT FROM attachment_row.source_digest
                        OR (NEW.state = 'COMMITTED' AND
                            (attachment_row.state <> 'CLEAN'
                             OR attachment_row.revision <> NEW.expected_revision+1
                             OR attachment_row.private_object_id IS DISTINCT FROM NEW.candidate_object_id))
                        OR (NEW.state <> 'COMMITTED' AND
                            (attachment_row.state <> 'SCANNING'
                             OR attachment_row.revision <> NEW.expected_revision))))
                   OR (NEW.phase = 'ATTACHMENT_DOWNLOAD_PREFLIGHT' AND attachment_row.state <> 'CLEAN') THEN
                    RAISE EXCEPTION 'Staging attempt attachment mismatch' USING ERRCODE = '23514';
                END IF;
            ELSE
                SELECT * INTO STRICT export_row FROM public.patient_exports e
                WHERE (e.organization_id,e.patient_id,e.id) =
                      (NEW.organization_id,NEW.patient_id,NEW.export_id) FOR SHARE;
                IF export_row.generation <> NEW.generation
                   OR (TG_OP = 'INSERT' AND export_row.revision <> NEW.expected_revision)
                   OR (NEW.phase = 'EXPORT_EXTRACT' AND
                       ((NEW.state = 'COMMITTED' AND (export_row.state <> 'READY'
                            OR NEW.expected_revision NOT IN (export_row.revision-1,export_row.revision-2)))
                        OR (NEW.state <> 'COMMITTED' AND export_row.state <> 'PREPARING') OR
                        (export_row.creator_id,export_row.operation,export_row.idempotency_key,export_row.request_digest)
                          IS DISTINCT FROM (NEW.actor_id,NEW.operation,NEW.idempotency_key,NEW.request_digest)
                        OR (NEW.state = 'STAGED' AND NEW.expected_revision NOT IN
                            (export_row.revision,export_row.revision-1))
                        OR (NEW.state IN ('STAGED','COMMITTED') AND
                            (NEW.snapshot_digest IS NULL OR NEW.snapshot_digest IS DISTINCT FROM export_row.snapshot_digest))))
                   OR (NEW.phase = 'EXPORT_DOWNLOAD_PREFLIGHT' AND export_row.state <> 'READY') THEN
                    RAISE EXCEPTION 'Staging attempt export mismatch' USING ERRCODE = '23514';
                END IF;
            END IF;
            IF NEW.grant_id IS NOT NULL AND NOT EXISTS (
                SELECT 1 FROM public.download_grants g
                WHERE (g.organization_id,g.id,g.actor_id,g.session_id,g.security_revision) =
                      (NEW.organization_id,NEW.grant_id,NEW.actor_id,NEW.session_id,NEW.security_revision)
                  AND (NEW.state = 'COMMITTED' AND g.state = 'CONSUMED' AND EXISTS (
                           SELECT 1 FROM public.sensitive_audit a
                           WHERE (a.organization_id,a.id) = (g.organization_id,g.redemption_audit_id)
                             AND a.after_state->>'attempt_id' = NEW.attempt_id::text
                       )
                       OR NEW.state <> 'COMMITTED' AND g.state = 'ISSUED' AND g.expires_at > clock_timestamp())
            ) THEN
                RAISE EXCEPTION 'Staging attempt grant identity mismatch' USING ERRCODE = '23514';
            END IF;
            IF NEW.phase = 'ATTACHMENT_UPLOAD' AND NEW.state IN ('STAGED','COMMITTED')
               AND NEW.candidate_digest IS DISTINCT FROM NEW.chunk_digest THEN
                RAISE EXCEPTION 'Chunk candidate identity mismatch' USING ERRCODE = '23514';
            END IF;
            IF NEW.phase IN ('ATTACHMENT_FINALIZE_PREPARE','EXPORT_EXTRACT')
               AND NEW.state IN ('STAGED','COMMITTED') AND (
                   NOT EXISTS (
                       SELECT 1 FROM public.private_objects o
                       WHERE (o.organization_id,o.id) =
                             (NEW.organization_id,NEW.candidate_object_id)
                         AND o.artifact_kind = CASE WHEN NEW.phase = 'EXPORT_EXTRACT' THEN 'RECORD' ELSE 'ORIGINAL' END
                         AND (NEW.phase = 'EXPORT_EXTRACT' OR o.source_digest = NEW.input_digest)
                         AND o.ciphertext_digest = NEW.candidate_digest
                         AND ((NEW.state = 'STAGED' AND o.state = 'CANDIDATE'
                               AND (o.claimant_id,o.lease_expires_at) = (NEW.claimant_id,NEW.lease_expires_at))
                              OR (NEW.state = 'COMMITTED' AND o.state = 'COMMITTED'))
                   ) OR (NEW.phase = 'EXPORT_EXTRACT' AND NOT EXISTS (
                       SELECT 1 FROM public.private_objects o
                       WHERE (o.organization_id,o.id) = (NEW.organization_id,NEW.manifest_object_id)
                         AND o.artifact_kind = 'MANIFEST'
                         AND ((NEW.state = 'STAGED' AND o.state = 'CANDIDATE'
                               AND (o.claimant_id,o.lease_expires_at) = (NEW.claimant_id,NEW.lease_expires_at))
                              OR (NEW.state = 'COMMITTED' AND o.state = 'COMMITTED'))
                   )) OR (NEW.phase = 'EXPORT_EXTRACT' AND NEW.state = 'COMMITTED' AND (
                       NOT EXISTS (SELECT 1 FROM public.export_artifacts a
                                   WHERE (a.organization_id,a.export_id,a.private_object_id,a.kind) =
                                         (NEW.organization_id,NEW.export_id,NEW.candidate_object_id,'RECORD'::text))
                       OR NOT EXISTS (SELECT 1 FROM public.export_artifacts a
                                      WHERE (a.organization_id,a.export_id,a.private_object_id,a.kind) =
                                            (NEW.organization_id,NEW.export_id,NEW.manifest_object_id,'MANIFEST'::text))
                   ))
               ) THEN
                RAISE EXCEPTION 'Staging candidate identity mismatch' USING ERRCODE = '23514';
            END IF;
            IF NEW.state = 'COMMITTED' AND NEW.phase = 'ATTACHMENT_UPLOAD' AND NOT EXISTS (
                SELECT 1 FROM public.upload_chunks c
                WHERE (c.organization_id,c.attempt_id,c.committed_offset,c.committed_revision) =
                      (NEW.organization_id,NEW.attempt_id,NEW.committed_offset,NEW.committed_revision)
            ) THEN
                RAISE EXCEPTION 'Upload attempt requires committed chunk' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END $$;
        CREATE TRIGGER d10_attempt_guard BEFORE INSERT OR UPDATE OR DELETE
            ON public.staging_attempts FOR EACH ROW EXECUTE FUNCTION public.d10_guard_attempt();
        REVOKE ALL ON FUNCTION public.d10_guard_attempt() FROM PUBLIC;
    """)


def _chunk_guard() -> None:
    op.execute("""
        CREATE FUNCTION public.d10_publish_chunk() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
        DECLARE
            owner_row public.attachments%ROWTYPE;
            attempt_row public.staging_attempts%ROWTYPE;
        BEGIN
            SELECT * INTO STRICT owner_row FROM public.attachments a
                WHERE (a.organization_id,a.patient_id,a.id) =
                      (NEW.organization_id,NEW.patient_id,NEW.attachment_id) FOR UPDATE;
            SELECT * INTO STRICT attempt_row FROM public.staging_attempts s
                WHERE (s.organization_id,s.attempt_id) = (NEW.organization_id,NEW.attempt_id)
                FOR UPDATE;
            IF owner_row.state <> 'UPLOADING' OR owner_row.generation <> NEW.generation
               OR (owner_row.committed_offset,owner_row.total_length,owner_row.whole_digest) IS DISTINCT FROM
                  (NEW.chunk_offset,NEW.total_length,NEW.whole_digest)
               OR attempt_row.state <> 'STAGED' OR attempt_row.lease_expires_at <= clock_timestamp()
               OR attempt_row.expected_revision <> owner_row.revision
               OR NEW.committed_revision <> owner_row.revision+1
               OR (NEW.committed_offset = NEW.total_length AND
                   (attempt_row.assembly_length,attempt_row.assembly_digest,attempt_row.assembly_outcome)
                    IS DISTINCT FROM (NEW.total_length,NEW.whole_digest,'VERIFIED'::text)) THEN
                RAISE EXCEPTION 'Invalid chunk publication' USING ERRCODE = '23514';
            END IF;
            UPDATE public.staging_attempts SET state = 'COMMITTED', claimant_id = NULL,
                lease_expires_at = NULL, committed_offset = NEW.committed_offset,
                committed_revision = NEW.committed_revision WHERE attempt_id = NEW.attempt_id;
            UPDATE public.attachments SET committed_offset = NEW.committed_offset,
                revision = NEW.committed_revision,
                state = CASE WHEN NEW.committed_offset = NEW.total_length THEN 'STAGED' ELSE 'UPLOADING' END,
                assembly_length = attempt_row.assembly_length, assembly_digest = attempt_row.assembly_digest,
                byte_length = attempt_row.assembly_length, source_digest = attempt_row.assembly_digest
                WHERE id = NEW.attachment_id;
            RETURN NULL;
        END $$;
        CREATE TRIGGER d10_chunk_publish AFTER INSERT ON public.upload_chunks
            FOR EACH ROW EXECUTE FUNCTION public.d10_publish_chunk();
        CREATE TRIGGER d10_chunk_immutable BEFORE UPDATE OR DELETE
            ON public.upload_chunks FOR EACH ROW EXECUTE FUNCTION public.guard_immutable_evidence();
        REVOKE ALL ON FUNCTION public.d10_publish_chunk() FROM PUBLIC;
    """)


def _guards() -> None:
    _attachment_guard()
    _private_object_guard()
    _export_guards()
    _grant_guard()
    _attempt_guard()
    _chunk_guard()


def _permissions() -> None:
    # Only maintenance owns raw persistence; signed application purposes get
    # narrow projections. B-21/B-22 will register and implement those phases.
    for table in (
        "attachments",
        "patient_exports",
        "private_objects",
        "export_artifacts",
        "download_grants",
        "staging_attempts",
        "upload_chunks",
    ):
        op.execute(f"""
            ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY;
            ALTER TABLE public.{table} FORCE ROW LEVEL SECURITY;
            REVOKE ALL ON public.{table} FROM PUBLIC, carepulse_runtime,
                carepulse_api, carepulse_web, carepulse_worker, carepulse_gate,
                carepulse_sender, carepulse_operator, carepulse_auth;
            CREATE POLICY d10_maintenance ON public.{table} TO carepulse_migration
                USING (true) WITH CHECK (true);
        """)
    op.execute("""
        GRANT SELECT (id,organization_id,patient_id,visit_id,attachment_class,
            uploader_id,state,generation,revision,private_object_id)
            ON public.attachments TO carepulse_identity_owner;
        GRANT SELECT (id,organization_id,patient_id,creator_id,state,generation,revision)
            ON public.patient_exports TO carepulse_identity_owner;

        CREATE POLICY d10_attachment_projection ON public.attachments
            FOR SELECT TO carepulse_identity_owner USING (EXISTS (
                SELECT 1 FROM public.f01_context() c
                WHERE c.organization_id=attachments.organization_id::text AND c.target_id=attachments.id
                    AND c.stage='PRIMARY' AND (
                    (c.method='GET' AND c.purpose='ATTACHMENT_READ' AND
                        (c.role='DOCTOR_OWNER' OR (c.role='RECEPTIONIST' AND
                         (c.staff_id=attachments.uploader_id::text OR
                         (attachments.attachment_class='preliminary-report' AND attachments.state='CLEAN')))))
                    OR (c.method='GET' AND c.purpose IN ('ATTACHMENT_UPLOAD_STATUS',
                        'ATTACHMENT_FINALIZE_STATUS') AND c.role IN ('DOCTOR_OWNER','RECEPTIONIST')
                        AND c.staff_id=attachments.uploader_id::text)
                    OR (c.method='POST' AND c.purpose IN ('ATTACHMENT_GRANT_ISSUE',
                        'ATTACHMENT_DOWNLOAD_PREFLIGHT','ATTACHMENT_DOWNLOAD_REDEEM')
                        AND attachments.state='CLEAN' AND (c.role='DOCTOR_OWNER' OR
                        (c.role='RECEPTIONIST' AND attachments.attachment_class='preliminary-report')))
                )
            ));
        CREATE POLICY d10_export_projection ON public.patient_exports
            FOR SELECT TO carepulse_identity_owner USING (EXISTS (
                SELECT 1 FROM public.f01_context() c
                WHERE c.organization_id=patient_exports.organization_id::text AND c.target_id=patient_exports.id
                    AND c.stage='PRIMARY' AND c.method='POST' AND c.purpose='EXPORT_EXTRACT'
                    AND c.role IN ('DOCTOR_OWNER','RECEPTIONIST')
                    AND c.staff_id=patient_exports.creator_id::text AND patient_exports.state='PREPARING'
            ));
        GRANT CREATE ON SCHEMA public TO carepulse_identity_owner;
        SET LOCAL ROLE carepulse_identity_owner;
        CREATE FUNCTION public.f01_d10_attachment_metadata()
        RETURNS TABLE(id uuid, patient_id uuid, visit_id uuid, attachment_class text,
            state text, generation bigint, revision bigint)
        LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
            SELECT a.id,a.patient_id,a.visit_id,a.attachment_class,a.state,a.generation,a.revision
            FROM public.attachments a JOIN public.f01_context() c ON c.target_id=a.id
            WHERE c.stage='PRIMARY' AND c.method='GET' AND c.purpose IN
                ('ATTACHMENT_READ','ATTACHMENT_UPLOAD_STATUS','ATTACHMENT_FINALIZE_STATUS')
        $$;
        CREATE FUNCTION public.f01_d10_original_scope()
        RETURNS TABLE(id uuid, patient_id uuid, private_object_id uuid,
            generation bigint, revision bigint)
        LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
            SELECT a.id,a.patient_id,a.private_object_id,a.generation,a.revision
            FROM public.attachments a JOIN public.f01_context() c ON c.target_id=a.id
            WHERE c.stage='PRIMARY' AND c.method='POST' AND c.purpose IN
                ('ATTACHMENT_GRANT_ISSUE','ATTACHMENT_DOWNLOAD_PREFLIGHT','ATTACHMENT_DOWNLOAD_REDEEM')
                AND a.state='CLEAN'
        $$;
        CREATE FUNCTION public.f01_d10_export_scope()
        RETURNS TABLE(id uuid, patient_id uuid, generation bigint, revision bigint)
        LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
            SELECT e.id,e.patient_id,e.generation,e.revision
            FROM public.patient_exports e JOIN public.f01_context() c ON c.target_id=e.id
            WHERE c.stage='PRIMARY' AND c.method='POST' AND c.purpose='EXPORT_EXTRACT'
        $$;
        REVOKE ALL ON FUNCTION public.f01_d10_attachment_metadata(),
            public.f01_d10_original_scope(), public.f01_d10_export_scope() FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.f01_d10_attachment_metadata(),
            public.f01_d10_original_scope(), public.f01_d10_export_scope() TO carepulse_api;
        RESET ROLE;
        REVOKE CREATE ON SCHEMA public FROM carepulse_identity_owner;
    """)


def upgrade() -> None:
    _prerequisite_keys()
    _attachments()
    _patient_exports()
    _private_objects()
    _export_artifacts()
    _download_grants()
    _staging_attempts()
    _upload_chunks()
    _committed_attachment_reference()
    _guards()
    _permissions()


def downgrade() -> None:
    raise RuntimeError("D-10 file persistence migration is forward-only")
