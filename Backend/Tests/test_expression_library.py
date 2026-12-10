"""Explicitly approved expression references, exercised without WeChat or an LLM."""
import concurrent.futures
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'Runtime/src'))
from zhiliao_local_store import CardStore, LocalError


class ExpressionLibraryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve() / 'private'
        self.now = 1000.0
        self.store = CardStore(self.root, clock=lambda: self.now)

    def tearDown(self):
        self.temp.cleanup()

    def source(self, identifier='source-1', incoming='猫把包当窝了'):
        message = SimpleNamespace(talker='alice', message_id=identifier, chat_name='模拟小夏', text=incoming)
        card_id = self.store.add('synthetic-owner', message, ['原候选第一条', '原候选第二条'])
        self.store.finish(card_id, 'cancelled')
        card = next(row for row in self.store.snapshot()['items'] if row['id'] == card_id)
        return card_id, card

    def body(self, card, **extra):
        return {'id': card['id'], 'revision': card['revision'], 'tag': 'not_me', 'rewrite': ['本人认可的表达'],
                'scope': 'peer', 'approved': True, **extra}

    def test_legacy_save_defaults_enabled_and_new_toggle_preserves_source(self):
        identifier, card = self.source()
        self.store.feedback(self.body(card))
        saved = self.store.snapshot()['feedback'][0]
        self.assertTrue(saved['enabled'])
        self.assertEqual(saved['contact_name'], '模拟小夏')
        self.assertEqual(saved['source_incoming'], card['incoming'])
        self.assertEqual(saved['source_messages'], ['原候选第一条', '原候选第二条'])
        self.assertEqual(saved['source_revision'], card['revision'])
        self.assertEqual(self.store.examples(card['peer']), [['本人认可的表达']])
        self.store.feedback(self.body(card, enabled=False, feedback_revision=1))
        disabled = self.store.snapshot()['feedback'][0]
        self.assertFalse(disabled['enabled'])
        self.assertEqual(disabled['rewrite'], saved['rewrite'])
        self.assertEqual(disabled['created_at'], saved['created_at'])
        self.assertEqual(self.store.examples(card['peer']), [])
        self.store.feedback(self.body(card, enabled=True, feedback_revision=2))
        self.assertEqual(self.store.examples(card['peer']), [['本人认可的表达']])
        self.assertEqual(self.store.snapshot()['items'], [card], 'Library changes never alter the source candidate or draft.')

    def test_disabled_general_and_unapproved_rows_never_enter_prompt_references(self):
        identifier, card = self.source()
        self.store.feedback(self.body(card, scope='general', enabled=False, feedback_revision=0))
        self.assertEqual(self.store.examples('another-peer'), [])
        self.store.feedback(self.body(card, scope='general', enabled=True, feedback_revision=1))
        self.assertEqual(self.store.examples('another-peer'), [['本人认可的表达']])
        with self.store.db() as db:
            db.execute('UPDATE feedback SET approved=0 WHERE id=?', (identifier,))
        self.assertEqual(self.store.examples('another-peer'), [])

    def test_contact_expression_takes_priority_over_newer_general_reference(self):
        _, personal = self.source('personal')
        self.store.feedback(self.body(personal, rewrite=['仅这位的表达']))
        self.now += 1
        _, general = self.source('general')
        self.store.feedback(self.body(general, scope='general', rewrite=['通用表达']))
        self.assertEqual(self.store.examples(personal['peer']), [['仅这位的表达'], ['通用表达']])
        self.assertEqual(self.store.examples('different-person'), [['通用表达']])

    def test_stale_feedback_write_conflicts_without_losing_latest_edit_or_toggle(self):
        _, card = self.source()
        self.store.feedback(self.body(card, feedback_revision=0))
        self.store.feedback(self.body(card, rewrite=['更新后的本人说法'], enabled=False, feedback_revision=1))
        for stale in [self.body(card, feedback_revision=0), self.body(card, enabled=True, feedback_revision=1)]:
            with self.assertRaises(LocalError) as caught:
                self.store.feedback(stale)
            self.assertEqual(caught.exception.code, 'cicada_feedback_changed')
        saved = self.store.snapshot()['feedback'][0]
        self.assertEqual(saved['rewrite'], ['更新后的本人说法'])
        self.assertFalse(saved['enabled'])
        self.assertEqual(saved['revision'], 2)

    def test_concurrent_feedback_edits_commit_once_at_the_expected_revision(self):
        _, card = self.source()
        self.store.feedback(self.body(card, feedback_revision=0))
        def save(text):
            try:
                self.store.feedback(self.body(card, rewrite=[text], feedback_revision=1))
                return 'saved'
            except LocalError as error:
                return error.code
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            outcomes = list(pool.map(save, ['页面一的认可改稿', '页面二的认可改稿']))
        self.assertCountEqual(outcomes, ['saved', 'cicada_feedback_changed'])
        self.assertEqual(self.store.snapshot()['feedback'][0]['revision'], 2)

    def test_archived_source_can_be_edited_from_feedback_metadata(self):
        identifier, card = self.source(incoming='猫' * 2500)
        self.store.feedback(self.body(card, feedback_revision=0))
        # Terminal cards are deliberately capped in snapshots, but remain in
        # the store so a library item can retain its provenance and revision.
        with self.store.db() as db:
            for index in range(201):
                db.execute('''INSERT INTO cards
                    (id,account,talker,source,peer,name,incoming,candidates,selected,state,revision,deadline,chosen,error,created)
                    SELECT ?,account,talker,?,peer,name,incoming,candidates,selected,state,revision,deadline,chosen,error,?
                    FROM cards WHERE id=?''', (f'new-{index}', f'new-source-{index}', self.now + index + 1, identifier))
        snapshot = self.store.snapshot()
        self.assertNotIn(identifier, [row['id'] for row in snapshot['items']])
        saved = snapshot['feedback'][0]
        self.assertEqual(len(saved['source_incoming']), 2000)
        self.assertEqual(saved['source_revision'], card['revision'])
        self.store.feedback(self.body(card, rewrite=['归档后编辑的说法'], feedback_revision=saved['revision']))
        updated = self.store.snapshot()['feedback'][0]
        self.assertEqual(updated['rewrite'], ['归档后编辑的说法'])
        self.assertEqual(updated['source_messages'], saved['source_messages'])
        self.assertEqual(updated['source_revision'], saved['source_revision'])

    def test_origin_uses_actual_chosen_reply_and_never_the_library_rewrite(self):
        message = SimpleNamespace(talker='alice', message_id='edited-send', chat_name='模拟小夏', text='模拟来信')
        identifier = self.store.add('synthetic-owner', message, ['模型原候选'])
        self.store.decide({'id': identifier, 'revision': 1, 'action': 'hold'}, running=True)
        self.store.decide({'id': identifier, 'revision': 2, 'action': 'edit', 'messages': ['当时实际改稿']}, running=True)
        self.store.finish(identifier, 'sent')
        card = self.store.snapshot()['items'][0]
        self.store.feedback(self.body(card))
        self.assertEqual(self.store.snapshot()['feedback'][0]['source_messages'], ['当时实际改稿'])
        self.assertEqual(self.store.snapshot()['items'][0]['candidates'][0]['messages'], ['模型原候选'])

    def test_invalid_control_types_and_stale_source_do_not_write(self):
        _, card = self.source()
        for extra in [{'enabled': 'false'}, {'enabled': 0}, {'feedback_revision': True},
                      {'feedback_revision': -1}, {'revision': card['revision'] - 1}, {'approved': False}]:
            with self.assertRaises(LocalError):
                self.store.feedback(self.body(card, **extra))
        self.assertEqual(self.store.snapshot()['feedback'], [])

    def test_existing_database_migrates_once_without_losing_legacy_references(self):
        identifier, card = self.source()
        with self.store.db() as db:
            db.execute('DROP TABLE feedback')
            db.execute('''CREATE TABLE feedback (id TEXT PRIMARY KEY, peer TEXT NOT NULL, tag TEXT NOT NULL,
                rewrite TEXT NOT NULL, scope TEXT NOT NULL, approved INTEGER NOT NULL, created REAL NOT NULL, revision INTEGER NOT NULL)''')
            db.execute('INSERT INTO feedback VALUES(?,?,?,?,?,?,?,?)',
                       (identifier, card['peer'], 'good', json.dumps(['旧版认可表达']), 'peer', 1, 900, 4))
        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            stores = list(pool.map(lambda _: CardStore(self.root, clock=lambda: self.now), range(4)))
        reopened = stores[0]
        saved = reopened.snapshot()['feedback'][0]
        self.assertTrue(saved['enabled'])
        self.assertEqual(saved['revision'], 4)
        self.assertEqual(reopened.examples(card['peer']), [['旧版认可表达']])
        reopened.feedback(self.body(card, enabled=False, feedback_revision=4))
        self.assertEqual(reopened.examples(card['peer']), [])


if __name__ == '__main__':
    unittest.main()
