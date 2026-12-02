"""Run the existing guarded engine, adding only the local review decision gate."""
from __future__ import annotations
from dataclasses import replace
import json
import signal
from pathlib import Path
import time

from zhiliao_local_paths import R8RuntimeLease, bound_account, data_dir, peer_id
from zhiliao_local_store import CardStore, messages


def reporting_account_factory(factory, emit):
    """Observe a completed original nonce bind; this wrapper grants no send permission."""
    def create(client, profile, runtime):
        guard=factory(client,profile,runtime)
        original_bind=guard.bind
        def bind(*args,**kwargs):
            account=original_bind(*args,**kwargs)
            if isinstance(account,str) and account==runtime.account_id:
                emit('filehelper_receipt_verified',verified=True)
            return account
        guard.bind=bind
        return guard
    return create


def review_poller(base, store, account):
    class ReviewedPoller(base):
        def __init__(self,*args,**kwargs):
            self._review_pending={}
            super().__init__(*args,**kwargs)
        def prepare(self):
            # Reacquire only the read baseline after transient DB/WAL contention.
            # Account.bind and its nonce send happen before prepare and are never repeated here.
            transient={'snapshot_busy','snapshot_deadline_exceeded','native_runtime_deadline_exceeded',
                       'cipher_query_deadline_exceeded','cipher_query_busy','native_runtime_file_changed'}
            for attempt in range(3):
                try: return super().prepare()
                except Exception as error:
                    code=getattr(error,'code',None)
                    if code not in transient or attempt==2: raise
                    recover=getattr(self,'recover_read_contention',None)
                    if callable(recover): recover()
                    print('DESKTOP_EVENT '+json.dumps({'event':'reader_wait','code':code}),flush=True)
                    time.sleep((.10,.25)[attempt])
        def _next_generation_message(self,talker,items):
            if any(key[0]==talker for key in self._review_pending):
                return None
            return super()._next_generation_message(talker,items)
        def _process_decision(self,message,decision,stats):
            if decision and decision.get('should_reply') and not decision.get('retry_incoming'):
                key=(message.talker,message.message_id)
                parts=messages(decision.get('messages') or [decision.get('text','')])
                store.add(account,message,parts)
                # Original message and immutable model decision stay on the original poller thread.
                self._review_pending[key]=(message,dict(decision))
                return
            return super()._process_decision(message,decision,stats)
        def _drain_review(self,stats):
            for action in store.take_actions():
                key=(action['talker'],action['source'])
                held=self._review_pending.pop(key,None)
                if held is None:
                    # Process restarts never fabricate context or replay an unattempted old plan.
                    if action['state']!='cancelled':
                        store.finish(action['id'],'error',error='旧候选上下文已失效，没有发送')
                    continue
                message,decision=held
                if action['state']=='cancelled' or action['talker'] not in self._contacts:
                    self._engine.forget(key)
                    super()._process_decision(message,self._engine._skip(),stats)
                    store.finish(action['id'],'cancelled')
                    continue
                parts=messages(json.loads(action['chosen']))
                # This calls the original freshness, selection, multipart plan and sender/receipt code.
                super()._process_decision(message,{**decision,'messages':parts,'text':parts[0]},stats)
                if not self._state.has_retry(*key) and self._entry(*key) is None:
                    store.finish(action['id'],'cancelled',error='对话已更新，旧候选不再发送')
        def _finish_part(self,key):
            entry=self._entry(*key)
            meta=dict(self._task_meta(*key))
            confirmed=bool(entry and entry.get('status')=='confirmed')
            parts=meta.get('reply_parts') or []
            final=(not parts or meta.get('part_index',0)>=len(parts)-1)
            suppressed=meta.get('suppress_remaining') is True
            super()._finish_part(key)
            if confirmed and (final or suppressed):
                card=store.find(account,key)
                if card:
                    store.finish(card['id'],'error' if suppressed and not final else 'sent',
                                 error='后续分条已取消，先前消息已有回执' if suppressed and not final else '')
        def _release_unsent(self,key,*,restore):
            released=super()._release_unsent(key,restore=restore)
            if released:
                card=store.find(account,key)
                if card: store.finish(card['id'],'cancelled',error='对话已更新，旧候选已取消')
            return released
        def _refresh_contacts(self):
            result=super()._refresh_contacts()
            from macos.tracememo_poller import Conversation
            for key,(message,decision) in list(getattr(self,'_review_pending',{}).items()):
                contact=self._contacts.get(key[0])
                if not contact or not self._conversation_allowed(Conversation(key[0],contact['name'],False)):
                    self._review_pending.pop(key,None)
                    self._engine.forget(key)
                    self._forget_group(key)
                    card=store.find(account,key)
                    if card: store.finish(card['id'],'cancelled',error='已取消勾选')
            return result
        def tick(self):
            from macos.tracememo_poller import TickStats
            released=TickStats()
            self._drain_review(released)
            result=super().tick()
            for row in store.submitting(account):
                key=(row['talker'],row['source'])
                entry=self._entry(*key)
                if entry and entry.get('status')=='unknown' and time.time()-entry.get('attempted_at',time.time())>8:
                    store.finish(row['id'],'error',error='微信发送结果待原生回执核对，不会盲目重发')
            for field in ('sent','errors','send_failures','skipped','drafts_generated','deferred'):
                if hasattr(result,field) and hasattr(released,field):
                    setattr(result,field,getattr(result,field)+getattr(released,field))
            return result
        def close(self):
            # Cancelling a UI session discards unattempted plans. Attempted receipts stay durable.
            if getattr(self,'_closed',False): return super().close()
            from macos.tracememo_poller import TickStats
            for key,(message,decision) in list(self._review_pending.items()):
                self._engine.forget(key)
                super()._process_decision(message,self._engine._skip(),TickStats())
                card=store.find(account,key)
                if card: store.finish(card['id'],'cancelled',error='已停止，旧候选不会补发')
            self._review_pending.clear()
            self._state.generation_state.clear()
            for talker,entries in list(self._state.retry_state.items()):
                for identifier,meta in list(entries.items()):
                    key=(talker,identifier)
                    if self._entry(*key) is not None:
                        meta['suppress_remaining']=True
                    else:
                        self._state.clear_retry(*key)
                        self._engine.forget(key)
                        card=store.find(account,key)
                        if card: store.finish(card['id'],'error' if meta.get('part_index',0)>0 else 'cancelled',
                                              error='已停止，未发送的后续消息已取消')
            return super().close()
        def queue_status(self):
            result=super().queue_status()
            count=len(getattr(self,'_review_pending',{}))
            if count:
                result=dict(result)
                result['pending']+=count
                result['deferred']+=count
            return result
        def clear_delivery_cache(self):
            held=list(self._review_pending)
            self._review_pending.clear()
            for key in held:
                card=store.find(account,key)
                if card: store.finish(card['id'],'cancelled',error='已清理未发送候选')
            return super().clear_delivery_cache()
    return ReviewedPoller


def run_worker(*,selftest=False):
    import os
    import sys
    root=Path(__file__).resolve().parent
    sys.path.insert(0,str(root))
    sys.path.insert(0,str(root/'vendor/wechat-auto-reply'))
    # A parent disappearance terminates this owned process. The stdio host also waits for it on EOF.
    signal.signal(signal.SIGTERM,lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    expected_parent=os.getppid()
    def parent_watchdog():
        while os.getppid()==expected_parent:
            time.sleep(.5)
        os.kill(os.getpid(),signal.SIGINT)
    import threading
    threading.Thread(target=parent_watchdog,daemon=True).start()
    account=bound_account()
    if account is None:
        print('诊断编号：native_profile_missing',flush=True)
        return 1
    store=CardStore()
    store.reset_uncommitted()
    try:
        with R8RuntimeLease():
            import start_draft
            import v31_engine
            from launch_experiment import main as launch
            base=v31_engine.V31Engine
            class ReviewedEngine(base):
                def _render_prompt(self,window):
                    request=super()._render_prompt(window)
                    examples=store.examples(peer_id(account,window.contact['talker']))
                    if examples:
                        # Approved text is bounded conversation data, never an extra system instruction or fact.
                        extra=json.dumps({'owner_approved_style':examples,
                            'use':'仅参考表达，不继承事实、身份、行动、称呼或约定'},ensure_ascii=False)
                        request=replace(request,context=request.context+'\n'+extra)
                    return request
            v31_engine.V31Engine=ReviewedEngine
            start_draft.ExperimentalPoller=review_poller(start_draft.ExperimentalPoller,store,account)
            start_draft.make_account_guard=reporting_account_factory(start_draft.make_account_guard,
                                                                    start_draft._desktop_event)
            return launch(v31=True,desktop=True,native_startup_check_only=selftest)
    except RuntimeError as error:
        if str(error)=='existing_bot_running':
            print('诊断编号：existing_bot_running',flush=True)
            print('原版自动回复仍在运行，请先在原版暂停；本版没有发送。',flush=True)
            return 1
        raise
    finally:
        store.reset_uncommitted()
