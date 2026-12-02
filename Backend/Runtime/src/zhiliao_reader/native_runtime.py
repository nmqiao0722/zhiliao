"""Independent, read-only runtime for explicit native-profile snapshots.

Only the R8 profile and its own Keychain service are used. Every provider is a
new, bounded generation of disposable copies. No sender, legacy key import,
third-party API, shared runtime lock, or persistent source SQLite handle exists.
"""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
import math
import os
from pathlib import Path
import plistlib
import re
import stat
import subprocess
import tempfile
import threading
import time
from types import MappingProxyType
from typing import Callable

from .cipher_driver import CtypesSQLCipherFactory
from .errors import AccountMismatch, ReaderError, SourceUnavailable, ValidationError
from .keyvault import IndependentKeyVault, SERVICE
from .models import validate_identifier
from .native_source import NativeSchemaProfile, NativeSnapshotDataSource
from .snapshot import create_candidate_snapshot
from .sqlite_reader import SnapshotShard

_MAX_PROFILE = 262144
_MAX_COPY = 512 * 1024 * 1024
_MAX_FILE = 256 * 1024 * 1024
_WECHAT_VERSION, _CIPHER_VERSION = "4.1.15", "4.20.0"


def _signature(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _path(path: Path) -> Path:
    if not isinstance(path, Path) or not path.is_absolute() or ".." in path.parts or "\0" in str(path):
        raise ValidationError(code="unsafe_native_runtime_path")
    try:
        if any(item.is_symlink() for item in (path, *path.parents)):
            raise ValidationError(code="unsafe_native_runtime_path")
    except OSError:
        raise SourceUnavailable(code="native_runtime_path_unavailable") from None
    return path


def _lab_path(path: Path) -> Path:
    path = _path(path)
    home = Path.home()
    protected = (Path("/Applications"), home / "Applications", home / "Library/Containers",
                 home / "Library/Group Containers", home / "微信机器人实验版/20261111-R7-智了")
    if path in (Path("/"), home) or any(path == item or path in item.parents or item in path.parents for item in protected):
        raise ValidationError(code="unsafe_native_runtime_lab")
    if any(part.casefold().startswith(("tracememo", "wechat-persona-bot", "xwechat_files")) for part in path.parts):
        raise ValidationError(code="unsafe_native_runtime_lab")
    return path


@contextmanager
def _private_directory(path: Path):
    """Create private descendants while retaining a no-symlink directory fd."""
    _path(path)
    descriptor = os.open("/", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for part in path.parts[1:]:
            try:
                os.mkdir(part, 0o700, dir_fd=descriptor)
            except FileExistsError:
                pass
            following = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = following
        info = os.fstat(descriptor)
        if info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValidationError(code="native_runtime_scratch_not_private")
        yield descriptor
    except OSError:
        raise SourceUnavailable(code="native_runtime_scratch_unavailable") from None
    finally:
        os.close(descriptor)


def _stage_library(source: Path, lab_root: Path, expected: str):
    # The source may be a read-only signed application asset. Only its verified
    # independent private copy is ever passed to the dynamic library loader.
    if any(part.casefold().startswith(("tracememo", "wechat-persona-bot")) for part in source.parts):
        raise ValidationError(code="native_runtime_library_not_independent")
    payload, original_signature = _read_file(source, 16 * 1024 * 1024)
    if hashlib.sha256(payload).hexdigest() != expected:
        raise ValidationError(code="native_runtime_library_mismatch")
    native = lab_root / "native"
    staged = native / ("libsqlcipher-" + expected + ".dylib")
    with _private_directory(native) as directory:
        descriptor, created = None, False
        try:
            try:
                descriptor = os.open(staged.name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=directory)
                created = True
            except FileExistsError:
                pass
            if descriptor is not None:
                position = 0
                while position < len(payload):
                    written = os.write(descriptor, payload[position:position + 131072])
                    if written <= 0:
                        raise SourceUnavailable(code="native_runtime_library_stage_failed")
                    position += written
                os.fsync(descriptor)
                os.close(descriptor)
                descriptor = None
                os.fsync(directory)
            info = os.stat(staged.name, dir_fd=directory, follow_symlinks=False)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o600:
                raise ValidationError(code="unsafe_native_runtime_library_copy")
            copied, signature = _read_file(staged, 16 * 1024 * 1024, private=True)
            after, after_signature = _read_file(source, 16 * 1024 * 1024)
            if (hashlib.sha256(copied).hexdigest() != expected or hashlib.sha256(after).hexdigest() != expected
                    or original_signature != after_signature or _signature(info) != signature):
                raise ValidationError(code="native_runtime_library_mismatch")
            return staged, signature
        except BaseException:
            if created:
                try:
                    os.unlink(staged.name, dir_fd=directory)
                except OSError:
                    pass
            raise
        finally:
            if descriptor is not None:
                os.close(descriptor)


def _read_file(path: Path, maximum: int, *, private: bool = False):
    _path(path)
    descriptor = None
    try:
        before = path.lstat()
        if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or not 0 < before.st_size <= maximum:
            raise ValidationError(code="unsafe_native_runtime_file")
        if private and (before.st_uid != os.getuid() or before.st_mode & 0o077):
            raise ValidationError(code="native_profile_not_private")
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        if _signature(before) != _signature(os.fstat(descriptor)):
            raise SourceUnavailable(code="native_runtime_file_changed")
        chunks, remaining = [], before.st_size
        while remaining:
            block = os.read(descriptor, min(remaining, 131072))
            if not block:
                raise SourceUnavailable(code="native_runtime_file_changed")
            chunks.append(block)
            remaining -= len(block)
        if _signature(before) != _signature(os.fstat(descriptor)) or _signature(before) != _signature(path.lstat()):
            raise SourceUnavailable(code="native_runtime_file_changed")
        return b"".join(chunks), _signature(before)
    except OSError:
        raise SourceUnavailable(code="native_runtime_file_unavailable") from None
    finally:
        if descriptor is not None:
            os.close(descriptor)


def _profile(profile_dir: Path):
    profile_dir = _path(profile_dir)
    try:
        info = profile_dir.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValidationError(code="native_profile_not_private")
        payload, signature = _read_file(profile_dir / "native-profile.json", _MAX_PROFILE, private=True)
        value = json.loads(payload)
        required = {"version", "account_root", "account_id", "key_mode", "key_service", "library_sha256", "wechat_version", "cipher_version", "selected_contacts", "read_only", "automatic_reply_enabled"}
        if not isinstance(value, dict) or set(value) != required or type(value["version"]) is not int or value["version"] != 1:
            raise ValueError
        self_id = validate_identifier(value["account_id"])
        root = _path(Path(value["account_root"]))
        if root.name != self_id and not root.name.startswith(self_id + "_"):
            raise AccountMismatch(code="native_runtime_account_root_mismatch")
        if value["key_mode"] != "binary_passphrase32" or value["key_service"] != SERVICE or value["read_only"] is not True or value["automatic_reply_enabled"] is not False:
            raise ValueError
        if not isinstance(value["library_sha256"], str) or not re.fullmatch(r"[0-9a-f]{64}", value["library_sha256"]):
            raise ValueError
        if value["wechat_version"] != _WECHAT_VERSION or value["cipher_version"] != _CIPHER_VERSION:
            raise ValueError
        selection = value["selected_contacts"]
        if not isinstance(selection, dict) or set(selection) != {"version", "account", "talkers", "since"} or type(selection["version"]) is not int or selection["version"] != 1 or selection["account"] != hashlib.sha256(self_id.encode()).hexdigest():
            raise ValueError
        talkers, since = selection["talkers"], selection["since"]
        if not isinstance(talkers, list) or len(talkers) > 2000 or len(set(talkers)) != len(talkers) or not isinstance(since, dict) or set(since) != set(talkers):
            raise ValueError
        for talker in talkers:
            validate_identifier(talker)
            if talker == self_id or talker.endswith("@chatroom"):
                raise ValueError
            stamp = since[talker]
            if type(stamp) not in (int, float) or not math.isfinite(stamp) or not 0 < stamp < 1e12:
                raise ValueError
        return value, signature
    except ReaderError:
        raise
    except (OSError, ValueError, TypeError, KeyError):
        raise ValidationError(code="native_runtime_profile_invalid") from None


def _attestation(profile_dir: Path, profile):
    path = _path(profile_dir / "native-attestation.json")
    try:
        path.lstat()
    except FileNotFoundError:
        return None, None
    except OSError:
        raise SourceUnavailable(code="native_runtime_attestation_unavailable") from None
    try:
        payload, signature = _read_file(path, _MAX_PROFILE, private=True)
        value = json.loads(payload)
        required = {"version", "account_sha256", "library_sha256", "wechat_version", "cipher_version", "private_mute", "identity_mapping"}
        if (not isinstance(value, dict) or set(value) != required or type(value["version"]) is not int or value["version"] != 1
                or value["account_sha256"] != hashlib.sha256(profile["account_id"].encode()).hexdigest()
                or any(value[key] != profile[key] for key in ("library_sha256", "wechat_version", "cipher_version"))):
            raise ValueError
        mute, identity = value["private_mute"], value["identity_mapping"]
        if (not isinstance(mute, dict) or set(mute) != {"verified", "mask", "samples", "muted", "unmuted", "provenance"}
                or type(mute["verified"]) is not bool or type(mute["mask"]) is not int or mute["mask"] != 512
                or mute["provenance"] != "user_confirmed_and_sidebar_observed"):
            raise ValueError
        if (not isinstance(identity, dict) or set(identity) != {"verified", "samples", "incoming", "outgoing", "contacts", "mismatches"}
                or type(identity["verified"]) is not bool):
            raise ValueError
        for values, names in ((mute, ("samples", "muted", "unmuted")),
                              (identity, ("samples", "incoming", "outgoing", "contacts", "mismatches"))):
            if any(type(values[name]) is not int or not 0 <= values[name] <= 10_000_000 for name in names):
                raise ValueError
        value["private_mute"], value["identity_mapping"] = MappingProxyType(mute), MappingProxyType(identity)
        return MappingProxyType(value), signature
    except ReaderError:
        raise
    except (OSError, ValueError, TypeError, KeyError):
        raise ValidationError(code="native_runtime_attestation_invalid") from None


class _DeadlineConnection:
    def __init__(self, connection, deadline, clock):
        self._connection, self._deadline, self._clock = connection, deadline, clock

    def execute(self, *args, **kwargs):
        remaining = self._deadline - self._clock()
        if remaining <= 0:
            raise SourceUnavailable(code="native_runtime_deadline_exceeded")
        # The explicit native driver checks this per-query timeout from its C
        # progress callback. A query cannot retain the original longer budget.
        if hasattr(self._connection, "_timeout"):
            self._connection._timeout = min(self._connection._timeout, remaining)
        result = self._connection.execute(*args, **kwargs)
        if self._clock() >= self._deadline:
            raise SourceUnavailable(code="native_runtime_deadline_exceeded")
        return result

    def close(self):
        self._connection.close()


class _DeadlineFactory:
    def __init__(self, factory, deadline, clock):
        self._factory, self._deadline, self._clock = factory, deadline, clock
        self.library = factory.library

    def __call__(self, path):
        remaining = self._deadline - self._clock()
        if remaining <= 0:
            raise SourceUnavailable(code="native_runtime_deadline_exceeded")
        if hasattr(self._factory, "_timeout"):
            self._factory._timeout = min(self._factory._timeout, remaining)
        connection = self._factory(path)
        if self._clock() >= self._deadline:
            connection.close()
            raise SourceUnavailable(code="native_runtime_deadline_exceeded")
        return _DeadlineConnection(connection, self._deadline, self._clock)


class ManagedNativeProvider:
    """A fresh provider owns its copies until close; never refreshes in place."""
    def __init__(self, runtime, source, temporary, deadline):
        self._runtime, self._source, self._temporary = runtime, source, temporary
        self._deadline, self._closed = deadline, False

    @property
    def automatic_reply_ready(self):
        return False

    def _call(self, name, *args, **kwargs):
        if self._closed:
            raise SourceUnavailable(code="native_provider_closed")
        try:
            self._runtime._check(self._deadline)
            result = getattr(self._source, name)(*args, **kwargs)
            self._runtime._check(self._deadline)
            return result
        except BaseException:
            self._runtime._read_ready = False
            try:
                self.close()
            except Exception:
                pass
            raise

    def health(self): return self._call("health")
    def list_contacts(self): return self._call("list_contacts")
    def raw_contact_candidates(self): return self._call("raw_contact_candidates")
    def recent_talkers(self, limit=100): return self._call("recent_talkers", limit)
    def read_native_records(self, talker, start_ms, end_ms, *, max_rows=5000):
        return self._call("read_native_records", talker, start_ms, end_ms, max_rows=max_rows)
    def read_messages(self, talker, start_ms, end_ms, limit=200, cursor=None):
        return self._call("read_messages", talker, start_ms, end_ms, limit, cursor)

    def close(self):
        if self._closed:
            return
        self._closed = True
        try:
            close = getattr(self._source, "close", None)
            if close is not None:
                close()
        finally:
            try:
                self._temporary.cleanup()
            finally:
                self._runtime._providers.discard(self)
                self._source = None

    cancel = close

    def __enter__(self): return self
    def __exit__(self, *_): self.close()


class NativeRuntime:
    """One independent read-only account session. Keychain is loaded once."""
    def __init__(self, profile_dir: Path, *, lab_root: Path, library_path: Path,
                 vault_factory: Callable = IndependentKeyVault, environment_probe: Callable | None = None,
                 source_factory: Callable = NativeSnapshotDataSource,
                 connection_factory_factory: Callable = CtypesSQLCipherFactory,
                 snapshot_factory: Callable = create_candidate_snapshot,
                 clock: Callable[[], float] = time.monotonic, selected_only: bool = False):
        self._closed, self._providers, self._key, self._read_ready = False, set(), None, False
        self._selected_only = selected_only is True
        self._startup_read_verified = False
        self._acquisition_lock = threading.Lock()
        self.profile_dir, self.lab_root = _path(profile_dir), _lab_path(lab_root)
        supplied_library = _path(library_path)
        data, self._profile_signature = _profile(self.profile_dir)
        selection = data["selected_contacts"]
        data["selected_contacts"] = MappingProxyType({**selection, "talkers": tuple(selection["talkers"]),
                                                       "since": MappingProxyType(dict(selection["since"]))})
        self.profile = MappingProxyType(data)
        self.account_id = data["account_id"]
        self.account_root = Path(data["account_root"])
        if self.lab_root == self.account_root or self.lab_root in self.account_root.parents or self.account_root in self.lab_root.parents:
            raise ValidationError(code="native_runtime_source_lab_overlap")
        self.selected_talkers = tuple(data["selected_contacts"]["talkers"])
        self.selected_since = MappingProxyType(dict(data["selected_contacts"]["since"]))
        self._attestation, self._attestation_signature = _attestation(self.profile_dir, data)
        mute = self._attestation["private_mute"] if self._attestation else {}
        identity = self._attestation["identity_mapping"] if self._attestation else {}
        self._identity_mapping_verified = (identity.get("verified") is True and identity.get("incoming", 0) > 0
            and identity.get("outgoing", 0) > 0 and identity.get("contacts", 0) >= 2
            and identity.get("samples", 0) >= identity.get("incoming", 0) + identity.get("outgoing", 0)
            and identity.get("mismatches") == 0)
        self._schema_profile = NativeSchemaProfile(self.account_id, data["wechat_version"], data["cipher_version"], data["library_sha256"],
            account_root_verified=True, filehelper_sender_id=self.account_id, filehelper_outgoing_count=1,
            private_mute_mask=mute.get("mask"), mute_attestation_verified=mute.get("verified", False),
            mute_attestation_samples=mute.get("samples", 0), mute_attestation_true=mute.get("muted", 0),
            mute_attestation_false=mute.get("unmuted", 0), identity_mapping_compatible=self._identity_mapping_verified)
        self._environment_probe, self._clock = environment_probe, clock
        self._source_factory, self._connection_factory_factory, self._snapshot_factory = source_factory, connection_factory_factory, snapshot_factory
        with _private_directory(self.lab_root):
            pass
        self.library_path, self._library_signature = _stage_library(supplied_library, self.lab_root, data["library_sha256"])
        self._environment = self._probe_environment()
        try:
            key = vault_factory(self.account_root, self.account_id).load()
            if not isinstance(key, (bytes, bytearray)) or len(key) != 32:
                raise SourceUnavailable(code="native_runtime_key_unverified")
            self._key = bytes(key)
            if self._probe_environment() != self._environment:
                raise AccountMismatch(code="native_runtime_login_changed")
        except BaseException as exc:
            self._key = None
            if not isinstance(exc, Exception):
                raise
            if isinstance(exc, ReaderError):
                raise
            raise SourceUnavailable(code="native_runtime_key_unavailable") from None

    def __repr__(self):
        return "<NativeRuntime read_only=True selected_count=" + str(len(self.selected_talkers)) + ">"

    @property
    def automatic_reply_ready(self):
        # A profile or persisted attestation can never establish a fresh send.
        return False

    @property
    def startup_prerequisites_ready(self):
        # A failed disposable background read cannot revoke the same pinned
        # session's successful startup verification. Fresh account/context and
        # nonce checks still gate every send; this property authorizes none.
        startup_read = self._read_ready or (self._selected_only and self._startup_read_verified)
        return bool(startup_read and (self._selected_only or self._schema_profile.private_mute_verified)
                    and self._identity_mapping_verified and self.identity_guard(self.account_id))

    @property
    def readiness(self):
        identity = self.identity_guard(self.account_id)
        ready = self._read_ready and identity
        startup_read = self._read_ready or (self._selected_only and self._startup_read_verified)
        return MappingProxyType({"read_ready": ready,
                                 "startup_prerequisites_ready": bool(identity and startup_read and (self._selected_only or self._schema_profile.private_mute_verified) and self._identity_mapping_verified),
                                 "automatic_reply_ready": False})

    def _probe_environment(self, timeout=1.0):
        if self._environment_probe is not None:
            value = self._environment_probe()
            if value is None or value is False:
                raise AccountMismatch(code="native_runtime_login_unverified")
            return value
        try:
            process = subprocess.run(["/usr/bin/pgrep", "-x", "WeChat"], capture_output=True, text=True, timeout=max(0.001, min(timeout, 1)), check=False)
            pids = process.stdout.split()
            if process.returncode != 0 or len(pids) != 1 or not pids[0].isdigit():
                raise ValueError
            config = Path.home() / "Library/Containers/com.tencent.xinWeChat/Data/Documents/xwechat_files/all_users/config/global_config"
            content, _ = _read_file(config, 4 * 1024 * 1024)
            metadata, _ = _read_file(Path("/Applications/WeChat.app/Contents/Info.plist"), 1024 * 1024)
            if plistlib.loads(metadata).get("CFBundleShortVersionString") != self.profile["wechat_version"]:
                raise ValueError
            return (pids[0], hashlib.sha256(content).digest())
        except ReaderError:
            raise
        except subprocess.TimeoutExpired:
            # A caller can reach the process probe with milliseconds left.
            # Running out of read time does not prove the login changed.
            raise SourceUnavailable(code="native_runtime_deadline_exceeded") from None
        except Exception:
            raise AccountMismatch(code="native_runtime_login_unverified") from None

    def _check(self, deadline=None):
        if self._closed or self._key is None:
            raise SourceUnavailable(code="native_runtime_closed")
        remaining = None if deadline is None else deadline - self._clock()
        if remaining is not None and remaining <= 0:
            raise SourceUnavailable(code="native_runtime_deadline_exceeded")
        try:
            profile_file = _path(self.profile_dir / "native-profile.json")
            info = profile_file.lstat()
            if _signature(info) != self._profile_signature or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise AccountMismatch(code="native_runtime_profile_changed")
            try:
                attestation_info = _path(self.profile_dir / "native-attestation.json").lstat()
                attestation_signature = _signature(attestation_info)
                if not stat.S_ISREG(attestation_info.st_mode) or attestation_info.st_nlink != 1:
                    raise AccountMismatch(code="native_runtime_attestation_changed")
            except FileNotFoundError:
                attestation_signature = None
            if attestation_signature != self._attestation_signature:
                raise AccountMismatch(code="native_runtime_attestation_changed")
            if _signature(_path(self.library_path).lstat()) != self._library_signature:
                raise SourceUnavailable(code="native_runtime_library_changed")
        except OSError:
            raise SourceUnavailable(code="native_runtime_configuration_unavailable") from None
        if self._probe_environment(1 if remaining is None else remaining) != self._environment:
            raise AccountMismatch(code="native_runtime_login_changed")
        if deadline is not None and self._clock() >= deadline:
            raise SourceUnavailable(code="native_runtime_deadline_exceeded")

    def identity_guard(self, expected_id: str) -> bool:
        if expected_id != self.account_id:
            return False
        try:
            self._check()
            return True
        except ReaderError:
            return False

    def _inventory(self):
        storage = self.account_root / "db_storage"
        paths = [("contacts", storage / "contact/contact.db"), ("sessions", storage / "session/session.db")]
        message_dir = _path(storage / "message")
        try:
            with os.scandir(message_dir) as entries:
                for index, item in enumerate(entries):
                    if index >= 256:
                        raise SourceUnavailable(code="native_runtime_inventory_budget")
                    if re.fullmatch(r"message_[0-9]+\.db", item.name):
                        if item.is_symlink() or not item.is_file(follow_symlinks=False):
                            raise ValidationError(code="unsafe_native_runtime_source")
                        paths.append((item.name[:-3], Path(item.path)))
        except OSError:
            raise SourceUnavailable(code="native_runtime_inventory_unavailable") from None
        if not 3 <= len(paths) <= 16:
            raise SourceUnavailable(code="native_runtime_inventory_unverified")
        return paths[:2] + sorted(paths[2:], key=lambda item: int(item[0].split("_")[-1]))

    def provider_factory(self, timeout=15):
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(timeout) or not 0 < timeout <= 60:
            raise ValidationError(code="invalid_native_runtime_timeout")
        deadline = self._clock() + timeout
        self._check(deadline)
        remaining = deadline - self._clock()
        if remaining <= 0 or not self._acquisition_lock.acquire(timeout=remaining):
            raise SourceUnavailable(code="native_runtime_deadline_exceeded")
        try:
            # Copying complete generations concurrently competes with the live
            # DB/WAL writer and can invalidate every caller's metadata check.
            # Keep initial health in the same acquisition, then release before
            # callers read their independent copies or invoke a model.
            return self._acquire_provider(deadline)
        finally:
            self._acquisition_lock.release()

    def _acquire_provider(self, deadline):
        self._check(deadline)
        paths, reserved = self._inventory(), 0
        sizes = []
        for _, path in paths:
            size = 0
            _path(path)
            for candidate in (path, Path(str(path) + "-wal"), Path(str(path) + "-journal")):
                try:
                    info = candidate.lstat()
                except FileNotFoundError:
                    if candidate == path:
                        raise SourceUnavailable(code="native_runtime_source_missing") from None
                    continue
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                    raise ValidationError(code="unsafe_native_runtime_source")
                size += info.st_size
            if not 0 < size <= _MAX_FILE:
                raise SourceUnavailable(code="native_runtime_file_budget")
            reserved += size
            if reserved > _MAX_COPY:
                raise SourceUnavailable(code="native_runtime_copy_budget")
            sizes.append(size)
        # Always one attempt: receipt callers and normal reads share a strictly
        # bounded acquisition path. A later caller can acquire a fresh provider.
        private = _path(self.lab_root / "var")
        try:
            with _private_directory(private):
                temporary = tempfile.TemporaryDirectory(prefix="native-runtime-", dir=private)
        except OSError:
            raise SourceUnavailable(code="native_runtime_scratch_unavailable") from None
        source, managed = None, None
        try:
            shards = []
            copied_bytes = 0
            for (role, path), size in zip(paths, sizes):
                self._check(deadline)
                reserved -= size
                # Inventory sizes are a baseline, not a cap on a live WAL.
                # Give this DB/WAL room to grow without spending bytes already
                # copied or reserved for sources that still need to be copied.
                budget = min(_MAX_FILE, _MAX_COPY - copied_bytes - reserved)
                copied = self._snapshot_factory(path, lab_root=Path(temporary.name), name=role,
                    max_bytes=budget, attempts=1, timeout_seconds=min(30, max(0.001, deadline - self._clock())))
                actual = sum(item.lstat().st_size for item in (copied.database, copied.wal) if item is not None)
                if not 0 < actual <= _MAX_FILE:
                    raise SourceUnavailable(code="native_runtime_file_budget")
                copied_bytes += actual
                if copied_bytes + reserved > _MAX_COPY:
                    raise SourceUnavailable(code="native_runtime_copy_budget")
                shards.append(SnapshotShard(copied.database, role))
            self._check(deadline)
            connection_factory = self._connection_factory_factory(self.library_path, lab_root=self.lab_root, key=self._key,
                key_mode="binary_passphrase32", timeout=min(2, max(0.001, deadline - self._clock())))
            source = self._source_factory(self.account_id, shards[0], shards[1], shards[2:], lab_root=self.lab_root,
                connection_factory=_DeadlineFactory(connection_factory, deadline, self._clock), profile=self._schema_profile,
                kind_by_talker=({"filehelper": "private"} if self._selected_only else
                               {talker: "private" for talker in (*self.selected_talkers, "filehelper")}),
                **({"discover_private_contacts": True} if self._selected_only else {}))
            managed = ManagedNativeProvider(self, source, temporary, deadline)
            self._providers.add(managed)
            managed.health()
            self._read_ready = True
            self._startup_read_verified = True
            return managed
        except BaseException as exc:
            self._read_ready = False
            try:
                if managed is not None:
                    managed.close()
                else:
                    try:
                        if source is not None:
                            source.close()
                    finally:
                        temporary.cleanup()
            except Exception:
                pass
            if not isinstance(exc, Exception):
                raise
            if isinstance(exc, ReaderError):
                raise
            raise SourceUnavailable(code="native_runtime_provider_unavailable") from None

    def close(self):
        if self._closed:
            return
        self._closed = True
        self._read_ready = False
        self._startup_read_verified = False
        try:
            for provider in tuple(self._providers):
                try:
                    provider.close()
                except Exception:
                    pass
        finally:
            self._key = None

    cancel = close

    def __enter__(self): return self
    def __exit__(self, *_): self.close()
