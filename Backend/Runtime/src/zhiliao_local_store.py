"""Transactional UI cards; a card is sent only after the legacy receipt hook."""
from __future__ import annotations
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import time
from zhiliao_local_paths import data_dir, private_directory, peer_id

TAGS = {'too_preachy', 'too_long', 'repetitive', 'not_me', 'good'}
TERMINAL = {'sent', 'cancelled', 'error'}


class LocalError(Exception):
    def __init__(self, code, message='本机操作尚未完成，请刷新后核对。'):
        self.code, self.message = code, message
        super().__init__(code)


def messages(value):
    if (not isinstance(value, list) or not 1 <= len(value) <= 3
            or any(not isinstance(x, str) or not x.strip() or len(x) > 2000
                   or any(ord(c)<32 and c not in '\n\r\t' for c in x) for x in value)):
        raise LocalError('invalid_cicada_messages', '请填写一至三条完整消息。')
    return [x.strip() for x in value]


class CardStore:
    def __init__(self, root=None, *, clock=time.time):
        self.root = private_directory(root or data_dir()); self.clock = clock
        self.path = self.root/'cicada.sqlite3'
        if self.path.is_symlink():
            raise LocalError('local_data_unavailable')
        with self.db() as db:
            db.executescript('''
              CREATE TABLE IF NOT EXISTS cards (
                id TEXT PRIMARY KEY, account TEXT NOT NULL, talker TEXT NOT NULL, source TEXT NOT NULL,
                peer TEXT NOT NULL, name TEXT NOT NULL, incoming TEXT NOT NULL, candidates TEXT NOT NULL,
                selected TEXT NOT NULL, state TEXT NOT NULL, revision INTEGER NOT NULL,
                deadline REAL, chosen TEXT NOT NULL, error TEXT NOT NULL, started INTEGER NOT NULL DEFAULT 0,
                created REAL NOT NULL, UNIQUE(account,talker,source));
              CREATE TABLE IF NOT EXISTS feedback (
                id TEXT PRIMARY KEY, peer TEXT NOT NULL, tag TEXT NOT NULL, rewrite TEXT NOT NULL,
                scope TEXT NOT NULL, approved INTEGER NOT NULL, created REAL NOT NULL, revision INTEGER NOT NULL);
              CREATE TABLE IF NOT EXISTS snapshot_metadata (
                name TEXT PRIMARY KEY, value INTEGER NOT NULL);
              INSERT OR IGNORE INTO snapshot_metadata(name,value) VALUES('revision',0);
            ''')
        self.path.chmod(0o600)
    @contextmanager
    def db(self):
        db = sqlite3.connect(self.path, timeout=3)
        db.row_factory = sqlite3.Row
        try:
            db.execute('PRAGMA busy_timeout=3000'); db.execute('BEGIN IMMEDIATE')
            yield db
            db.commit()
        except BaseException:
            db.rollback(); raise
        finally:
            db.close()
    def add(self, account, message, parts):
        parts = messages(parts)
        identifier = hashlib.sha256(json.dumps([account,message.talker,message.message_id]).encode()).hexdigest()
        with self.db() as db:
            db.execute('''INSERT OR IGNORE INTO cards
              (id,account,talker,source,peer,name,incoming,candidates,selected,state,revision,deadline,chosen,error,created)
              VALUES(?,?,?,?,?,?,?,?,?,'ready',1,?,'[]','',?)''',
              (identifier,account,message.talker,message.message_id,peer_id(account,message.talker),
               message.chat_name[:160],message.text[:12000],json.dumps([{'id':'generated','messages':parts}],ensure_ascii=False),
               'generated',self.clock()+3,self.clock()))
        return identifier
    @staticmethod
    def card(row):
        return {'id':row['id'],'peer':row['peer'],'contact_name':row['name'],'incoming':row['incoming'],
                'candidates':json.loads(row['candidates']),'selected_id':row['selected'],'state':row['state'],
                'revision':row['revision'],'deadline':row['deadline'],'chosen_messages':json.loads(row['chosen']),
                'error':row['error']}
    def snapshot(self, running=False):
        with self.db() as db:
            # Allocate the ordering token under the same lock as the rows. Wall
            # time can tie or move backwards; a delayed response cannot be used
            # to erase a newer peer's candidates or resurrect removed feedback.
            db.execute("UPDATE snapshot_metadata SET value=value+1 WHERE name='revision'")
            revision=db.execute("SELECT value FROM snapshot_metadata WHERE name='revision'").fetchone()[0]
            active=db.execute("SELECT rowid AS row_sequence,* FROM cards WHERE state NOT IN ('sent','cancelled','error') ORDER BY created,rowid LIMIT 2001").fetchall()
            if len(active)>2000:
                raise LocalError('cicada_snapshot_capacity')
            recent=db.execute("SELECT rowid AS row_sequence,* FROM cards WHERE state IN ('sent','cancelled','error') ORDER BY created DESC,rowid DESC LIMIT 200").fetchall()
            # Never evict an older held card just because other peers keep
            # arriving. The client treats a snapshot as the complete active set.
            rows=sorted(active+recent,key=lambda row:(row['created'],row['row_sequence']))
            feedback=db.execute('SELECT * FROM feedback ORDER BY created DESC,rowid DESC LIMIT 200').fetchall()
            server_time=self.clock()
        return {'items':[self.card(r) for r in rows],
                'feedback':[{'id':r['id'],'peer':r['peer'],'tag':r['tag'],'rewrite':json.loads(r['rewrite']),
                             'scope':r['scope'],'approved':bool(r['approved']),'created_at':r['created'],
                             'revision':r['revision']} for r in reversed(feedback)],
                'server_time':server_time,'snapshot_revision':revision,'window_seconds':3,'running':running}
    def decide(self, body, *, running):
        if not running: raise LocalError('cicada_stopped')
        if not isinstance(body,dict) or type(body.get('revision')) is not int:
            raise LocalError('invalid_cicada_messages')
        with self.db() as db:
            row=db.execute('SELECT * FROM cards WHERE id=?',(body.get('id'),)).fetchone()
            if not row or row['revision']!=body['revision'] or row['state'] not in {'ready','editing'}:
                raise LocalError('cicada_changed')
            if row['state']=='ready' and (row['deadline'] or 0)<=self.clock():
                raise LocalError('cicada_changed','默认回复已进入发送，请刷新核对。')
            action=body.get('action')
            if action=='hold':
                state,chosen='editing',row['chosen']
            elif action=='cancel':
                state,chosen='cancelled',row['chosen']
            elif action=='choose':
                candidates=json.loads(row['candidates'])
                found=next((c for c in candidates if c['id']==body.get('candidate_id')),None)
                if not found: raise LocalError('cicada_changed')
                state,chosen='submitting',json.dumps(found['messages'],ensure_ascii=False)
            elif action=='edit' and row['state']=='editing':
                state,chosen='submitting',json.dumps(messages(body.get('messages')),ensure_ascii=False)
            else: raise LocalError('cicada_not_ready')
            db.execute('UPDATE cards SET state=?,chosen=?,deadline=NULL,revision=revision+1 WHERE id=?',
                       (state,chosen,row['id']))
    def take_actions(self):
        """The worker is the sole claimant; GUI and timeout decisions serialize."""
        with self.db() as db:
            due=db.execute("SELECT * FROM cards WHERE state='ready' AND deadline<=?",(self.clock(),)).fetchall()
            for row in due:
                default=next(c for c in json.loads(row['candidates']) if c['id']==row['selected'])
                db.execute("UPDATE cards SET state='submitting',chosen=?,deadline=NULL,revision=revision+1 WHERE id=?",
                           (json.dumps(default['messages'],ensure_ascii=False),row['id']))
            actions=db.execute("SELECT * FROM cards WHERE state IN ('submitting','cancelled') AND started=0 ORDER BY created").fetchall()
            for row in actions: db.execute('UPDATE cards SET started=1 WHERE id=?',(row['id'],))
            return [dict(row) for row in actions]
    def find(self, account, key):
        with self.db() as db:
            row=db.execute('SELECT * FROM cards WHERE account=? AND talker=? AND source=?',(account,*key)).fetchone()
            return dict(row) if row else None
    def submitting(self, account):
        with self.db() as db:
            return [dict(row) for row in db.execute("SELECT * FROM cards WHERE account=? AND state='submitting' AND started=1",(account,)).fetchall()]
    def finish(self, identifier, state, *, error=''):
        if state not in TERMINAL: raise ValueError('invalid terminal state')
        with self.db() as db:
            # A late receipt may resolve an error; a cancelled unsent card may not become sent.
            row=db.execute('SELECT state,started FROM cards WHERE id=?',(identifier,)).fetchone()
            if not row or row['state']=='sent' or (state=='sent' and row['state']=='cancelled'): return
            db.execute('UPDATE cards SET state=?,error=?,deadline=NULL,revision=revision+1 WHERE id=?',
                       (state,error[:160],identifier))
    def reset_uncommitted(self):
        with self.db() as db:
            db.execute("UPDATE cards SET state='cancelled',started=1,deadline=NULL,error='已停止，旧候选不会自动补发',revision=revision+1 WHERE state IN ('ready','editing','paused')")
            db.execute("UPDATE cards SET state='error',deadline=NULL,error='发送状态需要原生回执核对',revision=revision+1 WHERE state='submitting' AND started=0")
    def clear(self):
        self.reset_uncommitted()
    def feedback(self, body):
        if (not isinstance(body,dict) or body.get('approved') is not True or body.get('tag') not in TAGS
                or body.get('scope') not in {'peer','general'} or type(body.get('revision')) is not int):
            raise LocalError('invalid_cicada_feedback')
        rewrite=body.get('rewrite')
        if rewrite!=[]: rewrite=messages(rewrite)
        with self.db() as db:
            card=db.execute('SELECT * FROM cards WHERE id=?',(body.get('id'),)).fetchone()
            if not card or card['state'] not in TERMINAL or card['revision']!=body['revision']:
                raise LocalError('cicada_changed')
            old=db.execute('SELECT revision FROM feedback WHERE id=?',(card['id'],)).fetchone()
            db.execute('INSERT OR REPLACE INTO feedback VALUES(?,?,?,?,?,?,?,?)',
                       (card['id'],card['peer'],body['tag'],json.dumps(rewrite,ensure_ascii=False),body['scope'],1,
                        self.clock(),old['revision']+1 if old else 1))
    def remove_feedback(self, identifier):
        with self.db() as db: db.execute('DELETE FROM feedback WHERE id=?',(identifier,))
    def examples(self, peer):
        with self.db() as db:
            rows=db.execute("SELECT rewrite FROM feedback WHERE approved=1 AND rewrite!='[]' AND (scope='general' OR peer=?) ORDER BY created DESC LIMIT 2",(peer,)).fetchall()
        return [json.loads(row['rewrite']) for row in rows]
    def counts(self):
        with self.db() as db: rows=db.execute('SELECT state,COUNT(*) AS n FROM cards GROUP BY state').fetchall()
        counts={r['state']:r['n'] for r in rows}
        return {'done':counts.get('sent',0),'pending':sum(counts.get(s,0) for s in ['ready','editing','paused','submitting']),
                'failed':counts.get('error',0),'cancelled':counts.get('cancelled',0)}
