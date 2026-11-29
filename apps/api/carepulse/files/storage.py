"""Descriptor-relative, exclusive private staging and candidate files."""

import hashlib
import os
import re
import stat
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from carepulse.identity.contracts import ContractError

if os.name == "posix":
    import fcntl

_LOCATOR = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


@dataclass(frozen=True, slots=True, repr=False)
class StoredFile:
    locator: str
    digest: str
    length: int


def new_locator() -> str:
    return str(uuid4())


def _validate_locator(locator: str) -> None:
    if not _LOCATOR.fullmatch(locator):
        raise ContractError(503)


def _private_regular(descriptor: int) -> os.stat_result:
    metadata = os.fstat(descriptor)
    if (
        not stat.S_ISREG(metadata.st_mode)
        or metadata.st_nlink != 1
        or metadata.st_uid != os.geteuid()
        or metadata.st_mode & 0o077
    ):
        raise ContractError(503)
    return metadata


class PrivateStorage:
    def __init__(self, root: str | Path):
        self.root = Path(root)

    def validate_root(self) -> None:
        with self._directory():
            pass

    @contextmanager
    def _directory(self, *, exclusive: bool = False):
        if (
            os.name != "posix"
            or not self.root.is_absolute()
            or len(self.root.parts) < 2
            or ".." in self.root.parts
        ):
            raise ContractError(503)
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        descriptor = None
        try:
            descriptor = os.open(self.root.anchor, flags)
            for component in self.root.parts[1:]:
                child = os.open(component, flags, dir_fd=descriptor)
                os.close(descriptor)
                descriptor = child
            metadata = os.fstat(descriptor)
            if metadata.st_uid != os.geteuid() or metadata.st_mode & 0o077:
                raise ContractError(503)
            # The shared volume's directory inode is the cross-process fence.
            # Closing this descriptor releases the lock, including on failure.
            fcntl.flock(descriptor, fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
            yield descriptor
        except OSError:
            raise ContractError(503) from None
        finally:
            if descriptor is not None:
                os.close(descriptor)

    def write(self, locator: str, content: bytes, max_bytes: int) -> StoredFile:
        _validate_locator(locator)
        if not 0 < len(content) <= max_bytes:
            raise ContractError(503)
        with self._directory(exclusive=True) as directory:
            self._require_not_disposed(directory, locator)
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
            descriptor = os.open(locator, flags, 0o600, dir_fd=directory)
            with os.fdopen(descriptor, "wb") as stream:
                _private_regular(stream.fileno())
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.fsync(directory)
        return StoredFile(locator, hashlib.sha256(content).hexdigest(), len(content))

    def read(self, locator: str, max_bytes: int) -> bytes:
        _validate_locator(locator)
        if max_bytes <= 0:
            raise ContractError(503)
        with self._directory() as directory:
            self._require_not_disposed(directory, locator)
            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
            descriptor = os.open(locator, flags, dir_fd=directory)
            with os.fdopen(descriptor, "rb") as stream:
                metadata = _private_regular(stream.fileno())
                if not 0 < metadata.st_size <= max_bytes:
                    raise ContractError(503)
                content = stream.read(metadata.st_size + 1)
                if len(content) != metadata.st_size:
                    raise ContractError(503)
                return content

    @staticmethod
    def _require_not_disposed(directory: int, locator: str) -> None:
        try:
            os.stat(f".disposed-{locator}", dir_fd=directory, follow_symlinks=False)
        except FileNotFoundError:
            return
        raise ContractError(503)

    @staticmethod
    def _mark_disposed(directory: int, locator: str) -> None:
        marker = f".disposed-{locator}"
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        try:
            descriptor = os.open(
                marker, flags | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=directory
            )
        except FileExistsError:
            descriptor = os.open(marker, flags, dir_fd=directory)
        try:
            if _private_regular(descriptor).st_size != 0:
                raise ContractError(503)
            os.fsync(descriptor)
            os.fsync(directory)
        finally:
            os.close(descriptor)

    def delete(self, locator: str) -> None:
        _validate_locator(locator)
        with self._directory(exclusive=True) as directory:
            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
            try:
                descriptor = os.open(locator, flags, dir_fd=directory)
            except FileNotFoundError:
                self._mark_disposed(directory, locator)
                return
            try:
                _private_regular(descriptor)
                # Persist the irreversible empty marker before unlinking bytes.
                # A crash between the two steps is recoverable by repeated delete.
                self._mark_disposed(directory, locator)
                os.unlink(locator, dir_fd=directory)
                os.fsync(directory)
            finally:
                os.close(descriptor)
