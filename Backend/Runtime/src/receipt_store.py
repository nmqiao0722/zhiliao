"""Incremental account-scoped receipt journal. Contains hashes, never bodies."""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import sqlite3

from draft_data import DraftDataError
from macos.wechat_sender import SenderError


def _hash(value):
    return hashlib.sha256(value.encode()).hexdigest()


class SQLiteReceiptLedger:
    def __init__(self, path, *, account_id):
        if not isinstance(account_id, str) or not account_id.strip():
            raise ValueError('Bound account required')
        self.path, self.account_id = Path(path), account_id
        self.scope = _hash(account_id)
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._db = None
        try:
            if self.path.is_symlink():
                raise OSError('Symlink receipt store')
            if self.path.exists() and self.path.stat().st_size:
                existing = sqlite3.connect(self.path.resolve().as_uri() + '?mode=ro', uri=True)
                try:
                    scope = existing.execute("SELECT value FROM metadata WHERE name='scope'").fetchone()
                    schema = existing.execute("SELECT value FROM metadata WHERE name='schema'").fetchone()
                    if scope is None or scope[0] != self.scope or schema is None or schema[0] != '1':
                        raise ValueError('Account or schema mismatch')
                finally:
                    existing.close()
            fd = os.open(self.path, os.O_CREAT | os.O_RDWR | getattr(os, 'O_NOFOLLOW', 0), 0o600)
            os.fchmod(fd, 0o600)
            os.close(fd)
            self._db = sqlite3.connect(self.path, timeout=.25)
            self._db.row_factory = sqlite3.Row
            self._db.execute('PRAGMA journal_mode=WAL')
            self._db.execute('PRAGMA synchronous=FULL')
            self._db.executescript('''
                CREATE TABLE IF NOT EXISTS metadata (name TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS receipts (
                    incoming_key TEXT PRIMARY KEY,
                    status TEXT NOT NULL CHECK(status IN ('attempted','confirmed','unknown')),
                    reply_hash TEXT NOT NULL,
                    before_ids TEXT NOT NULL,
                    attempted_at REAL NOT NULL,
                    echo_id TEXT UNIQUE
                );
            ''')
            columns = {row[1] for row in self._db.execute('PRAGMA table_info(receipts)')}
            if 'finished_at' not in columns:
                self._db.execute('ALTER TABLE receipts ADD COLUMN finished_at REAL')
            with self._db:
                self._db.execute("INSERT OR IGNORE INTO metadata VALUES ('scope', ?)", (self.scope,))
                stored = self._db.execute("SELECT value FROM metadata WHERE name='scope'").fetchone()[0]
                if stored != self.scope:
                    raise ValueError('Account mismatch')
                self._db.execute("INSERT OR IGNORE INTO metadata VALUES ('schema', '1')")
                if self._db.execute("SELECT value FROM metadata WHERE name='schema'").fetchone()[0] != '1':
                    raise ValueError('Schema mismatch')
        except (OSError, ValueError, sqlite3.Error):
            self.close()
            raise DraftDataError('R3 发送回执库无法核对或账号不一致，未启动发送。') from None

    def _key(self, talker, incoming):
        return _hash(json.dumps([self.scope, talker, incoming], ensure_ascii=False))

    def get(self, talker, incoming):
        try:
            row = self._db.execute('SELECT * FROM receipts WHERE incoming_key=?',
                                   (self._key(talker, incoming),)).fetchone()
            if row is None:
                return None
            result = {name: row[name] for name in ('status', 'reply_hash', 'attempted_at')}
            result['before_ids'] = json.loads(row['before_ids'])
            if row['echo_id'] is not None:
                result['echo_id'] = row['echo_id']
            if row['finished_at'] is not None:
                result['finished_at'] = row['finished_at']
            return result
        except (sqlite3.Error, ValueError, TypeError):
            raise DraftDataError('发送回执库读取失败，本次不盲目重发。') from None

    def attempt(self, talker, incoming, reply, before_ids, now):
        if (not isinstance(reply, str) or not reply or type(now) not in (int, float)
                or not math.isfinite(now) or now <= 0
                or not all(isinstance(value, str) and len(value) == 64 for value in before_ids)):
            raise ValueError('Invalid attempt evidence')
        try:
            with self._db:
                self._db.execute('INSERT INTO receipts (incoming_key,status,reply_hash,before_ids,attempted_at,echo_id) VALUES (?, ?, ?, ?, ?, NULL)',
                    (self._key(talker, incoming), 'attempted', _hash(reply),
                     json.dumps(sorted(set(before_ids))), now))
        except sqlite3.IntegrityError:
            raise SenderError('本条已有发送尝试，查询回执，不重复发送。',
                              send_attempted=True, code='receipt_already_attempted') from None
        except sqlite3.OperationalError:
            raise SenderError('回执库暂时不可写，本次未发送，稍后检查。', defer_retry=True,
                              retry_after=1, code='receipt_store_busy') from None
        except sqlite3.Error:
            raise DraftDataError('发送尝试未能安全保存，本次未发送。') from None

    def finish_attempt(self, talker, incoming, now):
        if type(now) not in (int, float) or not math.isfinite(now):
            raise ValueError('Invalid completion time')
        try:
            with self._db:
                self._db.execute('UPDATE receipts SET finished_at=MAX(attempted_at, ?) WHERE incoming_key=? AND finished_at IS NULL',
                                 (now, self._key(talker, incoming)))
        except sqlite3.Error:
            raise DraftDataError('发送结束时间未能保存，保留尝试记录，未盲目重发。') from None

    def used_echoes(self, candidates=None):
        try:
            if candidates is None:
                return {row[0] for row in self._db.execute('SELECT echo_id FROM receipts WHERE echo_id IS NOT NULL')}
            values = list(set(candidates))
            result = set()
            for start in range(0, len(values), 200):
                chunk = values[start:start + 200]
                placeholders = ','.join('?' for _ in chunk)
                result.update(row[0] for row in self._db.execute(
                    f'SELECT echo_id FROM receipts WHERE echo_id IN ({placeholders})', chunk))
            return result
        except sqlite3.Error:
            raise DraftDataError('回执归属无法核对，本次不盲目重发。') from None

    def confirm(self, talker, incoming, echo_id):
        if not isinstance(echo_id, str) or len(echo_id) != 64:
            raise ValueError('Stable echo key required')
        key = self._key(talker, incoming)
        current = self.get(talker, incoming)
        if current is None or (current['status'] == 'confirmed' and current['echo_id'] != echo_id):
            raise DraftDataError('回执与原任务不一致，没有修改发送记录。')
        try:
            with self._db:
                self._db.execute("UPDATE receipts SET status='confirmed', echo_id=?, before_ids='[]' WHERE incoming_key=?",
                                 (echo_id, key))
        except sqlite3.Error:
            raise DraftDataError('该发出记录已被占用或无法保存，未重复计为已回复。') from None

    def unknown(self, talker, incoming):
        try:
            with self._db:
                self._db.execute("UPDATE receipts SET status='unknown' WHERE incoming_key=? AND status='attempted'",
                                 (self._key(talker, incoming),))
        except sqlite3.Error:
            raise DraftDataError('发送结果待核实记录无法保存，未盲目重发。') from None

    def close(self):
        if self._db is not None:
            self._db.close()
            self._db = None
