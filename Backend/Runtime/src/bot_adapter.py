"""Private-chat polling with a scan-first, per-peer fair queue and serial sends."""
from __future__ import annotations

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
import math
from pathlib import Path
import re
import time
from types import SimpleNamespace
import unicodedata
from dataclasses import dataclass, replace

from draft_data import DraftDataError, ReaderError, _personal_contact, _timestamp, load_draft_window
from core.models import normalize_chat_name
from macos.tracememo_poller import ChatMessage, Conversation, Poller, TickStats, TraceMemoError, parse_messages
from core.llm_openai import LLMConfigError
from macos.wechat_sender import SenderError, _compact_name, _ocr_name_key
from scripts.tracememo_contacts import parse_contacts
from runtime_prompt import RuntimePrompt
from owner_fact_dialog import OwnerFactDialogError
from profile_scope import reply_in_scope, owner_name_reply
from owner_reality import unsupported_activity
from casual_style import sounds_lecturing, space_short_clauses, split_clear_short_clauses, unfinished_part_boundary
from v31_prompt import V31Request

_WAIT_LABELS = {
    "wechat_capture_hidden": "微信主窗口开启了截图隐藏保护",
    "wechat_window_not_visible": "微信窗口尚未真正显示到前台",
    "wechat_surface_unavailable": "微信实际窗口暂未核对成功",
    "user_busy": "旧模式正在等待键鼠空闲",
    "sender_lock_busy": "另一条微信发送尚未结束",
    "sidebar_target_pending": "左侧会话列表尚未定位到目标",
    "sidebar_overlay_pending": "微信搜索浮层尚未关闭",
    "wechat_capture_unavailable": "微信画面不可读，已停止无效查找",
    "wechat_capture_interrupted": "读取微信画面时窗口发生变化",
    "wechat_capture_busy": "微信截图操作尚未结束",
    "context_check_pending": "消息记录暂时未核对成功",
    "frontmost_switch_deferred": "等待切换微信前台",
    "wechat_not_frontmost": "发送前微信不在前台",
    "title_not_confirmed": "会话标题尚未核对成功",
    "input_readback_mismatch": "输入框文字核对不一致",
    "input_text_not_confirmed": "输入框文字尚未核对成功",
    "awaiting_receipt": "已尝试发送，等待本机会话记录确认",
    "sidebar_budget_exhausted": "本轮左栏定位到时限，先处理其他联系人",
    "send_button_not_confirmed": "发送按钮未明确识别，保留回复重试",
    "pre_send_retry": "发送前核对未完成，保留重试",
    "ocr_helper_missing": "完整输入与发送按钮识别组件缺失，需要重新启动准备",
    "capture_helper_missing": "现代窗口捕获组件未准备好",
    "window_capture_blank": "实际窗口画面为空，已停止重复尝试",
    "window_capture_unavailable": "当前窗口捕获不可用",
    "screen_permission_missing": "当前进程没有系统屏幕读取权限",
    "sidebar_scan_progress": "正从左栏建立窗口定位，先轮到其他联系人",
    "sidebar_cleanup_pending": "先关闭刚打开的非目标窗口，再继续定位，暂不打开更多窗口",
    "sidebar_open_pending": "等待刚点击的独立聊天窗口出现，暂不打开下一个",
    "sidebar_discovery_exhausted": "该条首次定位已超时，有限核对后取消，不阻塞其他联系人",
    "detached_target_changed": "目标窗口已变化，重新核对完整名称",
    "detached_focus_changed": "当前聊天焦点已变化，保留本条重试",
    "detached_user_draft": "该聊天有你尚未发送的草稿，保留草稿并处理其他联系人",
    "detached_nontext_draft": "输入框含非文字草稿，保留草稿并处理其他联系人",
    "detached_input_mismatch": "输入文字尚未逐字回读一致",
    "detached_control_unavailable": "独立窗口操作暂未返回",
    "detached_target_ambiguous": "存在重名独立窗口，需要关闭重复窗口",
    "filehelper_detached_not_open": "文件传输助手尚未独立弹出",
    "sidebar_main_not_open": "微信主窗口不在当前桌面",
}


_CREDENTIAL = re.compile(
    r"sk-[A-Za-z0-9_-]{12,}|Bearer\s+\S{12,}|gh[pousr]_[A-Za-z0-9]{16,}"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----|eyJ[\w-]{10,}\.[\w-]{10,}\."
    r"|(?:api[_ -]?key|access[_ -]?token|secret|password)\s*[:=]\s*\S{8,}"
    r"|(?:密码|验证码|口令)\s*(?:是|为|[:：=])?\s*[A-Za-z0-9_-]{4,}", re.I,
)


def _plain_text(value: str, limit: int) -> bool:
    return (len(value) <= limit and value == value.strip()
            and not any(unicodedata.category(c) in {"Cc", "Cf", "Cs"}
                        or c in "\u2028\u2029" for c in value))


def _contact_name_keys(value):
    # Reserve both reader and GUI equivalence classes; the sender also strips
    # trailing ellipsis/middle dots. Neither class may point to two people.
    return ({normalize_chat_name(value), _compact_name(value), "ocr:" + _ocr_name_key(value)} - {"", "ocr:"}
            if isinstance(value, str) else set())


def _unique_contact_name(owners, value, talker):
    keys = _contact_name_keys(value)
    return bool(keys) and all(owners.get(key) == {talker} for key in keys)


def _repeats_last_reply(window, text):
    normalize = lambda value: "".join(c.casefold() for c in value if c.isalnum())
    candidate = normalize(text)
    previous = next((turn["text"] for turn in reversed(window.turns)
                     if turn.get("role") == "assistant"), "")
    # Compare verified sent history, never an unsent model draft. Tiny factual
    # answers and ordinary acknowledgements may legitimately recur.
    return len(candidate) >= 6 and candidate == normalize(previous)


def _identity_inquiry(text):
    text = re.sub(r"\s+", "", text.casefold())
    if re.search(r"(?:你觉得|你认为|你怎么看|推荐|哪个|哪种).*(?:ai|机器人)", text):
        return False
    if re.search(r"画|图片|照片|视频|代码|论文|翻译|作业", text) and not re.search(r"回复|聊天|本人|真人", text):
        return False
    return bool(re.search(
        r"你(?:到底|真的|该不会|不会|现在|是不是|是否|是|不是|没|用|用了|用的|让|靠|拿|又|开着|开了|一直|在|也|有|个|一只|一个)*"
        r"(?:ai|机器人|自动回复|人机)"
        r"|(?:用|让|拿)(?:ai|机器人).{0,12}(?:跟我|和我|帮你|替你|回|聊)"
        r"|(?:你|是你)(?:到底|真的|是|不是|本人|自己|在|回的|回复的)*真人"
        r"|(?:你是本人吗|是你本人(?:在)?(?:回|聊)|本人回复的吗)"
        r"|你(?:是|到底是)?(?:真人|人)(?:还是|或是)(?:ai|机器人)"
        r"|这(?:是|个|条|些|边|聊天|消息|回复)*(?:ai|机器人|自动回复)", text))


def parse_reply(text: str) -> dict:
    """Accept one exact JSON object; never repair, truncate or choose alternatives."""
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("模型返回格式无法确认。")
            result[key] = value
        return result

    if not isinstance(text, str) or len(text) > 4000 or _CREDENTIAL.search(text):
        raise ValueError("模型返回格式无法确认。")
    result = json.loads(text, object_pairs_hook=unique)
    if (not isinstance(result, dict) or set(result) not in ({"reply", "needs_owner", "reason"},
                                                        {"messages", "needs_owner", "reason"})):
        raise ValueError("模型返回格式无法确认。")
    if "messages" in result:
        parts = result.pop("messages")
        if (not isinstance(parts, list) or not 1 <= len(parts) <= 3
                or any(not isinstance(part, str) or not part.strip() or not _plain_text(part, 4000)
                       for part in parts) or len(set(parts)) != len(parts)):
            raise ValueError("模型返回格式无法确认。")
        result["reply"] = " ".join(parts)
        result["messages"] = parts
        if _CREDENTIAL.search(''.join(parts)):
            raise ValueError("模型返回格式无法确认。")
    if (type(result["needs_owner"]) is not bool
            or not isinstance(result["reply"], str) or not isinstance(result["reason"], str)
            or not _plain_text(result["reply"], 4000) or not _plain_text(result["reason"], 300)
            or _CREDENTIAL.search(result["reply"] + " " + result["reason"])):
        raise ValueError("模型返回格式无法确认。")
    return result


_V31_CLICHE = re.compile(r"(?:^|[。！？!?，,；;\s])\s*(?:这就对了|你应该|这样才好|听起来你|建议你)")
_V31_META = re.compile(r"^(?:回复|建议回复|可直接发|分析|复盘)\s*[:：]")


def _v31_reply_problem(parts):
    if len(set(parts)) != len(parts):
        return '去掉重复的短消息，保留各条不同的意思。'
    if unfinished_part_boundary(parts):
        return '有一条话没说完。把同一个意思说完整，时间、地点、名字和问句放在所属的同一条。'
    for reply in parts:
        if _V31_META.search(reply) or (reply[:1], reply[-1:]) in {('“', '”'), ('"', '"'), ('「', '」')}:
            return '只保留能发给对方的正文，去掉说明、分析和外层引号。'
        if _V31_CLICHE.search(reply):
            return '去掉训话、诊断或客服式开头，直接接对方说的具体事。对方请你给建议时用普通聊天的语气说看法。'
    return ''


def load_contact_rows(client, *, payload=None) -> list[dict]:
    """Keep every contact for display-name collisions; eligibility is separate."""
    try:
        if payload is None:
            payload = client._get("/contact")
        if (not isinstance(payload, dict) or not isinstance(payload.get("contacts"), list)
                or not all(isinstance(row, dict) for row in payload["contacts"])):
            raise ValueError()
        rows = []
        for record in payload["contacts"]:
            # Parse one row at a time: upstream's whole-list first-wins dedup
            # would discard a later group restriction or a conflicting name.
            parsed = parse_contacts({"contacts": [record]})
            if parsed:
                row = parsed[0]
            else:
                # Reuse upstream name parsing even without an identity. These
                # names reserve collision slots, never become sendable IDs.
                probe = dict(record, m_nsUsrName="unresolved-contact")
                row = parse_contacts({"contacts": [probe]})[0]
                row["talker"] = None
                row["name"] = row["aliases"][0] if row["aliases"] else ""
            def restricted(value):
                if value is None or value is False or value == 0:
                    return False
                return not (isinstance(value, str) and value.strip().lower() in {"", "0", "false", "no"})
            row["isGroup"] = row["isGroup"] or any(
                restricted(record.get(key)) for key in ("isGroup", "is_group"))
            row["isOfficialAccount"] = row["isOfficialAccount"] or any(
                restricted(record.get(key)) for key in ("isOfficialAccount", "is_official_account"))
            kind = str(record.get("type") or "").strip().lower()
            row["_not_personal"] = kind not in {"", "user", "private", "person", "contact", "group", "chatroom"}
            # Keep mute metadata informational under checkbox-only policy;
            # legacy callers retain the original explicit-unmuted policy.
            row["isMuted"] = record.get("isMuted") if type(record.get("isMuted")) is bool else None
            row["_has_session"] = record.get("hasSession") if type(record.get("hasSession")) is bool else None
            talker = row.get("talker")
            row["_conversation_ids"] = ([hashlib.md5(talker.encode("utf-8")).hexdigest()]
                                        if isinstance(talker, str) else [])
            rows.append(row)
        return rows
    except ReaderError:
        # The loop owns bounded native read recovery. Do not replace its
        # precise code with a fatal format error, or keep sending from a cache.
        raise
    except Exception:
        raise DraftDataError("联系人数据暂时无法核对，请重试。诊断编号：contact_data_invalid") from None


@dataclass(frozen=True, slots=True)
class OwnerFactRequest:
    """One local-only question, bound to the validated incoming record."""

    question: str
    contact_name: str
    source_key: str


class BotEngine:
    def __init__(self, client, writer, root: Path, guard, *, ask_owner=None, contact_cards=None, learning=None):
        self.client, self.writer, self.root, self.guard = client, writer, Path(root), guard
        self.pending: dict[tuple[str, str], str] = {}
        self._pending_text: dict[tuple[str, str], str] = {}
        self._handled: dict[tuple[str, str], str] = {}
        self.ask_owner = ask_owner
        self._runtime_prompt = None
        self._owner_facts = {}
        self._contact_cards = contact_cards
        self._learning = learning
        self._card_reference = {}
        self._timings = {"model_ms": 0, "context_ms": 0, "model_calls": 0, "prompt_chars": 0}
        self._secrets = [value for value in (getattr(writer, "_api_key", ""),
                         getattr(writer, "_vision_api_key", ""), getattr(client, "_token", ""))
                         if isinstance(value, str) and len(value) >= 8]
        self._reference_stats = {'bootstrap': 0, 'approved': 0, 'memories': 0, 'renders': 0}

    def forget(self, key):
        self.pending.pop(key, None)
        self._pending_text.pop(key, None)

    def _window(self, contact, message=None):
        # Capture exactly the read already checked by load_draft_window. A second
        # raw read could bind a newer message ID to an older context window.
        captured = []
        def read(*args):
            records = self.client.raw_chatlog(*args)
            captured.extend(records if isinstance(records, list) else [])
            return records
        started = time.perf_counter()
        try:
            window = load_draft_window(
                SimpleNamespace(raw_chatlog=read), contact, time.time(),
                max_turns=getattr(self, '_context_turn_limit', 12),
                target_message_id=message.message_id if message is not None else None)
        finally:
            self._timings["context_ms"] += max(0, round((time.perf_counter() - started) * 1000))
        conversation = Conversation(contact["talker"], contact["name"], False)
        if message is None:
            latest = sorted(captured, key=_timestamp)[-1]
        else:
            latest = next(row for row in captured
                          if any(parsed.message_id == message.message_id
                                 for parsed in parse_messages([row], conversation)))
        observer = getattr(self, '_after_window_read', None)
        if observer is not None:
            observer(contact, captured, latest)
        return window, parse_messages([latest], conversation)[0]

    def _render_prompt(self, window):
        self.prepare_prompt()
        talker, now = window.contact["talker"], time.time()
        entries = [(stamp, fact) for stamp, fact in self._owner_facts.get(talker, [])
                   if 0 <= now - stamp <= 900]
        if entries:
            self._owner_facts[talker] = entries
        else:
            self._owner_facts.pop(talker, None)
        extra = {}
        if self._learning is not None:
            try:
                extra['learning_context'] = self._learning.reference(window)
            except (OSError, ValueError, TypeError, RuntimeError):
                pass
        prompt = self._runtime_prompt.render(
            window, owner_facts=[fact for _, fact in entries],
            contact_card=self._card_reference.get(talker), **extra)
        evidence = self._runtime_prompt.last_evidence
        self._reference_stats['bootstrap'] += evidence['bootstrap']
        self._reference_stats['approved'] += evidence['approved']
        if getattr(self._runtime_prompt, 'version', 'V30') != 'V31':
            self._reference_stats['memories'] += len(extra.get('learning_context', {}).get('有来源的对方事件', []))
        self._reference_stats['renders'] += 1
        return prompt

    def take_reference_stats(self):
        result = dict(self._reference_stats)
        self._reference_stats = {key: 0 for key in self._reference_stats}
        return result

    def _observe_contact(self, window):
        if self._learning is not None:
            try:
                self._learning.observe(window)
            except (OSError, ValueError, TypeError, RuntimeError):
                pass
        if self._contact_cards is None:
            return
        talker = window.contact["talker"]
        try:
            # Reuse this exact validated window once. No added chatlog read,
            # model call, synchronous write, or learning from outgoing text.
            self._contact_cards.observe(talker, window.turns)
            card = self._contact_cards.reference(talker)
        except (OSError, ValueError, TypeError, RuntimeError):
            card = None  # Memory failure must not prevent an otherwise valid reply.
        if card is None:
            self._card_reference.pop(talker, None)
        else:
            self._card_reference[talker] = card
        while len(self._card_reference) > 256:
            self._card_reference.pop(next(iter(self._card_reference)))

    def prepare_prompt(self):
        if self._runtime_prompt is None:
            self._runtime_prompt = RuntimePrompt(self.root, use_owner_examples=(
                getattr(self._learning, 'owner_examples_enabled', False) is True),
                require_v30=getattr(self, 'require_v30', False))
        return self._runtime_prompt

    def _request_reply(self, prompt):
        started = time.perf_counter()
        self._timings["prompt_chars"] += len(prompt)
        self._timings["model_calls"] += 1
        try:
            return self.post_reply(prompt)
        finally:
            self._timings["model_ms"] += max(0, round((time.perf_counter() - started) * 1000))
            self.guard()

    def post_reply(self, prompt):
        # This is the only generation operation permitted in a model worker.
        # It reads immutable writer settings and returns data; no GUI or state.
        return self.writer._post([
            {"role": "system", "content": prompt},
            {"role": "user", "content":
             '只返回一个JSON对象。必须含 needs_owner（布尔）和 reason（字符串），不能省略；'
             '正文用 reply（字符串）或 messages（1至3条字符串）二选一。'
             '普通回复示例：{"reply":"正文","needs_owner":false,"reason":""}。'
             '需要核实或自然结束时按系统规定返回空reply。所有字段仅供程序读取，不会发给对方。'},
        ], 450)

    def take_timings(self):
        result = dict(self._timings)
        self._timings = {"model_ms": 0, "context_ms": 0, "model_calls": 0, "prompt_chars": 0}
        return result

    @staticmethod
    def _skip(*, retry=False):
        return {"should_reply": False, "text": "", "reason": "本轮跳过",
                "retry_incoming": retry}

    def draft(self, message, style_context=None):
        steps = self.draft_steps(message, style_context)
        try:
            request = next(steps)
            while True:
                answer = (self.request_owner_fact(request) if isinstance(request, OwnerFactRequest)
                          else self._request_reply(request))
                request = steps.send(answer)
        except StopIteration as finished:
            return finished.value
        finally:
            steps.close()

    def request_owner_fact(self, request):
        """Worker entry point for the local dialog. Never mutate reply state."""
        try:
            return self.ask_owner(request.question, request.contact_name)
        except OwnerFactDialogError:
            print("本机事实核实未完成，本条没有发送给对方。", flush=True)
            return None

    def draft_steps(self, message, style_context=None):
        """Advance on the poller thread, yielding model or local fact requests.

        The synchronous driver above preserves the existing behavior. The
        experimental driver can overlap requests while retaining every account,
        context, persona and final-send check on the original thread.
        """
        self.guard()  # Account exceptions must propagate, never become a skip.
        if message.is_group or message.outgoing or message.message_type != "text":
            return self._skip()
        key = (message.talker, message.message_id)
        contact = {"talker": message.talker, "name": message.chat_name, "isGroup": False}
        try:
            window, latest = self._window(contact, message)
        except DraftDataError:
            return self._skip(retry=True)
        finally:
            self.guard()
        if (latest.message_id != message.message_id or latest.text != message.text
                or latest.timestamp != message.timestamp):
            return self._skip(retry=True)
        if self._handled.get(key) == window.latest_key:
            return self._skip()
        self._observe_contact(window)
        prompt = self._render_prompt(window)
        self.guard()
        try:
            current, _ = self._window(contact, message)
        except DraftDataError:
            return self._skip(retry=True)
        finally:
            self.guard()
        if current.latest_key != window.latest_key:
            return self._skip(retry=True)
        self._handled[key] = window.latest_key
        incoming_text = (self._incoming_text(message) if hasattr(self, '_incoming_text') else message.text)
        identity_inquiry = _identity_inquiry(incoming_text)
        name_answer = owner_name_reply(incoming_text)
        for attempt in range(2):
            # This is known runtime fact, not a style/model choice. Do not let
            # a model deny automation even when prompted to imitate the owner.
            text = (json.dumps({"reply": "这边开了AI自动回复", "needs_owner": False, "reason": ""})
                    if identity_inquiry else json.dumps({"reply": name_answer, "needs_owner": False, "reason": ""})
                    if name_answer else (yield prompt))
            try:
                current, _ = self._window(contact, message)
            except DraftDataError:
                return self._skip(retry=True)
            finally:
                self.guard()
            if current.latest_key != window.latest_key:
                return self._skip(retry=True)
            try:
                result = parse_reply(text)
            except (ValueError, TypeError):
                if not isinstance(prompt, V31Request):
                    return self._skip(retry=True)
                if attempt:
                    return self._skip(retry=getattr(self, 'reply_to_all_selected', False))
                prompt = prompt.with_correction('按要求返回完整 JSON，含 reply 或 messages 二选一，以及 needs_owner 和 reason。')
                continue
            if any(s in result["reply"] + result["reason"]
                   or s in ''.join(result.get('messages', [])) for s in self._secrets):
                return self._skip()
            if not result["needs_owner"]:
                if not result["reply"]:
                    if result["reason"] == "natural_end":
                        if getattr(self, 'reply_to_all_selected', False):
                            if not attempt:
                                note = '本机已要求每条新来信都回复。请结合上下文给一条简短自然的非空正文，不用 natural_end，不强行追问或开启新话题。'
                                prompt = (prompt.with_correction(note) if isinstance(prompt, V31Request)
                                          else prompt + '\n' + note)
                                continue
                            return self._skip(retry=True)
                        return {**self._skip(), "reason": "natural_end"}
                    return self._skip(retry=True)
                exposes_card = (self._card_reference.get(message.talker) is not None and re.search(
                    r'"(?:preferences|observed_style|stated_role|preferred_address|interests|avoid_topics)"\s*:',
                    result["reply"]))
                v31 = isinstance(prompt, V31Request)
                parts = result.get('messages', [result['reply']])
                if v31:
                    if 'messages' in result:
                        parts = [space_short_clauses(part) for part in parts]
                    else:
                        parts = split_clear_short_clauses(result['reply'])
                repeats = not identity_inquiry and not name_answer and any(
                    _repeats_last_reply(window, candidate)
                    for candidate in [result['reply'], *parts])
                confirmed = [fact['answer'] for stamp, fact in self._owner_facts.get(message.talker, [])
                             if 0 <= time.time()-stamp <= 900 and fact.get('scope') == message.talker]
                invented = unsupported_activity(result['reply'], confirmed)
                lecturing = sounds_lecturing(incoming_text, parts)
                v31_problem = _v31_reply_problem(parts) if v31 else ''
                if not reply_in_scope(incoming_text, result["reply"]) or exposes_card or repeats or invented or lecturing or v31_problem:
                    if not attempt:
                        correction = ("上一稿编造了本人刚做、正在做或准备做的现实活动。删除这些无依据活动，直接回应对方的具体内容；不需要编一段本人近况来凑参与感。" if invented else
                                      "上一稿重复了上一轮已发的话。回应本条新增意思，换一个实质不同的自然回复。" if repeats else
                                      "上一稿在给对方的日常选择打分或训人。先接住她实际在意的事。她在分享想法或更新决定时，顺着聊一句，不盖章、不替她安排。她明确问建议时再给具体看法。" if lecturing else
                                      v31_problem or "上一稿夹带了未被问到的个人资料或联系人卡内部字段。自然接当前话题，不展示卡片、不补个人档案，意思说完整。")
                        prompt = (prompt.with_correction(correction) if isinstance(prompt, V31Request)
                                  else prompt + "\n" + correction)
                        continue
                    return self._skip(retry=getattr(self, 'reply_to_all_selected', False)
                                      or not (repeats or invented or lecturing or v31_problem))
                if v31:
                    result['reply'] = ' '.join(parts)
                    if len(parts) > 1:
                        result['messages'] = parts
                    else:
                        result.pop('messages', None)
                self.pending[key], self._pending_text[key] = window.latest_key, result["reply"]
                return {"should_reply": True, "text": result["reply"],
                        **({"messages": result["messages"]} if "messages" in result else {}),
                        "reason": "自然回复", "delay_seconds": 0}
            question = result["reason"]
            # needs_owner gates sending regardless of a malformed nonempty
            # draft. Discard that draft; only the local fact question is used.
            if (attempt or not callable(self.ask_owner)
                    or not question or len(question) > 80):
                return self._skip()
            self.guard()
            answer = yield OwnerFactRequest(question, message.chat_name, window.latest_key)
            self.guard()
            if (not isinstance(answer, str) or not _plain_text(answer, 300) or not answer
                    or _CREDENTIAL.search(answer) or any(s in answer for s in self._secrets)):
                return self._skip()
            try:
                current, _ = self._window(contact, message)
            except DraftDataError:
                return self._skip()
            finally:
                self.guard()
            if current.latest_key != window.latest_key:
                return self._skip()
            facts = self._owner_facts.pop(message.talker, [])
            facts.append((time.time(), {"scope": message.talker, "question": question, "answer": answer}))
            self._owner_facts[message.talker] = facts[-8:]
            while len(self._owner_facts) > 128:
                self._owner_facts.pop(next(iter(self._owner_facts)))
            prompt = self._render_prompt(current)
            self.guard()
        return self._skip()


class _QueuedConversationReader:
    """Bounded view over the pinned reader, covering authorized private peers.

    TraceMemo2.5.2 recent_chat is listContacts().slice(0, limit), not an active
    session feed. Rotate verified contacts instead of trusting its first100.
    All fetching, parsing, claiming and sending remains in the upstream poller.
    """
    def __init__(self, client, owner):
        self._client, self._owner = client, owner
        self._cursor = self._queued_cursor = 0
        self._started_at = None
        self._baseline_talkers = set()
        self._last_successful = {}
        self._last_reconciled = {}
        self._cutoffs = {}
        self._wide_query_talkers = set()
        self._hot_talkers = {}
        self.monitor_total = self.monitor_scanned = self.baseline_errors = 0

    def __getattr__(self, name):
        return getattr(self._client, name)

    def note_incoming(self, talker):
        # Only the already authorized/deduplicated incoming path calls this.
        # Keep recent conversation priority in memory, never a contact profile.
        now = time.time()
        self._hot_talkers[talker] = now
        self._hot_talkers = dict(sorted(
            ((key, stamp) for key, stamp in self._hot_talkers.items()
             if 0 <= now - stamp <= 600),
            key=lambda item: (item[1], item[0]), reverse=True)[:256])

    def recent_conversations(self, *args, **kwargs):
        candidates = []
        for talker, contact in sorted(self._owner._contacts.items()):
            candidate = Conversation(talker, contact["name"], False)
            if self._owner._conversation_allowed(candidate):
                candidates.append(candidate)
        queued = []
        for talker, entries in list(self._owner._state.retry_state.items()):
            contact = self._owner._contacts.get(talker)
            if not entries or contact is None:
                continue
            for meta in entries.values():
                if not isinstance(meta, dict):
                    continue
                name = meta.get("chat_name") or contact["name"]
                if not isinstance(name, str):
                    continue
                candidate = Conversation(talker, name, False)
                if self._owner._conversation_allowed(candidate):
                    queued.append(candidate)
                    break
        # Start recent real conversations first; never let priority consume
        # all64 slots. At least40 slots remain for complete fair rotation.
        result, seen = [], set()
        now = time.time()
        self._hot_talkers = {talker: stamp for talker, stamp in self._hot_talkers.items()
                             if 0 <= now - stamp <= 600}
        by_talker = {item.talker: item for item in candidates}
        for talker, _ in sorted(self._hot_talkers.items(),
                               key=lambda item: (item[1], item[0]), reverse=True):
            if talker not in by_talker:
                continue
            result.append(by_talker[talker])
            seen.add(talker)
            if len(result) == 8:
                break
        if queued:
            visited = added = 0
            while visited < len(queued) and added < 16:
                candidate = queued[(self._queued_cursor + visited) % len(queued)]
                visited += 1
                if candidate.talker not in seen:
                    result.append(candidate)
                    seen.add(candidate.talker)
                    added += 1
            self._queued_cursor = (self._queued_cursor + visited) % len(queued)
        if candidates:
            visited = 0
            while visited < len(candidates) and len(result) < 64:
                candidate = candidates[(self._cursor + visited) % len(candidates)]
                visited += 1
                if candidate.talker not in seen:
                    result.append(candidate)
                    seen.add(candidate.talker)
            self._cursor = (self._cursor + visited) % len(candidates)
        self.monitor_total = len({c.talker for c in candidates + queued})
        self.monitor_scanned = len(result)
        return result

    def chatlog(self, conversation, start_time, end_time, *args):
        # A peer may wait longer than the overlap while the bounded rotation
        # visits others. Until its first successful read, the startup boundary
        # is its only reliable cursor; the global cursor would lose messages.
        initial = (self._started_at if self._started_at is not None
                   else self._owner._state.last_polled_at)
        prior = self._last_successful.get(conversation.talker, initial)
        # A small overlap is necessary because WeChat DB ingestion can lag and
        # integer-second message times can equal the preceding poll boundary.
        cutoff = max(0, prior - 120)
        if self._started_at is not None:
            cutoff = max(cutoff, math.floor(self._started_at))
        reconcile = (self._started_at is not None and conversation.talker in self._last_reconciled
                     and end_time - self._last_reconciled[conversation.talker] >= 30)
        if reconcile:
            # Cross-device ingestion can arrive much later than 120 seconds.
            # Periodically reconcile the running session; IDs still deduplicate.
            cutoff = max(start_time, math.floor(self._started_at))
        # Keep the existing transport/parser but avoid refetching a whole day
        # for every peer every cycle. Very narrow ranges have timed out on
        # some 独立读取 backends, so always request at least120 seconds while
        # retaining the stricter local cutoff above.
        requested_start = max(start_time, min(math.floor(cutoff), end_time - 120))
        if conversation.talker in self._wide_query_talkers:
            requested_start = start_time
        try:
            messages = self._client.chatlog(conversation, requested_start, end_time, *args)
        except TraceMemoError as exc:
            # A bounded read-only fallback preserves compatibility with the
            # original24h query. Remember this peer even if both reads fail,
            # avoiding a repeated narrow-query timeout on every future cycle.
            cause = exc.__cause__
            status = getattr(getattr(cause, "response", None), "status_code", None)
            unavailable = (status in {401, 403, 404, 429}
                           or "Token 无效" in str(exc) or "数据库尚未就绪" in str(exc))
            if requested_start <= start_time or unavailable:
                raise
            self._wide_query_talkers.add(conversation.talker)
            messages = self._client.chatlog(conversation, start_time, end_time, *args)
        self._cutoffs[conversation.talker] = cutoff
        self._last_successful[conversation.talker] = end_time
        if reconcile or conversation.talker not in self._last_reconciled:
            self._last_reconciled[conversation.talker] = end_time
        return messages

    def establish_baseline(self):
        if self._started_at is not None:
            return
        self._started_at = time.time()
        cursor, queued_cursor = self._cursor, self._queued_cursor
        conversations = self.recent_conversations()
        self._cursor, self._queued_cursor = cursor, queued_cursor
        fetched = self._owner._fetch_conversations(
            conversations, int(self._started_at) - 86400, int(self._started_at) + 1)
        try:
            for conversation, messages, error in fetched:
                if error is not None:
                    self.baseline_errors += 1
                    continue
                self._baseline_talkers.add(conversation.talker)
                for message in messages or []:
                    if message.timestamp <= self._started_at:
                        self._owner._state.mark_seen(message.talker, message.message_id)
        finally:
            close = getattr(fetched, "close", None)
            if callable(close):
                close()
        self._owner._state.save(self._started_at)
        if self.monitor_total > len(self._baseline_talkers):
            # Unscanned or failed peers have no known IDs for the startup
            # second. Let that single ambiguous second pass before declaring
            # readiness, so their first incoming *after* ready is not dropped.
            # Scanning every peer here would make startup unboundedly slow.
            delay = max(0.0, math.floor(self._started_at) + 1 - time.time())
            if delay:
                time.sleep(min(delay, 1.0))


class PrivatePoller(Poller):
    def __init__(self, trace_memo, engine: BotEngine, *, contacts_provider=None,
                 account_guard, selection=None, selected_only=False, **kwargs):
        super().__init__(trace_memo=trace_memo, engine=engine, **kwargs)
        self._contacts_provider = contacts_provider or (lambda: load_contact_rows(trace_memo))
        self._account_guard = account_guard
        self._selection = selection
        self._selected_only = selected_only is True
        self._engine.reply_to_all_selected = self._selected_only
        self._contacts, self._name_owners, self._title_owners = {}, {}, {}
        self._contact_diagnostics = {}
        self._trace_memo = _QueuedConversationReader(trace_memo, self)
        self._scan_first_result_ms = self._scan_read_ms = self._scan_jobs_completed = 0
        self._active_fetch = None
        self._incoming_retry = {}
        self._observed_ids = defaultdict(set)
        self._work_cursor = 0
        self._generation_retry_at = {}
        self._send_check_deferred = False
        self._last_wait_codes = {}
        self._discard_before = 0
        self._location_failures = {}

    def _claim_batch(self, messages):
        for message in messages:
            self._observed_ids[message.talker].add(message.message_id)
        super()._claim_batch(messages)

    def _process_decision(self, message, decision, stats):
        key = (message.talker, message.message_id)
        if decision and decision.get("retry_incoming"):
            self._incoming_retry.setdefault(message.talker, {})[message.message_id] = message
            self._engine._handled.pop(key, None)
            self._generation_retry_at[key] = time.time() + 2
            return
        self._generation_retry_at.pop(key, None)
        entries = self._incoming_retry.get(message.talker, {})
        entries.pop(message.message_id, None)
        if not entries:
            self._incoming_retry.pop(message.talker, None)
        super()._process_decision(message, decision, stats)
        if decision and decision.get("reason") == "natural_end":
            stats.skipped -= 1
            stats.natural_ends = getattr(stats, "natural_ends", 0) + 1

    def _fetch_conversation(self, job):
        conversation, messages, error = super()._fetch_conversation(job)
        if error is None:
            # A retry remains discoverable even after the incremental query no
            # longer returns its timestamp, or returns an empty result.
            by_id = {message.message_id: message for message in messages or []}
            for identifier, message in self._incoming_retry.get(conversation.talker, {}).items():
                by_id.setdefault(identifier, message)
            messages = sorted(by_id.values(), key=lambda message: (message.timestamp, message.message_id))
        return conversation, messages, error

    def _fetch_conversations(self, conversations, start_time, end_time):
        stream = self._iter_fetch_conversations(conversations, start_time, end_time)
        self._active_fetch = stream
        return stream

    def _iter_fetch_conversations(self, conversations, start_time, end_time):
        """Yield completed reads without a64-contact barrier before drafting.

        Only read-only fetches run in workers. The parent consumes this iterator
        on its original thread, keeping message claims, model calls and sends
        serial. Bound in-flight work so final account/window checks do not queue
        behind dozens of unnecessary background requests.
        """
        started = time.perf_counter()
        self._scan_first_result_ms = self._scan_read_ms = self._scan_jobs_completed = 0
        jobs = ((conversation, start_time, end_time) for conversation in conversations
                if self._conversation_allowed(conversation))

        def fetch(job):
            before = time.perf_counter()
            result = self._fetch_conversation(job)
            return result, max(0, round((time.perf_counter() - before) * 1000))

        def completed(value):
            result, duration = value
            self._scan_read_ms += duration
            self._scan_jobs_completed += 1
            if self._scan_jobs_completed == 1:
                self._scan_first_result_ms = max(0, round((time.perf_counter() - started) * 1000))
            return result

        if self._fetch_workers == 1 or len(conversations) <= 1:
            for job in jobs:
                yield completed(fetch(job))
            return

        pool = ThreadPoolExecutor(max_workers=min(self._fetch_workers, len(conversations)))
        pending = set()
        try:
            for _ in range(self._fetch_workers):
                job = next(jobs, None)
                if job is None:
                    break
                pending.add(pool.submit(fetch, job))
            while pending:
                future = next(as_completed(pending))
                pending.remove(future)
                yield completed(future.result())
                # A yielded result can change scope during model/send checks;
                # the generator above rechecks before each next submission.
                job = next(jobs, None)
                if job is not None:
                    pending.add(pool.submit(fetch, job))
        finally:
            for future in pending:
                future.cancel()
            # In-flight operations are read-only with the existing30s HTTP
            # timeout. Closing this iterator must not wait for unrelated reads.
            pool.shutdown(wait=False, cancel_futures=True)

    def _refresh_contacts(self):
        rows = self._contacts_provider()
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            raise DraftDataError("联系人列表格式无法核对，本次停止。")
        contacts, owners, title_owners = {}, defaultdict(set), defaultdict(set)
        primary_names, excluded = defaultdict(set), set()
        seen, skipped, duplicates = set(), 0, 0
        muted, unknown_mute = set(), set()
        for row in rows:
            talker = row.get("talker")
            aliases = row.get("aliases", [])
            aliases_valid = isinstance(aliases, list) and all(isinstance(a, str) for a in aliases)
            readable_aliases = aliases if isinstance(aliases, list) else ([aliases] if isinstance(aliases, str) else [])
            # R8 navigates by canonical title, never a nickname alias. Only
            # unknown member/history rows proven to have no actual session
            # can be omitted. Unknown/active private, group and official titles
            # still reserve their names even when they are not checked.
            names = ([row.get("name")] if self._selected_only else
                     [row.get("name"), *readable_aliases])
            if (self._selected_only and row.get("_not_personal") and not row.get("isGroup")
                    and not row.get("isOfficialAccount") and row.get("_has_session") is False):
                names = []
            include_title = bool(names)
            names = {key for name in names for key in _contact_name_keys(name)}
            stable = (isinstance(talker, str) and re.fullmatch(r"[A-Za-z0-9_.@-]{1,256}", talker) is not None
                      and re.fullmatch(r"(?:Unknown|Group)_[0-9a-fA-F]{32}", talker) is None)
            for name in names:
                owners[name].add(talker if stable else None)
            if include_title and isinstance(row.get('name'), str):
                title_owners[unicodedata.normalize('NFC', row['name']).strip()].add(talker if stable else None)
            if not stable:
                skipped += 1
                continue
            if talker in seen:
                duplicates += 1
            seen.add(talker)
            primary = ((unicodedata.normalize('NFC', row['name']).strip() if self._selected_only
                        else normalize_chat_name(row['name'])) if isinstance(row.get('name'), str) else '')
            if not aliases_valid or not primary:
                skipped += 1
                excluded.add(talker)
                continue
            primary_names[talker].add(primary)
            if _personal_contact(row) and not row.get("_not_personal"):
                if row.get("isMuted") is True:
                    muted.add(talker)
                elif row.get("isMuted") is not False:
                    unknown_mute.add(talker)
            if (not _personal_contact(row) or row.get("is_group") or row.get("_not_personal")
                    or (not self._selected_only and row.get("isMuted") is not False)
                    or len(primary_names[talker]) > 1):
                excluded.add(talker)
            contacts.setdefault(talker, row)
        contacts = {talker: row for talker, row in contacts.items() if talker not in excluded}
        self._contacts, self._name_owners, self._title_owners = contacts, owners, title_owners
        if self._sender is not None and hasattr(self._sender, '_navigation_words'):
            self._sender._navigation_words = tuple(dict.fromkeys(
                name for talker, row in contacts.items()
                if self._conversation_allowed(Conversation(talker, row['name'], False))
                for name in ([row['name']] if self._selected_only else (row['name'], *row.get('aliases', [])))
                if self._recipient_title_unique(name, talker)))[:512]
        eligible = sum(self._conversation_allowed(Conversation(talker, row["name"], False))
                       for talker, row in contacts.items())
        self._contact_diagnostics = {"rows": len(rows), "eligible_private": eligible,
                                     "skipped_rows": skipped, "duplicate_rows": duplicates,
                                     "muted_private": len(muted), "unknown_mute": len(unknown_mute)}
        if self._selected_only:
            self._contact_diagnostics['available_private'] = len(contacts)
        for talker, entries in list(self._incoming_retry.items()):
            for identifier, message in list(entries.items()):
                if talker in contacts:
                    message = replace(message, chat_name=contacts[talker]['name'])
                    entries[identifier] = message
                if (not self._conversation_allowed(Conversation(talker, message.chat_name, False))
                        or not self._message_selected(message)):
                    entries.pop(identifier)
                    self._engine.forget((talker, identifier))
            if not entries:
                self._incoming_retry.pop(talker, None)
        # A queue is automatic, never an approval queue. Cancel entries that
        # lost recipient authority rather than retaining an unsendable choice.
        for talker, entries in list(self._state.retry_state.items()):
            for message_id, meta in list(entries.items()):
                name = contacts[talker]['name'] if talker in contacts else None
                valid = (isinstance(meta, dict) and isinstance(name, str)
                         and meta.get("is_group") is False and self._conversation_allowed(
                             Conversation(talker, name, False))
                         and (self._selection is None or self._selection.allows_message(
                             talker, meta.get("message_timestamp", 0))))
                if not valid:
                    self._state.clear_retry(talker, message_id)
                    self._engine.forget((talker, message_id))
                else:
                    meta['chat_name'] = name

    def prepare(self):
        """Validate the contact index before announcing a running bot."""
        self._account_guard()
        self._refresh_contacts()
        self._account_guard()
        if self._skip_startup_history:
            self._trace_memo.establish_baseline()
            self._skip_startup_history = False
            self._account_guard()
        self._restore_pending_replies()
        return dict(self._contact_diagnostics)

    def _restore_pending_replies(self):
        """Resume only explicitly queued unsent IDs, never arbitrary history."""
        for talker, entries in list(self._state.retry_state.items()):
            contact = self._contacts.get(talker)
            if contact is None:
                continue
            for identifier, meta in list(entries.items()):
                key = (talker, identifier)
                if key in self._engine.pending:
                    continue
                fingerprint = meta.get("source_key")
                text = meta.get("reply_text")
                if (isinstance(fingerprint, str) and re.fullmatch(r"[0-9a-f]{64}", fingerprint)
                        and isinstance(text, str) and text and _plain_text(text, 4096)
                        and not _CREDENTIAL.search(text)
                        and not any(secret in text for secret in self._engine._secrets)):
                    self._engine.pending[key] = fingerprint
                    self._engine._pending_text[key] = text
                    meta["next_at"] = time.time()
                else:
                    # Legacy queue entries have no original message fingerprint.
                    # Re-read and regenerate that exact incoming ID instead of
                    # blindly trusting an old selected sentence.
                    meta["needs_generation"] = True
                    self._restore_legacy_incoming(talker, identifier, meta)
        self._state.save()

    def _restore_legacy_incoming(self, talker, identifier, meta):
        contact = self._contacts.get(talker)
        if contact is None:
            return False
        message = self._retry_message(talker, identifier, meta)
        try:
            _, original = self._engine._window(contact, message)
        except DraftDataError:
            meta["next_at"] = time.time() + 1
            self._record_wait_reason((talker, identifier), "context_check_pending")
            return False
        self._account_guard()
        if original.outgoing or original.is_group or original.message_type != "text":
            self._state.clear_retry(talker, identifier)
            return False
        self._incoming_retry.setdefault(talker, {})[identifier] = original
        self._observed_ids[talker].add(identifier)
        self._state.clear_retry(talker, identifier)
        return True

    def _retry_message(self, talker, identifier, meta):
        contact = self._contacts[talker]
        return ChatMessage(
            message_id=identifier, talker=talker,
            chat_name=contact["name"], text="",
            timestamp=float(meta.get("message_timestamp") or time.time()),
            sender_name=meta.get("sender_name") or contact["name"],
            is_group=False, outgoing=False)

    def _send_one_due_reply(self, talker, stats):
        if talker not in self._contacts:
            return False
        entries = sorted(self._state.retry_entries(talker),
                         key=lambda item: (item[1].get("message_timestamp", 0), item[0]))
        if not entries:
            return False
        identifier, meta = entries[0]
        if not self._state.retry_ready(talker, identifier, time.time()):
            return False
        if meta.get("needs_generation"):
            self._restore_legacy_incoming(talker, identifier, meta)
            return False
        message = self._retry_message(talker, identifier, meta)
        stats.retries_attempted += 1
        self._send_reply(message, self._state.retry_text(talker, identifier), stats,
                         retry_attempt=self._state.retry_attempts(talker, identifier))
        self._state.save()
        return True

    def clear_delivery_cache(self):
        # Preserve processed-ID deduplication, account binding and contact cards.
        for talker, entries in self._incoming_retry.items():
            for identifier in entries:
                self._state.mark_seen(talker, identifier)
                self._observed_ids[talker].add(identifier)
        self._incoming_retry.clear()
        self._state.retry_state.clear()
        self._engine.pending.clear()
        self._engine._pending_text.clear()
        self._generation_retry_at.clear()
        self._last_wait_codes.clear()
        self._location_failures.clear()
        self._discard_before = time.time()
        self._trace_memo._hot_talkers.clear()
        self._trace_memo._cursor = self._trace_memo._queued_cursor = 0
        if self._sender is not None:
            self._sender.before_send = None
            if hasattr(self._sender, '_filehelper_visible_target'):
                self._sender._filehelper_visible_target = None
        self._state.save(self._discard_before)

    def _record_wait_reason(self, key, code):
        if not isinstance(code, str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", code):
            code = "sender_failed"
        meta = self._state.retry_state.get(key[0], {}).get(key[1])
        if isinstance(meta, dict):
            meta["defer_code"] = code
            if code in {"sidebar_target_pending", "sidebar_overlay_pending", "title_not_confirmed", "sidebar_budget_exhausted", "sidebar_discovery_exhausted"}:
                meta["location_failures"] = int(meta.get("location_failures", 0)) + 1
                # Upstream replaces retry metadata each attempt, so retain the
                # independent in-memory count until success/cancellation.
                failures = self._location_failures.get(key, 0) + 1
                self._location_failures[key] = failures
                if failures >= 3:
                    self._state.clear_retry(*key)
                    self._engine.forget(key)
                    self._location_failures.pop(key, None)
                    print("同一任务定位连续失败3次，已取消该条待发；其他联系人继续处理。", flush=True)
                    return
            expected = self._engine.pending.get(key)
            if expected:
                meta["source_key"] = expected
        if self._last_wait_codes.get(key) != code:
            self._last_wait_codes[key] = code
            print("待发原因：" + _WAIT_LABELS.get(code, "微信发送步骤尚未完成")
                  + "（" + code + "）", flush=True)

    def pending_reason_summary(self):
        labels = set()
        for entries in self._state.retry_state.values():
            for meta in entries.values():
                code = meta.get("defer_code") if isinstance(meta, dict) else None
                labels.add(_WAIT_LABELS.get(code, "发送步骤待核对") if isinstance(code, str)
                           else "旧待发任务待恢复")
        if self._incoming_retry:
            labels.add("等待生成回复")
        return "、".join(sorted(labels)) or "正在发送"

    def queue_status(self):
        """Actual queued entries, not this tick's deferred-attempt counter."""
        pending, deferred, next_at = 0, 0, []
        for entries in self._state.retry_state.values():
            for meta in entries.values():
                if not isinstance(meta, dict):
                    continue
                pending += 1
                deferred += meta.get("deferred") is True
                stamp = meta.get("next_at")
                if type(stamp) in (int, float) and 0 <= stamp <= 1e12 and math.isfinite(stamp):
                    next_at.append(stamp)
        generation_pending = sum(len(entries) for entries in self._incoming_retry.values())
        pending += generation_pending
        if generation_pending:
            next_at.append(time.time())
        delay = max(0, math.ceil(min(next_at) - time.time())) if next_at else 0
        return {"pending": pending, "deferred": deferred, "retry": pending - deferred,
                "next_check_seconds": min(delay, 86400)}

    def _recipient_title_unique(self, name, talker):
        if self._selected_only:
            # The native sender checks the complete window title at prepare,
            # verify and commit. OCR similarity is useful for finding a row,
            # but cannot establish that two distinct full titles are one peer.
            key = unicodedata.normalize('NFC', name).strip() if isinstance(name, str) else ''
            return bool(key) and self._title_owners.get(key) == {talker}
        return _unique_contact_name(self._name_owners, name, talker)

    def _conversation_allowed(self, conversation):
        return (not conversation.is_group and conversation.talker in self._contacts
                and (self._selection is None or self._selection.allows(conversation.talker))
                and (self._selected_only or (self._contacts[conversation.talker].get("isMuted") is False
                and _unique_contact_name(self._name_owners, conversation.name, conversation.talker))))

    def _message_selected(self, message):
        return self._selection is None or self._selection.allows_message(message.talker, message.timestamp)

    def _message_batches(self, messages):
        """Each incoming ID has its own generation, pending reply and send."""
        return [[message] for message in messages]

    def _new_messages_for_conversation(self, messages, previous_poll, stats):
        # Parent media enrichment can download/OCR. Reuse its dedup/claim state,
        # but apply a per-session overlap instead of a global strict timestamp.
        retry = self._incoming_retry.get(messages[0].talker, {}) if messages else {}
        fresh = [message for message in retry.values() if self._conversation_allowed(
            Conversation(message.talker, message.chat_name, message.is_group))]
        retry_ids = {message.message_id for message in fresh}
        reader = self._trace_memo
        for message in messages:
            if message.timestamp <= self._discard_before or not self._message_selected(message):
                continue
            if message.message_id in retry_ids:
                continue
            if (not self._conversation_allowed(Conversation(message.talker, message.chat_name, message.is_group))
                    or message.message_type != "text" or message.is_group or message.outgoing
                    or not math.isfinite(message.timestamp) or message.timestamp <= 0
                    or message.timestamp > time.time() + 1):
                continue
            cutoff = reader._cutoffs.get(message.talker, previous_poll)
            if reader._started_at is not None:
                boundary = math.floor(reader._started_at)
                if message.timestamp < boundary:
                    continue
                # If no startup snapshot exists for this peer, the boundary
                # second is ambiguous. Never replay it as known-new history.
                if message.timestamp == boundary and message.talker not in reader._baseline_talkers:
                    continue
            if (message.timestamp < cutoff or self._state.has_seen(message.talker, message.message_id)
                    or message.message_id in self._observed_ids[message.talker]):
                continue
            stats.new_messages += 1
            fresh.append(message)
            reader.note_incoming(message.talker)
        return sorted(fresh, key=lambda message: (message.timestamp, message.message_id))

    def tick(self):
        """Discover and enqueue the whole scan before any model/UI operation.

        Each peer gets at most one generation/send attempt per cycle. A burst,
        busy GUI or transient model error for A cannot consume B's whole turn.
        """
        started = time.perf_counter()
        self._account_guard()
        self._refresh_contacts()
        self._account_guard()
        if self._skip_startup_history:
            self._trace_memo.establish_baseline()
            self._skip_startup_history = False
            self._account_guard()
        now = time.time()
        stats = TickStats()
        # A completed reply should not wait behind another 64-contact scan.
        # Bound this fast lane so new-message discovery also continues.
        sent_before_scan = set()
        for talker in sorted(self._state.retry_state):
            if self._send_one_due_reply(talker, stats):
                sent_before_scan.add(talker)
            if len(sent_before_scan) >= 4:
                break
        conversations = [c for c in self._trace_memo.recent_conversations()
                         if self._conversation_allowed(c)]
        stats.conversations_scanned = len(conversations)
        fetched = self._fetch_conversations(conversations, int(now - 86400), int(now))
        try:
            for conversation, messages, error in fetched:
                if error is not None:
                    stats.errors += 1
                    continue
                self._state.ready_talkers.add(conversation.talker)
                fresh = self._new_messages_for_conversation(messages or [], self._state.last_polled_at, stats)
                if fresh:
                    entries = self._incoming_retry.setdefault(conversation.talker, {})
                    for message in fresh:
                        entries.setdefault(message.message_id, message)
                    self._claim_batch(fresh)
            self._state.save(now)
            stats.detected_peers = sum(bool(entries) for entries in self._incoming_retry.values())
            if stats.new_messages:
                print(f"新来信已入队：涉及 {stats.detected_peers} 人，本轮新增 {stats.new_messages} 条；按联系人轮流回复。", flush=True)
            peers = sorted(set(self._incoming_retry) | set(self._state.retry_state))
            if peers:
                offset = self._work_cursor % len(peers)
                peers = peers[offset:] + peers[:offset]
                self._work_cursor = (offset + 1) % len(peers)
            for talker in peers:
                if talker in sent_before_scan:
                    continue
                self._account_guard()
                contact = self._contacts.get(talker)
                if contact is None or not self._conversation_allowed(Conversation(talker, contact["name"], False)):
                    continue
                retries = sorted(self._state.retry_entries(talker),
                                 key=lambda item: (item[1].get("message_timestamp", 0), item[0]))
                if retries:
                    self._send_one_due_reply(talker, stats)
                else:
                    messages = self._incoming_retry.get(talker, {})
                    if not messages:
                        continue
                    message = min(messages.values(), key=lambda item: (item.timestamp, item.message_id))
                    key = (talker, message.message_id)
                    if time.time() < self._generation_retry_at.get(key, 0):
                        continue
                    if not self._message_selected(message):
                        self._process_decision(message, self._engine._skip(), stats)
                        continue
                    try:
                        decision = self._engine.draft(message)
                    except LLMConfigError as error:
                        if error.status_code in {401, 402, 403, 404}:
                            raise
                        self._engine._handled.pop(key, None)
                        self._generation_retry_at[key] = time.time() + 2
                        stats.errors += 1
                        continue
                    self._process_decision(message, decision, stats)
                self._state.save()
            stats.monitor_total = self._trace_memo.monitor_total
            stats.monitor_scanned = self._trace_memo.monitor_scanned
            stats.baseline_errors = self._trace_memo.baseline_errors
            stats.scan_first_result_ms = self._scan_first_result_ms
            stats.scan_read_ms = self._scan_read_ms
            stats.scan_jobs_completed = self._scan_jobs_completed
            return stats
        finally:
            if self._active_fetch is not None:
                self._active_fetch.close()
                self._active_fetch = None
            self._state.save(now)
            self._account_guard()
            stats.tick_ms = max(0, round((time.perf_counter() - started) * 1000))

    def _send_ready(self, message, reply_text, *, refresh_contacts=True, read_window=True):
        key = (message.talker, message.message_id)
        self._account_guard()
        if refresh_contacts:
            self._refresh_contacts()
            self._account_guard()
        if message.talker in self._contacts:
            message = replace(message, chat_name=self._contacts[message.talker]['name'])
        allowed = (not message.outgoing and self._message_selected(message) and self._conversation_allowed(
            Conversation(message.talker, message.chat_name, message.is_group)))
        expected = self._engine.pending.get(key)
        self._send_check_deferred = False
        if not allowed or not expected or self._engine._pending_text.get(key) != reply_text:
            return False
        if self._selected_only and not self._recipient_title_unique(message.chat_name, message.talker):
            # Preserve the source/draft if actual private titles are ambiguous.
            # This is recipient verification, not permission to drop a message.
            self._send_check_deferred = True
            return False
        if not read_window:
            return True
        try:
            current = self._engine._window(self._contacts[message.talker], message)[0]
        except DraftDataError:
            current = None
            self._send_check_deferred = True
        self._account_guard()
        return current is not None and current.latest_key == expected

    def _preflight_send_ready(self, message, reply_text):
        return self._send_ready(message, reply_text)

    def _send_reply(self, message, reply_text, stats, *, retry_attempt=0):
        started = time.perf_counter()
        try:
            return self._send_guarded_reply(message, reply_text, stats, retry_attempt=retry_attempt)
        finally:
            stats.send_ms = getattr(stats, "send_ms", 0) + max(0, round((time.perf_counter() - started) * 1000))

    def _send_guarded_reply(self, message, reply_text, stats, *, retry_attempt=0):
        key = (message.talker, message.message_id)
        if not self._preflight_send_ready(message, reply_text):
            if self._send_check_deferred and self._engine.pending.get(key):
                self._state.schedule_deferred_retry(
                    message.talker, message.message_id, time.time(), reply_text, 2,
                    chat_name=message.chat_name, is_group=False,
                    message_timestamp=message.timestamp, sender_name=message.sender_name)
                stats.deferred += 1
                self._record_wait_reason(key, "context_check_pending")
                return
            self._state.clear_retry(*key)
            self._engine.forget(key)
            stats.skipped += 1
            return
        # Delivery follows the live, canonical contact row. A queued task may
        # still carry a historical remark; its source proof is tied to IDs.
        message = replace(message, chat_name=self._contacts[message.talker]['name'])
        failures, stale = [], []
        def before_send():
            try:
                ready = self._send_ready(message, reply_text)
            except BaseException as exc:
                failures.append(exc)  # Parent catches Exception; preserve guard failures.
                raise
            if not ready:
                if self._send_check_deferred:
                    raise SenderError("消息核对暂时不可用，保留待发回复", defer_retry=True,
                                      retry_after=2, code="context_check_pending")
                stale.append(True)
                raise SenderError("会话条件已变化，已取消旧稿。", code="draft_superseded", phase="context")
            if self._contacts[message.talker]['name'] != message.chat_name:
                raise SenderError("联系人显示名已变化，稍后重新定位。", defer_retry=True,
                                  retry_after=1, code="context_check_pending")
            prepare_delivery = getattr(self, "_before_delivery_prepare", None)
            if callable(prepare_delivery):
                try:
                    prepare_delivery(message, reply_text)
                except SenderError:
                    raise  # Expected readback deferral remains a queued task.
                except BaseException as exc:
                    failures.append(exc)
                    raise
        hooked = self._sender is not None and hasattr(self._sender, "before_send")
        if hooked:
            self._sender.before_send = before_send
            self._sender._delivery_key = key
        try:
            super()._send_reply(message, reply_text, stats, retry_attempt=retry_attempt)
        finally:
            if hooked:
                self._sender.before_send = None
                self._sender._delivery_key = None
            self._account_guard()
        if failures:
            raise failures[0]
        if stale:
            self._state.clear_retry(*key)
        if stale or not self._state.has_retry(*key):
            self._engine.forget(key)
            self._last_wait_codes.pop(key, None)
            self._location_failures.pop(key, None)
        elif self._state.has_retry(*key):
            self._record_wait_reason(key, getattr(self._sender, "last_error_code", "sender_failed"))
