"""Read-only, fail-closed adapters around the MIT upstream TraceMemo reader.

Returned text is untrusted chat data. This module does not interpret instructions,
call a model, log private records, or import a WeChat sender.
"""

from dataclasses import dataclass
from datetime import datetime
import hashlib
import json
import math
from pathlib import Path
import sys
from typing import Any

from zhiliao_reader.errors import ReaderError


_UPSTREAM = Path(__file__).resolve().parent / "vendor" / "wechat-auto-reply"
if str(_UPSTREAM) not in sys.path:
    sys.path.insert(0, str(_UPSTREAM))

from macos.tracememo_poller import Conversation, TraceMemoClient, parse_messages
from scripts.tracememo_contacts import parse_contacts


class DraftDataError(RuntimeError):
    """A fixed user-facing error, never an upstream exception with private data."""


@dataclass(frozen=True)
class DraftWindow:
    contact: dict[str, Any]
    turns: list[dict[str, str]]
    latest_key: str
    incoming_text: str
    incoming_time: str


def _personal_contact(contact: Any) -> bool:
    if not isinstance(contact, dict):
        return False
    talker = contact.get("talker")
    if not isinstance(talker, str) or not talker or talker != talker.strip():
        return False
    identifier = talker.casefold()
    return not (
        contact.get("isGroup")
        or contact.get("isOfficialAccount")
        or identifier.endswith("@chatroom")
        or identifier.startswith("gh_")
        or identifier == "filehelper"
    )


def available_contacts(client: TraceMemoClient) -> list[dict[str, Any]]:
    """Return personal contacts by exact talker, putting recent ones first."""
    try:
        payload = client._get("/contact")
        if not isinstance(payload, dict) or not isinstance(payload.get("contacts"), list):
            raise DraftDataError("联系人列表格式无法识别，请确认 TraceMemo 已连接。")
        if not all(isinstance(row, dict) for row in payload["contacts"]):
            raise DraftDataError("联系人列表格式无法识别，请确认 TraceMemo 已连接。")
        contacts = [row for row in parse_contacts(payload) if _personal_contact(row)]
        rank: dict[str, int] = {}
        for conversation in client.recent_conversations():
            rank.setdefault(conversation.talker, len(rank))
        # Python's stable sort retains the upstream contact order for the rest.
        return sorted(contacts, key=lambda row: rank.get(row["talker"], len(rank)))
    except DraftDataError:
        raise
    except Exception:
        raise DraftDataError("读取联系人列表失败，请检查 TraceMemo 本地 API 连接。") from None


def _timestamp(record: dict[str, Any]) -> float:
    value = record.get("createTime")
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise DraftDataError("聊天记录缺少可靠时间，暂不生成回复。")
    try:
        timestamp = float(value)
    except (TypeError, ValueError, OverflowError):
        raise DraftDataError("聊天记录缺少可靠时间，暂不生成回复。") from None
    if not math.isfinite(timestamp) or timestamp <= 0:
        raise DraftDataError("聊天记录缺少可靠时间，暂不生成回复。")
    if timestamp > 10_000_000_000:
        timestamp /= 1000  # Match the pinned TraceMemo parser's millisecond handling.
    return timestamp


def _source_id(record: dict[str, Any]) -> str:
    # localId alone repeats across database shards. It is always combined with
    # talker, time, direction and the original content hash below.
    for field in ("serverId", "msgSvrId", "msgId", "id", "messageId", "localId"):
        value = record.get(field)
        if isinstance(value, bool) or not isinstance(value, (str, int)):
            continue
        normalized = str(value).strip()
        if normalized and normalized != "0":
            return f"{field}:{normalized}"
    return ""


def _record_key(talker: str, record: dict[str, Any], timestamp: float) -> str:
    raw_text = record["content"]
    fingerprint = {
        "talker": talker,
        "source_id": _source_id(record),
        "timestamp": timestamp,
        "isSender": record["isSender"],
        "content_sha256": hashlib.sha256(raw_text.encode("utf-8", "surrogatepass")).hexdigest(),
    }
    return hashlib.sha256(
        json.dumps(fingerprint, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def _text_message(record: dict[str, Any], conversation: Conversation):
    # TraceMemo 2.5.2's canonical direction must be an actual boolean. Do not
    # adopt upstream's numeric/string compatibility for this reviewed flow.
    if type(record.get("isSender")) is not bool:
        return None
    if not isinstance(record.get("content"), str) or not record["content"].strip():
        return None
    if record.get("type") is None or record.get("from") == "system":
        return None
    content_data = record.get("contentData")
    if isinstance(content_data, dict) and content_data.get("type") == "system":
        return None
    normalized = parse_messages([record], conversation)
    if len(normalized) != 1 or normalized[0].message_type != "text":
        return None
    return normalized[0]


def _display_time(timestamp: float) -> str:
    try:
        return datetime.fromtimestamp(timestamp).astimezone().isoformat(timespec="seconds")
    except (ValueError, OverflowError, OSError):
        raise DraftDataError("聊天记录时间无法识别，暂不生成回复。") from None


def load_draft_window(
    client: TraceMemoClient,
    contact: dict[str, Any],
    now: float,
    max_turns: int = 12,
    *,
    target_message_id: str | None = None,
) -> DraftWindow:
    """Read only the selected talker's last 48h; the final turn appears once.

    Without a target, validate the newest raw record as before. The live bot
    supplies an incoming message ID: validate that exact record, and build
    context only up to it. Later messages, outgoing replies and read receipts
    must not disqualify another independently queued incoming message.
    """
    if not _personal_contact(contact):
        raise DraftDataError("请选择有稳定会话标识的个人联系人。")
    if type(max_turns) is not int or max_turns < 1:
        raise DraftDataError("聊天上下文条数设置无效。")
    if isinstance(now, bool) or not isinstance(now, (int, float)) or not math.isfinite(now) or now <= 0:
        raise DraftDataError("本机时间无法确认，请校准时间后重试。")

    talker = contact["talker"]
    name = contact.get("name")
    conversation = Conversation(
        talker=talker,
        name=name if isinstance(name, str) and name else talker,
        is_group=False,
    )
    end_time = int(now)
    start_time = end_time - 48 * 3600
    try:
        raw_records = client.raw_chatlog(conversation, start_time, end_time)
    except ReaderError:
        # Keep native identity/integrity failures fatal and temporary reads
        # retryable. Turning either into a draft error loses that distinction.
        raise
    except Exception:
        raise DraftDataError("读取所选会话失败，请重试。诊断编号：conversation_read_failed") from None
    if not isinstance(raw_records, list) or not all(isinstance(row, dict) for row in raw_records):
        raise DraftDataError("聊天记录格式无法识别，请确认 TraceMemo 已连接。")
    if not raw_records:
        raise DraftDataError("所选会话近 48 小时没有可用记录。")
    # Only the canonical username or its deterministic MD5 is a valid alias.
    # Never trust arbitrary per-record IDs supplied with the chat payload.
    allowed_ids = {None, "", talker, hashlib.md5(talker.encode("utf-8")).hexdigest()}
    if any(not isinstance(row.get("sessionId"), (str, type(None)))
           or row.get("sessionId") not in allowed_ids for row in raw_records):
        raise DraftDataError("会话标识无法核对，请刷新联系人后重试。")

    # Preserve source order when multiple records share a second. The upstream
    # whole-list parser sorts equal times by ID, which cannot establish recency.
    dated_records = [(row, _timestamp(row)) for row in raw_records]
    if any(timestamp < start_time or timestamp > end_time for _, timestamp in dated_records):
        raise DraftDataError("聊天时间范围无法核对，请刷新后重试。")
    dated_records.sort(key=lambda item: item[1])
    if target_message_id is not None:
        if not isinstance(target_message_id, str) or not target_message_id:
            raise DraftDataError("待回复消息标识无法确认。")
        matches = []
        for index, (row, timestamp) in enumerate(dated_records):
            try:
                parsed = parse_messages([row], conversation)
            except Exception:
                raise DraftDataError("聊天记录格式无法核对，稍后重试。") from None
            if len(parsed) == 1 and parsed[0].message_id == target_message_id:
                if type(row.get("isSender")) is not bool or not isinstance(row.get("content"), str):
                    raise DraftDataError("待回复消息格式无法核对，稍后重试。")
                matches.append((index, _record_key(talker, row, timestamp)))
        if not matches or len({key for _, key in matches}) != 1:
            raise DraftDataError("待回复消息不存在或标识冲突，稍后重试。")
        dated_records = dated_records[:matches[-1][0] + 1]
    latest, latest_timestamp = dated_records[-1]
    if type(latest.get("isSender")) is not bool:
        raise DraftDataError("最新记录的收发方向无法确认，暂不生成回复。")
    if latest["isSender"]:
        raise DraftDataError("最新记录已经是你发出的消息，暂不生成回复。")
    try:
        latest_message = _text_message(latest, conversation)
    except Exception:
        raise DraftDataError("最新记录格式无法识别，暂不生成回复。") from None
    if latest_message is None:
        raise DraftDataError("最新记录不是可回复的普通文字，暂不生成回复。")
    latest_key = _record_key(talker, latest, latest_timestamp)

    turns_reversed: list[dict[str, str]] = []
    seen: set[str] = set()
    for row, timestamp in reversed(dated_records):
        try:
            message = _text_message(row, conversation)
        except Exception:
            raise DraftDataError("聊天记录格式无法识别，暂不生成回复。") from None
        if message is None:
            continue
        key = _record_key(talker, row, timestamp)
        if key in seen:
            continue
        seen.add(key)
        turns_reversed.append({
            "role": "assistant" if message.outgoing else "user",
            "text": message.text,
            "time": _display_time(timestamp),
            "id": key,
        })
        if len(turns_reversed) >= max_turns:
            break
    turns = list(reversed(turns_reversed))
    if not turns or turns[-1]["id"] != latest_key:
        raise DraftDataError("最新来信无法可靠核对，请刷新后重试。")
    return DraftWindow(
        contact=dict(contact),
        turns=turns,
        latest_key=latest_key,
        incoming_text=latest_message.text,
        incoming_time=turns[-1]["time"],
    )
