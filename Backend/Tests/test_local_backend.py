import concurrent.futures
import fcntl
import importlib
import json
from pathlib import Path
from types import SimpleNamespace
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

SOURCE=Path(__file__).resolve().parents[1]/'Runtime/src'
sys.path.insert(0,str(SOURCE)); sys.path.insert(0,str(SOURCE/'vendor/wechat-auto-reply'))
from zhiliao_local_paths import data_dir,import_profile,peer_id,R8RuntimeLease
from zhiliao_local_store import CardStore,LocalError
from zhiliao_local_worker import review_poller


class BackendTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name).resolve()
        self.now=[1000.0]
        self.store=CardStore(self.root/'private',clock=lambda:self.now[0])
    def tearDown(self): self.temp.cleanup()
    def add(self,peer='alice',identifier='source-1',text='收到新消息'):
        message=SimpleNamespace(talker=peer,message_id=identifier,chat_name=peer,text=text)
        identifier=self.store.add('owner',message,['第一条','第二条'])
        return identifier,message
    def card(self,identifier): return next(x for x in self.store.snapshot()['items'] if x['id']==identifier)
    def decide(self,identifier,action,**extra):
        card=self.card(identifier)
        return self.store.decide({'id':identifier,'revision':card['revision'],'action':action,**extra},running=True)
    def test_timeout_commits_once_and_rejects_late_hold(self):
        identifier,_=self.add(); self.now[0]+=3
        with self.assertRaises(LocalError): self.decide(identifier,'hold')
        self.assertEqual(len(self.store.take_actions()),1)
        self.assertEqual(self.store.take_actions(),[])
        self.assertEqual(self.card(identifier)['state'],'submitting')
    def test_timeout_vs_choose_race_has_one_commit(self):
        identifier,_=self.add()
        def choose():
            try: self.decide(identifier,'choose',candidate_id='generated')
            except LocalError: pass
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            list(pool.map(lambda f:f(),[choose,lambda:self.store.take_actions()]))
        actions=self.store.take_actions()
        self.assertLessEqual(len(actions),1)
        self.assertEqual(self.card(identifier)['state'],'submitting')
    def test_hold_keeps_one_peer_other_peer_expires(self):
        first,_=self.add(); second,_=self.add('bob','source-2')
        self.decide(first,'hold'); self.now[0]+=30
        actions=self.store.take_actions()
        self.assertEqual([x['id'] for x in actions],[second])
        self.assertEqual(self.card(first)['state'],'editing')
    def test_edit_preserves_two_parts_and_original_source(self):
        identifier,_=self.add(); self.decide(identifier,'hold')
        self.decide(identifier,'edit',messages=['改过第一条','改过第二条'])
        action=self.store.take_actions()[0]
        self.assertEqual(json.loads(action['chosen']),['改过第一条','改过第二条'])
        self.assertEqual(action['source'],'source-1')
        self.assertEqual(self.card(identifier)['peer'],peer_id('owner','alice'))
    def test_cancel_cannot_be_chosen_or_timeout_sent(self):
        identifier,_=self.add(); self.decide(identifier,'cancel'); self.now[0]+=10
        with self.assertRaises(LocalError): self.decide(identifier,'choose',candidate_id='generated')
        self.assertEqual(self.store.take_actions()[0]['state'],'cancelled')
        self.store.finish(identifier,'sent')
        self.assertEqual(self.card(identifier)['state'],'cancelled')
    def test_stopped_never_accepts_edits(self):
        identifier,_=self.add()
        with self.assertRaises(LocalError): self.store.decide({'id':identifier,'revision':1,'action':'hold'},running=False)
        self.assertEqual(self.card(identifier)['state'],'ready')
    def test_invalid_edit_does_not_release_hold(self):
        identifier,_=self.add(); self.decide(identifier,'hold')
        for parts in [[],[''],['a']*4,[None],['a\x00b']]:
            with self.assertRaises(LocalError): self.decide(identifier,'edit',messages=parts)
        self.assertEqual(self.card(identifier)['state'],'editing')
    def test_restart_cancels_unattempted_but_retains_attempted_receipt_work(self):
        held,_=self.add(); attempted,_=self.add('bob','source-2')
        self.decide(held,'hold'); self.decide(attempted,'choose',candidate_id='generated')
        self.store.take_actions(); self.store.reset_uncommitted()
        restarted=CardStore(self.store.root,clock=lambda:self.now[0])
        self.assertEqual(self.card(held)['state'],'cancelled')
        self.assertEqual(self.card(attempted)['state'],'submitting')
        self.assertEqual(restarted.take_actions(),[])
    def test_feedback_requires_explicit_approval_and_matching_revision(self):
        identifier,_=self.add(); self.decide(identifier,'choose',candidate_id='generated')
        self.store.take_actions(); self.store.finish(identifier,'sent')
        body={'id':identifier,'revision':self.card(identifier)['revision'],'tag':'not_me','rewrite':['我的说法'],
              'scope':'peer','approved':False}
        with self.assertRaises(LocalError): self.store.feedback(body)
        body['approved']=True; self.store.feedback(body)
        self.assertEqual(self.store.examples(peer_id('owner','alice')),[['我的说法']])
        self.assertEqual(self.store.examples(peer_id('owner','bob')),[])
        self.store.remove_feedback(identifier)
        self.assertEqual(self.store.examples(peer_id('owner','alice')),[])
    def test_tag_only_never_becomes_style_example(self):
        identifier,_=self.add(); self.store.finish(identifier,'error')
        self.store.feedback({'id':identifier,'revision':self.card(identifier)['revision'],'tag':'too_long',
                             'rewrite':[],'scope':'general','approved':True})
        self.assertEqual(self.store.examples('any-peer'),[])
        self.assertEqual(len(self.store.snapshot()['feedback']),1)
    def test_import_allowlist_never_copies_old_delivery_or_secret_files(self):
        home=self.root/'home'; old=home/'Library/Application Support/Zhiliao-R8-Native'
        old.mkdir(parents=True); (old/'selected-contacts').mkdir()
        selected='a'*64+'.json'
        for filename in ['native-profile.json','native-attestation.json','account.json','reply-system-prompt.json',
                         'state.json','pending-replies.jsonl','delivery-receipts.sqlite3','api.key']:
            (old/filename).write_text('{}')
        (old/'selected-contacts'/selected).write_text('{}')
        report=import_profile(home,allow_legacy=True)
        target=data_dir(home)
        self.assertEqual(report['queued_messages_imported'],0)
        self.assertTrue((target/'selected-contacts'/selected).exists())
        for filename in ['state.json','pending-replies.jsonl','delivery-receipts.sqlite3','api.key']:
            self.assertFalse((target/filename).exists())
        (target/'account.json').write_text('{"wxid":"new"}')
        import_profile(home,allow_legacy=True)
        self.assertEqual((target/'account.json').read_text(),'{"wxid":"new"}')
    def test_original_runtime_lease_blocks_second_sender_and_never_changes_file(self):
        home=self.root/'home'; path=home/'Library/Application Support/Zhiliao-R8-Native/runtime.lock'
        path.parent.mkdir(parents=True); path.write_text('protected-old-pid')
        with path.open('rb') as original:
            fcntl.flock(original,fcntl.LOCK_EX|fcntl.LOCK_NB)
            with self.assertRaises(RuntimeError):
                with R8RuntimeLease(home): pass
        self.assertEqual(path.read_text(),'protected-old-pid')
        with R8RuntimeLease(home): self.assertEqual(path.read_text(),'protected-old-pid')
    def test_opaque_peer_matches_existing_contact_panel_digest(self):
        from desktop_contacts import _digest
        self.assertEqual(peer_id('owner','alice'),_digest(['owner','alice']))


class FakeBase:
    def __init__(self):
        self.calls=[]; self.finished=[]; self.receipt=None; self.meta={}; self.retries=set()
        self._contacts={'alice':{},'bob':{}}
        self._engine=SimpleNamespace(_skip=lambda:{'should_reply':False},forget=lambda key:None)
        self._state=SimpleNamespace(has_retry=lambda *key: key in self.retries)
        self._state.generation_state={}
        self._state.retry_state={}
        self._state.clear_retry=lambda *key:self.retries.discard(key)
        self._closed=False
    def _process_decision(self,message,decision,stats):
        self.calls.append((message.talker,message.message_id,decision))
        if decision.get('should_reply'): self.retries.add((message.talker,message.message_id))
    def _next_generation_message(self,talker,items): return 'eligible'
    def _entry(self,*key): return self.receipt
    def _task_meta(self,*key): return self.meta
    def _finish_part(self,key): self.finished.append(key)
    def _release_unsent(self,key,*,restore): return True
    def close(self): self._closed=True


class GateTests(unittest.TestCase):
    setUp=BackendTests.setUp
    tearDown=BackendTests.tearDown
    add=BackendTests.add
    card=BackendTests.card
    decide=BackendTests.decide
    def gate(self): return review_poller(FakeBase,self.store,'owner')()
    def test_generated_decision_never_calls_sender_before_review(self):
        gate=self.gate(); _,message=self.add()
        gate._process_decision(message,{'should_reply':True,'messages':['你好']},None)
        self.assertEqual(gate.calls,[])
        self.assertIsNone(gate._next_generation_message('alice',{}))
        self.assertEqual(gate._next_generation_message('bob',{}),'eligible')
    def test_approved_edit_resumes_original_delivery_path_once(self):
        gate=self.gate(); _,message=self.add()
        gate._process_decision(message,{'should_reply':True,'messages':['旧话']},None)
        card=self.store.snapshot()['items'][0]
        self.decide(card['id'],'hold'); self.decide(card['id'],'edit',messages=['新第一条','新第二条'])
        gate._drain_review(None); gate._drain_review(None)
        self.assertEqual(len(gate.calls),1)
        self.assertEqual(gate.calls[0][:2],('alice','source-1'))
        self.assertEqual(gate.calls[0][2]['messages'],['新第一条','新第二条'])
        self.assertEqual(self.card(card['id'])['state'],'submitting')
    def test_receipt_confirmation_required_for_all_parts(self):
        gate=self.gate(); identifier,message=self.add()
        gate._process_decision(message,{'should_reply':True,'messages':['第一','第二']},None)
        self.decide(identifier,'choose',candidate_id='generated'); gate._drain_review(None)
        key=('alice','source-1')
        gate.receipt={'status':'unknown'}; gate.meta={'reply_parts':['第一','第二'],'part_index':1}
        gate._finish_part(key); self.assertEqual(self.card(identifier)['state'],'submitting')
        gate.receipt={'status':'confirmed'}; gate.meta['part_index']=0
        gate._finish_part(key); self.assertEqual(self.card(identifier)['state'],'submitting')
        gate.meta['part_index']=1
        gate._finish_part(key); self.assertEqual(self.card(identifier)['state'],'sent')
    def test_cancel_uses_original_skip_and_never_delivery(self):
        gate=self.gate(); identifier,message=self.add()
        gate._process_decision(message,{'should_reply':True,'messages':['第一']},None)
        self.decide(identifier,'cancel'); gate._drain_review(None)
        self.assertFalse(gate.calls[0][2]['should_reply'])
        self.assertEqual(self.card(identifier)['state'],'cancelled')
    def test_stop_discards_held_and_generation_plans_without_calling_sender(self):
        gate=self.gate(); identifier,message=self.add()
        gate._state.generation_state={'alice':{'source-1':{}}}
        gate._process_decision(message,{'should_reply':True,'messages':['第一']},None)
        gate.close()
        self.assertTrue(gate._closed)
        self.assertEqual(gate._state.generation_state,{})
        self.assertEqual(self.card(identifier)['state'],'cancelled')
        self.assertTrue(all(not decision['should_reply'] for _,_,decision in gate.calls))
    def test_stop_retains_attempted_receipt_without_resending(self):
        gate=self.gate(); identifier,message=self.add()
        gate._process_decision(message,{'should_reply':True,'messages':['第一']},None)
        self.decide(identifier,'choose',candidate_id='generated'); gate._drain_review(None)
        gate.receipt={'status':'unknown'}
        meta={}; gate._state.retry_state={'alice':{'source-1':meta}}
        gate.close()
        self.assertTrue(meta['suppress_remaining'])
        self.assertEqual(self.card(identifier)['state'],'submitting')
        self.assertEqual(len(gate.calls),1)


class ReadRecoveryTests(unittest.TestCase):
    def service(self):
        from zhiliao_local import LocalService
        value=object.__new__(LocalService)
        value.lock=threading.RLock(); value.native_read_lock=threading.Lock()
        return value
    def test_contact_and_permission_reads_never_overlap(self):
        service=self.service(); active=[0]; peak=[0]
        def operation():
            active[0]+=1; peak[0]=max(peak[0],active[0])
            time.sleep(.02); active[0]-=1
            return 'done'
        service._contacts_once=lambda **_:operation()
        service._permissions_once=operation
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            first=pool.submit(service.contacts); second=pool.submit(service.permissions)
            self.assertEqual(first.result(),'done'); self.assertEqual(second.result(),'done')
        self.assertEqual(peak[0],1)
    def test_changed_native_file_uses_fresh_bounded_attempts(self):
        service=self.service(); calls=[]
        class ReadError(Exception): code='native_runtime_file_changed'
        def operation():
            calls.append(True)
            if len(calls)<3: raise ReadError('private path must not be surfaced')
            return {'items':[{'id':'opaque','name':'合成好友','selected':True}],'revision':'new'}
        service._contacts_once=lambda **_:operation()
        with patch('zhiliao_local.time.sleep'):
            value=service.contacts()
        self.assertEqual(value['revision'],'new'); self.assertEqual(len(calls),3)
    def test_identity_change_never_retries_or_returns_cached_scope(self):
        service=self.service(); calls=[]
        class IdentityError(Exception): code='native_runtime_login_changed'
        def operation(**_): calls.append(True); raise IdentityError('private value')
        service._contacts_once=operation
        with self.assertRaises(IdentityError): service.contacts()
        self.assertEqual(len(calls),1)
    def test_exhausted_transient_failure_is_bounded_and_status_lock_free(self):
        service=self.service(); calls=[]
        class ReadError(Exception): code='snapshot_busy'
        def operation(**_):
            self.assertTrue(service.lock.acquire(blocking=False)); service.lock.release()
            calls.append(True); raise ReadError()
        service._contacts_once=operation
        with patch('zhiliao_local.time.sleep'),self.assertRaises(ReadError): service.contacts()
        self.assertEqual(len(calls),3)

if __name__=='__main__': unittest.main()
