"""Bounded candidate DB/WAL copies; the source is opened only with O_RDONLY.

Matching file metadata before/after copying detects concurrent changes. This
does not prove transactional consistency or decrypt/validate a native database.
Only a published lab copy may subsequently be passed to a database driver.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import stat
import time
import uuid
from typing import Iterator, Sequence

from .errors import ReaderError, SourceUnavailable, ValidationError

_NAME = re.compile(r"[A-Za-z0-9_-]{1,64}\Z", re.ASCII)
_DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


@dataclass(frozen=True, slots=True)
class Snapshot:
    directory: Path
    database: Path
    wal: Path | None
    manifest: Path


def _absolute(path: Path) -> Path:
    if not isinstance(path, Path) or not path.is_absolute() or ".." in path.parts:
        raise ValidationError(code="unsafe_snapshot_path")
    return path


@contextmanager
def _directory(path: Path, *, create: bool = False) -> Iterator[int]:
    """Walk and retain directory descriptors, never following symlinks."""
    path = _absolute(path)
    descriptor = os.open("/", _DIR_FLAGS)
    try:
        for part in path.parts[1:]:
            if create:
                try:
                    os.mkdir(part, 0o700, dir_fd=descriptor)
                except FileExistsError:
                    pass
            following = os.open(part, _DIR_FLAGS, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = following
        yield descriptor
    finally:
        os.close(descriptor)


def _overlaps(left: Path, right: Path) -> bool:
    return left == right or left in right.parents or right in left.parents


def _validate_lab(root: Path, source: Path, forbidden_roots: Sequence[Path]) -> None:
    home = Path.home()
    support = home / "Library/Application Support"
    protected = (
        Path("/Applications"), home / "Applications",
        home / "Library/Containers/com.tencent.xinWeChat",
        home / "Library/Containers/com.tencent.WeChat",
        home / "Library/Group Containers/5A4RE8SF68.com.tencent.xinWeChat",
        support / "WeChat", support / "com.tencent.xinWeChat",
        support / "TraceMemo", support / "tracememo",
        home / ".config/wechat", home / ".local/share/wechat",
        home / "Documents/WeChat Files", home / "Documents/xwechat_files",
        home / "微信机器人实验版/20261111-R7-智了",
        *(Path(item).absolute() for item in forbidden_roots),
    )
    sensitive_parts = ("WeChat-Persona-Bot", "TraceMemo", "tracememo", "com.tencent.xinWeChat", "com.tencent.WeChat", "xwechat_files")
    if root == Path("/") or root == home or any(_overlaps(root, item) for item in protected):
        raise ValidationError(code="unsafe_snapshot_path")
    if any(any(part.startswith(prefix) for prefix in sensitive_parts) for part in root.parts):
        raise ValidationError(code="unsafe_snapshot_path")
    if root == source.parent or root in source.parents or source.parent in root.parents:
        raise ValidationError(code="source_lab_overlap")


def _signature(info: os.stat_result) -> tuple[int, ...]:
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _file_info(parent_fd: int, name: str) -> os.stat_result | None:
    try:
        info = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValidationError(code="unsafe_snapshot_source")
    return info


def _check_deadline(deadline: float) -> None:
    if time.monotonic() >= deadline:
        raise SourceUnavailable(code="snapshot_deadline_exceeded")


def _copy_fd(source_fd: int, target: Path, size: int, deadline: float) -> str:
    digest = hashlib.sha256()
    descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        offset = 0
        while offset < size:
            _check_deadline(deadline)
            block = os.pread(source_fd, min(131072, size - offset), offset)
            if not block:
                raise SourceUnavailable(code="snapshot_busy")
            digest.update(block)
            position = 0
            while position < len(block):
                position += os.write(descriptor, block[position:])
            offset += len(block)
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
    return digest.hexdigest()


def create_candidate_snapshot(
    source: Path, *, lab_root: Path, name: str | None = None,
    max_bytes: int = 64 * 1024 * 1024, timeout_seconds: float = 5,
    attempts: int = 2, forbidden_roots: Sequence[Path] = (),
) -> Snapshot:
    """Copy one explicit source DB plus its WAL without source SQLite access.

    A busy source fails within the shared deadline/attempt budget. No fallback
    writes, checkpoints, key discovery or automatic production scanning exist.
    Source basenames/paths are deliberately absent from the manifest.
    """
    source, lab_root = _absolute(source), _absolute(lab_root)
    name = uuid.uuid4().hex if name is None else name
    if not isinstance(name, str) or not _NAME.fullmatch(name):
        raise ValidationError(code="invalid_snapshot_name")
    if type(max_bytes) is not int or not 1 <= max_bytes <= 2**34:
        raise ValidationError(code="invalid_snapshot_budget")
    if type(attempts) is not int or not 1 <= attempts <= 3:
        raise ValidationError(code="invalid_snapshot_attempts")
    if isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, (int, float)) or not math.isfinite(timeout_seconds) or not 0 < timeout_seconds <= 30:
        raise ValidationError(code="invalid_snapshot_timeout")
    _validate_lab(lab_root, source, forbidden_roots)
    deadline = time.monotonic() + timeout_seconds
    temporary: Path | None = None
    try:
        with _directory(source.parent) as source_dir, _directory(lab_root, create=True) as lab_dir:
            source_dir_info = os.fstat(source_dir)
            root_info = os.fstat(lab_dir)
            # Existing lab roots must already be private; never chmod callers'
            # existing directories, which could be unrelated user data.
            if root_info.st_uid != os.getuid() or root_info.st_mode & 0o077:
                raise ValidationError(code="lab_directory_not_private")
            if os.path.lexists(lab_root / name):
                raise ValidationError(code="snapshot_destination_exists")
            db_name, wal_name = source.name, source.name + "-wal"
            journal_name = source.name + "-journal"
            for attempt in range(attempts):
                _check_deadline(deadline)
                handles: list[int] = []
                temporary_name = ".building-" + uuid.uuid4().hex
                os.mkdir(temporary_name, 0o700, dir_fd=lab_dir)
                temporary = lab_root / temporary_name
                try:
                    before = {role: _file_info(source_dir, filename) for role, filename in
                              (("database", db_name), ("wal", wal_name), ("journal", journal_name))}
                    if before["database"] is None:
                        raise SourceUnavailable(code="snapshot_source_unavailable")
                    if before["journal"] is not None and before["journal"].st_size:
                        raise SourceUnavailable(code="snapshot_busy")
                    if sum(item.st_size for item in before.values() if item is not None) > max_bytes:
                        raise SourceUnavailable(code="snapshot_too_large")
                    entries = []
                    for role, filename in (("database", db_name), ("wal", wal_name)):
                        info = before[role]
                        if info is None:
                            continue
                        descriptor = os.open(filename, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=source_dir)
                        handles.append(descriptor)
                        if _signature(os.fstat(descriptor)) != _signature(info):
                            raise SourceUnavailable(code="snapshot_busy")
                        entries.append((role, descriptor, info))
                    copied = []
                    for role, descriptor, info in entries:
                        filename = "database.db" if role == "database" else "database.db-wal"
                        digest = _copy_fd(descriptor, temporary / filename, info.st_size, deadline)
                        copied.append({"role": role, "bytes": info.st_size, "sha256": digest})
                    _check_deadline(deadline)
                    for role, filename in (("database", db_name), ("wal", wal_name), ("journal", journal_name)):
                        current = _file_info(source_dir, filename)
                        if (None if current is None else _signature(current)) != (None if before[role] is None else _signature(before[role])):
                            raise SourceUnavailable(code="snapshot_busy")
                    if any(_signature(os.fstat(fd)) != _signature(info) for _, fd, info in entries):
                        raise SourceUnavailable(code="snapshot_busy")
                    with _directory(source.parent) as current_source:
                        now = os.fstat(current_source)
                        if (now.st_dev, now.st_ino) != (source_dir_info.st_dev, source_dir_info.st_ino):
                            raise SourceUnavailable(code="snapshot_busy")
                    # Re-walk the output path to detect directory replacement.
                    with _directory(lab_root) as current_lab:
                        now = os.fstat(current_lab)
                        if (now.st_dev, now.st_ino) != (root_info.st_dev, root_info.st_ino):
                            raise ValidationError(code="unsafe_snapshot_path")
                    manifest = {"format": "zhiliao_candidate_snapshot_v1", "snapshot_id": name,
                                "source_open_mode": "read_only", "metadata_stable": True,
                                "transactional_integrity": "unverified", "files": copied}
                    manifest_path = temporary / "manifest.json"
                    payload = (json.dumps(manifest, sort_keys=True, indent=2) + "\n").encode()
                    with manifest_path.open("xb") as stream:
                        os.chmod(manifest_path, 0o600)
                        stream.write(payload)
                        stream.flush()
                        os.fsync(stream.fileno())
                    if os.path.lexists(lab_root / name):
                        raise ValidationError(code="snapshot_destination_exists")
                    os.rename(temporary_name, name, src_dir_fd=lab_dir, dst_dir_fd=lab_dir)
                    temporary = None
                    os.fsync(lab_dir)
                    directory = lab_root / name
                    return Snapshot(directory, directory / "database.db",
                                    directory / "database.db-wal" if before["wal"] is not None else None,
                                    directory / "manifest.json")
                except SourceUnavailable as exc:
                    if exc.code != "snapshot_busy" or attempt == attempts - 1:
                        raise
                finally:
                    for descriptor in handles:
                        os.close(descriptor)
                    if temporary is not None:
                        shutil.rmtree(temporary.name, dir_fd=lab_dir)
                        temporary = None
        raise SourceUnavailable(code="snapshot_busy")
    except ReaderError:
        raise
    except OSError:
        raise SourceUnavailable(code="snapshot_source_or_lab_unavailable") from None
