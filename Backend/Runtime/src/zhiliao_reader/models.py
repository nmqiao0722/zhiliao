"""Immutable data-source contract; identity, type, and time errors fail closed."""

from __future__ import annotations

from dataclasses import dataclass
import re

from .errors import InvalidCursor, ValidationError

MAX_TIMESTAMP_MS = 253_402_300_799_999
MAX_SEQUENCE = 9_223_372_036_854_775_807
CONTACT_KINDS = frozenset({"private", "group", "official", "unknown"})
MESSAGE_TYPES = frozenset({"text", "image", "sticker", "voice", "video", "file", "location", "link", "system", "recall", "unknown"})
_IDENTIFIER = re.compile(r"[A-Za-z0-9_.@:+-]{1,256}\Z", re.ASCII)


def validate_identifier(value: object) -> str:
    if not isinstance(value, str) or not _IDENTIFIER.fullmatch(value):
        raise ValidationError(code="invalid_identifier")
    return value


def validate_integer(value: object, *, maximum: int = MAX_SEQUENCE) -> int:
    if type(value) is not int or not 0 <= value <= maximum:
        raise ValidationError(code="invalid_integer")
    return value


def validate_timestamp(value: object) -> int:
    return validate_integer(value, maximum=MAX_TIMESTAMP_MS)


def validate_window(start_ms: int, end_ms: int, limit: int = 200, cursor: Cursor | None = None) -> None:
    validate_timestamp(start_ms)
    validate_timestamp(end_ms)
    if start_ms > end_ms:
        raise ValidationError(code="invalid_window")
    if type(limit) is not int or not 1 <= limit <= 10_000:
        raise ValidationError(code="invalid_limit")
    if cursor is not None and (not isinstance(cursor, Cursor) or not start_ms <= cursor.timestamp_ms <= end_ms):
        raise InvalidCursor()


@dataclass(frozen=True, slots=True)
class Account:
    account_id: str
    ready: bool
    source: str

    def __post_init__(self) -> None:
        validate_identifier(self.account_id)
        if type(self.ready) is not bool:
            raise ValidationError(code="invalid_ready")
        validate_identifier(self.source)


@dataclass(frozen=True, slots=True)
class Contact:
    talker: str
    name: str
    aliases: tuple[str, ...]
    kind: str
    muted: bool | None
    has_session: bool | None = None

    def __post_init__(self) -> None:
        validate_identifier(self.talker)
        if not isinstance(self.name, str) or type(self.aliases) is not tuple or any(not isinstance(item, str) for item in self.aliases):
            raise ValidationError(code="invalid_contact_text")
        if not isinstance(self.kind, str) or self.kind not in CONTACT_KINDS:
            raise ValidationError(code="invalid_contact_kind")
        if self.muted is not None and type(self.muted) is not bool:
            raise ValidationError(code="invalid_mute")
        if self.has_session is not None and type(self.has_session) is not bool:
            raise ValidationError(code="invalid_session_presence")


@dataclass(frozen=True, slots=True)
class Message:
    account_id: str
    talker: str
    message_id: str
    sequence: int
    timestamp_ms: int
    direction: str
    sender_id: str
    content: str
    message_type: str = "text"

    def __post_init__(self) -> None:
        for value in (self.account_id, self.talker, self.message_id, self.sender_id):
            validate_identifier(value)
        validate_integer(self.sequence)
        validate_timestamp(self.timestamp_ms)
        if not isinstance(self.direction, str) or self.direction not in {"incoming", "outgoing"}:
            raise ValidationError(code="invalid_direction")
        if not isinstance(self.content, str):
            raise ValidationError(code="invalid_content")
        if not isinstance(self.message_type, str) or self.message_type not in MESSAGE_TYPES:
            raise ValidationError(code="invalid_message_type")

    @property
    def sort_key(self) -> tuple[int, int, str]:
        return (self.timestamp_ms, self.sequence, self.message_id)


@dataclass(frozen=True, slots=True, order=True)
class Cursor:
    timestamp_ms: int
    sequence: int
    message_id: str

    def __post_init__(self) -> None:
        validate_timestamp(self.timestamp_ms)
        validate_integer(self.sequence)
        validate_identifier(self.message_id)

    @classmethod
    def from_message(cls, message: Message) -> Cursor:
        return cls(*message.sort_key)

    @property
    def sort_key(self) -> tuple[int, int, str]:
        return (self.timestamp_ms, self.sequence, self.message_id)


@dataclass(frozen=True, slots=True)
class MessagePage:
    messages: tuple[Message, ...]
    next_cursor: Cursor | None
    complete: bool

    def __post_init__(self) -> None:
        if type(self.messages) is not tuple or any(not isinstance(item, Message) for item in self.messages):
            raise ValidationError(code="invalid_page")
        if type(self.complete) is not bool or (self.next_cursor is not None and not isinstance(self.next_cursor, Cursor)):
            raise ValidationError(code="invalid_page")
        keys = tuple(item.sort_key for item in self.messages)
        if keys != tuple(sorted(set(keys))):
            raise ValidationError(code="invalid_page_order")
        if len({item.message_id for item in self.messages}) != len(self.messages):
            raise ValidationError(code="duplicate_page_identity")
        if len({(item.account_id, item.talker) for item in self.messages}) > 1:
            raise ValidationError(code="mixed_page_identity")
        if self.complete and self.next_cursor is not None:
            raise InvalidCursor()
        if not self.complete and (not self.messages or self.next_cursor != Cursor.from_message(self.messages[-1])):
            raise InvalidCursor()
