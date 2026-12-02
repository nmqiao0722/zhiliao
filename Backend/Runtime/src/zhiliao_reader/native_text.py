"""Narrow native text-window experiment, not an account-verified DataSource.

The caller must supply an already-open DBAPI connection to a stable, lab-only
snapshot. This module executes SELECT/PRAGMA inspection only: it never opens a
path, discovers keys, establishes account provenance, sends, or authorizes an
automatic reply. ``self_id`` is explicitly a caller assertion.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import re
from typing import Any

from .errors import (
    DataConflict, IncompleteRead, ReaderError, SourceUnavailable,
    UnsupportedSchema, ValidationError,
)
from .models import MAX_TIMESTAMP_MS, validate_identifier, validate_window
from .schemas import quote_identifier

_SHARD = re.compile(r"[A-Za-z0-9_-]{1,64}\Z", re.ASCII)
_ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"
MAX_BODY_BYTES = 524_288
MAX_TEXT_BYTES = 1_048_576
_REQUIRED = frozenset({
    "local_id", "server_id", "local_type", "sort_seq", "real_sender_id",
    "create_time", "message_content",
})


@dataclass(frozen=True, slots=True)
class NativeRecord:
    message_id: str
    shard_id: str
    table_name: str
    local_id: int
    server_id: int
    sort_seq: int
    timestamp_ms: int
    sender_id: str
    direction: str
    raw_type: int
    base_type: int
    message_kind: str
    decode_status: str
    text: str | None

    @property
    def sort_key(self) -> tuple[int, int, int]:
        return self.timestamp_ms, self.sort_seq, self.local_id


@dataclass(frozen=True, slots=True)
class NativeWindow:
    records: tuple[NativeRecord, ...]
    complete: bool = field(default=True, init=False)
    account_provenance: str = field(default="caller_asserted", init=False)
    native_ready: bool = field(default=False, init=False)

    @property
    def unsupported_count(self) -> int:
        return sum(item.decode_status != "decoded" for item in self.records)


def _columns(connection: Any, name: str) -> set[str]:
    tables = connection.execute(
        "SELECT type, sql FROM sqlite_schema WHERE name = ?", (name,),
    ).fetchall()
    if len(tables) != 1 or tables[0][0] != "table" or not isinstance(tables[0][1], str):
        raise UnsupportedSchema(code="native_table_unverified")
    if re.match(r"\s*CREATE\s+VIRTUAL\b", tables[0][1], re.IGNORECASE):
        raise UnsupportedSchema(code="native_table_unverified")
    rows = connection.execute("PRAGMA table_info(" + quote_identifier(name) + ")").fetchall()
    columns = [row[1] for row in rows]
    if not columns or any(not isinstance(item, str) for item in columns) or len(set(columns)) != len(columns):
        raise UnsupportedSchema(code="native_columns_unverified")
    return set(columns)


def _decode_text(body: bytes | str | None, byte_length: int, marker: int | None) -> tuple[str | None, str]:
    if marker not in (None, 0, 4):
        return None, "unsupported_compression"
    if byte_length > MAX_BODY_BYTES:
        return None, "body_too_large"
    if body is None:
        return None, "missing_text"
    raw = body.encode("utf-8", "strict") if isinstance(body, str) else body
    if len(raw) > MAX_BODY_BYTES:
        return None, "body_too_large"
    if marker == 4 and not raw.startswith(_ZSTD_MAGIC):
        return None, "compression_marker_mismatch"
    if raw.startswith(_ZSTD_MAGIC):
        try:
            from compression import zstd
        except ImportError:
            return None, "zstd_unavailable"
        try:
            decoder = zstd.ZstdDecompressor()
            decoded = decoder.decompress(raw, max_length=MAX_TEXT_BYTES + 1)
            if len(decoded) > MAX_TEXT_BYTES:
                return None, "text_too_large"
            if not decoder.eof or decoder.unused_data:
                return None, "invalid_compressed_text"
            raw = decoded
        except Exception:
            return None, "invalid_compressed_text"
    if len(raw) > MAX_TEXT_BYTES:
        return None, "text_too_large"
    try:
        return raw.decode("utf-8", "strict"), "decoded"
    except UnicodeError:
        return None, "invalid_utf8"


def read_native_text_window(
    connection: Any, *, shard_id: str, talker: str, self_id: str,
    start_ms: int, end_ms: int, max_rows: int = 200,
) -> NativeWindow:
    """Read one bounded conversation window from a supplied lab connection.

    Only personal one-to-one conversations are supported. A complete result
    means this query's bounded rows were exhausted, not that
    account provenance, other shards, contacts, mute flags, or native schema
    compatibility have been validated. Unsupported bodies are retained as
    records with explicit status; they cannot silently become a text reply.
    No read/unread flag is used to omit rows.
    """
    if not isinstance(shard_id, str) or not _SHARD.fullmatch(shard_id):
        raise ValidationError(code="invalid_snapshot_shard")
    validate_identifier(talker)
    validate_identifier(self_id)
    if talker == self_id:
        raise ValidationError(code="native_identity_collision")
    if talker.endswith("@chatroom"):
        raise ValidationError(code="native_private_only")
    validate_window(start_ms, end_ms, max_rows)
    table = "Msg_" + hashlib.md5(talker.encode("utf-8"), usedforsecurity=False).hexdigest()
    quoted = quote_identifier(table)
    try:
        columns = _columns(connection, table)
        mapping_columns = _columns(connection, "Name2Id")
        if not _REQUIRED <= columns or "user_name" not in mapping_columns:
            raise UnsupportedSchema(code="native_columns_unverified")
        if {item.lower() for item in mapping_columns} & {"rowid", "_rowid_", "oid"}:
            raise UnsupportedSchema(code="native_mapping_rowid_shadowed")
        marker_present = "WCDB_CT_message_content" in columns
        integer_columns = ("local_id", "server_id", "local_type", "sort_seq", "real_sender_id", "create_time")
        invalid = ["typeof(" + quote_identifier(name) + ") != 'integer'" for name in integer_columns]
        invalid += ["local_id <= 0", "real_sender_id <= 0", "server_id < 0", "local_type < 0", "sort_seq < 0", "create_time < 0", "create_time > ?"]
        invalid += ["typeof(message_content) NOT IN ('blob', 'text', 'null')"]
        if marker_present:
            invalid.append("typeof(WCDB_CT_message_content) NOT IN ('integer', 'null')")
        if connection.execute("SELECT 1 FROM " + quoted + " WHERE " + " OR ".join(invalid) + " LIMIT 1", (MAX_TIMESTAMP_MS // 1000,)).fetchone() is not None:
            raise ValidationError(code="invalid_native_storage")
        if connection.execute("SELECT 1 FROM Name2Id WHERE typeof(user_name) != 'text' LIMIT 1").fetchone() is not None:
            raise ValidationError(code="invalid_native_mapping")
        if connection.execute("SELECT 1 FROM Name2Id GROUP BY user_name HAVING count(*) > 1 LIMIT 1").fetchone() is not None:
            raise DataConflict(code="ambiguous_native_mapping")
        own = connection.execute("SELECT rowid FROM Name2Id WHERE user_name = ? LIMIT 2", (self_id,)).fetchall()
        if len(own) != 1:
            raise ValidationError(code="native_self_mapping_unverified")
        marker = "WCDB_CT_message_content" if marker_present else "NULL"
        # Bound BLOB transfer before it enters Python. length(CAST(... AS BLOB))
        # measures UTF-8 byte length even for a TEXT storage value.
        rows = connection.execute(
            "SELECT local_id, server_id, local_type, sort_seq, real_sender_id, create_time, "
            "CASE WHEN length(CAST(message_content AS BLOB)) <= ? THEN CAST(message_content AS BLOB) END, "
            "coalesce(length(CAST(message_content AS BLOB)), 0), " + marker + " FROM " + quoted +
            " WHERE create_time >= ? AND create_time <= ? "
            "ORDER BY create_time, sort_seq, local_id LIMIT ?",
            (MAX_BODY_BYTES, start_ms // 1000, end_ms // 1000, max_rows + 1),
        ).fetchall()
        if len(rows) > max_rows:
            raise IncompleteRead(code="native_window_row_cap")
        mapping: dict[int, str] = {}
        seen: set[int] = set()
        result = []
        kinds = {1: "text", 3: "image", 34: "voice", 43: "video", 47: "sticker", 48: "location", 49: "app", 10000: "system", 10002: "recall"}
        for row in rows:
            local_id, server_id, raw_type, sequence, sender_number, seconds, body, body_length, compression_marker = row
            if local_id in seen:
                raise DataConflict(code="duplicate_native_local_id")
            seen.add(local_id)
            base_type = raw_type & 0xFFFFFFFF
            if sender_number not in mapping:
                names = connection.execute("SELECT user_name FROM Name2Id WHERE rowid = ? LIMIT 2", (sender_number,)).fetchall()
                if len(names) != 1:
                    raise ValidationError(code="native_sender_unresolved")
                mapping[sender_number] = names[0][0]
            sender_name = mapping[sender_number]
            # Native system events may reference an existing empty mapping.
            # Preserve its unknown sender; text always requires a real person.
            if base_type == 1 or sender_name != "":
                validate_identifier(sender_name)
            timestamp = seconds * 1000
            if not start_ms <= timestamp <= end_ms:
                continue
            if base_type == 1 and sender_name not in {talker, self_id}:
                raise ValidationError(code="native_private_sender_mismatch")
            direction = ("outgoing" if sender_name == self_id else
                         "incoming" if sender_name == talker else "unknown")
            text, status = _decode_text(body, body_length, compression_marker) if base_type == 1 else (None, "unsupported_type")
            result.append(NativeRecord(
                f"{shard_id}:{table}:{local_id}", shard_id, table, local_id, server_id,
                sequence, timestamp, sender_name, direction,
                raw_type, base_type, kinds.get(base_type, "unknown"), status, text,
            ))
        return NativeWindow(tuple(result))
    except ReaderError:
        raise
    except Exception:
        # Native exceptions can expose SQL, paths, keys or raw content.
        raise SourceUnavailable(code="native_text_read_failed") from None
