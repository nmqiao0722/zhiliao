"""Small, explicit SQLCipher C API reader for independent lab snapshots.

Only the supplied lab-local library is loaded. There is no driver discovery,
keychain access, TraceMemo linkage, source database discovery or writable API.
"""
from __future__ import annotations

import ctypes as C
import math
import os
from pathlib import Path
import stat
import time

from .errors import SourceUnavailable, ValidationError

SQLITE_OK, SQLITE_ROW, SQLITE_DONE = 0, 100, 101
SQLITE_BUSY, SQLITE_LOCKED, SQLITE_INTERRUPT = 5, 6, 9
SQLITE_OPEN_READONLY = 1
SQLITE_OPEN_FULLMUTEX = 0x10000
SQLITE_OPEN_PRIVATECACHE = 0x40000
SQLITE_TRANSIENT = C.c_void_p(-1)
_AUTHORIZE = C.CFUNCTYPE(C.c_int, C.c_void_p, C.c_int, C.c_char_p, C.c_char_p, C.c_char_p, C.c_char_p)
_PROGRESS = C.CFUNCTYPE(C.c_int, C.c_void_p)


def _path(path: Path, root: Path, *, independent: bool = True) -> Path:
    if not isinstance(path, Path) or not path.is_absolute() or ".." in path.parts or "\0" in str(path):
        raise ValidationError(code="invalid_cipher_path")
    if path == root or not path.is_relative_to(root):
        raise ValidationError(code="cipher_path_outside_lab")
    try:
        for current in (path, *path.parents):
            if current.is_symlink():
                raise ValidationError(code="unsafe_cipher_path")
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or (independent and info.st_nlink != 1):
            raise ValidationError(code="unsafe_cipher_path")
    except OSError:
        raise SourceUnavailable(code="cipher_file_unavailable") from None
    return path


def _root(path: Path) -> Path:
    if not isinstance(path, Path) or not path.is_absolute() or ".." in path.parts:
        raise ValidationError(code="invalid_cipher_lab_root")
    home = Path.home()
    forbidden = (Path("/Applications"), home / "Applications", home / "Library/Containers",
                 home / "Library/Group Containers", home / "微信机器人实验版/20261111-R7-智了")
    if any(path == item or path in item.parents or item in path.parents for item in forbidden):
        raise ValidationError(code="unsafe_cipher_lab_root")
    if any(part.startswith(("WeChat-Persona-Bot", "TraceMemo", "tracememo", "xwechat_files")) for part in path.parts):
        raise ValidationError(code="unsafe_cipher_lab_root")
    try:
        if not path.is_dir() or any(item.is_symlink() for item in (path, *path.parents)):
            raise ValueError
    except (OSError, ValueError):
        raise ValidationError(code="invalid_cipher_lab_root") from None
    return path


class SQLCipherLibrary:
    """Bound C functions; this class does not open a database."""
    def __init__(self, library_path: Path, *, lab_root: Path) -> None:
        self.lab_root = _root(lab_root)
        self.path = _path(library_path, self.lab_root)
        try:
            lib = C.CDLL(str(self.path), mode=os.RTLD_LOCAL)
            definitions = {
                "sqlite3_open_v2": (C.c_int, [C.c_char_p, C.POINTER(C.c_void_p), C.c_int, C.c_char_p]),
                "sqlite3_close_v2": (C.c_int, [C.c_void_p]),
                "sqlite3_key": (C.c_int, [C.c_void_p, C.c_void_p, C.c_int]),
                "sqlite3_busy_timeout": (C.c_int, [C.c_void_p, C.c_int]),
                "sqlite3_prepare_v3": (C.c_int, [C.c_void_p, C.c_char_p, C.c_int, C.c_uint, C.POINTER(C.c_void_p), C.POINTER(C.c_char_p)]),
                "sqlite3_step": (C.c_int, [C.c_void_p]),
                "sqlite3_finalize": (C.c_int, [C.c_void_p]),
                "sqlite3_stmt_readonly": (C.c_int, [C.c_void_p]),
                "sqlite3_bind_parameter_count": (C.c_int, [C.c_void_p]),
                "sqlite3_bind_null": (C.c_int, [C.c_void_p, C.c_int]),
                "sqlite3_bind_int64": (C.c_int, [C.c_void_p, C.c_int, C.c_longlong]),
                "sqlite3_bind_double": (C.c_int, [C.c_void_p, C.c_int, C.c_double]),
                "sqlite3_bind_text": (C.c_int, [C.c_void_p, C.c_int, C.c_void_p, C.c_int, C.c_void_p]),
                "sqlite3_bind_blob": (C.c_int, [C.c_void_p, C.c_int, C.c_void_p, C.c_int, C.c_void_p]),
                "sqlite3_column_count": (C.c_int, [C.c_void_p]),
                "sqlite3_column_type": (C.c_int, [C.c_void_p, C.c_int]),
                "sqlite3_column_int64": (C.c_longlong, [C.c_void_p, C.c_int]),
                "sqlite3_column_double": (C.c_double, [C.c_void_p, C.c_int]),
                "sqlite3_column_text": (C.c_void_p, [C.c_void_p, C.c_int]),
                "sqlite3_column_blob": (C.c_void_p, [C.c_void_p, C.c_int]),
                "sqlite3_column_bytes": (C.c_int, [C.c_void_p, C.c_int]),
                "sqlite3_set_authorizer": (C.c_int, [C.c_void_p, _AUTHORIZE, C.c_void_p]),
                "sqlite3_progress_handler": (None, [C.c_void_p, C.c_int, _PROGRESS, C.c_void_p]),
                "sqlite3_limit": (C.c_int, [C.c_void_p, C.c_int, C.c_int]),
                "sqlite3_enable_load_extension": (C.c_int, [C.c_void_p, C.c_int]),
            }
            for name, (result, arguments) in definitions.items():
                function = getattr(lib, name)
                function.restype, function.argtypes = result, arguments
            self.api = lib
        except (OSError, AttributeError):
            raise SourceUnavailable(code="cipher_library_unavailable") from None


class CipherCursor:
    def __init__(self, rows: list[tuple]) -> None:
        self._rows, self._index = rows, 0

    def fetchone(self):
        if self._index == len(self._rows):
            return None
        row = self._rows[self._index]
        self._index += 1
        return row

    def fetchall(self) -> list[tuple]:
        rows = self._rows[self._index:]
        self._index = len(self._rows)
        return rows

    def __iter__(self):
        return self

    def __next__(self):
        row = self.fetchone()
        if row is None:
            raise StopIteration
        return row


class CipherConnection:
    """Private construction; public execute is readonly and deadline-bounded."""
    def __init__(self, library: SQLCipherLibrary, path: Path, key: bytes, *, timeout: float, key_mode: str = "raw32") -> None:
        self._api, self._handle = library.api, C.c_void_p()
        self._timeout, self._deadline = timeout, 0.0
        self._closed = False
        _path(path, library.lab_root)
        for suffix in ("-wal", "-shm", "-journal"):
            sidecar = Path(str(path) + suffix)
            if os.path.lexists(sidecar):
                _path(sidecar, library.lab_root)
        rc = self._api.sqlite3_open_v2(os.fsencode(path), C.byref(self._handle),
                                      SQLITE_OPEN_READONLY | SQLITE_OPEN_FULLMUTEX | SQLITE_OPEN_PRIVATECACHE, None)
        if rc != SQLITE_OK:
            self.close()
            raise SourceUnavailable(code="cipher_open_failed")
        try:
            # An explicit profile distinguishes raw AES material (KDF bypass)
            # from a binary account secret or its ASCII hex passed through KDF.
            # Never silently guess profiles in a normal reader connection.
            material = {"raw32": b"x'" + key.hex().encode("ascii") + b"'",
                        "binary_passphrase32": key,
                        "hex_passphrase64": key.hex().encode("ascii")}[key_mode]
            secret = C.create_string_buffer(material)
            try:
                if self._api.sqlite3_key(self._handle, secret, len(secret.raw) - 1) != SQLITE_OK:
                    raise SourceUnavailable(code="cipher_key_failed")
            finally:
                C.memset(secret, 0, C.sizeof(secret))
            self._api.sqlite3_busy_timeout(self._handle, min(1000, max(1, int(timeout * 1000))))
            self._api.sqlite3_enable_load_extension(self._handle, 0)
            self._api.sqlite3_limit(self._handle, 1, 65536)  # SQL text length.
            self._api.sqlite3_limit(self._handle, 0, 16 * 1024 * 1024)  # Largest cell.
            self._progress = _PROGRESS(lambda _: int(time.monotonic() >= self._deadline))
            self._api.sqlite3_progress_handler(self._handle, 1000, self._progress, None)
            self._run("PRAGMA cipher_log_level = NONE", (), internal=True)
            self._run("PRAGMA cipher_compatibility = 4", (), internal=True)
            self._run("PRAGMA cipher_page_size = 4096", (), internal=True)
            version = self._run("PRAGMA cipher_version", (), internal=True).fetchone()
            if not version or not isinstance(version[0], str) or not version[0].startswith("4."):
                raise SourceUnavailable(code="cipher_version_unverified")
            self._run("PRAGMA query_only = ON", (), internal=True)
            self._run("PRAGMA trusted_schema = OFF", (), internal=True)
            self._authorizer = _AUTHORIZE(self._authorize)
            if self._api.sqlite3_set_authorizer(self._handle, self._authorizer, None) != SQLITE_OK:
                raise SourceUnavailable(code="cipher_authorizer_failed")
            # A successful key call does not validate the supplied key.
            self.execute("SELECT count(*) FROM sqlite_schema")
        except Exception as exc:
            self.close()
            if isinstance(exc, SourceUnavailable) and exc.code in {
                    "cipher_query_deadline_exceeded", "cipher_query_busy"}:
                raise
            raise SourceUnavailable(code="cipher_key_or_database_unverified") from None

    @staticmethod
    def _authorize(_, action, first, second, database, trigger) -> int:
        if action == 19:  # PRAGMA: allow only introspection, not setters.
            name = (first or b"").lower()
            allowed = {b"cipher_version", b"cipher_page_size", b"cipher_integrity_check", b"integrity_check", b"quick_check", b"table_info", b"table_xinfo", b"user_version", b"query_only", b"trusted_schema", b"busy_timeout", b"cipher_settings", b"compile_options", b"database_list", b"schema_version"}
            if name == b"query_only" and (second or b"").lower() in {b"on", b"1", b"true"}:
                return 0
            if name == b"trusted_schema" and (second or b"").lower() in {b"off", b"0", b"false"}:
                return 0
            return 0 if name in allowed and (second is None or name in {b"table_info", b"table_xinfo"}) else 1
        if action == 31:  # FUNCTION
            return 1 if (second or b"").lower() in {b"load_extension", b"readfile", b"writefile", b"sqlcipher_export", b"eval", b"fts3_tokenizer"} else 0
        return 0 if action in {20, 21, 22, 32, 33} else 1  # READ, SELECT, transaction/savepoint/recursive.

    def _bind(self, statement, parameters) -> None:
        if not isinstance(parameters, (tuple, list)) or self._api.sqlite3_bind_parameter_count(statement) != len(parameters):
            raise ValidationError(code="invalid_cipher_parameters")
        for index, value in enumerate(parameters, 1):
            if value is None:
                rc = self._api.sqlite3_bind_null(statement, index)
            elif type(value) is int and -(2**63) <= value < 2**63:
                rc = self._api.sqlite3_bind_int64(statement, index, value)
            elif type(value) is float and math.isfinite(value):
                rc = self._api.sqlite3_bind_double(statement, index, value)
            elif isinstance(value, (str, bytes, bytearray)):
                encoded = value.encode("utf-8") if isinstance(value, str) else bytes(value)
                if len(encoded) > 16 * 1024 * 1024:
                    raise ValidationError(code="invalid_cipher_parameters")
                buffer = C.create_string_buffer(encoded)
                function = self._api.sqlite3_bind_text if isinstance(value, str) else self._api.sqlite3_bind_blob
                rc = function(statement, index, buffer, len(encoded), SQLITE_TRANSIENT)
            else:
                raise ValidationError(code="invalid_cipher_parameters")
            if rc != SQLITE_OK:
                raise SourceUnavailable(code="cipher_bind_failed")

    def _query_error(self, result: int, default: str) -> SourceUnavailable:
        # Extended SQLite result codes retain the primary code in the low byte.
        # Only a deadline-caused interrupt is transient; other failures must
        # not disguise a bad key, damaged database or rejected SQL as a retry.
        primary = result & 0xff
        if primary in {SQLITE_BUSY, SQLITE_LOCKED}:
            return SourceUnavailable(code="cipher_query_busy")
        if primary == SQLITE_INTERRUPT and time.monotonic() >= self._deadline:
            return SourceUnavailable(code="cipher_query_deadline_exceeded")
        return SourceUnavailable(code=default)

    def _run(self, sql: str, parameters, *, internal: bool = False) -> CipherCursor:
        if self._closed:
            raise SourceUnavailable(code="cipher_connection_closed")
        if not isinstance(sql, str) or not sql.strip() or "\0" in sql:
            raise ValidationError(code="invalid_cipher_query")
        statement, tail = C.c_void_p(), C.c_char_p()
        self._deadline = time.monotonic() + self._timeout
        try:
            encoded = sql.encode("utf-8")
            rc = self._api.sqlite3_prepare_v3(self._handle, encoded, len(encoded), 0, C.byref(statement), C.byref(tail))
            if rc != SQLITE_OK:
                raise self._query_error(rc, "cipher_query_rejected")
            if not statement or (tail.value and tail.value.strip()):
                raise ValidationError(code="cipher_single_statement_required")
            if not internal and not self._api.sqlite3_stmt_readonly(statement):
                raise SourceUnavailable(code="cipher_read_only")
            self._bind(statement, parameters)
            rows, total_bytes = [], 0
            while True:
                if time.monotonic() >= self._deadline:
                    raise SourceUnavailable(code="cipher_query_deadline_exceeded")
                rc = self._api.sqlite3_step(statement)
                if rc == SQLITE_DONE:
                    break
                if rc != SQLITE_ROW:
                    raise self._query_error(rc, "cipher_read_failed")
                row = []
                for index in range(self._api.sqlite3_column_count(statement)):
                    kind = self._api.sqlite3_column_type(statement, index)
                    if kind == 1:
                        value = self._api.sqlite3_column_int64(statement, index)
                    elif kind == 2:
                        value = self._api.sqlite3_column_double(statement, index)
                    elif kind in (3, 4):
                        size = self._api.sqlite3_column_bytes(statement, index)
                        total_bytes += size
                        if total_bytes > 64 * 1024 * 1024:
                            raise SourceUnavailable(code="cipher_result_budget_exceeded")
                        pointer = (self._api.sqlite3_column_text if kind == 3 else self._api.sqlite3_column_blob)(statement, index)
                        value = C.string_at(pointer, size) if size else b""
                        if kind == 3:
                            value = value.decode("utf-8")
                    elif kind == 5:
                        value = None
                    else:
                        raise SourceUnavailable(code="cipher_invalid_storage_type")
                    row.append(value)
                rows.append(tuple(row))
                if len(rows) > 100000:
                    raise SourceUnavailable(code="cipher_result_budget_exceeded")
            return CipherCursor(rows)
        except UnicodeError:
            raise ValidationError(code="cipher_text_encoding_invalid") from None
        finally:
            if statement:
                self._api.sqlite3_finalize(statement)

    def execute(self, sql: str, parameters=()) -> CipherCursor:
        return self._run(sql, parameters)

    def close(self) -> None:
        if self._handle:
            self._api.sqlite3_close_v2(self._handle)
            self._handle = C.c_void_p()
        self._closed = True


class CtypesSQLCipherFactory:
    """Exactly pinned format; intended for explicit lab copies, never live DBs."""
    def __init__(self, library_path: Path, *, lab_root: Path, key: bytes | bytearray, timeout: float = 2.0, key_mode: str = "raw32") -> None:
        if not isinstance(key, (bytes, bytearray)) or len(key) != 32:
            raise ValidationError(code="invalid_sqlcipher_key")
        if not isinstance(key_mode, str) or key_mode not in {"raw32", "binary_passphrase32", "hex_passphrase64"}:
            raise ValidationError(code="invalid_cipher_key_mode")
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(timeout) or not 0 < timeout <= 10:
            raise ValidationError(code="invalid_cipher_timeout")
        self.library = SQLCipherLibrary(library_path, lab_root=lab_root)
        self._key, self._timeout, self._key_mode = bytes(key), timeout, key_mode

    def __call__(self, path: Path) -> CipherConnection:
        return CipherConnection(self.library, path, self._key, timeout=self._timeout, key_mode=self._key_mode)
