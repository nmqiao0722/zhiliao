"""Compare reader windows without returning names, bodies, or raw identifiers."""

from __future__ import annotations

from collections import Counter, defaultdict
import hashlib
import hmac
import json
import secrets
from typing import Any

from .datasource import DataSource
from .errors import AccountMismatch, IncompleteRead, SourceUnavailable, ValidationError
from .models import Contact, Message, validate_identifier, validate_window


def _fingerprint(key: bytes, category: str, value: Any) -> str:
    raw = json.dumps([category, value], sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    return hmac.new(key, raw, hashlib.sha256).hexdigest()[:24]


def _collect(source: DataSource, account_id: str, talker: str, start_ms: int, end_ms: int, limit: int, max_pages: int) -> tuple[tuple[Message, ...], dict[str, int]]:
    result: list[Message] = []
    seen: dict[str, Message] = {}
    cursor = None
    previous_key = None
    stats = {"pages": 0, "duplicates": 0, "conflicting_duplicates": 0, "order_violations": 0}
    for _ in range(max_pages):
        page = source.read_messages(talker, start_ms, end_ms, limit=limit, cursor=cursor)
        stats["pages"] += 1
        if len(page.messages) > limit:
            raise IncompleteRead(code="page_limit_exceeded")
        for message in page.messages:
            if message.account_id != account_id:
                raise AccountMismatch()
            if message.talker != talker or not start_ms <= message.timestamp_ms <= end_ms:
                raise ValidationError(code="message_outside_requested_window")
            if previous_key is not None and message.sort_key <= previous_key:
                stats["order_violations"] += 1
            previous_key = message.sort_key
            if message.message_id in seen:
                stats["duplicates"] += 1
                stats["conflicting_duplicates"] += seen[message.message_id] != message
            else:
                seen[message.message_id] = message
                result.append(message)
        if page.complete:
            if source.health().account_id != account_id:
                raise AccountMismatch()
            return tuple(result), stats
        if page.next_cursor is None or (cursor is not None and page.next_cursor <= cursor):
            raise IncompleteRead(code="cursor_not_advancing")
        cursor = page.next_cursor
    raise IncompleteRead(code="page_budget_exceeded")


def _contact_index(contacts: tuple[Contact, ...]) -> dict[str, Contact]:
    result = {}
    for contact in contacts:
        if contact.talker in result:
            raise ValidationError(code="duplicate_contact")
        result[contact.talker] = contact
    return result


def compare_sources(left: DataSource, right: DataSource, talker: str, start_ms: int, end_ms: int, *, limit: int = 200, fingerprint_key: bytes | None = None, max_pages: int = 10_000) -> dict[str, Any]:
    """Return only fixed categories, counts and keyed, short-lived fingerprints.

    A caller can supply a secret fingerprint_key to compare repeated reports.
    The default key is random for each report so IDs cannot be dictionary-
    attacked or correlated across unrelated reports. The key is never returned.
    """
    validate_identifier(talker)
    validate_window(start_ms, end_ms, limit)
    if type(max_pages) is not int or not 1 <= max_pages <= 100_000:
        raise ValidationError(code="invalid_page_budget")
    key = secrets.token_bytes(32) if fingerprint_key is None else fingerprint_key
    if not isinstance(key, bytes) or len(key) < 16:
        raise ValidationError(code="invalid_fingerprint_key")
    left_account, right_account = left.health(), right.health()
    if left_account.account_id != right_account.account_id:
        raise AccountMismatch()
    if not left_account.ready or not right_account.ready:
        raise SourceUnavailable(code="source_not_ready")
    left_contacts = _contact_index(left.list_contacts())
    right_contacts = _contact_index(right.list_contacts())
    left_messages, left_stats = _collect(left, left_account.account_id, talker, start_ms, end_ms, limit, max_pages)
    right_messages, right_stats = _collect(right, right_account.account_id, talker, start_ms, end_ms, limit, max_pages)
    a = {item.message_id: item for item in left_messages}
    b = {item.message_id: item for item in right_messages}
    common = set(a) & set(b)
    only_left, only_right = set(a) - set(b), set(b) - set(a)
    changed = {identity for identity in common if a[identity] != b[identity]}
    # Sources can namespace their public message IDs differently (for example
    # a snapshot reader must include its shard). Compare window coverage with
    # one-to-one semantic multiplicities as well as exact identity equality.
    def semantic(message: Message) -> tuple:
        return (message.timestamp_ms, message.sequence, message.direction, message.sender_id, message.message_type, message.content)
    left_semantics = Counter(semantic(item) for item in left_messages)
    right_semantics = Counter(semantic(item) for item in right_messages)
    left_semantic_only = left_semantics - right_semantics
    right_semantic_only = right_semantics - left_semantics
    semantic_matches = sum((left_semantics & right_semantics).values())
    left_semantic_ids, right_semantic_ids = defaultdict(set), defaultdict(set)
    for item in left_messages: left_semantic_ids[semantic(item)].add(item.message_id)
    for item in right_messages: right_semantic_ids[semantic(item)].add(item.message_id)
    namespace_changes = sum(min(left_semantics[item], right_semantics[item]) - len(left_semantic_ids[item] & right_semantic_ids[item]) for item in left_semantics.keys() & right_semantics.keys())
    shared_contacts = set(left_contacts) & set(right_contacts)
    mute_changes = sum(left_contacts[item].muted != right_contacts[item].muted for item in shared_contacts)
    kind_changes = sum(left_contacts[item].kind != right_contacts[item].kind for item in shared_contacts)
    name_changes = sum((left_contacts[item].name, left_contacts[item].aliases) != (right_contacts[item].name, right_contacts[item].aliases) for item in shared_contacts)
    only_left_contacts = set(left_contacts) - set(right_contacts)
    only_right_contacts = set(right_contacts) - set(left_contacts)
    order_difference = tuple(item.message_id for item in left_messages if item.message_id in common) != tuple(item.message_id for item in right_messages if item.message_id in common)
    mismatch = bool(only_left or only_right or changed or mute_changes or kind_changes or name_changes or only_left_contacts or only_right_contacts or order_difference or left_stats["duplicates"] or right_stats["duplicates"] or left_stats["order_violations"] or right_stats["order_violations"])
    fingerprints = lambda category, items: sorted(_fingerprint(key, category, item) for item in items)
    report = {
        "status": "different" if mismatch else "match",
        "messages": {
            "left_count": len(a), "right_count": len(b), "common_count": len(common),
            "left_only_count": len(only_left), "right_only_count": len(only_right), "changed_count": len(changed),
            "identity_namespace_difference_count": namespace_changes,
            "left_incoming_count": sum(item.direction == "incoming" for item in left_messages),
            "right_incoming_count": sum(item.direction == "incoming" for item in right_messages),
            "left_outgoing_count": sum(item.direction == "outgoing" for item in left_messages),
            "right_outgoing_count": sum(item.direction == "outgoing" for item in right_messages),
            "order_difference_count": int(order_difference),
        },
        "window_coverage": {"left_complete_count": 1, "right_complete_count": 1, "semantic_matched_count": semantic_matches, "left_missing_count": sum(right_semantic_only.values()), "right_missing_count": sum(left_semantic_only.values())},
        "contacts": {
            "left_count": len(left_contacts), "right_count": len(right_contacts), "common_count": len(shared_contacts),
            "left_only_count": len(only_left_contacts), "right_only_count": len(only_right_contacts),
            "mute_difference_count": mute_changes, "kind_difference_count": kind_changes, "name_difference_count": name_changes,
            "left_unknown_mute_count": sum(item.muted is None for item in left_contacts.values()),
            "right_unknown_mute_count": sum(item.muted is None for item in right_contacts.values()),
        },
        "left_diagnostics": left_stats,
        "right_diagnostics": right_stats,
        "fingerprints": {
            "left_only_messages": fingerprints("message", only_left),
            "right_only_messages": fingerprints("message", only_right),
            "changed_messages": fingerprints("message", changed),
            "left_only_contacts": fingerprints("contact", only_left_contacts),
            "right_only_contacts": fingerprints("contact", only_right_contacts),
            "left_only_records": fingerprints("record", left_semantic_only.elements()),
            "right_only_records": fingerprints("record", right_semantic_only.elements()),
        },
    }
    return report
