"""Retry only post-nonce read preparation; successful bind emits redacted proof."""
import contextlib
import io
import json
from pathlib import Path
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

SOURCE=Path(__file__).resolve().parents[1]/'Runtime/src'
sys.path.insert(0,str(SOURCE))
from zhiliao_local_worker import review_poller,reporting_account_factory


class StartupReadRecoveryTests(unittest.TestCase):
    def make_poller(self, errors):
        class Base:
            def __init__(self): self.calls=0; self.recoveries=0
            def prepare(self):
                self.calls+=1
                if self.calls<=len(errors): raise errors[self.calls-1]
                return {'eligible_private':2}
            def recover_read_contention(self): self.recoveries+=1
        return review_poller(Base,None,'synthetic-owner')()
    def test_post_nonce_busy_retries_only_preparation(self):
        class Busy(Exception): code='snapshot_busy'
        poller=self.make_poller([Busy(),Busy()])
        stdout=io.StringIO()
        with patch('zhiliao_local_worker.time.sleep'),contextlib.redirect_stdout(stdout):
            result=poller.prepare()
        self.assertEqual(result,{'eligible_private':2})
        self.assertEqual(poller.calls,3); self.assertEqual(poller.recoveries,2)
        events=[json.loads(x.removeprefix('DESKTOP_EVENT ')) for x in stdout.getvalue().splitlines()]
        self.assertTrue(all(x=={'event':'reader_wait','code':'snapshot_busy'} for x in events))
    def test_identity_failure_is_not_retried(self):
        class Changed(Exception): code='native_runtime_login_changed'
        poller=self.make_poller([Changed()])
        with self.assertRaises(Changed): poller.prepare()
        self.assertEqual(poller.calls,1); self.assertEqual(poller.recoveries,0)
    def test_stop_interrupt_is_not_swallowed(self):
        poller=self.make_poller([KeyboardInterrupt()])
        with self.assertRaises(KeyboardInterrupt): poller.prepare()
        self.assertEqual(poller.calls,1); self.assertEqual(poller.recoveries,0)
    def test_exhausted_busy_remains_failure(self):
        class Busy(Exception): code='snapshot_busy'
        poller=self.make_poller([Busy()]*3)
        with patch('zhiliao_local_worker.time.sleep'),contextlib.redirect_stdout(io.StringIO()),self.assertRaises(Busy):
            poller.prepare()
        self.assertEqual(poller.calls,3)
    def test_successful_same_account_original_bind_emits_only_boolean_proof(self):
        events=[]; calls=[]
        def factory(*_):
            def original_bind(*args,**kwargs): calls.append((args,kwargs)); return 'synthetic-owner'
            return SimpleNamespace(bind=original_bind)
        wrapped=reporting_account_factory(factory,lambda event,**kw:events.append((event,kw)))
        guard=wrapped(None,None,SimpleNamespace(account_id='synthetic-owner'))
        self.assertEqual(guard.bind('sender',automatic=True),'synthetic-owner')
        self.assertEqual(len(calls),1)
        self.assertEqual(events,[('filehelper_receipt_verified',{'verified':True})])
    def test_failed_original_bind_emits_no_receipt(self):
        events=[]
        def factory(*_):
            def original_bind(*args,**kwargs): raise RuntimeError('synthetic failure')
            return SimpleNamespace(bind=original_bind)
        guard=reporting_account_factory(factory,lambda *a,**k:events.append((a,k)))(
            None,None,SimpleNamespace(account_id='synthetic-owner'))
        with self.assertRaises(RuntimeError): guard.bind()
        self.assertEqual(events,[])
    def test_receipt_event_does_not_mark_whole_preflight_complete(self):
        import threading
        from zhiliao_local import LocalService
        service=object.__new__(LocalService)
        service.lock=threading.RLock(); service.state='starting'; service.progress=[]
        service.filehelper_receipt=None
        service._worker_line('DESKTOP_EVENT {"event":"filehelper_receipt_verified","verified":true}')
        self.assertEqual(service.state,'starting')
        self.assertEqual(service.code,'filehelper_receipt_verified')
        self.assertEqual(set(service.filehelper_receipt),{'verified','at'})
        self.assertTrue(service.filehelper_receipt['verified'])
        service._worker_line('DESKTOP_EVENT {"event":"native_startup_verified"}')
        self.assertEqual(service.code,'startup_verified')

    def test_successful_process_exit_without_receipt_is_unconfirmed(self):
        import threading
        from zhiliao_local import LocalService
        service=object.__new__(LocalService)
        service.lock=threading.RLock()
        service.state='starting'
        service.progress=[]
        service.filehelper_receipt=None
        service._closing=False
        service.store=SimpleNamespace(reset_uncommitted=lambda:None)
        line=b'DESKTOP_EVENT {"event":"native_startup_verified"}\n'
        child=SimpleNamespace(stdout=[line],wait=lambda:0,returncode=0)
        service.child=child
        service._watch(child,True)
        self.assertEqual(service.state,'stopped')
        self.assertIsNone(service.filehelper_receipt)
        self.assertEqual(service.code,'filehelper_receipt_unconfirmed')


if __name__=='__main__': unittest.main()
