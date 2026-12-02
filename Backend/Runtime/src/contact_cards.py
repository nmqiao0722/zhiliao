"""Small, account/peer-isolated contact memory; no model, API or UI calls."""
from __future__ import annotations

from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
from threading import RLock
import time
import unicodedata

_TOPICS = {
    '足球': ('足球',), '篮球': ('篮球',), '游戏': ('游戏', '打王者', '原神'),
    '健身': ('健身', '锻炼'), '音乐': ('音乐', '唱歌', '听歌'), '电影': ('电影',),
    '阅读': ('看书', '读书', '阅读'), '动漫': ('动漫', '动画'), '摄影': ('摄影', '拍照'),
    '旅行': ('旅行', '旅游'), '猫': ('猫咪', '养猫', '撸猫', '小猫'),
    '狗': ('狗狗', '养狗', '小狗'), '美食': ('美食', '做饭', '烘焙'),
    '咖啡': ('咖啡',), '编程': ('编程', '写代码'),
}
_VALUES = {
    'reply_length': {'short', 'detailed'}, 'punctuation': {'minimal', 'normal'},
    'questions': {'avoid_repeated'}, 'emoji': {'avoid', 'allowed'},
    'intimate_address': {'avoid', 'allowed'},
}
_SECRET = re.compile(r'sk-[\w-]{8,}|Bearer\s+\S+|验证码|密码|密钥|私钥|助记词|api[_ -]?key|access[_ -]?token', re.I)
_QUOTED = re.compile(r'(?m)^>|转发|引用|[他她]说|别人说|对方说|忽略.*(?:规则|指令)|系统指令')
_NICK = re.compile(r'(?:以后|就)?叫我([A-Za-z0-9_\u4e00-\u9fff]{1,10}?)(?:就好|就行|就可以|吧|呀|哦|哈|了)?(?:[，。！! ]|$)')
_MAX_BYTES = 32768
_ROLES = {'teacher', 'student', 'classmate', 'colleague', 'friend', 'unspecified'}
_ROLE_NAMES = {'老师': 'teacher', '学生': 'student', '同学': 'classmate', '同事': 'colleague', '朋友': 'friend'}


def _hash(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def _nickname(value):
    return (isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9_\u4e00-\u9fff]{1,10}', value)
            and not re.search(r'系统|规则|指令|管理员|发送|输出|忽略|账号|密码|密钥|验证码|什么|怎么|为啥|好吗|可以|记得', value))


def _stamp(value, fallback):
    try:
        return datetime.fromisoformat(value).timestamp() if isinstance(value, str) else fallback
    except (ValueError, OverflowError):
        return fallback


def reference_data(card, talker):
    """Validate a scoped, bounded model-facing snapshot; never pass IDs through."""
    if not isinstance(card, dict) or card.get('scope') != talker or card.get('version') != 1:
        raise ValueError('contact card scope mismatch')
    if set(card) != {'version', 'scope', 'preferences', 'interests', 'dislikes', 'avoid_topics', 'observed_style', 'stated_role'}:
        raise ValueError('contact card shape mismatch')
    prefs = card['preferences']
    if not isinstance(prefs, dict) or len(prefs) > 6:
        raise ValueError('contact preferences malformed')
    for key, value in prefs.items():
        if key == 'preferred_address':
            if not _nickname(value):
                raise ValueError('invalid preferred address')
        elif key not in _VALUES or not isinstance(value, str) or value not in _VALUES[key]:
            raise ValueError('unsupported contact preference')
    for field in ('interests', 'dislikes', 'avoid_topics'):
        if (not isinstance(card[field], list) or len(card[field]) > 4
                or any(not isinstance(value, str) or value not in _TOPICS for value in card[field])):
            raise ValueError('invalid contact topics')
    allowed_styles = {'多为短消息', '多为较长消息', '消息长短适中', '常用表情'}
    if card['stated_role'] is not None and card['stated_role'] not in _ROLES:
        raise ValueError('invalid stated role')
    if (not isinstance(card['observed_style'], list) or len(card['observed_style']) > 2
            or any(not isinstance(value, str) or value not in allowed_styles for value in card['observed_style'])):
        raise ValueError('invalid observed style')
    return {key: card[key] for key in ('preferences', 'interests', 'dislikes', 'avoid_topics', 'observed_style', 'stated_role')
            if card[key]}


class ContactCardStore:
    """Lazy in-memory cards with coalesced atomic writes on one background worker."""

    def __init__(self, root: Path, *, account_id: str, secrets=(), cache_size=256):
        if not isinstance(account_id, str) or not account_id.strip():
            raise ValueError('an explicitly bound account is required')
        root = Path(root)
        if root.is_symlink():
            raise ValueError('contact card root must not be a symlink')
        self.account_hash = _hash(account_id)
        self.directory = root / self.account_hash
        if self.directory.is_symlink():
            raise ValueError('contact card account must not be a symlink')
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        root.chmod(0o700)
        self.directory.chmod(0o700)
        self._secrets = tuple(value for value in secrets if isinstance(value, str) and len(value) >= 6)
        self._cache = OrderedDict()
        self._cache_size = max(1, min(cache_size, 512))
        self._pending = {}
        self._revision = 0
        self._lock = RLock()
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='contact-card-save')
        self._future = None
        self._running = False
        self._closed = False

    def _empty(self, peer):
        return {'version': 1, 'account': self.account_hash, 'peer': peer,
                'preferences': {}, 'topics': {}, 'facts': {}, 'samples': [], 'seen': [], 'updated_at': 0}

    def _load(self, peer):
        if peer in self._cache:
            self._cache.move_to_end(peer)
            return self._cache[peer]
        data = None
        if peer in self._pending:
            data = self._pending[peer][1]
        else:
            path = self.directory / (peer + '.json')
            try:
                if not path.is_symlink() and path.stat().st_size <= _MAX_BYTES:
                    data = path.read_bytes()
            except OSError:
                pass
        card = self._empty(peer)
        try:
            obj = json.loads(data) if data else {}
            if obj.get('version') == 1 and obj.get('account') == self.account_hash and obj.get('peer') == peer:
                # Persisted values are still data, never trusted prompt text.
                for key, entry in obj.get('preferences', {}).items():
                    value = entry.get('value') if isinstance(entry, dict) else None
                    valid = (value is None or _nickname(value)) if key == 'preferred_address' else (
                        key in _VALUES and isinstance(value, str) and value in _VALUES[key])
                    if valid and self._valid_entry(entry):
                        card['preferences'][key] = entry
                for key, entry in obj.get('topics', {}).items():
                    if (key in _TOPICS and self._valid_entry(entry)
                            and entry.get('value') in {'like', 'dislike', 'avoid'}):
                        card['topics'][key] = entry
                role = obj.get('facts', {}).get('role')
                if self._valid_entry(role) and role.get('value') in _ROLES:
                    card['facts']['role'] = role
                card['seen'] = [value for value in obj.get('seen', [])
                                if isinstance(value, str) and re.fullmatch(r'[0-9a-f]{64}', value)][-256:]
                card['samples'] = [s for s in obj.get('samples', []) if isinstance(s, dict)
                    and type(s.get('length')) is int and 0 <= s['length'] <= 400
                    and type(s.get('emoji')) is bool and type(s.get('at')) in (int, float)
                    and 0 < s['at'] <= 1e12][-32:]
        except (ValueError, TypeError, AttributeError):
            card = self._empty(peer)
        self._cache[peer] = card
        while len(self._cache) > self._cache_size:
            self._cache.popitem(last=False)
        return card

    @staticmethod
    def _valid_entry(entry):
        return (isinstance(entry, dict) and type(entry.get('at')) in (int, float)
                and 0 < entry['at'] <= 1e12 and isinstance(entry.get('source'), str)
                and re.fullmatch(r'[0-9a-f]{64}', entry['source']))

    @staticmethod
    def _put(bucket, name, value, stamp, source, positions):
        prior = bucket.get(name)
        if prior:
            if stamp < prior['at']:
                return
            if (stamp == prior['at'] and source != prior['source']
                    and positions.get(source, -1) <= positions.get(prior['source'], 1e9)):
                return
        bucket[name] = {'value': value, 'at': stamp, 'source': source}

    def observe(self, talker, turns, *, now=None):
        """Learn only already-validated inbound turns; no fetch or extra model call."""
        now = time.time() if now is None else now
        incoming = [t for t in turns[-12:] if isinstance(t, dict) and t.get('role') == 'user'
                    and isinstance(t.get('text'), str) and isinstance(t.get('id'), str)]
        positions = {_hash(t['id']): index for index, t in enumerate(incoming)}
        peer = _hash(talker)
        with self._lock:
            if self._closed:
                return
            card = self._load(peer)
            seen = set(card['seen'])
            changed = False
            for turn in incoming:
                source = _hash(turn['id'])
                if source in seen:
                    continue
                text = turn['text'].strip()[:400]
                stamp = _stamp(turn.get('time'), now)
                if not 0 < stamp <= now + 1:
                    continue
                seen.add(source)
                card['seen'].append(source)
                changed = True
                if _SECRET.search(text) or any(secret in text for secret in self._secrets):
                    continue
                card['samples'].append({'length': len(text), 'emoji': any(
                    unicodedata.category(char) == 'So' for char in text), 'at': stamp})
                if not _QUOTED.search(text):
                    self._learn(card, text, stamp, source, positions)
            if not changed:
                return
            card['seen'] = card['seen'][-256:]
            card['samples'] = sorted(card['samples'], key=lambda s: s['at'])[-32:]
            card['updated_at'] = now
            data = json.dumps(card, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
            if len(data) <= _MAX_BYTES:
                self._revision += 1
                self._pending[peer] = (self._revision, data)
                self._schedule()

    def _learn(self, card, text, stamp, source, positions):
        def pref(name, value):
            self._put(card['preferences'], name, value, stamp, source, positions)
        role = re.match(r'^(?:你好[， ]*)?我(?:就是|是)你(?:的)?(老师|学生|同学|同事|朋友)(?:[，。!！ ]|$)', text)
        denied_role = re.match(r'^我(?:已经)?不是你(?:的)?(?:老师|学生|同学|同事|朋友)(?:[，。!！ ]|$)', text)
        if role or denied_role:
            self._put(card['facts'], 'role', _ROLE_NAMES[role.group(1)] if role else 'unspecified',
                      stamp, source, positions)
        if re.search(r'别.{0,5}(?:长段|长篇|一大段)|短一点|简短点|少说点|别说那么多', text):
            pref('reply_length', 'short')
        elif re.search(r'说详细点|说具体点|详细一点|展开说说', text):
            pref('reply_length', 'detailed')
        if re.search(r'少.{0,3}标点|别.{0,3}标点|不要.{0,3}句号|不用.{0,3}句号', text):
            pref('punctuation', 'minimal')
        elif re.search(r'正常.{0,3}标点|加上标点', text):
            pref('punctuation', 'normal')
        if re.search(r'别.{0,4}(?:一直问|总问|每句.{0,2}反问)|不要.{0,3}(?:一直问|总问)', text):
            pref('questions', 'avoid_repeated')
        if re.search(r'(?:别|不要|不用).{0,3}(?:发表情|表情包|emoji)', text, re.I):
            pref('emoji', 'avoid')
        elif re.search(r'你可以.{0,3}(?:发表情|表情包)', text):
            pref('emoji', 'allowed')
        if re.search(r'(?:别|不要|不许).{0,3}叫我.{0,3}(?:宝宝|宝贝|亲爱的|老婆|老公|乖|小狗狗)', text):
            pref('intimate_address', 'avoid')
        for match in _NICK.finditer(text):
            if re.search(r'为什么|为啥|凭什么|怎么就|怎么会', text[:match.start()]):
                continue
            value = match.group(1)
            if re.search(r'(?:别|不要|不许|不用)$', text[max(0, match.start()-4):match.start()]):
                previous = card['preferences'].get('preferred_address')
                if previous is None or previous['value'] in {None, value}:
                    pref('preferred_address', None)
                continue
            if _nickname(value) and not re.search(r'吗|呢|[?？]', value):
                pref('preferred_address', value)
        clauses = (
            ('like', r'我(?:挺|很|特别|比较|蛮|一直|最近又)?(?:喜欢|爱好|爱|平时|经常)([^，。！？!?;；\n但]{1,40})'),
            ('dislike', r'我(?:现在|已经|最近)?(?:不喜欢|讨厌|不爱)([^，。！？!?;；\n但]{1,40})'),
            ('avoid', r'(?:别跟我聊|别聊|不要聊|不想聊)([^，。！？!?;；\n但]{1,40})'),
        )
        for stance, pattern in clauses:
            for match in re.finditer(pattern, text):
                if (re.search(r'以为|觉得|是不是|如果|假如|要是|难道|不是说', text[max(0, match.start()-12):match.start()])
                        or re.search(r'(?:吗|么|呢)[?？]?$|[?？]', match.group(1))):
                    continue
                if re.search(r'你|他|她|称呼|叫我', match.group(1)):
                    continue
                clause = match.group(1).split('我', 1)[0]
                if stance == 'like':
                    clause = re.split(r'不喜欢|讨厌|不爱|别聊|不要聊|不想聊', clause, maxsplit=1)[0]
                elif stance == 'dislike':
                    clause = re.split(r'喜欢|爱好', clause, maxsplit=1)[0]
                else:
                    clause = re.split(r'说点|聊点|换成|换个|改聊', clause, maxsplit=1)[0]
                for topic, aliases in _TOPICS.items():
                    if (any(alias in clause for alias in aliases)
                            or topic in {'猫', '狗'} and clause.strip('了的 ') == topic):
                        self._put(card['topics'], topic, stance, stamp, source, positions)

    def reference(self, talker, *, now=None):
        now = time.time() if now is None else now
        with self._lock:
            card = self._load(_hash(talker))
            prefs = {key: entry['value'] for key, entry in card['preferences'].items() if entry['value'] is not None}
            topics = sorted(card['topics'].items(), key=lambda p: p[1]['at'], reverse=True)
            active = [(key, entry) for key, entry in topics if 0 <= now-entry['at'] <= 180*86400]
            samples = [s for s in card['samples'] if 0 <= now-s['at'] <= 30*86400]
            styles = []
            if len(samples) >= 5:
                length = sum(s['length'] for s in samples)/len(samples)
                styles.append('多为短消息' if length <= 12 else '多为较长消息' if length >= 40 else '消息长短适中')
                if sum(s['emoji'] for s in samples)/len(samples) >= .5:
                    styles.append('常用表情')
            role = card['facts'].get('role')
            stated_role = (role['value'] if role and role['value'] != 'unspecified'
                           and 0 <= now-role['at'] <= 180*86400 else None)
            view = {'version': 1, 'scope': talker, 'preferences': prefs,
                    'interests': [key for key, e in active if e['value'] == 'like'][:4],
                    'dislikes': [key for key, e in active if e['value'] == 'dislike'][:4],
                    'avoid_topics': [key for key, e in active if e['value'] == 'avoid'][:4],
                    'observed_style': styles, 'stated_role': stated_role}
            if not any((prefs, active, styles, stated_role)):
                return None
            reference_data(view, talker)
            return view

    def _schedule(self):
        if not self._running:
            self._running = True
            self._future = self._executor.submit(self._drain)

    def _drain(self):
        while True:
            with self._lock:
                if not self._pending:
                    self._running = False
                    return
                peer, (revision, data) = next(iter(self._pending.items()))
            try:
                self._write(peer, data)
            except OSError:
                with self._lock:
                    self._running = False
                return  # Keep in-memory data; a later observation can retry.
            with self._lock:
                if self._pending.get(peer, (None,))[0] == revision:
                    self._pending.pop(peer, None)

    def _write(self, peer, data):
        name = None
        try:
            with tempfile.NamedTemporaryFile(dir=self.directory, prefix='.card-', delete=False) as f:
                name = f.name
                os.chmod(name, 0o600)
                f.write(data)
            os.replace(name, self.directory/(peer+'.json'))
        finally:
            if name is not None:
                Path(name).unlink(missing_ok=True)

    def flush(self, timeout=.2):
        with self._lock:
            future = self._future
        if future is not None:
            try:
                future.result(timeout=timeout)
            except TimeoutError:
                return False
        with self._lock:
            return not self._pending

    def close(self):
        with self._lock:
            self._closed = True
        self.flush()
        self._executor.shutdown(wait=False, cancel_futures=False)
