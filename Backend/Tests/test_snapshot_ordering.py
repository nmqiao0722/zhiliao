"""Full candidate snapshots stay ordered across peers, processes and clock ties."""
import concurrent.futures
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest

SOURCE = Path(__file__).resolve().parents[1] / 'Runtime/src'
sys.path.insert(0, str(SOURCE))
from zhiliao_local_store import CardStore


class SnapshotOrderingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve() / 'private'
        self.store = CardStore(self.root, clock=lambda: 1000.0)

    def add(self, store, peer, source):
        message = SimpleNamespace(talker=peer, message_id=source, chat_name=peer, text='模拟来信')
        return store.add('synthetic-owner', message, ['模拟回复'])

    def test_constant_clock_uses_persistent_snapshot_order_across_restarts(self):
        before = self.store.snapshot()
        identifier = self.add(self.store, 'alice', '1')
        added = self.store.snapshot()
        reopened = CardStore(self.root, clock=lambda: 999.0).snapshot()
        self.assertLess(before['snapshot_revision'], added['snapshot_revision'])
        self.assertLess(added['snapshot_revision'], reopened['snapshot_revision'])
        self.assertEqual(before['server_time'], added['server_time'])
        self.assertEqual(reopened['items'][0]['id'], identifier)

    def test_independent_store_instances_allocate_distinct_order_tokens(self):
        other = CardStore(self.root, clock=lambda: 1000.0)
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda i: (self.store if i % 2 else other).snapshot(), range(20)))
        revisions = [r['snapshot_revision'] for r in results]
        self.assertEqual(sorted(revisions), list(range(1, 21)))

    def test_same_time_peers_are_chronological_and_removed_feedback_stays_removed(self):
        first = self.add(self.store, 'alice', '1')
        second = self.add(self.store, 'bob', '2')
        snapshot = self.store.snapshot()
        self.assertEqual([r['id'] for r in snapshot['items']], [first, second])
        self.store.finish(first, 'sent')
        card = self.store.snapshot()['items'][0]
        self.store.feedback({'id': first, 'revision': card['revision'], 'tag': 'good',
                             'rewrite': ['我认可的模拟改稿'], 'scope': 'peer', 'approved': True})
        before = self.store.snapshot()
        self.store.remove_feedback(first)
        after = self.store.snapshot()
        self.assertEqual(before['feedback'][0]['id'], first)
        self.assertEqual(after['feedback'], [])
        self.assertGreater(after['snapshot_revision'], before['snapshot_revision'])

    def test_old_held_card_survives_more_than_two_hundred_other_peer_updates(self):
        held = self.add(self.store, 'alice', 'held')
        self.store.decide({'id': held, 'revision': 1, 'action': 'hold'}, running=True)
        for index in range(205):
            identifier = self.add(self.store, 'bob', str(index))
            self.store.finish(identifier, 'sent')
        snapshot = self.store.snapshot()
        self.assertEqual(len(snapshot['items']), 201)
        self.assertEqual(snapshot['items'][0]['id'], held)
        self.assertEqual(snapshot['items'][0]['state'], 'editing')


if __name__ == '__main__':
    unittest.main()
