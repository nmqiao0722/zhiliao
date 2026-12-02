"""Read-only bridge to R7-shaped records, with explicit native provenance.

The legacy source-ID priority and draft fingerprint below mirror the reviewed
R7 contract. That does not prove migration compatibility: each real source
window must still be compared before reusing any processed-message ledger.
No R7 module, sender, runtime lock, production profile or secret is imported.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
import hashlib
import json
import math
import re
from typing import Any, Callable, Iterator, Protocol

from .errors import AccountMismatch, DataConflict, IncompleteRead, ReaderError, SourceUnavailable, ValidationError
from .models import Account, Contact, MAX_TIMESTAMP_MS, validate_identifier, validate_integer, validate_timestamp
from .native_text import NativeRecord

_SHARD = re.compile(r"[A-Za-z0-9_-]{1,64}\Z", re.ASCII)
_SOURCE_PRIORITY = ("serverId", "msgSvrId", "msgId", "id", "messageId", "localId")


def legacy_source_id(record: dict[str, Any]) -> str:
    """Match R7 draft_data._source_id exactly, including its field name."""
    if not isinstance(record, dict):
        raise ValidationError(code="invalid_legacy_source_record")
    for name in _SOURCE_PRIORITY:
        value = record.get(name)
        if isinstance(value, bool) or not isinstance(value, (str, int)):
            continue
        normalized = str(value).strip()
        if normalized and normalized != "0":
            return f"{name}:{normalized}"
    return ""


def legacy_record_key(talker: str, record: dict[str, Any], timestamp: float) -> str:
    """Match R7 draft_data._record_key; caller supplies normalized timestamp.

    No timestamp coercion or Unicode normalization is applied. In particular,
    int versus float JSON encodings have distinct fingerprints in the legacy
    algorithm; normal R7 callers obtain a float from its timestamp parser.
    """
    if not isinstance(record, dict) or not isinstance(record.get("content"), str) or type(record.get("isSender")) is not bool:
        raise ValidationError(code="invalid_legacy_fingerprint_input")
    validate_identifier(talker)
    if isinstance(timestamp, bool) or not isinstance(timestamp, (int, float)) or not math.isfinite(timestamp) or timestamp <= 0:
        raise ValidationError(code="invalid_legacy_fingerprint_time")
    fingerprint = {"talker": talker, "source_id": legacy_source_id(record), "timestamp": timestamp,
                   "isSender": record["isSender"],
                   "content_sha256": hashlib.sha256(record["content"].encode("utf-8", "surrogatepass")).hexdigest()}
    return hashlib.sha256(json.dumps(fingerprint, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def legacy_timestamp(record: dict[str, Any]) -> float:
    """R7's seconds/milliseconds normalization, without raw exception text."""
    value = record.get("createTime") if isinstance(record, dict) else None
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise ValidationError(code="invalid_legacy_timestamp")
    try:
        stamp = float(value)
    except (TypeError, ValueError, OverflowError):
        raise ValidationError(code="invalid_legacy_timestamp") from None
    if not math.isfinite(stamp) or stamp <= 0:
        raise ValidationError(code="invalid_legacy_timestamp")
    return stamp / 1000 if stamp > 10_000_000_000 else stamp


_ECMASCRIPT_TRIM = "\u0009\u000a\u000b\u000c\u000d\u0020\u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"


def native_record_to_legacy(talker: str, record: NativeRecord, *, self_id: str) -> dict[str, Any]:
    """Map source fields without substituting namespaced IDs for real IDs.

    Positive server IDs stay serverId. A zero server ID is preserved separately
    as nativeServerId, while canonical serverId is omitted: the old generic
    parser otherwise treats zero as the literal message ID "0". The old draft
    fingerprint still correctly falls back to localId in either representation.
    Non-text records retain their numeric type and explicit decode status.
    """
    validate_identifier(talker)
    validate_identifier(self_id)
    if talker == self_id or talker.endswith("@chatroom"):
        raise ValidationError(code="compat_private_identity_required")
    if not isinstance(record, NativeRecord) or not isinstance(record.shard_id, str) or not _SHARD.fullmatch(record.shard_id):
        raise ValidationError(code="invalid_native_record")
    for number in (record.local_id, record.server_id, record.sort_seq, record.raw_type, record.base_type):
        validate_integer(number)
    validate_timestamp(record.timestamp_ms)
    # Unsupported native events may have a verified, explicitly empty sender.
    # The direction check below keeps that distinct from an incoming person.
    if record.base_type == 1 or record.sender_id != "":
        validate_identifier(record.sender_id)
    table = "Msg_" + hashlib.md5(talker.encode("utf-8"), usedforsecurity=False).hexdigest()
    if record.local_id == 0 or record.timestamp_ms == 0 or record.table_name != table or record.message_id != f"{record.shard_id}:{table}:{record.local_id}":
        raise ValidationError(code="native_record_scope_mismatch")
    if record.raw_type & 0xFFFFFFFF != record.base_type:
        raise ValidationError(code="native_record_type_mismatch")
    if record.direction not in {"incoming", "outgoing", "unknown"}:
        raise ValidationError(code="native_direction_unverified")
    expected_direction = "outgoing" if record.sender_id == self_id else "incoming" if record.sender_id == talker else "unknown"
    if record.direction != expected_direction:
        raise ValidationError(code="native_direction_unverified")
    if record.base_type == 1:
        if record.decode_status != "decoded" or not isinstance(record.text, str):
            raise IncompleteRead(code="native_text_not_decoded")
        if expected_direction == "unknown" or record.message_kind != "text":
            raise ValidationError(code="native_private_sender_mismatch")
        try:
            record.text.encode("utf-8", "strict")
        except UnicodeError:
            raise ValidationError(code="native_text_encoding_invalid") from None
        # The legacy HTTP representation trims text. Keep the native record
        # untouched, while reproducing that representation for its persisted
        # processed-message fingerprint. Python's default strip differs from
        # JavaScript String.trim for BOM and several ASCII control characters.
        content = record.text.strip(_ECMASCRIPT_TRIM)
    else:
        if record.text is not None or record.decode_status != "unsupported_type":
            raise ValidationError(code="native_nontext_payload_unverified")
        content = ""
    timestamp = record.timestamp_ms / 1000
    result = {
        "localId": record.local_id, "createTime": record.timestamp_ms if timestamp > 10_000_000_000 else timestamp,
        "isSender": record.direction == "outgoing" if record.direction != "unknown" else None,
        "senderId": record.sender_id, "senderName": record.sender_id, "sessionId": talker,
        "type": record.base_type, "content": content,
        "nativeServerId": record.server_id, "nativeRawType": record.raw_type,
        "sourceShard": record.shard_id, "sourceMessageId": record.message_id,
        "sourceMessageIds": [record.message_id],
        "sourceSequence": record.sort_seq, "decodeStatus": record.decode_status,
    }
    if record.server_id > 0:
        result["serverId"] = record.server_id
    return result


@dataclass(frozen=True, slots=True)
class CompatibilityConversation:
    talker: str
    name: str
    is_group: bool
    aliases: tuple[str, ...] = field(default=(), compare=False)


@dataclass(frozen=True, slots=True)
class CompatibilityMessage:
    message_id: str
    talker: str
    chat_name: str
    text: str = field(repr=False)
    timestamp: float
    sender_name: str
    is_group: bool
    outgoing: bool
    mentioned_me: bool = False
    message_type: str = "text"
    media_url: str = ""
    media_id: str = ""
    ocr_text: str = ""
    media_data: str = ""
    media_mime_type: str = ""
    message_ids: tuple[str, ...] = ()
    batch_size: int = 1

    def __post_init__(self) -> None:
        if not self.message_ids:
            object.__setattr__(self, "message_ids", (self.message_id,))


class NativeReadProvider(Protocol):
    def health(self) -> Account: ...
    def list_contacts(self) -> tuple[Contact, ...]: ...
    def recent_talkers(self, limit: int = 100) -> tuple[str, ...]: ...
    def read_native_records(self, talker: str, start_ms: int, end_ms: int, *, max_rows: int = 5000) -> tuple[NativeRecord, ...]: ...


def _timeout(value: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 < value <= 60:
        raise ValidationError(code="invalid_compat_timeout")
    return float(value)


def _seconds_window(start: int, end: int) -> tuple[int, int]:
    # The legacy API uses whole seconds and inclusive bounds. Native records
    # currently have whole-second source precision; include the complete final
    # second if a future decoder provides subsecond records.
    if type(start) is not int or type(end) is not int or start < 0 or end < start or end > MAX_TIMESTAMP_MS // 1000:
        raise ValidationError(code="invalid_compat_window")
    return start * 1000, min(MAX_TIMESTAMP_MS, end * 1000 + 999)


class NativeCompatibilityClient:
    """Fresh, guarded read generations behind R7's reader-shaped interface.

    ``provider_factory(timeout=...)`` must construct one new fixed-generation
    snapshot per operation and respect that deadline. The external guard must
    verify the current login/process/account markers and return exactly True.
    Read-ready health is separate from the sender's startup nonce proof.
    This class has no sending method and never retries a receipt read internally.
    """
    def __init__(self, provider_factory: Callable[..., NativeReadProvider], *, expected_account: str,
                 identity_guard: Callable[[str], bool], max_rows: int = 5000) -> None:
        self.expected_account = validate_identifier(expected_account)
        if not callable(provider_factory) or not callable(identity_guard) or type(max_rows) is not int or not 1 <= max_rows <= 10000:
            raise ValidationError(code="invalid_compat_configuration")
        self._factory, self._guard, self._max_rows = provider_factory, identity_guard, max_rows

    @contextmanager
    def _session(self, timeout: float) -> Iterator[NativeReadProvider]:
        timeout = _timeout(timeout)
        source = None
        try:
            if self._guard(self.expected_account) is not True:
                raise AccountMismatch(code="compat_login_guard_failed")
            source = self._factory(timeout=timeout)
            self._check_account(source)
            yield source
            self._check_account(source)
            if self._guard(self.expected_account) is not True:
                raise AccountMismatch(code="compat_login_guard_failed")
        except ReaderError:
            raise
        except Exception:
            raise SourceUnavailable(code="compat_read_unverified") from None
        finally:
            if source is not None:
                close = getattr(source, "close", None)
                if callable(close):
                    try:
                        close()
                    except Exception:
                        pass

    def _check_account(self, source: NativeReadProvider) -> None:
        account = source.health()
        if not isinstance(account, Account) or account.account_id != self.expected_account:
            raise AccountMismatch()
        if account.ready is not True:
            raise SourceUnavailable(code="native_read_not_ready")

    @staticmethod
    def _contacts(source: NativeReadProvider) -> dict[str, Contact]:
        contacts = source.list_contacts()
        if not isinstance(contacts, tuple) or any(not isinstance(contact, Contact) for contact in contacts):
            raise ValidationError(code="invalid_native_contacts")
        result = {contact.talker: contact for contact in contacts}
        if len(result) != len(contacts):
            raise DataConflict(code="duplicate_native_contact")
        return result

    def health(self) -> dict[str, Any]:
        with self._session(2):
            result = {"ok": True, "ready": True, "accountId": self.expected_account,
                      "source": "native_read_compatibility", "automaticReplyReady": False}
        return result

    def _get(self, path: str, **params: Any) -> Any:
        if path == "/health" and not params:
            return self.health()
        if path != "/contact" or set(params) - {"_timeout", "_retry_read_timeout"}:
            raise ValidationError(code="compat_route_unsupported")
        if "_retry_read_timeout" in params and type(params["_retry_read_timeout"]) is not bool:
            raise ValidationError(code="invalid_compat_retry_flag")
        with self._session(params.get("_timeout", 15)) as source:
            contacts = self._contacts(source)
            rows = []
            for item in contacts.values():
                # R7's contact parser reads named alias fields, not an aliases
                # list. Preserve each distinct name in those fields as well.
                aliases = tuple(dict.fromkeys((item.name, *item.aliases)))
                if len(aliases) > 6:
                    raise IncompleteRead(code="legacy_contact_alias_capacity")
                row = {"username": item.talker, "m_nsUsrName": item.talker,
                       "name": item.name, "aliases": list(item.aliases),
                       "isGroup": item.kind == "group", "isOfficialAccount": item.kind == "official",
                       "type": "user" if item.kind == "private" else item.kind,
                       "isMuted": item.muted}
                if type(item.has_session) is bool:
                    row["hasSession"] = item.has_session
                for key, value in zip(("remark", "m_nsNickName", "wechatNickname", "nickname", "displayName", "chatName"), aliases):
                    row[key] = value
                rows.append(row)
            result = {"contacts": rows}
        return result

    def recent_conversations(self, limit: int = 100) -> list[CompatibilityConversation]:
        if type(limit) is not int or not 1 <= limit <= 10000:
            raise ValidationError(code="invalid_compat_limit")
        with self._session(15) as source:
            contacts = self._contacts(source)
            talkers = source.recent_talkers(limit=limit)
            if not isinstance(talkers, tuple) or len(talkers) > limit or len(set(talkers)) != len(talkers):
                raise ValidationError(code="invalid_native_recent_talkers")
            result = []
            for talker in talkers:
                validate_identifier(talker)
                if talker not in contacts:
                    raise ValidationError(code="native_recent_contact_missing")
                contact = contacts[talker]
                if contact.kind not in {"private", "group", "official"}:
                    continue
                result.append(CompatibilityConversation(talker, contact.name, contact.kind == "group", contact.aliases))
        return result

    def raw_chatlog(self, conversation: Any, start_time: int, end_time: int, *, timeout: float = 30,
                    retry_read_timeout: bool = True) -> list[dict[str, Any]]:
        if type(retry_read_timeout) is not bool:
            raise ValidationError(code="invalid_compat_retry_flag")
        talker = validate_identifier(getattr(conversation, "talker", None))
        if getattr(conversation, "is_group", None) is not False or talker.endswith("@chatroom"):
            raise ValidationError(code="compat_private_identity_required")
        start_ms, end_ms = _seconds_window(start_time, end_time)
        with self._session(timeout) as source:
            records = source.read_native_records(talker, start_ms, end_ms, max_rows=self._max_rows)
            if not isinstance(records, tuple) or len(records) > self._max_rows:
                raise IncompleteRead(code="native_compat_window_incomplete")
            result, seen, previous = [], set(), None
            server_rows, parsed_text_ids = {}, {}
            for record in records:
                row = native_record_to_legacy(talker, record, self_id=self.expected_account)
                key = (record.timestamp_ms, record.sort_seq, record.local_id, record.shard_id, record.message_id)
                if record.message_id in seen or (previous is not None and key < previous):
                    raise DataConflict(code="native_compat_order_or_identity_conflict")
                if not start_ms <= record.timestamp_ms <= end_ms:
                    raise ValidationError(code="native_record_outside_window")
                seen.add(record.message_id)
                previous = key
                server_id = row.get("serverId")
                if server_id in server_rows:
                    existing = server_rows[server_id]
                    signature = lambda item: tuple(item[name] for name in ("createTime", "isSender", "senderId", "type", "content", "decodeStatus"))
                    if signature(existing) != signature(row):
                        raise DataConflict(code="legacy_server_id_conflict")
                    # Positive server identity plus identical source semantics
                    # proves an overlapping copy. Retain every native origin.
                    existing["sourceMessageIds"].extend(row["sourceMessageIds"])
                    continue
                if row["type"] == 1:
                    parsed_id = str(server_id if server_id is not None else row["localId"])
                    if parsed_id in parsed_text_ids:
                        # The old parser cannot distinguish these raw IDs.
                        # Reusing its ledger would lose or mis-target a reply.
                        raise DataConflict(code="legacy_parser_id_ambiguous")
                    parsed_text_ids[parsed_id] = row
                if server_id is not None:
                    server_rows[server_id] = row
                result.append(row)
        return result

    def raw_receipt_chatlog(self, conversation: Any, start_time: int, end_time: int, *, timeout: float) -> list[dict[str, Any]]:
        return self.raw_chatlog(conversation, start_time, end_time, timeout=timeout, retry_read_timeout=False)

    def chatlog(self, conversation: Any, start_time: int, end_time: int, self_nicknames=()) -> list[CompatibilityMessage]:
        # Source order within a second is retained. Media with no decoded text
        # remain visible in raw_chatlog, but are not invented as textual events.
        rows = self.raw_chatlog(conversation, start_time, end_time)
        result = []
        for row in rows:
            if row["type"] != 1 or not row["content"].strip() or type(row["isSender"]) is not bool:
                continue
            raw_id = row.get("serverId", row["localId"])
            result.append(CompatibilityMessage(str(raw_id), conversation.talker, conversation.name,
                          row["content"].strip(), legacy_timestamp(row), row["senderName"], False, row["isSender"]))
        return result
