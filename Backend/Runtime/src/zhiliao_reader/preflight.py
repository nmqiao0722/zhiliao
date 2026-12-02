"""Content-free, explicitly scoped environment checks for the reader lab.

No source discovery, SQL connection, driver import, key lookup, or network I/O
occurs here. A non-SQLite header is classified as unknown, not proof that a
particular encryption format or key works. Reports contain aggregate counts.
"""

from __future__ import annotations

import importlib.util
import hashlib
import json
import os
from pathlib import Path
import platform
import plistlib
import re
import sqlite3
import stat
from typing import Sequence

from .errors import ValidationError

_SQLITE_HEADER = b"SQLite format 3\x00"
_VERSION = re.compile(r"[0-9]{1,8}(?:\.[0-9]{1,8}){0,7}\Z", re.ASCII)
_MAX_PATHS = 1024


def _signature(info: os.stat_result) -> tuple[int, ...]:
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _checked_path(path: Path) -> os.stat_result:
    """Reject symlinks in every supplied component, including the final file."""
    if not isinstance(path, Path) or not path.is_absolute() or ".." in path.parts:
        raise OSError("unsafe source path")
    current = Path(path.anchor)
    info = current.lstat()
    for index, part in enumerate(path.parts[1:]):
        current = current / part
        info = current.lstat()
        if stat.S_ISLNK(info.st_mode):
            raise OSError("unsafe source path")
        if index < len(path.parts) - 2 and not stat.S_ISDIR(info.st_mode):
            raise OSError("unsafe source path")
    if not stat.S_ISREG(info.st_mode):
        raise OSError("source is not a regular file")
    return info


def _read_prefix(path: Path, count: int) -> bytes:
    """Open read-only; validate pathname and descriptor before and after read."""
    before = _checked_path(path)
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | getattr(os, "O_CLOEXEC", 0)
    fd = os.open(path, flags)
    try:
        opened = os.fstat(fd)
        if not stat.S_ISREG(opened.st_mode) or _signature(before) != _signature(opened):
            raise OSError("source changed")
        data = os.read(fd, count)
        after = _checked_path(path)
        if _signature(opened) != _signature(os.fstat(fd)) or _signature(opened) != _signature(after):
            raise OSError("source changed")
        return data
    finally:
        os.close(fd)


def _sidecar(path: Path) -> str:
    try:
        info = _checked_path(path)
    except FileNotFoundError:
        return "absent"
    except (OSError, ValueError):
        return "unsafe"
    return "nonempty" if info.st_size else "empty"


def _driver_available(name: str) -> bool:
    # Top-level find_spec avoids importing either optional database driver.
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, AttributeError, ValueError):
        return False


def _wechat_metadata(app: Path | None) -> dict[str, str]:
    if app is None:
        return {"status": "not_requested"}
    try:
        if not isinstance(app, Path):
            raise OSError("invalid app path")
        path = app / "Contents" / "Info.plist"
        info = _checked_path(path)
        if info.st_size > 1_048_576:
            raise OSError("metadata too large")
        payload = plistlib.loads(_read_prefix(path, 1_048_577))
        version, build = payload.get("CFBundleShortVersionString"), payload.get("CFBundleVersion")
        if not all(isinstance(value, str) and _VERSION.fullmatch(value) for value in (version, build)):
            raise OSError("invalid app metadata")
        return {"status": "available", "version": version, "build": build}
    except (OSError, ValueError, TypeError, AttributeError, plistlib.InvalidFileException):
        return {"status": "unavailable"}


def build_preflight(
    source_paths: Sequence[Path] = (), *, wechat_app: Path | None = None,
    native_library: Path | None = None, native_manifest: Path | None = None,
    lab_root: Path | None = None,
) -> dict:
    """Inspect at most 16 bytes per explicitly supplied candidate DB.

    Absolute paths without symlink components are required. Callers may resolve
    a known system alias before choosing a path; this function never follows it.
    Missing files, unsafe paths and changing files count as unreadable. No raw
    path, database header, identifier, key, or exception text reaches the report.
    The result is a capability inventory, never authorization to cut over.
    """
    if isinstance(source_paths, (str, bytes, Path)) or not isinstance(source_paths, Sequence):
        raise ValidationError(code="invalid_preflight_sources")
    if len(source_paths) > _MAX_PATHS or any(not isinstance(item, Path) for item in source_paths):
        raise ValidationError(code="invalid_preflight_sources")
    counts = {
        "requested": len(source_paths), "sqlite3": 0,
        "encrypted_or_unknown": 0, "unreadable": 0,
        "wal_present": 0, "wal_nonempty": 0,
        "journal_present": 0, "journal_nonempty": 0,
        "unsafe_sidecar": 0,
    }
    for path in source_paths:
        try:
            header = _read_prefix(path, 16)
        except (OSError, ValueError):
            counts["unreadable"] += 1
            continue
        counts["sqlite3" if header == _SQLITE_HEADER else "encrypted_or_unknown"] += 1
        for suffix, role in (("-wal", "wal"), ("-journal", "journal")):
            state = _sidecar(Path(str(path) + suffix))
            if state == "unsafe":
                counts["unsafe_sidecar"] += 1
            elif state != "absent":
                counts[role + "_present"] += 1
                counts[role + "_nonempty"] += state == "nonempty"
    drivers = {name: _driver_available(name) for name in ("sqlcipher3", "pysqlcipher3")}
    native = {"status": "not_requested"}
    if any(item is not None for item in (native_library, native_manifest, lab_root)):
        if not all(isinstance(item, Path) for item in (native_library, native_manifest, lab_root)):
            raise ValidationError(code="invalid_native_capability_request")
        native = _native_artifact(native_library, native_manifest, lab_root)
    blockers = ["native_schema_pending_validation"]
    if counts["encrypted_or_unknown"]:
        blockers.append("encrypted_read_unverified")
    if not any(drivers.values()) and native["status"] != "artifact_verified":
        blockers.append("sqlcipher_driver_unavailable")
    if counts["unreadable"]:
        blockers.append("candidate_unreadable")
    if counts["unsafe_sidecar"]:
        blockers.append("unsafe_sidecar")
    return {
        "report_version": 1,
        "mode": "metadata_only",
        "native_ready": False,
        "environment": {
            "system": platform.system(), "architecture": platform.machine(),
            "sqlite_version": sqlite3.sqlite_version,
            "optional_driver_available": drivers,
            "independent_native_driver": native,
        },
        "wechat": _wechat_metadata(wechat_app),
        "candidates": counts,
        "blockers": blockers,
    }


def _native_artifact(library: Path, manifest: Path, lab_root: Path) -> dict:
    """Check an explicit lab artifact, without loading code or opening a DB."""
    try:
        if not lab_root.is_absolute() or ".." in lab_root.parts or any(item.is_symlink() for item in (lab_root, *lab_root.parents)):
            raise ValueError
        if any(not path.is_relative_to(lab_root) or path == lab_root for path in (library, manifest)):
            raise ValueError
        data = json.loads(_read_prefix(manifest, 65537))
        info = _checked_path(library)
        if info.st_nlink != 1 or not 1 <= info.st_size <= 16 * 1024 * 1024:
            raise ValueError
        # Keep the checked read bounded and verify its descriptor/path metadata.
        blob = _read_prefix(library, info.st_size + 1)
        if len(blob) != info.st_size or hashlib.sha256(blob).hexdigest() != data["library_sha256"]:
            raise ValueError
        if data.get("scope") != "lab_only" or data.get("global_install") is not False or data.get("tracememo_linkage") is not False or data.get("architecture") != platform.machine():
            raise ValueError
        version, revision = data["version"], data["revision"]
        if not isinstance(version, str) or not _VERSION.fullmatch(version) or not isinstance(revision, str) or not re.fullmatch(r"[0-9a-f]{40}", revision):
            raise ValueError
        return {"status": "artifact_verified", "version": version, "revision": revision,
                "tracememo_linkage": False, "global_install": False,
                "live_database_validation": "pending"}
    except (OSError, ValueError, TypeError, KeyError):
        return {"status": "artifact_unverified"}
