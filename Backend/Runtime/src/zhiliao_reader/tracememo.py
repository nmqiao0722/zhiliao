"""Strict, injectable TraceMemo reader. Construction performs no I/O.

The pinned R7 mapping uses GET /health, /contact and bounded /chatlog with
startTime/endTime in seconds. No upstream limit is sent: the complete bounded
window is verified before local keyset pagination. Unsupported truncation is
an error, never an apparently complete page. No token or home discovery exists.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
import ipaddress
import json
import math
from typing import Any, Callable, Mapping, Protocol
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from .errors import AccountMismatch, DataConflict, IncompleteRead, ReaderError, SourceUnavailable, ValidationError
from .models import Account, Contact, Cursor, Message, MessagePage, validate_identifier, validate_integer, validate_timestamp, validate_window


class ReadTransport(Protocol):
    def get(self, path: str, *, params: Mapping[str, str | int]) -> Any: ...


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise SourceUnavailable(code="redirect_rejected")


class LocalHTTPTransport:
    """Explicit opt-in, numeric-loopback-only GET transport; no discovery.

    This object does not connect until get() is called. It rejects proxies,
    redirects and routes outside the three reviewed reader endpoints.
    """

    def __init__(self, token: str, base_url: str = "http://127.0.0.1:6131/api/v1", *, timeout: float = 30, max_bytes: int = 16_777_216) -> None:
        parts = urlsplit(base_url)
        try:
            local = ipaddress.ip_address(parts.hostname or "").is_loopback
            port = parts.port
        except ValueError:
            raise ValidationError(code="invalid_local_endpoint") from None
        if not local or parts.scheme != "http" or not port or parts.username or parts.password or parts.query or parts.fragment or parts.path.rstrip("/") != "/api/v1":
            raise ValidationError(code="invalid_local_endpoint")
        if not isinstance(token, str) or not token or any(ord(char) < 33 or ord(char) > 126 for char in token):
            raise ValidationError(code="invalid_token")
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(timeout) or not 0 < timeout <= 300:
            raise ValidationError(code="invalid_timeout")
        if type(max_bytes) is not int or not 1 <= max_bytes <= 67_108_864:
            raise ValidationError(code="invalid_response_limit")
        self._base_url = base_url.rstrip("/")
        self._token = token
        self._timeout = timeout
        self._max_bytes = max_bytes

    def get(self, path: str, *, params: Mapping[str, str | int]) -> Any:
        allowed = {"/health": set(), "/contact": set(), "/chatlog": {"talker", "startTime", "endTime"}}
        if path not in allowed or not isinstance(params, Mapping) or set(params) != allowed[path]:
            raise ValidationError(code="read_route_rejected")
        if path == "/chatlog":
            validate_identifier(params["talker"])
            validate_integer(params["startTime"])
            validate_integer(params["endTime"])
            if params["startTime"] > params["endTime"]:
                raise ValidationError(code="invalid_window")
        suffix = "?" + urlencode(params) if params else ""
        request = Request(self._base_url + path + suffix, headers={"Authorization": "Bearer " + self._token, "Accept": "application/json"}, method="GET")
        try:
            with build_opener(ProxyHandler({}), _NoRedirect()).open(request, timeout=self._timeout) as response:
                if response.status != 200:
                    raise SourceUnavailable()
                raw = response.read(self._max_bytes + 1)
            if len(raw) > self._max_bytes:
                raise IncompleteRead(code="response_too_large")
            return json.loads(raw)
        except ReaderError:
            raise
        except Exception:
            # urllib exceptions include request URLs; never expose their text.
            raise SourceUnavailable() from None


def _object(value: Any) -> dict[str, Any]:
    if type(value) is not dict:
        raise ValidationError(code="invalid_response_shape")
    return value


def _check_envelope(payload: dict[str, Any]) -> None:
    for key in ("ok", "success"):
        if key in payload and (type(payload[key]) is not bool or not payload[key]):
            raise SourceUnavailable(code="upstream_not_successful")
    if "error" in payload and payload["error"] not in (None, ""):
        raise SourceUnavailable(code="upstream_error")


def _records(payload: Any, keys: tuple[str, ...]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Recognize reviewed envelopes; never recursively pick a convenient list."""
    if type(payload) is list:
        records, envelope = payload, {}
    else:
        envelope = _object(payload)
        _check_envelope(envelope)
        candidates = [envelope[key] for key in keys if key in envelope]
        if candidates and "data" in envelope:
            raise ValidationError(code="ambiguous_response_shape")
        if not candidates and "data" in envelope:
            nested = envelope["data"]
            if type(nested) is list:
                records = nested
            elif type(nested) is dict:
                records, nested_meta = _records(nested, keys)
                # The nested layer was already checked. Preserve outer
                # metadata here so it cannot be hidden by an inner default.
                envelope = {**nested_meta, **envelope}
            else:
                raise ValidationError(code="invalid_response_shape")
        elif len(candidates) == 1:
            records = candidates[0]
        else:
            raise ValidationError(code="ambiguous_response_shape")
    if type(records) is not list or any(type(record) is not dict for record in records):
        raise ValidationError(code="invalid_response_shape")
    for key in ("hasMore", "has_more"):
        if key in envelope and (type(envelope[key]) is not bool or envelope[key]):
            raise IncompleteRead()
    if "complete" in envelope and envelope["complete"] is not True:
        raise IncompleteRead()
    for key in ("nextCursor", "next_cursor", "next"):
        if key in envelope and envelope[key] not in (None, ""):
            raise IncompleteRead()
    for key in ("total", "totalCount", "total_count"):
        if key in envelope:
            validate_integer(envelope[key])
            if envelope[key] != len(records):
                raise IncompleteRead()
    return records, envelope


def _identifier(record: Mapping[str, Any], keys: tuple[str, ...], *, numeric: bool = False, required: bool = True) -> str | None:
    values: list[str] = []
    for key in keys:
        if key not in record:
            continue
        value = record[key]
        if numeric and type(value) is int:
            validate_integer(value)
            value = str(value)
        values.append(validate_identifier(value))
    if not values:
        if required:
            raise ValidationError(code="missing_identifier")
        return None
    if len(set(values)) != 1:
        raise DataConflict(code="conflicting_identifier")
    return values[0]


def _strict_bool(record: Mapping[str, Any], keys: tuple[str, ...], *, required: bool = False) -> bool | None:
    values = [record[key] for key in keys if key in record]
    if any(type(value) is not bool for value in values):
        raise ValidationError(code="invalid_boolean")
    if len(set(values)) > 1:
        raise DataConflict(code="conflicting_boolean")
    if not values:
        if required:
            raise ValidationError(code="missing_direction")
        return None
    return values[0]


def _timestamp(record: Mapping[str, Any]) -> int:
    values: list[int] = []
    for key in ("timestamp_ms", "timestampMs", "createTime", "timestamp", "msgTime", "time"):
        if key not in record:
            continue
        raw = record[key]
        if isinstance(raw, bool) or not isinstance(raw, (str, int, float)):
            raise ValidationError(code="invalid_timestamp")
        try:
            parsed = Decimal(str(raw))
            if not parsed.is_finite() or parsed < 0:
                raise InvalidOperation()
            # Pinned TraceMemo accepts Unix seconds or milliseconds.
            if key not in {"timestamp_ms", "timestampMs"} and parsed <= 10_000_000_000:
                parsed *= 1000
            if parsed != parsed.to_integral_value():
                raise InvalidOperation()
            values.append(validate_timestamp(int(parsed)))
        except (InvalidOperation, ValueError, OverflowError):
            raise ValidationError(code="invalid_timestamp") from None
    if not values:
        raise ValidationError(code="missing_timestamp")
    if len(set(values)) > 1:
        raise DataConflict(code="conflicting_timestamp")
    return values[0]


_TYPE_MAP = {
    "1": "text", "text": "text", "message": "text", "普通文本": "text", "文本消息": "text", "文字消息": "text",
    "3": "image", "image": "image", "图片": "image", "照片": "image",
    "34": "voice", "voice": "voice", "语音": "voice", "语音消息": "voice",
    "43": "video", "video": "video", "视频": "video", "视频消息": "video",
    "47": "sticker", "sticker": "sticker", "emoji": "sticker", "表情包": "sticker",
    "48": "location", "location": "location", "位置": "location",
    "49": "link", "link": "link", "链接": "link", "file": "file", "文件": "file",
    "10000": "system", "system": "system", "系统消息": "system",
    "10002": "recall", "recall": "recall", "撤回消息": "recall", "unknown": "unknown",
}


def _message_type(record: Mapping[str, Any]) -> str:
    values = []
    for key in ("type", "message_type", "messageType"):
        if key in record:
            raw = record[key]
            if isinstance(raw, bool) or not isinstance(raw, (str, int)):
                raise ValidationError(code="invalid_message_type")
            value = _TYPE_MAP.get(str(raw).lower())
            if value is None:
                raise ValidationError(code="unsupported_message_type")
            values.append(value)
    if not values:
        raise ValidationError(code="missing_message_type")
    if len(set(values)) > 1:
        raise DataConflict(code="conflicting_message_type")
    return values[0]


class TraceMemoAdapter:
    """A read-only adapter with an injected transport and verified account ID.

    expected account_id constrains identity; it never supplies absent identity.
    Legacy health responses without an account ID are rejected. Such versions
    require a separately verified identity transport before use.
    """

    def __init__(self, transport: ReadTransport, account_id: str | None = None, *, identity_probe: Callable[[], str] | None = None) -> None:
        if not callable(getattr(transport, "get", None)):
            raise ValidationError(code="invalid_transport")
        if account_id is not None:
            validate_identifier(account_id)
        if identity_probe is not None and not callable(identity_probe):
            raise ValidationError(code="invalid_identity_probe")
        self._transport = transport
        self._expected_account_id = account_id
        self._identity_probe = identity_probe
        self._bound_account_id: str | None = None
        self._snapshot: tuple[tuple[str, str, int, int], tuple[Message, ...]] | None = None

    def _get(self, path: str, **params: str | int) -> Any:
        try:
            return self._transport.get(path, params=params)
        except ReaderError:
            raise
        except Exception:
            raise SourceUnavailable() from None

    def health(self) -> Account:
        payload = _object(self._get("/health"))
        _check_envelope(payload)
        layers = [payload]
        if "data" in payload:
            nested_payload = _object(payload["data"])
            _check_envelope(nested_payload)
            layers.append(nested_payload)
        # Do not replace the outer envelope with its data layer: that would
        # discard an explicit account mismatch or an outer ready=False.
        accounts, readiness = [], []
        for layer in layers:
            identity = _identifier(layer, ("account_id", "accountId", "wxid"), required=False)
            if identity is not None:
                accounts.append(identity)
            if "account" in layer:
                accounts.append(_identifier(_object(layer["account"]), ("account_id", "accountId", "wxid", "username")))
            ready_value = _strict_bool(layer, ("ready", "isReady"))
            if ready_value is not None:
                readiness.append(ready_value)
        if len(set(accounts)) > 1:
            raise DataConflict(code="conflicting_account")
        if len(set(readiness)) > 1:
            raise DataConflict(code="conflicting_ready")
        if not readiness:
            raise ValidationError(code="missing_ready")
        account = accounts[0] if accounts else None
        if account is None:
            if self._identity_probe is None:
                raise SourceUnavailable(code="account_identity_unavailable")
            try:
                account = validate_identifier(self._identity_probe())
            except ReaderError:
                raise
            except Exception:
                raise SourceUnavailable(code="account_identity_unavailable") from None
        ready = readiness[0]
        if any(expected is not None and expected != account for expected in (self._expected_account_id, self._bound_account_id)):
            self._snapshot = None
            raise AccountMismatch()
        self._bound_account_id = account
        return Account(account, ready, "tracememo")

    def _ready(self) -> Account:
        account = self.health()
        if not account.ready:
            raise SourceUnavailable(code="source_not_ready")
        return account

    def list_contacts(self) -> tuple[Contact, ...]:
        self._ready()
        records, _ = _records(self._get("/contact"), ("contacts",))
        contacts: dict[str, Contact] = {}
        for record in records:
            talker = _identifier(record, ("m_nsUsrName", "talker", "username", "wxid", "conversationId"))
            aliases = []
            for key in ("remark", "m_nsNickName", "wechatNickname", "nickname", "displayName", "chatName", "name"):
                if key in record:
                    value = record[key]
                    if not isinstance(value, str):
                        raise ValidationError(code="invalid_contact_text")
                    if value.strip() and value.strip() not in aliases:
                        aliases.append(value.strip())
            group = _strict_bool(record, ("isChatRoom", "isGroup", "is_group"))
            official = _strict_bool(record, ("isOfficialAccount", "is_official_account"))
            raw_kind = record.get("type")
            kinds = {"user": "private", "private": "private", "person": "private", "contact": "private", "group": "group", "chatroom": "group", "official": "official", "official_account": "official", "unknown": "unknown"}
            if raw_kind is not None and (not isinstance(raw_kind, str) or raw_kind.lower() not in kinds):
                raise ValidationError(code="invalid_contact_kind")
            kind = kinds.get(raw_kind.lower(), "unknown") if raw_kind is not None else "unknown"
            inferred_group = talker.endswith("@chatroom")
            inferred_official = talker.startswith("gh_")
            if (group is False and (inferred_group or kind == "group")) or (official is False and (inferred_official or kind == "official")):
                raise DataConflict(code="conflicting_contact_kind")
            if group is True or inferred_group:
                if kind not in {"unknown", "group"} or official is True or inferred_official:
                    raise DataConflict(code="conflicting_contact_kind")
                kind = "group"
            elif official is True or inferred_official:
                if kind not in {"unknown", "official"}:
                    raise DataConflict(code="conflicting_contact_kind")
                kind = "official"
            elif kind == "unknown" and group is False and official is False:
                kind = "private"
            # An untyped, absent, or non-boolean mute is unknown, never False.
            muted = record.get("isMuted") if type(record.get("isMuted")) is bool else None
            contact = Contact(talker, aliases[0] if aliases else "", tuple(aliases), kind, muted)
            if talker in contacts and contacts[talker] != contact:
                raise DataConflict(code="conflicting_contact")
            contacts[talker] = contact
        self._ready()
        return tuple(sorted(contacts.values(), key=lambda item: item.talker))

    def _message(self, record: dict[str, Any], account: Account, talker: str) -> Message:
        source_talker = _identifier(record, ("talker", "conversationId"), required=False)
        if source_talker is not None and source_talker != talker:
            raise DataConflict(code="wrong_conversation")
        source_account = _identifier(record, ("account_id", "accountId"), required=False)
        if source_account is not None and source_account != account.account_id:
            raise AccountMismatch()
        # Server and local IDs are different namespaces; aliases within each
        # namespace must agree. No hashes of body text are invented as IDs.
        identity = _identifier(record, ("message_id", "messageId", "id"), numeric=True, required=False)
        server_id = _identifier(record, ("serverId", "msgSvrId", "msgId"), numeric=True, required=False)
        sequence = None
        for key in ("sequence", "localId", "local_id"):
            if key in record:
                raw = record[key]
                if isinstance(raw, str) and raw.isascii() and raw.isdecimal():
                    raw = int(raw)
                value = validate_integer(raw)
                if sequence is not None and sequence != value:
                    raise DataConflict(code="conflicting_sequence")
                sequence = value
        if sequence is None:
            raise ValidationError(code="missing_sequence")
        timestamp_ms = _timestamp(record)
        if identity in (None, "0"):
            if server_id in (None, "0"):
                # localId repeats across message shards. Timestamp+localId
                # cannot distinguish identical same-second messages, so it
                # must never be promoted to a global, deduplicatable ID.
                raise ValidationError(code="missing_stable_message_identity")
            identity = server_id
        outgoing = _strict_bool(record, ("isSender", "isSend", "isSelf", "fromMe", "isOutgoing", "outgoing"), required=True)
        direction = "outgoing" if outgoing else "incoming"
        if "direction" in record and record["direction"] != direction:
            raise DataConflict(code="conflicting_direction")
        sender = _identifier(record, ("senderId", "sender_id", "senderUsername", "sender_username", "fromUserName"))
        if outgoing != (sender == account.account_id):
            raise DataConflict(code="conflicting_sender_direction")
        content = record.get("content")
        if not isinstance(content, str):
            raise ValidationError(code="invalid_content")
        return Message(account.account_id, talker, identity, sequence, timestamp_ms, direction, sender, content, _message_type(record))

    def read_messages(self, talker: str, start_ms: int, end_ms: int, limit: int = 200, cursor: Cursor | None = None) -> MessagePage:
        validate_identifier(talker)
        validate_window(start_ms, end_ms, limit, cursor)
        account = self._ready()
        snapshot_key = (account.account_id, talker, start_ms, end_ms)
        if cursor is not None and self._snapshot is not None and self._snapshot[0] == snapshot_key:
            messages = self._snapshot[1]
            if not any(item.sort_key == cursor.sort_key for item in messages):
                raise ValidationError(code="cursor_not_in_window")
            remaining = tuple(item for item in messages if item.sort_key > cursor.sort_key)
            complete = len(remaining) <= limit
            page = remaining[:limit]
            return MessagePage(page, None if complete else Cursor.from_message(page[-1]), complete)
        # A continuation must refer to this adapter's retained window snapshot;
        # silently re-reading a changing service could skip late arrivals.
        if cursor is not None:
            raise IncompleteRead(code="cursor_snapshot_unavailable")
        # Widen to whole seconds, then filter in ms; retaining equal-second
        # records is essential for safe cursor continuation.
        records, _ = _records(self._get("/chatlog", talker=talker, startTime=start_ms // 1000, endTime=max(1, (end_ms + 999) // 1000)), ("messages", "records", "items", "list"))
        unique: dict[str, Message] = {}
        for record in records:
            message = self._message(record, account, talker)
            if message.message_id in unique and unique[message.message_id] != message:
                raise DataConflict(code="conflicting_message")
            unique[message.message_id] = message
        self._ready()
        messages = tuple(sorted((item for item in unique.values() if start_ms <= item.timestamp_ms <= end_ms), key=lambda item: item.sort_key))
        self._snapshot = (snapshot_key, messages)
        complete = len(messages) <= limit
        page = tuple(messages[:limit])
        return MessagePage(page, None if complete else Cursor.from_message(page[-1]), complete)
