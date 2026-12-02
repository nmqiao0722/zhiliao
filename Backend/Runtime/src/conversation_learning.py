"""Local, evidence-based learning for the independent experimental build.

No model/API/GUI calls. Owner examples require explicit approval and origin;
recipient plans are quoted claims, scoped by account and peer, not owner facts.
Only background workers persist automatically observed recipient events.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, TimeoutError
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import hashlib
import json
import math
from pathlib import Path
import re
from threading import RLock
import time

from contact_cards import _SECRET, _QUOTED
from owner_style import select_examples
from temporal_facts import KINDS, statements as fact_statements, relevant as fact_relevant

_EVENTS = ('面试', '考试', '出差', '旅行', '搬家', '聚餐', '看电影', '演唱会')
_PLAN = re.compile(r'^我(?:今天|明天|后天|周[一二三四五六日天]|下周|这周末|本周末)')
_CHANGE = re.compile(r'^我(?:的)?(?:面试|考试|出差|旅行|搬家|聚餐|电影|演唱会)')
_CANCEL = re.compile(r'取消|不去了|不去|不参加|不考了')
_TAGS = {'像我', '太油', '没接住问题', '机械反问', '太冷淡', '太长', '捏造事实', '重复', '客服腔', '机械碎句', '突然抒情'}
_DIRECTIONS = {'太油': '表达兴趣符合当前熟悉程度，不套营销情话',
    '没接住问题': '先回应对方实际问到的内容', '机械反问': '可以直接陈述，不必反问收尾',
    '太冷淡': '表达正常的聊天参与，不敷衍', '太长': '保留核心意思，去掉赘述',
    '捏造事实': '仅用本人已确认事实', '重复': '回应新信息，不重发同一意思',
    '客服腔': '用本人实际会说的口语', '机械碎句': '按完整意思分条，不按字数切碎',
    '突然抒情': '接当前具体内容，不突然抒情', '像我': '参考本人认可的表达方式'}
_ORIGINS = {'owner_written', 'owner_edited'}


def _due_time(statement, stamp):
    day = datetime.fromtimestamp(stamp, ZoneInfo('Asia/Shanghai')).replace(hour=0, minute=0, second=0, microsecond=0)
    for word, offset in [('后天', 2), ('明天', 1), ('今天', 0)]:
        if word in statement:
            return (day + timedelta(days=offset)).timestamp()
    return None


def _hash(value):
    return hashlib.sha256(value.encode()).hexdigest()


def _text(value, limit):
    return isinstance(value, str) and 0 < len(value.strip()) <= limit and '\x00' not in value


def _save(path, payload):
    # Separate from delivery commits: these writes are optional learning data.
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temporary = path.with_suffix('.tmp')
    with temporary.open('w', encoding='utf-8') as stream:
        temporary.chmod(0o600)
        json.dump(payload, stream, ensure_ascii=False, indent=2, allow_nan=False)
    temporary.replace(path)


class ConversationLearning:
    def __init__(self, root, *, account_id, secrets=(), owner_examples_enabled=False):
        if not _text(account_id, 256):
            raise ValueError('Bound account required')
        root = Path(root)
        self.account = _hash(account_id)
        self.owner_examples_enabled = owner_examples_enabled is True
        self.directory = root / self.account
        if root.is_symlink() or self.directory.is_symlink():
            raise ValueError('Learning store cannot be a symlink')
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        root.chmod(0o700)
        self.directory.chmod(0o700)
        self._secrets = tuple(s for s in secrets if isinstance(s, str) and len(s) >= 6)
        self._events = {}
        self._history = {}
        self._pending = {}
        self._feedback = []
        self._reviews = None
        self._feedback_mtime = None
        self._refresh_after = 0
        self._lock = RLock()
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='learning-save')
        self._future = None
        self._running = False
        self._closed = False
        if self.owner_examples_enabled:
            self._refresh_feedback(force=True)

    def _safe(self, text):
        return not _SECRET.search(text) and not any(secret in text for secret in self._secrets)

    def _load_events(self, peer):
        if peer in self._events:
            return self._events[peer]
        path = self.directory / (peer + '.json')
        events = {}
        try:
            if path.is_symlink() or path.stat().st_size > 32768:
                raise ValueError()
            data = json.loads(path.read_text())
            if data.get('account') != self.account or data.get('peer') != peer:
                raise ValueError()
            for topic, entry in data['events'].items():
                if (topic not in {*_EVENTS, *KINDS} or not isinstance(entry, dict)
                        or not _text(entry.get('statement'), 100)
                        or not self._safe(entry['statement'])
                        or type(entry.get('source_time')) not in (int, float)
                        or type(entry.get('expires_at')) not in (int, float)
                        or not math.isfinite(entry['source_time']) or not math.isfinite(entry['expires_at'])
                        or ('due_at' in entry and (type(entry['due_at']) not in (int, float)
                            or not math.isfinite(entry['due_at'])))
                        or not isinstance(entry.get('source'), str)):
                    raise ValueError()
            events = data['events']
            history = data.get('history', [])
            if isinstance(history, list) and len(history) <= 16:
                self._history[peer] = [item for item in history if isinstance(item, dict)
                    and item.get('topic') in KINDS and _text(item.get('statement'), 100)
                    and self._safe(item['statement']) and isinstance(item.get('source'), str)
                    and type(item.get('superseded_at')) in (int, float)
                    and math.isfinite(item['superseded_at'])]
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass  # Optional memory failure never blocks a reply.
        self._events[peer] = events
        return events

    def observe(self, window, *, now=None):
        now = time.time() if now is None else now
        peer = _hash(window.contact['talker'])
        changed = False
        with self._lock:
            events = self._load_events(peer)
            positions = {_hash(json.dumps([peer, turn.get('time'), turn.get('text')], ensure_ascii=False)): index
                         for index, turn in enumerate(window.turns)}
            for turn in window.turns:
                text = turn.get('text')
                if (turn.get('role') != 'user' or not _text(text, 512)
                        or not self._safe(text) or _QUOTED.search(text)):
                    continue
                try:
                    stamp = datetime.fromisoformat(turn['time']).timestamp()
                except (KeyError, TypeError, ValueError, OverflowError):
                    continue  # No reliable date means no durable plan memory.
                if not 0 <= now - stamp <= 8 * 86400:
                    continue
                for sentence in re.split(r'[。！？!?\n]', text):
                    sentence = sentence.strip()
                    source = _hash(json.dumps([peer, turn.get('time'), text], ensure_ascii=False))
                    for kind, statement, ttl, status in fact_statements(sentence):
                        previous = events.get(kind)
                        if previous and (previous['source_time'] > stamp or previous['source'] == source):
                            continue
                        if previous and previous['source_time'] == stamp and (
                                previous['source'] not in positions or positions[source] <= positions[previous['source']]):
                            continue
                        if previous:
                            history = self._history.setdefault(peer, [])
                            history.append({**previous, 'topic': kind, 'status': 'superseded', 'superseded_at': stamp})
                            self._history[peer] = history[-16:]
                        events[kind] = {'statement': statement, 'source_time': stamp, 'source': source,
                                        'expires_at': stamp+ttl, 'status': status}
                        changed = True
                    if not 0 < len(sentence) <= 100 or not (_PLAN.match(sentence) or _CHANGE.match(sentence)):
                        continue
                    topic = next((topic for topic in _EVENTS if topic in sentence), None)
                    if topic is None:
                        continue
                    source = _hash(json.dumps([peer, turn.get('time'), text], ensure_ascii=False))
                    previous = events.get(topic)
                    if previous and (previous['source_time'] > stamp or previous['source'] == source):
                        continue
                    if previous and previous['source_time'] == stamp and (
                            previous['source'] not in positions
                            or positions[source] <= positions[previous['source']]):
                        continue
                    events[topic] = {'statement': sentence, 'source_time': stamp,
                        'source': source, 'expires_at': stamp + 8 * 86400,
                        'status': 'cancelled' if _CANCEL.search(sentence) else 'stated'}
                    due = _due_time(sentence, stamp)
                    if due is None and previous:
                        due = previous.get('due_at')
                    if due is not None:
                        events[topic]['due_at'] = due
                        events[topic]['expires_at'] = min(stamp + 8 * 86400, due + 3 * 86400)
                    changed = True
            if changed:
                payload = {'version': 1, 'account': self.account, 'peer': peer,
                           'events': {key: dict(value) for key, value in events.items()},
                           'history': list(self._history.get(peer, []))}
                self._pending[peer] = payload
            if self._pending and not self._closed and not self._running:
                self._running = True
                self._future = self._pool.submit(self._drain)

    def _drain(self):
        while True:
            with self._lock:
                if not self._pending:
                    self._running = False
                    return
                peer, payload = next(iter(self._pending.items()))
            try:
                _save(self.directory / (peer + '.json'), payload)
            except (OSError, ValueError):
                with self._lock:
                    self._running = False
                return
            with self._lock:
                if self._pending.get(peer) is payload:
                    self._pending.pop(peer, None)

    def _refresh_feedback(self, *, force=False):
        # One local stat per render makes an explicit edit available on the
        # very next reply; unchanged files are never reparsed.
        path = self.directory / 'approved-feedback.json'
        try:
            if path.is_symlink() or path.stat().st_size > 2_000_000:
                raise ValueError()
            modified = path.stat().st_mtime_ns
            if not force and modified == self._feedback_mtime:
                return
            data = json.loads(path.read_text())
            if data.get('account') != self.account or not isinstance(data.get('examples'), list):
                raise ValueError()
            examples = data['examples']
            if len(examples) > 512:
                raise ValueError()
            for example in examples:
                if (not isinstance(example, dict) or example.get('approved_by_owner') is not True
                        or example.get('origin') not in _ORIGINS
                        or example.get('scope') not in {'peer', 'generic_style'}
                        or not isinstance(example.get('peer'), str)
                        or not _text(example.get('context'), 1000)
                        or not _text(example.get('approved_reply'), 1000)
                        or not isinstance(example.get('candidate'), str) or len(example['candidate']) > 1000
                        or not self._safe(example['context'] + example['approved_reply'] + example['candidate'])
                        or not isinstance(example.get('id'), str)
                        or example.get('tag') not in _TAGS
                        or type(example.get('created_at')) not in (int, float)
                        or not math.isfinite(example['created_at'])):
                    raise ValueError()
            self._feedback, self._feedback_mtime = examples, modified
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            self._feedback = []

    def approve(self, *, talker, context, approved_reply, origin, approved_by_owner,
                candidate='', tag='像我', generic_style_only=False, prompt_version='unversioned'):
        """Explicit owner feedback only. Never called by automatic observation."""
        if not self.owner_examples_enabled:
            raise ValueError('Owner example learning is disabled; use review-only feedback')
        if (approved_by_owner is not True or origin not in _ORIGINS or tag not in _TAGS
                or not _text(talker, 256) or not _text(context, 1000)
                or not _text(approved_reply, 1000) or not isinstance(candidate, str)
                or len(candidate) > 1000 or type(generic_style_only) is not bool
                or not _text(prompt_version, 100)
                or not self._safe(context + approved_reply + candidate)):
            raise ValueError('Explicit owner-approved, credential-free feedback required')
        self._refresh_feedback(force=True)
        peer = _hash(talker)
        identity = _hash(json.dumps([peer, context, approved_reply], ensure_ascii=False))
        example = {'id': identity, 'peer': peer, 'context': context, 'approved_reply': approved_reply,
            'candidate': candidate, 'tag': tag, 'approved_by_owner': True, 'origin': origin,
            'prompt_version': prompt_version,
            'scope': 'generic_style' if generic_style_only else 'peer', 'created_at': time.time()}
        examples = [item for item in self._feedback if item['id'] != identity] + [example]
        self._feedback = examples[-512:]
        _save(self.directory / 'approved-feedback.json', {'version': 1, 'account': self.account,
                                                        'examples': self._feedback})
        return identity

    def reference(self, window, *, now=None):
        now = time.time() if now is None else now
        peer, incoming = _hash(window.contact['talker']), window.incoming_text
        if self.owner_examples_enabled:
            self._refresh_feedback()
        with self._lock:
            events = self._load_events(peer)
            followup = bool(re.search(r'后来呢|怎么样了|今天怎么样|忙完|顺利吗|结果呢', incoming))
            relevant = [{**entry, 'kind': topic} for topic, entry in events.items() if entry['expires_at'] >= now
                        and (fact_relevant(topic, incoming) or topic in incoming or (followup and type(entry.get('due_at')) in (int, float)
                             and -86400 <= now - entry['due_at'] <= 2 * 86400))]
            relevant = sorted(relevant, key=lambda entry: (entry['kind'].startswith('话题边界:'), entry['source_time']), reverse=True)[:4]
        memories = [{'对方当时原话': entry['statement'],
                     '原话时间': datetime.fromtimestamp(entry['source_time']).astimezone().isoformat(timespec='minutes'),
                     '来源编号': entry['source'], '状态': entry['status'], '类别': entry['kind'],
                     '有效至': datetime.fromtimestamp(entry['expires_at']).astimezone().isoformat(timespec='minutes')} for entry in relevant]
        # Relevant characters rank approved examples; no token hit means no
        # arbitrary fallback. Private peer examples cannot leak to another peer.
        examples = [example for example in self._feedback
                    if example['peer'] == peer or example['scope'] == 'generic_style']
        if not self.owner_examples_enabled:
            examples = []
        examples = select_examples(examples, incoming, context=lambda item: item['context'],
                                   reply=lambda item: item['approved_reply'], limit=3)
        approved = [{'对方原话': item['context'], '本人认可的表达': item['approved_reply'],
                     '来源': item['origin'], '反馈': item['tag'], '改写方向': _DIRECTIONS[item['tag']],
                     **({'需避免的原候选': item['candidate'][:160]} if item['candidate']
                        and item['candidate'] != item['approved_reply'] else {})} for item in examples[:3]]
        # Mechanical state only; the model must infer meaning from full dialogue.
        last_assistant = max((i for i, turn in enumerate(window.turns) if turn.get('role') == 'assistant'), default=-1)
        questions = [turn['text'][:160] for turn in window.turns[last_assistant + 1:]
                     if turn.get('role') == 'user' and re.search(r'[？?]|怎么|为什么|哪[个里天]|吗$', turn['text'])][-3:]
        previous = [turn['text'][:160] for turn in window.turns if turn.get('role') == 'assistant'][-2:]
        return {'当前问题': questions, '最近已发': previous, '有来源的对方事件': memories,
                '本人认可示例': approved, 'scope': window.contact['talker']}

    def feedback_report(self):
        if self.owner_examples_enabled:
            self._refresh_feedback(force=True)
        examples = self._feedback if self.owner_examples_enabled else []
        feedback = examples + self.review_feedback()
        tags = {tag: sum(item['tag'] == tag for item in feedback) for tag in sorted(_TAGS)}
        versions = sorted({item.get('prompt_version', 'unversioned') for item in feedback})
        return {'owner_example_learning_enabled': self.owner_examples_enabled,
                'approved_examples': len(examples), 'review_records': len(self.review_feedback()), 'feedback_tags': tags,
                'by_prompt_version': {version: {'samples': sum(item.get('prompt_version', 'unversioned') == version
                    for item in feedback), 'tags': {tag: sum(item.get('prompt_version', 'unversioned') == version
                    and item['tag'] == tag for item in feedback) for tag in sorted(_TAGS)}} for version in versions},
                'preference_pairs': len(self.preference_pairs())}

    def review_feedback(self):
        path = self.directory / 'review-feedback.json'
        try:
            if path.is_symlink() or path.stat().st_size > 2_000_000:
                raise ValueError()
            data = json.loads(path.read_text())
            if data.get('account') != self.account or not isinstance(data.get('reviews'), list):
                raise ValueError()
            rows = data['reviews'][-512:]
            if any(not isinstance(item, dict) or item.get('tag') not in _TAGS
                   or not _text(item.get('context'), 1000) or not _text(item.get('candidate'), 1000)
                   or not isinstance(item.get('revision'), str)
                   or not self._safe(item['context'] + item['candidate'] + item['revision']) for item in rows):
                raise ValueError()
            return rows
        except (OSError, ValueError, KeyError, TypeError):
            return []

    def record_review(self, *, context, candidate, revision='', tag, prompt_version='unversioned'):
        if (tag not in _TAGS or not _text(context, 1000) or not _text(candidate, 1000)
                or not isinstance(revision, str) or len(revision) > 1000
                or not _text(prompt_version, 100) or not self._safe(context + candidate + revision)):
            raise ValueError('Invalid review-only feedback')
        rows = self.review_feedback()
        rows.append({'context': context, 'candidate': candidate, 'revision': revision,
                     'tag': tag, 'prompt_version': prompt_version, 'created_at': time.time(),
                     'use_for_style_learning': False})
        _save(self.directory / 'review-feedback.json', {'version': 1, 'account': self.account,
                                                        'reviews': rows[-512:]})

    def review_candidates(self):
        with self._lock:
            if self._reviews is None:
                self._reviews = []
                path = self.directory / 'review-inbox.json'
                try:
                    if path.is_symlink() or path.stat().st_size > 2_000_000:
                        raise ValueError()
                    data = json.loads(path.read_text())
                    if data.get('account') != self.account or not isinstance(data.get('reviews'), list):
                        raise ValueError()
                    rows = data['reviews'][-256:]
                    for item in rows:
                        if (not isinstance(item, dict) or not _text(item.get('talker'), 256)
                                or not _text(item.get('incoming'), 1000)
                                or not _text(item.get('candidate'), 1000)
                                or not _text(item.get('chat_name'), 256)
                                or not self._safe(item['incoming'] + item['candidate'])):
                            raise ValueError()
                    self._reviews = rows
                except (OSError, ValueError, TypeError, KeyError, AttributeError):
                    pass
            return [dict(item) for item in self._reviews]

    def record_candidate(self, message, decision, *, prompt_version, context=''):
        incoming = message.text
        candidate = '\n'.join(decision['messages']) if decision.get('messages') else decision.get('text')
        if (not _text(incoming, 1000) or not _text(candidate, 1000)
                or not isinstance(context, str) or len(context) > 1000
                or not self._safe(incoming + candidate + context)):
            return
        identifier = _hash(json.dumps([message.talker, message.message_id, candidate], ensure_ascii=False))
        with self._lock:
            reviews = self.review_candidates()
            reviews = [row for row in reviews if row.get('id') != identifier]
            reviews.append({'id': identifier, 'talker': message.talker, 'chat_name': message.chat_name,
                'incoming': incoming, 'candidate': candidate, 'prompt_version': prompt_version,
                'conversation_context': context,
                'created_at': time.time(), 'approved_by_owner': False})
            self._reviews = reviews[-256:]
            self._pending['review-inbox'] = {'version': 1, 'account': self.account, 'reviews': self._reviews}
            if not self._closed and not self._running:
                self._running = True
                self._future = self._pool.submit(self._drain)

    def preference_pairs(self):
        if not self.owner_examples_enabled:
            return []
        self._refresh_feedback(force=True)
        return [{'prompt': item['context'], 'chosen': item['approved_reply'], 'rejected': item['candidate']}
                for item in self._feedback if item['candidate'] and item['candidate'] != item['approved_reply']]

    def flush(self, timeout=.2):
        if self._future is not None:
            try:
                self._future.result(timeout=timeout)
            except (TimeoutError, OSError, ValueError):
                return False
        return not self._pending

    def close(self):
        self.flush()
        self._closed = True
        self._pool.shutdown(wait=False)
