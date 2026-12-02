"""Actual R4/V31 -> review gate -> original native receipt path, wholly synthetic."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
from threading import get_ident
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

SOURCE=Path(__file__).resolve().parents[1]/'Runtime/src'
sys.path.insert(0,str(SOURCE)); sys.path.insert(0,str(SOURCE/'vendor/wechat-auto-reply'))
from r4_poller import R4Poller
from r4_state import R4State
from receipt_store import SQLiteReceiptLedger
from v31_engine import V31Engine
from zhiliao_local_store import CardStore,LocalError
from zhiliao_local_worker import review_poller
from zhiliao_reader.legacy_compat import NativeCompatibilityClient
from zhiliao_reader.models import Account,Contact
from zhiliao_reader.native_text import NativeRecord


class ActualReviewedPipelineTests(unittest.TestCase):
    def test_two_peers_hold_edit_default_confirm_native_parts_exactly_once(self):
        owner='wxid_synthetic_owner'; wall=[2_000_000_000]; deadline=[1000.0]
        thread=get_ident(); selected={'peer_a','peer_b'}
        contacts=(Contact('peer_a','合成甲',(),'private',False),
                  Contact('peer_b','合成乙',(),'private',True),
                  Contact('peer_unchecked','合成戊',(),'private',False))
        incoming={'peer_a':'今天看到一只橘猫','peer_b':'那朵云像棉花糖','peer_unchecked':'未勾选来信'}
        identifiers={'peer_a':'101','peer_b':'102','peer_unchecked':'103'}
        def native(peer,local_id,server_id,text,*,outgoing=False):
            table='Msg_'+hashlib.md5(peer.encode(),usedforsecurity=False).hexdigest()
            return NativeRecord(f'synthetic:{table}:{local_id}','synthetic',table,local_id,server_id,
                local_id,wall[0]*1000,owner if outgoing else peer,
                'outgoing' if outgoing else 'incoming',1,1,'text','decoded',text)
        records={peer:[native(peer,1,41+i,'旧来信，不应生成回复')]
                 for i,peer in enumerate(incoming)}
        reads=[]
        class Selection:
            def allows(self,peer): return peer in selected
            def allows_message(self,peer,stamp): return self.allows(peer) and stamp>=wall[0]-10
        class Provider:
            def __init__(self): self.snapshot={peer:tuple(rows) for peer,rows in records.items()}
            def health(self): return Account(owner,True,'synthetic_native_profile')
            def list_contacts(self): return contacts
            def recent_talkers(self,limit=100): return tuple(incoming)[:limit]
            def read_native_records(self,talker,start_ms,end_ms,*,max_rows):
                reads.append(talker)
                return tuple(row for row in self.snapshot[talker] if start_ms<=row.timestamp_ms<=end_ms)[:max_rows]
            def close(self): pass
        client=NativeCompatibilityClient(lambda *,timeout:Provider(),expected_account=owner,
                    identity_guard=lambda account:account==owner)
        generated={incoming['peer_a']:['这猫真会挑地方','它后来跟你走了吗？'],
                   incoming['peer_b']:['这形状还挺像的','你拍下来了吗？']}
        class Writer:
            def __init__(self): self.calls=[]
            def _post(self,messages,tokens,**kwargs):
                self.calls.append((messages,tokens,kwargs))
                context=json.loads(messages[1]['content'].split('\n\n')[1])
                return json.dumps({'messages':generated[context['本轮来信']],
                                   'needs_owner':False,'reason':''},ensure_ascii=False)
        def guard(): self.assertEqual(get_ident(),thread)
        with tempfile.TemporaryDirectory() as raw:
            root=Path(raw).resolve()
            with patch('bot_adapter.time.time',lambda:wall[0]):
                writer=Writer(); engine=V31Engine(client,writer,SOURCE,guard)
                state=R4State(root/'state.json'); state.last_polled_at=wall[0]-10
                ledger=SQLiteReceiptLedger(root/'receipts.sqlite3',account_id=owner)
                cards=CardStore(root/'cards',clock=lambda:deadline[0])
                sends=[]; attempts=[]; names={c.name:c.talker for c in contacts}
                test=self
                class Sender:
                    before_send=before_commit=None
                    last_error_code=''
                    def send(self,name,text,**kwargs):
                        guard(); self.before_send(); self.before_commit()
                        peer=names[name]
                        receipt_id=poller._receipt_id(peer,identifiers[peer])
                        test.assertEqual(ledger.get(peer,receipt_id)['status'],'attempted')
                        attempts.append((peer,receipt_id)); sends.append((peer,text))
                        records[peer].append(native(peer,len(records[peer])+1,1000+len(sends),text,outgoing=True))
                poller=review_poller(R4Poller,cards,owner)(client,engine,allowed_names=set(),state=state,
                    drafts=SimpleNamespace(append=lambda *_:None),sender=Sender(),send_all=True,
                    replay_offline=False,fetch_workers=2,generation_workers=2,receipt_store=ledger,
                    account_guard=guard,selected_only=True,selection=Selection())
                def until(predicate,limit=300):
                    for _ in range(limit):
                        stats=poller.tick(); self.assertEqual(stats.errors,0)
                        if predicate(): return
                        time.sleep(.002)
                    self.fail('Actual reviewed R4 pipeline did not reach expected state')
                try:
                    diagnostics=poller.prepare()
                    self.assertEqual(diagnostics['eligible_private'],2)
                    self.assertEqual(sends,[])
                    # New events arrive after the real no-replay baseline has been established.
                    wall[0]+=1
                    for peer,text in incoming.items():
                        records[peer].append(native(peer,2,int(identifiers[peer]),text))
                    until(lambda:len(cards.snapshot()['items'])==2)
                    first={row['contact_name']:row for row in cards.snapshot()['items']}
                    a,b=first['合成甲'],first['合成乙']
                    self.assertEqual(sends,[],'Model completion must not bypass the review gate')
                    self.assertEqual(len(writer.calls),2)
                    cards.decide({'id':a['id'],'revision':a['revision'],'action':'hold'},running=True)
                    deadline[0]+=3
                    until(lambda:next(row for row in cards.snapshot()['items'] if row['id']==b['id'])['state']=='sent')
                    self.assertEqual([text for peer,text in sends if peer=='peer_b'],generated[incoming['peer_b']])
                    self.assertEqual([text for peer,text in sends if peer=='peer_a'],[])
                    held=next(row for row in cards.snapshot()['items'] if row['id']==a['id'])
                    self.assertEqual(held['state'],'editing')
                    edited=['你这包被征用了','后来咋拿回来的']
                    cards.decide({'id':a['id'],'revision':held['revision'],'action':'edit','messages':edited},running=True)
                    until(lambda:all(row['state']=='sent' for row in cards.snapshot()['items']))
                    self.assertEqual([text for peer,text in sends if peer=='peer_a'],edited)
                    self.assertEqual(len(sends),4); self.assertEqual(len(set(attempts)),4)
                    self.assertTrue(all(ledger.get(*key)['status']=='confirmed' for key in attempts))
                    self.assertEqual(len({ledger.get(*key)['echo_id'] for key in attempts}),4)
                    self.assertNotIn('peer_unchecked',reads)
                    self.assertIsNone(ledger.get('peer_unchecked',identifiers['peer_unchecked']))
                    self.assertFalse(state.generation_state); self.assertFalse(state.batch_state)
                    with self.assertRaises(LocalError):
                        cards.decide({'id':a['id'],'revision':a['revision'],'action':'choose','candidate_id':'generated'},running=True)
                    for _ in range(10): poller.tick(); time.sleep(.002)
                    self.assertEqual(len(sends),4); self.assertEqual(len(writer.calls),2)
                    for model_messages,tokens,options in writer.calls:
                        self.assertEqual(tokens,450); self.assertEqual(options,{'temperature':.8})
                        self.assertIn('按意思分成两三条依次发',model_messages[0]['content'])
                finally:
                    poller.close()


if __name__=='__main__': unittest.main()
