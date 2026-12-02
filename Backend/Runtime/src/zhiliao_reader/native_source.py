"""Account-bound native reads from a fixed generation of private lab copies.

This reader never discovers production data or keys, sends, or starts a bot.
The profile is an explicit record of independently checked evidence. Reading
readiness is distinct from the stricter automatic-reply readiness gate.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
import hashlib
from pathlib import Path
import re
from types import MappingProxyType
from typing import Any, Callable, Iterator, Mapping, Sequence

from .errors import AccountMismatch, DataConflict, IncompleteRead, InvalidCursor, ReaderError, SourceUnavailable, UnsupportedSchema, ValidationError
from .models import Account, CONTACT_KINDS, Contact, Cursor, Message, MessagePage, validate_identifier, validate_window
from .native_text import NativeRecord, _columns, read_native_text_window
from .schemas import quote_identifier
from .sqlite_reader import SQLiteSnapshotDataSource, SnapshotShard

_VERSION = re.compile(r"[0-9]+(?:\.[0-9]+){1,3}\Z")
_CONTACT_COLUMNS = frozenset({"username", "nick_name", "remark", "alias", "flag", "local_type", "delete_flag", "verify_flag", "chat_room_notify"})


@dataclass(frozen=True, slots=True)
class NativeSchemaProfile:
    account_id: str = field(repr=False)
    wechat_version: str
    cipher_version: str
    library_sha256: str
    account_root_verified: bool = False
    filehelper_sender_id: str | None = field(default=None, repr=False)
    filehelper_outgoing_count: int = 0
    private_mute_mask: int | None = None
    mute_attestation_verified: bool = False
    mute_attestation_samples: int = 0
    mute_attestation_true: int = 0
    mute_attestation_false: int = 0
    startup_send_proof_verified: bool = False
    identity_mapping_compatible: bool = False

    def __post_init__(self):
        validate_identifier(self.account_id)
        if self.filehelper_sender_id is not None:
            validate_identifier(self.filehelper_sender_id)
        if any(not isinstance(value, str) or not _VERSION.fullmatch(value) for value in (self.wechat_version, self.cipher_version)):
            raise ValidationError(code="invalid_native_profile")
        if not isinstance(self.library_sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", self.library_sha256):
            raise ValidationError(code="invalid_native_profile")
        for name in ("account_root_verified", "mute_attestation_verified", "startup_send_proof_verified", "identity_mapping_compatible"):
            if type(getattr(self, name)) is not bool:
                raise ValidationError(code="invalid_native_profile")
        for name in ("filehelper_outgoing_count", "mute_attestation_samples", "mute_attestation_true", "mute_attestation_false"):
            if type(getattr(self, name)) is not int or not 0 <= getattr(self, name) <= 10_000_000:
                raise ValidationError(code="invalid_native_profile")
        if self.private_mute_mask is not None and (type(self.private_mute_mask) is not int or not 1 <= self.private_mute_mask <= 2**63-1):
            raise ValidationError(code="invalid_native_mute_mask")

    @property
    def private_mute_verified(self) -> bool:
        return (self.private_mute_mask is not None and self.mute_attestation_verified
                and self.mute_attestation_true > 0 and self.mute_attestation_false > 0
                and self.mute_attestation_samples >= self.mute_attestation_true + self.mute_attestation_false)


@dataclass(frozen=True, slots=True)
class RawContactCandidate:
    talker: str = field(repr=False)
    name: str = field(repr=False)
    aliases: tuple[str, ...] = field(repr=False)
    flag: int | None
    local_type: int | None
    delete_flag: int | None
    verify_flag: int | None
    chat_room_notify: int | None


class NativeSnapshotDataSource:
    """One immutable, bounded, explicit native generation; no hidden refresh.

    ``kind_by_talker`` comes from validated contact classification, not a flag
    guessed here. Unknown contacts remain in the list as unknown. A new set of
    copies requires a new instance, especially for later send-receipt polling.
    Call ``close()`` to release the owned connections before removing copies.
    """
    def __init__(self, account_id: str, contact_shard: SnapshotShard,
                 session_shard: SnapshotShard | None, message_shards: Sequence[SnapshotShard], *,
                 lab_root: Path, connection_factory: Callable[[Path], Any],
                 profile: NativeSchemaProfile, kind_by_talker: Mapping[str, str] | None = None,
                 max_window_rows: int = 10_000, forbidden_roots: Sequence[Path] = (),
                 discover_private_contacts: bool = False):
        self.account_id = validate_identifier(account_id)
        if not isinstance(profile, NativeSchemaProfile) or profile.account_id != account_id:
            raise AccountMismatch()
        if not isinstance(contact_shard, SnapshotShard) or (session_shard is not None and not isinstance(session_shard, SnapshotShard)):
            raise ValidationError(code="invalid_native_shards")
        self.message_shards = tuple(message_shards)
        if not self.message_shards or any(not isinstance(item, SnapshotShard) for item in self.message_shards):
            raise ValidationError(code="invalid_native_shards")
        if type(max_window_rows) is not int or not 1 <= max_window_rows <= 10_000:
            raise ValidationError(code="invalid_native_window_budget")
        kinds = dict(kind_by_talker or {})
        for talker, kind in kinds.items():
            validate_identifier(talker)
            if not isinstance(kind, str) or kind not in CONTACT_KINDS or (talker.endswith("@chatroom") and kind != "group"):
                raise ValidationError(code="invalid_native_contact_kind")
        self.kind_by_talker = MappingProxyType(kinds)
        if type(discover_private_contacts) is not bool:
            raise ValidationError(code="invalid_native_contact_discovery")
        if discover_private_contacts and profile.wechat_version != "4.1.15":
            raise UnsupportedSchema(code="native_contact_profile_unverified")
        self._discover_private_contacts = discover_private_contacts
        self._resolved_kinds = None
        self.profile, self.contact_shard, self.session_shard = profile, contact_shard, session_shard
        self._factory, self._max_rows = connection_factory, max_window_rows
        self._all = (contact_shard,) + ((session_shard,) if session_shard else ()) + self.message_shards
        self._guard = SQLiteSnapshotDataSource(account_id, self._all, lab_root=lab_root,
                                              connection_factory=connection_factory, forbidden_roots=forbidden_roots)
        self._verified = False
        self._contacts: tuple[RawContactCandidate, ...] | None = None
        self._session_names: tuple[str, ...] | None = None
        self._windows: dict[tuple[str, int, int, int], tuple[NativeRecord, ...]] = {}
        self._connections: dict[str, Any] = {}
        self._library_identity: tuple[Any, ...] | None = None
        self._closed = False

    def _clear_cache(self):
        connections, self._connections = self._connections, {}
        self._verified = False
        self._contacts = None
        self._resolved_kinds = None
        self._session_names = None
        self._windows.clear()
        self._library_identity = None
        for connection in connections.values():
            try:
                connection.close()
            except Exception:
                pass

    def close(self):
        """Release owned read-only connections; a closed source never reopens."""
        self._closed = True
        self._clear_cache()

    @staticmethod
    def _library_stat(path: Path) -> tuple[Any, ...]:
        info = path.stat()
        return (str(path), info.st_dev, info.st_ino, info.st_size,
                info.st_mtime_ns, info.st_ctime_ns)

    def _verify_library(self):
        try:
            path = self._guard._checked_path(self._factory.library.path)
        except (AttributeError, TypeError):
            raise SourceUnavailable(code="native_library_binding_unavailable") from None
        before = self._library_stat(path)
        if before == self._library_identity:
            return
        if not 1 <= before[3] <= 16 * 1024 * 1024:
            raise SourceUnavailable(code="native_library_binding_mismatch")
        with path.open("rb") as stream:
            artifact = stream.read(16 * 1024 * 1024 + 1)
        if (len(artifact) != before[3] or self._library_stat(path) != before
                or hashlib.sha256(artifact).hexdigest() != self.profile.library_sha256):
            raise SourceUnavailable(code="native_library_binding_mismatch")
        self._library_identity = before

    def _native_open(self, shard: SnapshotShard):
        # The native verifier inspects only the named tables it actually needs.
        # Rebuilding a full catalog for hundreds of per-contact message tables
        # on every contact/page would add unnecessary work to the polling path.
        connection = None
        try:
            path = self._guard._checked_path(shard.path)
            connection = self._factory(path)
            connection.execute("PRAGMA query_only = ON")
            connection.execute("PRAGMA trusted_schema = OFF")
            return connection
        except Exception:
            if connection is not None:
                try:
                    connection.close()
                except Exception:
                    pass
            raise

    @contextmanager
    def _sessions(self) -> Iterator[dict[str, Any]]:
        try:
            if self._closed:
                raise SourceUnavailable(code="native_source_closed")
            with self._guard._generation_guard():
                self._verify_library()
                for shard in self._all:
                    if shard.shard_id not in self._connections:
                        self._connections[shard.shard_id] = self._native_open(shard)
                sessions = self._connections
                # Keep connections, not long-lived read locks. The surrounding
                # file signatures bind every transaction to the same generation.
                for connection in sessions.values():
                    connection.execute("BEGIN")
                if not self._verified:
                    self._verify_native(sessions)
                yield sessions
                self._verify_library()
                for connection in sessions.values():
                    connection.execute("ROLLBACK")
            self._verified = True
        except Exception as exc:
            self._clear_cache()
            if isinstance(exc, ReaderError):
                raise
            raise SourceUnavailable(code="native_snapshot_read_failed") from None

    def _verify_native(self, sessions):
        profile = self.profile
        if not profile.account_root_verified or profile.filehelper_sender_id != self.account_id or profile.filehelper_outgoing_count < 1:
            raise SourceUnavailable(code="native_account_provenance_unverified")
        for connection in sessions.values():
            row = connection.execute("PRAGMA cipher_version").fetchone()
            if not row or not isinstance(row[0], str) or row[0].split()[0] != profile.cipher_version:
                raise UnsupportedSchema(code="native_cipher_profile_mismatch")
        if not _CONTACT_COLUMNS <= _columns(sessions[self.contact_shard.shard_id], "contact"):
            raise UnsupportedSchema(code="native_contact_schema_unverified")
        if self.session_shard is not None and not {"username", "sort_timestamp", "last_timestamp"} <= _columns(sessions[self.session_shard.shard_id], "SessionTable"):
            raise UnsupportedSchema(code="native_session_schema_unverified")
        helper = "Msg_" + hashlib.md5(b"filehelper", usedforsecurity=False).hexdigest()
        proof_count = 0
        for shard in self.message_shards:
            connection = sessions[shard.shard_id]
            mapping_columns = _columns(connection, "Name2Id")
            if "user_name" not in mapping_columns or {name.lower() for name in mapping_columns} & {"rowid", "_rowid_", "oid"}:
                raise UnsupportedSchema(code="native_sender_schema_unverified")
            names = connection.execute("SELECT rowid FROM Name2Id WHERE user_name=? LIMIT 2", (self.account_id,)).fetchall()
            if len(names) != 1:
                raise AccountMismatch(code="native_self_mapping_unverified")
            if connection.execute("SELECT 1 FROM sqlite_schema WHERE name=? AND type='table'", (helper,)).fetchone() is not None:
                columns = _columns(connection, helper)
                if not {"local_id", "server_id", "local_type", "real_sender_id", "create_time"} <= columns:
                    raise UnsupportedSchema(code="native_self_proof_schema_unverified")
                proof_count += connection.execute(
                    "SELECT count(DISTINCT m.local_id) FROM " + quote_identifier(helper) + " AS m JOIN Name2Id AS n ON n.rowid=m.real_sender_id "
                    "WHERE n.user_name=? AND typeof(m.server_id)='integer' AND m.server_id>0 "
                    "AND typeof(m.local_id)='integer' AND m.local_id>0 "
                    "AND typeof(m.real_sender_id)='integer' AND m.real_sender_id>0 "
                    "AND typeof(m.local_type)='integer' AND (m.local_type & 4294967295)=1 "
                    "AND typeof(m.create_time)='integer' AND m.create_time>0", (self.account_id,)).fetchone()[0]
        if proof_count < profile.filehelper_outgoing_count:
            raise AccountMismatch(code="native_self_proof_unverified")

    def health(self) -> Account:
        with self._sessions():
            return Account(self.account_id, True, "native_sqlcipher_snapshot")

    @property
    def automatic_reply_ready(self) -> bool:
        if not (self._verified and self.profile.private_mute_verified
                and self.profile.startup_send_proof_verified and self.profile.identity_mapping_compatible):
            return False
        try:
            return self.health().ready and all(contact.muted is not None for contact in self.list_contacts() if contact.kind == "private")
        except ReaderError:
            return False

    def _raw_contacts(self, sessions) -> tuple[RawContactCandidate, ...]:
        if self._contacts is not None:
            return self._contacts
        rows = sessions[self.contact_shard.shard_id].execute(
            "SELECT username,nick_name,remark,alias,flag,local_type,delete_flag,verify_flag,chat_room_notify "
            "FROM contact ORDER BY username LIMIT 100001").fetchall()
        if len(rows) > 100000:
            raise IncompleteRead(code="native_contact_budget_exceeded")
        result = {}
        for row in rows:
            talker = validate_identifier(row[0])
            text = tuple("" if item is None else item for item in row[1:4])
            if any(not isinstance(item, str) for item in text):
                raise ValidationError(code="native_contact_text_invalid")
            flags = row[4:]
            if any(item is not None and type(item) is not int for item in flags):
                raise ValidationError(code="native_contact_flags_invalid")
            nickname, remark, alias = text
            aliases = tuple(dict.fromkeys(item for item in (remark, nickname, alias) if item))
            candidate = RawContactCandidate(talker, remark or nickname or alias or talker, aliases, *flags)
            if talker in result:
                raise DataConflict(code="native_duplicate_contact")
            result[talker] = candidate
        self._contacts = tuple(result.values())
        return self._contacts

    def raw_contact_candidates(self) -> tuple[RawContactCandidate, ...]:
        try:
            with self._sessions() as sessions:
                return self._raw_contacts(sessions)
        except ReaderError:
            raise
        except Exception:
            raise SourceUnavailable(code="native_contact_read_failed") from None

    def _contact_kinds(self, sessions):
        if not self._discover_private_contacts:
            return self.kind_by_talker
        if self._resolved_kinds is None:
            # This is address-book classification, never reply permission.
            # local_type=3 is a nonfriend group member, 5/6 are enterprise
            # contacts. The verified 4.1.15 personal row has local_type=1,
            # no deletion and no official verification flags. A session is
            # not required: friends without recent conversations still exist.
            kinds = {}
            for contact in self._raw_contacts(sessions):
                talker = contact.talker
                if talker.endswith("@chatroom") or contact.local_type == 2:
                    kind = "group"
                elif talker.startswith("gh_") or (contact.verify_flag is not None and contact.verify_flag != 0):
                    kind = "official"
                elif (contact.local_type == 1 and contact.delete_flag == 0
                      and contact.verify_flag == 0 and talker != self.account_id
                      and talker not in {"filehelper", "weixin", "fmessage", "medianote", "newsapp", "notification_messages"}):
                    kind = "private"
                else:
                    kind = "unknown"
                kinds[talker] = kind
            # File Helper is only an internal own-account nonce channel.
            # The profile's old selected list cannot classify other records.
            if self.kind_by_talker.get("filehelper") == "private":
                kinds["filehelper"] = "private"
            self._resolved_kinds = MappingProxyType(kinds)
        return self._resolved_kinds

    def list_contacts(self) -> tuple[Contact, ...]:
        with self._sessions() as sessions:
            kinds = self._contact_kinds(sessions)
            # Absence is authoritative only after the complete session table
            # has been validated in this same pinned snapshot generation.
            session_names = (None if self.session_shard is None else
                             set(self._read_session_talkers(sessions)))
            result = []
            for candidate in self._raw_contacts(sessions):
                kind = "group" if candidate.talker.endswith("@chatroom") else kinds.get(candidate.talker, "unknown")
                muted = None
                if kind == "private" and candidate.flag is not None and self.profile.private_mute_verified:
                    muted = bool(candidate.flag & self.profile.private_mute_mask)
                has_session = None if session_names is None else candidate.talker in session_names
                result.append(Contact(candidate.talker, candidate.name, candidate.aliases, kind, muted, has_session))
            return tuple(result)

    def _records(self, sessions, talker, start_ms, end_ms, max_rows):
        key = (talker, start_ms, end_ms, max_rows)
        if key in self._windows:
            return self._windows[key]
        table = "Msg_" + hashlib.md5(talker.encode(), usedforsecurity=False).hexdigest()
        records = []
        for shard in self.message_shards:
            connection = sessions[shard.shard_id]
            if connection.execute("SELECT 1 FROM sqlite_schema WHERE name=? AND type='table'", (table,)).fetchone() is None:
                continue
            window = read_native_text_window(connection, shard_id=shard.shard_id, talker=talker,
                                             self_id=self.account_id, start_ms=start_ms, end_ms=end_ms, max_rows=max_rows)
            records.extend(window.records)
            if len(records) > max_rows:
                raise IncompleteRead(code="native_window_row_cap")
        identities = [item.message_id for item in records]
        if len(identities) != len(set(identities)):
            raise DataConflict(code="native_duplicate_record")
        result = tuple(sorted(records, key=lambda row: (row.timestamp_ms, row.sort_seq, row.local_id, row.shard_id, row.message_id)))
        # A bounded cache within one pinned generation, never a live-source cache.
        if len(self._windows) >= 8:
            self._windows.clear()
        self._windows[key] = result
        return result

    def _validate_record_window(self, talker, start_ms, end_ms, max_rows):
        validate_identifier(talker)
        validate_window(start_ms, end_ms, max_rows)
        if max_rows > self._max_rows:
            raise ValidationError(code="native_window_budget_exceeded")
        if (talker.endswith("@chatroom") or talker == self.account_id
                or (not self._discover_private_contacts and self.kind_by_talker.get(talker) != "private")):
            raise ValidationError(code="native_private_contact_unverified")

    def read_native_records(self, talker: str, start_ms: int, end_ms: int, *, max_rows: int = 5000) -> tuple[NativeRecord, ...]:
        self._validate_record_window(talker, start_ms, end_ms, max_rows)
        try:
            with self._sessions() as sessions:
                if self._contact_kinds(sessions).get(talker) != "private":
                    raise ValidationError(code="native_private_contact_unverified")
                return self._records(sessions, talker, start_ms, end_ms, max_rows)
        except ReaderError:
            raise
        except Exception:
            raise SourceUnavailable(code="native_message_read_failed") from None

    def read_messages(self, talker: str, start_ms: int, end_ms: int, limit: int = 200, cursor: Cursor | None = None) -> MessagePage:
        validate_window(start_ms, end_ms, limit, cursor)
        self._validate_record_window(talker, start_ms, end_ms, self._max_rows)
        with self._sessions() as sessions:
            if self._contact_kinds(sessions).get(talker) != "private":
                raise ValidationError(code="native_private_contact_unverified")
            records = self._records(sessions, talker, start_ms, end_ms, self._max_rows)
            converted = []
            for row in records:
                if row.direction not in {"incoming", "outgoing"}:
                    raise IncompleteRead(code="native_direction_unverified")
                if row.base_type == 1 and (row.decode_status != "decoded" or row.text is None):
                    raise IncompleteRead(code="native_text_incomplete")
                kind = row.message_kind if row.message_kind in {"text", "image", "sticker", "voice", "video", "file", "location", "link", "system", "recall"} else "unknown"
                # Message/Cursor use lexical IDs as their last sort component.
                # Encode numeric local ID first so they preserve native order;
                # raw NativeRecord identities remain unchanged for receipts.
                message_id = f"{row.table_name}:{row.local_id:020d}:{row.shard_id}"
                converted.append(Message(self.account_id, talker, message_id, row.sort_seq, row.timestamp_ms,
                                         row.direction, row.sender_id, row.text if row.text is not None else "", kind))
            converted.sort(key=lambda row: row.sort_key)
            if cursor is not None:
                if not any(row.sort_key == cursor.sort_key for row in converted):
                    raise InvalidCursor(code="native_cursor_unverified")
                converted = [row for row in converted if row.sort_key > cursor.sort_key]
            page = tuple(converted[:limit])
            complete = len(converted) <= limit
            return MessagePage(page, None if complete else Cursor.from_message(page[-1]), complete)

    def _read_session_talkers(self, sessions) -> tuple[str, ...]:
        if self.session_shard is None:
            raise SourceUnavailable(code="native_sessions_unavailable")
        if self._session_names is not None:
            return self._session_names
        rows = sessions[self.session_shard.shard_id].execute(
            "SELECT username,sort_timestamp,last_timestamp FROM SessionTable "
            "ORDER BY sort_timestamp DESC,last_timestamp DESC,username LIMIT 100001").fetchall()
        if len(rows) > 100000:
            raise IncompleteRead(code="native_session_budget_exceeded")
        result, seen = [], set()
        for talker, sort_timestamp, last_timestamp in rows:
            validate_identifier(talker)
            if talker in seen:
                raise DataConflict(code="native_duplicate_session")
            seen.add(talker)
            if type(sort_timestamp) is not int or type(last_timestamp) is not int:
                raise ValidationError(code="native_session_time_invalid")
            result.append(talker)
        self._session_names = tuple(result)
        return self._session_names

    def recent_talkers(self, limit: int = 100) -> tuple[str, ...]:
        if type(limit) is not int or not 1 <= limit <= 10000:
            raise ValidationError(code="invalid_native_recent_limit")
        if self.session_shard is None:
            raise SourceUnavailable(code="native_sessions_unavailable")
        with self._sessions() as sessions:
            kinds = self._contact_kinds(sessions)
            return tuple(talker for talker in self._read_session_talkers(sessions)
                         if kinds.get(talker) == "private" and talker != self.account_id)[:limit]
