"""Validate immutable assembled bytes and obtain definitive ClamAV evidence."""

import hashlib
import re
import socket
import struct
import time
import unicodedata
from dataclasses import dataclass
from pathlib import PurePosixPath

from carepulse.config import Endpoint, FilePolicy, ServiceConfig
from carepulse.files.tables import ATTACHMENT_CLASSES
from carepulse.identity.contracts import ContractError

_TYPES = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".txt": "text/plain",
}
_VERSION = re.compile(
    rb"ClamAV ([0-9]+\.[0-9]+\.[0-9]+(?:[a-zA-Z0-9.-]*))(?:/[^\x00\r\n]{1,200})?"
)
_INFECTED = re.compile(rb"stream: [A-Za-z0-9_.-]{1,256} FOUND")
_CHUNK_BYTES = 65_536
_RESPONSE_BYTES = 1024


@dataclass(frozen=True, slots=True, repr=False)
class AttachmentInput:
    filename: str
    declared_mime: str
    attachment_class: str


@dataclass(frozen=True, slots=True)
class ScanEvidence:
    outcome: str
    engine: str
    engine_version: str
    source_digest: str
    detected_mime: str


def validate_attachment(
    policy: FilePolicy, filename: str, declared_mime: str, attachment_class: str
) -> str:
    if not policy.scanner_required:
        raise ContractError(503)
    if (
        not filename
        or filename != filename.strip()
        or len(filename) > 255
        or "/" in filename
        or "\\" in filename
        or ":" in filename
        or filename in (".", "..")
        or any(unicodedata.category(char).startswith("C") for char in filename)
    ):
        raise ContractError(422)
    extension = PurePosixPath(filename).suffix.lower()
    if (
        attachment_class not in ATTACHMENT_CLASSES
        or attachment_class not in policy.allowed_classes
        or extension not in policy.allowed_extensions
        or declared_mime not in policy.allowed_mime_types
        or _TYPES.get(extension) != declared_mime
    ):
        raise ContractError(422)
    return extension


def _detected_mime(assembled: bytes) -> str:
    if assembled.startswith(b"%PDF-"):
        return "application/pdf"
    if assembled.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if assembled.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    try:
        decoded = assembled.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        raise ContractError(422) from None
    if any(
        unicodedata.category(char).startswith("C") and char not in "\r\n\t"
        for char in decoded
    ):
        raise ContractError(422)
    return "text/plain"


def _remaining(deadline: float) -> float:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise ContractError(503)
    return remaining


def _send(connection: socket.socket, payload: bytes, deadline: float) -> None:
    connection.settimeout(_remaining(deadline))
    connection.sendall(payload)


def _reply(connection: socket.socket, deadline: float) -> bytes:
    response = bytearray()
    while len(response) < _RESPONSE_BYTES:
        connection.settimeout(_remaining(deadline))
        block = connection.recv(_RESPONSE_BYTES - len(response))
        if not block:
            break
        response.extend(block)
    if not response.endswith(b"\0") or response.count(b"\0") != 1:
        raise ContractError(503)
    return bytes(response[:-1])


def _scan_version(endpoint: Endpoint, deadline: float) -> str:
    with socket.create_connection(
        (endpoint.host, endpoint.port), _remaining(deadline)
    ) as connection:
        _send(connection, b"zVERSION\0", deadline)
        match = _VERSION.fullmatch(_reply(connection, deadline))
    if match is None:
        raise ContractError(503)
    return match[1].decode("ascii")


def _scan_bytes(endpoint: Endpoint, assembled: bytes, deadline: float) -> str:
    with socket.create_connection(
        (endpoint.host, endpoint.port), _remaining(deadline)
    ) as connection:
        _send(connection, b"zINSTREAM\0", deadline)
        for offset in range(0, len(assembled), _CHUNK_BYTES):
            block = assembled[offset : offset + _CHUNK_BYTES]
            _send(connection, struct.pack("!I", len(block)) + block, deadline)
        _send(connection, struct.pack("!I", 0), deadline)
        response = _reply(connection, deadline)
    if response == b"stream: OK":
        return "CLEAN"
    if _INFECTED.fullmatch(response):
        return "REJECTED"
    raise ContractError(503)


def scan_attachment(
    config: ServiceConfig,
    attachment: AttachmentInput,
    assembled: bytes,
    timeout_seconds: int,
) -> ScanEvidence:
    policy = config.policy.file_policy
    if not config.scan_enabled or config.scan is None or timeout_seconds <= 0:
        raise ContractError(503)
    validate_attachment(
        policy,
        attachment.filename,
        attachment.declared_mime,
        attachment.attachment_class,
    )
    if not 0 < len(assembled) <= policy.max_file_bytes:
        raise ContractError(422)
    detected_mime = _detected_mime(assembled)
    if detected_mime != attachment.declared_mime:
        raise ContractError(422)
    deadline = time.monotonic() + timeout_seconds
    try:
        version = _scan_version(config.scan, deadline)
        outcome = _scan_bytes(config.scan, assembled, deadline)
    except OSError:
        raise ContractError(503) from None
    return ScanEvidence(
        outcome, "ClamAV", version, hashlib.sha256(assembled).hexdigest(), detected_mime
    )
