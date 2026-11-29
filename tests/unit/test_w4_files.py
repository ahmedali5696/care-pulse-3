"""Focused synthetic tests of the private-file adapters."""

import hashlib
import multiprocessing
import os
import socket
import struct
from dataclasses import replace
from uuid import uuid4

import pytest
from carepulse.config import (
    ConfigError,
    Endpoint,
    FilePolicy,
    SecurityPolicy,
    ServiceConfig,
    file_policy_digest,
    file_runtime_settings,
)
from carepulse.files.crypto import (
    ObjectIdentity,
    decrypt_object,
    encrypt_object,
    open_stage,
    pack_encrypted,
    parse_keyring,
    seal_stage,
    unpack_encrypted,
)
from carepulse.files.scanner import (
    AttachmentInput,
    scan_attachment,
    validate_attachment,
)
from carepulse.files.storage import PrivateStorage, new_locator
from carepulse.identity.contracts import ContractError


@pytest.fixture
def config():
    policy = FilePolicy(
        (".txt", ".pdf", ".png", ".jpg"),
        ("text/plain", "application/pdf", "image/png", "image/jpeg"),
        ("preliminary-report",),
        65_537,
        2,
        131_074,
        True,
        True,
    )
    security = SecurityPolicy(
        30, 180, 4, 10, 3, 15, 60, 25, 7, 90, 15, 20, 250, 16, 2000, policy
    )
    return ServiceConfig(
        environment="test",
        policy=security,
        db_host="db",
        db_port=5432,
        db_name="synthetic",
        db_user="carepulse_api",
        db_password="synthetic",
        file_encryption_key=None,
        service_key=None,
        signing_key_id=None,
        mail_enabled=False,
        scan_enabled=True,
        mail=None,
        scan=Endpoint("scan", 3310),
    )


@pytest.fixture
def runtime_config(config, monkeypatch, tmp_path):
    monkeypatch.setenv("CP_FILE_ROOT", str(tmp_path))
    monkeypatch.setenv("CP_FILE_LEASE_SECONDS", "60")
    monkeypatch.setenv("CP_FILE_SCAN_TIMEOUT_SECONDS", "10")
    monkeypatch.setenv("CP_FILE_DISPOSAL_ENABLED", "true")
    return replace(config, file_encryption_key="v1=" + "a" * 64)


def test_file_runtime_requires_explicit_valid_settings(runtime_config, tmp_path):
    settings = file_runtime_settings(runtime_config)
    assert settings.root == tmp_path
    assert settings.lease_seconds == 60
    assert settings.scan_timeout_seconds == 10
    assert settings.disposal_enabled is True


@pytest.mark.parametrize(
    "name",
    [
        "CP_FILE_ROOT",
        "CP_FILE_LEASE_SECONDS",
        "CP_FILE_SCAN_TIMEOUT_SECONDS",
        "CP_FILE_DISPOSAL_ENABLED",
    ],
)
def test_missing_file_runtime_settings_fail_closed(runtime_config, monkeypatch, name):
    monkeypatch.delenv(name)
    with pytest.raises(ConfigError):
        file_runtime_settings(runtime_config)


@pytest.mark.parametrize(
    "name,value",
    [
        ("CP_FILE_ROOT", "relative"),
        ("CP_FILE_LEASE_SECONDS", "0"),
        ("CP_FILE_SCAN_TIMEOUT_SECONDS", "60"),
        ("CP_FILE_DISPOSAL_ENABLED", "yes"),
    ],
)
def test_invalid_file_runtime_settings_fail_closed(
    runtime_config, monkeypatch, name, value
):
    monkeypatch.setenv(name, value)
    with pytest.raises(ConfigError):
        file_runtime_settings(runtime_config)


def test_file_runtime_cannot_bypass_scanner(runtime_config):
    disabled = replace(runtime_config.policy.file_policy, scanner_required=False)
    with pytest.raises(ConfigError):
        file_runtime_settings(
            replace(
                runtime_config,
                policy=replace(runtime_config.policy, file_policy=disabled),
            )
        )
    with pytest.raises(ConfigError):
        file_runtime_settings(replace(runtime_config, scan_enabled=False))


def test_file_policy_digest_binds_effective_limits_and_expiry(config):
    policy = config.policy
    files = policy.file_policy
    reordered = replace(
        files, allowed_extensions=tuple(reversed(files.allowed_extensions))
    )
    assert file_policy_digest(policy) == file_policy_digest(
        replace(policy, file_policy=reordered)
    )
    assert file_policy_digest(policy) != file_policy_digest(
        replace(policy, download_grant_expiry_seconds=21)
    )
    assert file_policy_digest(policy) != file_policy_digest(
        replace(policy, file_policy=replace(files, max_file_bytes=65_536))
    )


class ClamConnection:
    """A scripted external socket boundary, retaining the actual bytes sent."""

    def __init__(self, response):
        self.response = iter(response)
        self.sent = bytearray()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return None

    def settimeout(self, timeout):
        assert timeout > 0

    def sendall(self, payload):
        self.sent.extend(payload)

    def recv(self, length):
        block = next(self.response, b"")
        if isinstance(block, OSError):
            raise block
        assert len(block) <= length
        return block


def _clam(monkeypatch, response):
    version = ClamConnection([b"ClamAV 1.4.3/123/Mon Nov 23 2026\0"])
    stream = ClamConnection(response)
    connections = iter((version, stream))
    monkeypatch.setattr(socket, "create_connection", lambda *_: next(connections))
    return version, stream


@pytest.mark.parametrize(
    ("response", "expected"),
    [
        ([b"stream: ", b"OK\0"], "CLEAN"),
        ([b"stream: Eicar-Test-Signature FOUND\0"], "REJECTED"),
    ],
)
def test_definitive_scan_binds_exact_bounded_bytes(
    monkeypatch, config, response, expected
):
    version, stream = _clam(monkeypatch, response)
    content = b"a" * config.policy.file_policy.max_file_bytes
    evidence = scan_attachment(
        config,
        AttachmentInput("report.TXT", "text/plain", "preliminary-report"),
        content,
        2,
    )
    assert evidence.outcome == expected
    assert evidence.source_digest == hashlib.sha256(content).hexdigest()
    assert evidence.engine == "ClamAV" and evidence.engine_version == "1.4.3"
    assert evidence.detected_mime == "text/plain"
    assert version.sent == b"zVERSION\0"
    assert stream.sent == (
        b"zINSTREAM\0"
        + struct.pack("!I", 65_536)
        + content[:65_536]
        + struct.pack("!I", 1)
        + content[-1:]
        + struct.pack("!I", 0)
    )


@pytest.mark.parametrize(
    "response",
    [
        [b"stream: OK"],
        [b"stream: OK\0extra"],
        [b"stream: OK\0", b"extra\0"],
        [b"stream: Size limit exceeded ERROR\0"],
        [b""],
        [TimeoutError()],
        [b"stream: patient-sensitive diagnostic FOUND ERROR\0"],
    ],
)
def test_incomplete_or_failed_scan_never_reports_clean(monkeypatch, config, response):
    _clam(monkeypatch, response)
    with pytest.raises(ContractError) as denial:
        scan_attachment(
            config,
            AttachmentInput("report.txt", "text/plain", "preliminary-report"),
            b"safe",
            2,
        )
    assert denial.value.status_code == 503
    assert str(denial.value) == "Service unavailable"


@pytest.mark.parametrize(
    ("filename", "mime", "attachment_class", "content"),
    [
        ("report.txt", "text/plain", "preliminary-report", b"%PDF-1.7"),
        ("report.pdf", "application/pdf", "preliminary-report", b"plain"),
        ("report.txt", "text/plain", "preliminary-report", b"\0binary"),
        ("report.txt", "text/plain", "clinical-report", b"plain"),
        ("../report.txt", "text/plain", "preliminary-report", b"plain"),
        ("report.exe", "text/plain", "preliminary-report", b"plain"),
        ("report.jpg", "image/png", "preliminary-report", b"\xff\xd8\xff"),
        ("report.txt", "text/plain", "preliminary-report", b""),
        pytest.param(
            "report.txt",
            "text/plain",
            "preliminary-report",
            b"a" * 65_538,
            id="over-limit",
        ),
    ],
)
def test_invalid_class_type_size_or_name_never_contacts_scanner(
    monkeypatch, config, filename, mime, attachment_class, content
):
    monkeypatch.setattr(
        socket, "create_connection", lambda *_: pytest.fail("unexpected scan")
    )
    with pytest.raises(ContractError) as denial:
        scan_attachment(
            config, AttachmentInput(filename, mime, attachment_class), content, 2
        )
    assert denial.value.status_code == 422


def test_disabled_scan_policy_denies_before_processing(monkeypatch, config):
    monkeypatch.setattr(
        socket, "create_connection", lambda *_: pytest.fail("unexpected scan")
    )
    policy = replace(config.policy.file_policy, scanner_required=False)
    config = replace(config, policy=replace(config.policy, file_policy=policy))
    with pytest.raises(ContractError) as denial:
        validate_attachment(policy, "report.txt", "text/plain", "preliminary-report")
    assert denial.value.status_code == 503
    with pytest.raises(ContractError) as denial:
        scan_attachment(
            config,
            AttachmentInput("report.txt", "text/plain", "preliminary-report"),
            b"safe",
            2,
        )
    assert denial.value.status_code == 503


def test_scanner_unavailable_denies(monkeypatch, config):
    def unavailable(*_):
        raise ConnectionRefusedError("sensitive endpoint")

    monkeypatch.setattr(socket, "create_connection", unavailable)
    with pytest.raises(ContractError, match="^Service unavailable$") as denial:
        scan_attachment(
            config,
            AttachmentInput("report.txt", "text/plain", "preliminary-report"),
            b"safe",
            2,
        )
    assert denial.value.status_code == 503


@pytest.fixture
def identity():
    return ObjectIdentity(
        uuid4(), uuid4(), uuid4(), "ATTACHMENT", uuid4(), "ORIGINAL", 1
    )


@pytest.fixture
def keyring():
    return parse_keyring("v2=" + "ab" * 32 + ",v1=" + "cd" * 32)


def test_encryption_exact_version_roundtrip_and_fresh_nonce(keyring, identity):
    content = b"private synthetic document"
    sealed = encrypt_object(keyring, identity, content)
    assert sealed.key_version == "v2" and sealed.ciphertext_length == len(content)
    assert len(sealed.nonce) == 12 and len(sealed.authentication_tag) == 16
    assert content not in sealed.ciphertext
    assert decrypt_object(keyring, identity, sealed) == content
    assert encrypt_object(keyring, identity, content).nonce != sealed.nonce
    old_keyring = parse_keyring("v1=" + "cd" * 32)
    old = encrypt_object(old_keyring, identity, content)
    assert decrypt_object(keyring, identity, old) == content


def test_encrypted_envelope_exact_roundtrip(keyring, identity):
    plaintext = b"private synthetic document"
    encrypted = encrypt_object(keyring, identity, plaintext)
    envelope = pack_encrypted(encrypted)
    assert plaintext not in envelope
    assert unpack_encrypted(envelope, len(plaintext)) == encrypted
    assert (
        decrypt_object(keyring, identity, unpack_encrypted(envelope, len(plaintext)))
        == plaintext
    )
    for corrupted in (
        envelope[:-1],
        envelope + b"x",
        b"\0\0\0\0" + envelope[4:],
        b"\xff" * 4 + envelope[4:],
    ):
        with pytest.raises(ContractError):
            unpack_encrypted(corrupted, len(plaintext))
    with pytest.raises(ContractError):
        unpack_encrypted(envelope, len(plaintext) - 1)


def test_stage_encryption_is_scoped_to_attempt_and_separate_from_final_key(
    keyring, identity
):
    attempt_id = uuid4()
    plaintext = b"private staged document"
    sealed = seal_stage(keyring, attempt_id, plaintext)
    assert plaintext not in sealed
    assert open_stage(keyring, attempt_id, sealed, len(plaintext)) == plaintext
    with pytest.raises(ContractError):
        open_stage(keyring, uuid4(), sealed, len(plaintext))
    with pytest.raises(ContractError):
        decrypt_object(keyring, identity, unpack_encrypted(sealed, len(plaintext)))
    with pytest.raises(ContractError):
        open_stage(keyring, attempt_id, sealed, len(plaintext) - 1)


@pytest.mark.parametrize(
    "field",
    [
        "organization_id",
        "patient_id",
        "object_id",
        "owner_id",
        "generation",
        "format_version",
        "owner_kind",
        "artifact_kind",
    ],
)
def test_tampered_object_identity_denies_all_plaintext(keyring, identity, field):
    sealed = encrypt_object(keyring, identity, b"private")
    different = {
        "generation": 2,
        "format_version": 2,
        "owner_kind": "EXPORT",
        "artifact_kind": "MANIFEST",
    }.get(field, uuid4())
    with pytest.raises(ContractError, match="^Service unavailable$"):
        decrypt_object(keyring, replace(identity, **{field: different}), sealed)


@pytest.mark.parametrize(
    "field",
    [
        "ciphertext",
        "authentication_tag",
        "nonce",
        "source_digest",
        "ciphertext_digest",
        "ciphertext_length",
        "key_version",
    ],
)
def test_tampered_encrypted_material_denies_all_plaintext(keyring, identity, field):
    sealed = encrypt_object(keyring, identity, b"private")
    changed_ciphertext = bytes([sealed.ciphertext[0] ^ 1]) + sealed.ciphertext[1:]
    changes = {
        "ciphertext": {
            "ciphertext": changed_ciphertext,
            "ciphertext_digest": hashlib.sha256(changed_ciphertext).hexdigest(),
        },
        "authentication_tag": {
            "authentication_tag": bytes([sealed.authentication_tag[0] ^ 1])
            + sealed.authentication_tag[1:]
        },
        "nonce": {"nonce": bytes([sealed.nonce[0] ^ 1]) + sealed.nonce[1:]},
        "source_digest": {"source_digest": "0" * 64},
        "ciphertext_digest": {"ciphertext_digest": "0" * 64},
        "ciphertext_length": {"ciphertext_length": 1},
        "key_version": {"key_version": "missing"},
    }
    with pytest.raises(ContractError, match="^Service unavailable$"):
        decrypt_object(keyring, identity, replace(sealed, **changes[field]))


@pytest.mark.parametrize(
    "material",
    [
        None,
        "",
        "a" * 64,
        "v1=" + "a" * 63,
        "v1=" + "g" * 64,
        "v1=" + "A" * 64,
        "v1=" + "a" * 64 + ",v1=" + "b" * 64,
        "v1=" + "a" * 64 + ",v2=" + "a" * 64,
    ],
)
def test_invalid_or_ambiguous_keyring_fails_closed(material):
    with pytest.raises(ContractError, match="^Service unavailable$"):
        parse_keyring(material)


@pytest.mark.parametrize(
    "locator", ["../escape", "/absolute", "C:\\escape", "name.txt", "a/b"]
)
def test_storage_rejects_client_paths(tmp_path, locator):
    storage = PrivateStorage(tmp_path)
    with pytest.raises(ContractError):
        storage.write(locator, b"private", 7)
    with pytest.raises(ContractError):
        storage.read(locator, 7)
    with pytest.raises(ContractError):
        storage.delete(locator)
    assert list(tmp_path.iterdir()) == []


def test_storage_exclusive_durable_bounded_regular_files(tmp_path, monkeypatch):
    storage = PrivateStorage(tmp_path)
    locator = new_locator()
    if os.name != "posix":
        with pytest.raises(ContractError):
            storage.write(locator, b"private", 7)
        assert list(tmp_path.iterdir()) == []
        return
    tmp_path.chmod(0o755)
    try:
        with pytest.raises(ContractError):
            storage.validate_root()
        with pytest.raises(ContractError):
            storage.write(locator, b"private", 7)
        assert not (tmp_path / locator).exists()
    finally:
        tmp_path.chmod(0o700)
    stored = storage.write(locator, b"private", 7)
    assert stored.digest == hashlib.sha256(b"private").hexdigest()
    assert stored.length == 7 and stored.locator == locator
    assert (tmp_path / locator).stat().st_mode & 0o777 == 0o600
    assert storage.read(locator, 7) == b"private"
    with pytest.raises(ContractError):
        storage.write(locator, b"changed", 7)
    with pytest.raises(ContractError):
        storage.read(locator, 6)
    assert storage.read(locator, 7) == b"private"
    storage.delete(locator)
    storage.delete(locator)
    assert not (tmp_path / locator).exists()
    # A delayed writer may arrive after the successful deletion or after
    # cleanup has fenced a locator that was never written in the first place.
    absent = new_locator()
    storage.delete(absent)
    for disposed in (locator, absent):
        with pytest.raises(ContractError):
            PrivateStorage(tmp_path).write(disposed, b"private", 7)
        with pytest.raises(ContractError):
            PrivateStorage(tmp_path).read(disposed, 7)
        assert not (tmp_path / disposed).exists()
        assert (tmp_path / f".disposed-{disposed}").read_bytes() == b""
    fresh = new_locator()
    storage.write(fresh, b"fresh", 5)
    assert storage.read(fresh, 5) == b"fresh"
    # A distinct process witnesses the actual directory lock while cleanup is
    # paused after its durable marker, then attempts a delayed publication.
    import fcntl

    context = multiprocessing.get_context("fork")
    marked, lock_observed = context.Event(), context.Event()
    delayed = new_locator()
    storage.write(delayed, b"private", 7)

    def delayed_writer():
        assert marked.wait(10)
        descriptor = os.open(tmp_path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            with pytest.raises(BlockingIOError):
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        finally:
            os.close(descriptor)
        lock_observed.set()
        with pytest.raises(ContractError):
            PrivateStorage(tmp_path).write(delayed, b"private", 7)

    mark_disposed = storage._mark_disposed

    def pause_after_marker(directory, target):
        mark_disposed(directory, target)
        marked.set()
        assert lock_observed.wait(10)

    process = context.Process(target=delayed_writer)
    process.start()
    try:
        with monkeypatch.context() as scoped:
            scoped.setattr(storage, "_mark_disposed", pause_after_marker)
            storage.delete(delayed)
        process.join(10)
        assert process.exitcode == 0
        assert not (tmp_path / delayed).exists()
        assert (tmp_path / f".disposed-{delayed}").read_bytes() == b""
    finally:
        if process.is_alive():
            process.terminate()
            process.join(10)
        process.close()

    # Process termination after the durable marker but before unlink must
    # leave an irreversible fence and a recoverable deletion.
    interrupted = new_locator()
    storage.write(interrupted, b"private", 7)

    def crash_after_marker():
        candidate = PrivateStorage(tmp_path)
        mark = candidate._mark_disposed

        def crash(directory, target):
            mark(directory, target)
            os._exit(17)

        candidate._mark_disposed = crash
        candidate.delete(interrupted)

    process = context.Process(target=crash_after_marker)
    process.start()
    try:
        process.join(10)
        assert process.exitcode == 17
        assert (tmp_path / interrupted).exists()
        assert (tmp_path / f".disposed-{interrupted}").read_bytes() == b""
        recovered = PrivateStorage(tmp_path)
        with pytest.raises(ContractError):
            recovered.read(interrupted, 7)
        with pytest.raises(ContractError):
            recovered.write(interrupted, b"private", 7)
        recovered.delete(interrupted)
        assert not (tmp_path / interrupted).exists()
        assert (tmp_path / f".disposed-{interrupted}").read_bytes() == b""
        assert recovered.read(fresh, 5) == b"fresh"
    finally:
        if process.is_alive():
            process.terminate()
            process.join(10)
        process.close()


def test_storage_rejects_symlink_nonregular_and_unprotected_files(tmp_path):
    storage = PrivateStorage(tmp_path)
    locator = new_locator()
    if os.name != "posix":
        with pytest.raises(ContractError):
            storage.read(locator, 10)
        return
    outside = tmp_path.parent / new_locator()
    outside.write_bytes(b"outside")
    link = tmp_path / locator
    link.symlink_to(outside)
    for operation in (
        lambda: storage.read(locator, 10),
        lambda: storage.delete(locator),
        lambda: storage.write(locator, b"bad", 10),
    ):
        with pytest.raises(ContractError):
            operation()
    assert outside.read_bytes() == b"outside"
    link.unlink()
    link.mkdir()
    with pytest.raises(ContractError):
        storage.read(locator, 10)
    with pytest.raises(ContractError):
        storage.delete(locator)
    link.rmdir()
    link.write_bytes(b"private")
    link.chmod(0o644)
    with pytest.raises(ContractError):
        storage.read(locator, 10)
    with pytest.raises(ContractError):
        storage.delete(locator)
