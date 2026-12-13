#!/usr/bin/env python3
"""Persistent private stdio RPC. No listener, unrestricted send API, or chat logs."""
from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor
import contextlib
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import threading
import time

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(ROOT/'vendor/wechat-auto-reply'))
from zhiliao_local_paths import bound_account, data_dir, import_profile, read_private
from zhiliao_local_store import CardStore, LocalError
from model_credentials import model_environment_key, model_keychain_account, model_keychain_service

SAFE_MESSAGES={
    'starting':'正在核对本机账号并发送文件助手校验码。',
    'running':'真实微信自动回复中，仅处理勾选的个人私聊。',
    'stopping':'正在结束本机自动回复。',
    'stopped':'本机自动回复已停止。',
    'startup_verified':'文件助手校验通过，未开启联系人自动回复。',
    'filehelper_receipt_unconfirmed':'检测已结束，尚未核对到同一账号的文件传输助手回执。',
    'existing_bot_running':'原版自动回复仍在运行，请先在原版暂停后重试。',
    'startup_accessibility_denied':'请为本版智了开启辅助功能后再检测。',
    'native_profile_missing':'找不到已有微信账号配置，请先核对原版账号。',
    'local_operation_failed':'本机操作未完成，请保留诊断编号。',
    'contact_revision_conflict':'联系人名单已变化，请刷新后重新勾选。',
    'prompt_revision_conflict':'提示词已变化，请保留草稿，重新载入后保存。',
    'local_backend_busy':'本机正在执行另一项操作，请稍后重试。',
}


def model_configured():
    """Check only keychain item existence; never return credential bytes."""
    if model_environment_key():
        return True
    try:
        result=subprocess.run(['/usr/bin/security','find-generic-password','-s',
                               model_keychain_service(),'-a',model_keychain_account()],
                              stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=3)
        return result.returncode==0
    except (OSError,subprocess.SubprocessError):
        return False


class LocalService:
    def __init__(self, *, initialize=True):
        if initialize: import_profile()
        self.store=CardStore()
        self.lock=threading.RLock()
        self.native_read_lock=threading.Lock()
        self.child=None
        self.state='stopped'; self.code=None; self.message=SAFE_MESSAGES['stopped']
        self.progress=[]; self._scan={}; self._selftest=False
        self.filehelper_receipt=None
        self._closing=False; self._contacts_cache=None; self._contacts_at=0
        self._configured=model_configured()
    def status(self):
        from selected_contacts import ContactSelection
        account=bound_account()
        selected=0
        if account:
            try: selected=len(ContactSelection(data_dir(),account).selected())
            except Exception: pass
        with self.lock:
            return {'version':'15.0','mode':'local_wechat','state':self.state,
                    'bound':account is not None,'selected':selected,'counts':self.store.counts(),
                    'code':self.code,'model_configured':self._configured,'message':self.message,
                    'progress':list(self.progress[-12:]),'scan':dict(self._scan),
                    'filehelper_receipt':self.filehelper_receipt}
    def _note(self,code,message=None):
        self.code=code
        self.message=message or SAFE_MESSAGES.get(code,SAFE_MESSAGES['local_operation_failed'])
        row={'code':code,'message':self.message,'time':time.time()}
        if not self.progress or self.progress[-1]['code']!=code:
            self.progress.append(row)
            self.progress=self.progress[-30:]
    def _worker_line(self,line):
        # Legacy stdout is captured, not echoed. Only whitelisted events/codes reach the UI.
        with self.lock:
            if line.startswith('DESKTOP_EVENT '):
                try: event=json.loads(line[len('DESKTOP_EVENT '):])
                except ValueError: return
                name=event.get('event')
                if name=='running': self.state='running'; self._note('running')
                elif name=='native_startup_verified':
                    self._note('startup_verified' if self.filehelper_receipt else 'filehelper_receipt_unconfirmed')
                elif name=='filehelper_receipt_verified' and event.get('verified') is True:
                    self.filehelper_receipt={'verified':True,'at':time.time()}
                    self._note('filehelper_receipt_verified','文件助手校验码已发出，并从当前账号的微信记录核对成功。')
                elif name=='scan':
                    self._scan={k:v for k,v in event.items() if k in
                        {'scanned','coverage','incoming','sent','pending','deferred','retry','unknown','failed'}
                        and type(v) is int and 0<=v<=1_000_000}
                elif name=='reader_wait':
                    code=event.get('code','')
                    if isinstance(code,str) and re.fullmatch('[a-z][a-z0-9_]{0,63}',code):
                        self._note(code,'微信数据库正在更新，稍后自动继续。')
                elif name=='cleared': self._note('queue_cleared','已清理未发送任务和定位缓存。')
                return
            if line.startswith('诊断编号：'):
                code=line[len('诊断编号：'):].strip()
                if re.fullmatch('[a-z][a-z0-9_]{0,63}',code): self._note(code)
                return
            for prefix,code,message in [
                ('检查独立实验版发送组件','checking_permissions','正在检查微信控制权限。'),
                ('独立读取已就绪','checking_account','独立数据库已连接，正在核对账号。'),
                ('正在准备独立聊天窗口','preparing_sender','正在准备已有微信发送组件。'),
                ('启动时自动从微信左栏','checking_filehelper','正在自动定位文件传输助手并核对回执。'),
                ('正在核对联系人范围','checking_contacts','正在核对勾选联系人。'),
                ('已加载勾选名单','contacts_loaded','勾选联系人已载入。'),
            ]:
                if line.startswith(prefix): self._note(code,message); return
    def _watch(self,child,selftest):
        try:
            for raw in child.stdout:
                if len(raw)<=32768:
                    self._worker_line(raw.decode('utf-8','replace').strip())
            child.wait()
        finally:
            with self.lock:
                if self.child is child:
                    requested=self.state=='stopping' or self._closing
                    self.child=None; self.state='stopped'
                    if requested: self._note('stopped')
                    elif selftest and child.returncode==0:
                        self._note('startup_verified' if self.filehelper_receipt else 'filehelper_receipt_unconfirmed')
                    elif child.returncode!=0 and self.code in {None,'starting','checking_permissions','checking_account',
                            'checking_filehelper','checking_contacts','contacts_loaded','preparing_sender'}:
                        self._note('local_start_failed','启动未完成，请查看本机权限和账号后重试。')
                    elif child.returncode==0 and not selftest: self._note('stopped')
            self.store.reset_uncommitted()
    def start(self,*,selftest=False):
        with self.lock:
            if self.child is not None:
                if selftest: raise LocalError('local_backend_busy')
                return self.status()
            if self._closing: raise LocalError('local_backend_closed')
            if not bound_account(): raise LocalError('native_profile_missing',SAFE_MESSAGES['native_profile_missing'])
            if not selftest and self.status()['selected']==0: raise LocalError('contacts_required','请先勾选联系人。')
            self._configured=model_configured()
            if not self._configured: raise LocalError('model_key_missing','本机没有可用的 DeepSeek 配置。')
            self.store.reset_uncommitted()
            self.state='starting'; self.progress=[]; self._note('starting'); self._selftest=selftest
            self.filehelper_receipt=None
            args=[sys.executable,'-I','-u','-B',str(ROOT/'zhiliao_local.py'),'--bot-worker']
            if selftest: args.append('--selftest')
            env=dict(os.environ); env.pop('WECHAT_DRAFT_CONFIGURE',None)
            env['PATH']='/usr/bin:/bin:/usr/sbin:/sbin'
            try:
                child=subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                                       stderr=subprocess.DEVNULL,env=env,start_new_session=False)
            except OSError:
                self.state='stopped'; self._note('local_start_failed')
                raise LocalError('local_start_failed') from None
            self.child=child
            threading.Thread(target=self._watch,args=(child,selftest),daemon=True).start()
            return self.status()
    def stop(self):
        with self.lock:
            child=self.child
            if child is None:
                self.state='stopped'; self.store.reset_uncommitted(); return self.status()
            self.state='stopping'; self._note('stopping')
            if child.poll() is None: child.send_signal(signal.SIGINT)
            self.store.reset_uncommitted()
            return self.status()
    def clear(self):
        with self.lock:
            child=self.child
            self.store.clear()
            if child is not None and child.poll() is None:
                if self.state!='running': raise LocalError('local_backend_busy')
                child.send_signal(signal.SIGQUIT)
            return self.status()
    def _native_read(self,operation):
        # RPC status stays responsive while independent native sessions acquire DB/WAL copies.
        transient={'snapshot_busy','snapshot_deadline_exceeded','native_runtime_deadline_exceeded',
                   'cipher_query_deadline_exceeded','cipher_query_busy','native_runtime_file_changed'}
        with self.native_read_lock:
            for attempt in range(3):
                try: return operation()
                except Exception as error:
                    if getattr(error,'code',None) not in transient or attempt==2: raise
                    time.sleep((.10,.25)[attempt])
    def contacts(self,*,force=False):
        return self._native_read(lambda:self._contacts_once(force=force))
    def _contacts_once(self,*,force=False):
        from desktop_contacts import _connect,_snapshot
        with self.lock:
            if not force and self._contacts_cache and time.monotonic()-self._contacts_at<5:
                return self._contacts_cache
        runtime=None
        try:
            selection,items,proof,verify,runtime=_connect()
            snapshot,_,_=_snapshot(selection,items,proof)
            result=self._public_contacts(snapshot)
        finally:
            if runtime is not None: runtime.close()
        with self.lock:
            self._contacts_cache=result; self._contacts_at=time.monotonic()
        return result
    @staticmethod
    def _public_contacts(snapshot):
        selected=set(snapshot['selected'])
        return {'items':[{'id':r['id'],'name':r['name'],'selected':r['id'] in selected,
                          'unavailable':bool(r['status'])} for r in snapshot['contacts']],
                'revision':snapshot['revision']}
    def save_contacts(self,body):
        return self._native_read(lambda:self._save_contacts_once(body))
    def _save_contacts_once(self,body):
        from desktop_contacts import _connect,_snapshot,_apply_changes,PanelError
        if (not isinstance(body,dict) or not isinstance(body.get('selected'),list)
                or len(body['selected'])>2000 or any(not isinstance(x,str) for x in body['selected'])
                or len(set(body['selected']))!=len(body['selected'])):
            raise LocalError('invalid_contacts')
        runtime=None
        try:
            selection,items,proof,verify,runtime=_connect()
            snapshot,mapping,chosen=_snapshot(selection,items,proof)
            if body.get('revision')!=snapshot['revision']: raise LocalError('contact_revision_conflict')
            requested=set(body['selected'])
            if not requested<=set(mapping): raise LocalError('contact_revision_conflict')
            existing=set(snapshot['selected'])
            changes={identifier:identifier in requested for identifier in existing|requested}
            saved=_apply_changes(selection,items,proof,verify,{'revision':body['revision'],'changes':changes})
            result=self._public_contacts(saved)
        except PanelError:
            raise LocalError('contact_revision_conflict') from None
        finally:
            if runtime is not None: runtime.close()
        with self.lock:
            self._contacts_cache=result; self._contacts_at=time.monotonic()
        return result
    def prompt(self):
        from desktop_settings import prompt_settings
        value=prompt_settings(data_dir())
        return {'prompt':value['prompt'],'revision':value['revision']}
    def save_prompt(self,body):
        from custom_prompt_store import CustomPromptStore,PromptStoreError
        from v31_prompt import V31Prompt
        if not isinstance(body,dict) or set(body)!={'prompt','revision'}: raise LocalError('invalid_prompt')
        default=V31Prompt(ROOT,use_owner_examples=True)
        try: value=CustomPromptStore(data_dir()).save(body['prompt'],body['revision'],default_prompt=default.system_prompt)
        except PromptStoreError: raise LocalError('prompt_revision_conflict') from None
        return {'prompt':value.prompt,'revision':value.revision}
    def permissions(self):
        return self._native_read(self._permissions_once)
    def _permissions_once(self):
        from native_bridge import open_native_runtime,native_client,require_startup_prerequisites
        from navigation_ocr import desktop_detached_control,detached_accessibility
        runtime=None
        try:
            runtime=open_native_runtime()
            native_client(runtime).health()
            require_startup_prerequisites(runtime)
            trusted=detached_accessibility(desktop_detached_control(ROOT,data_dir()))
            return {'trusted':trusted,'code':None if trusted else 'startup_accessibility_denied',
                    'message':'微信控制权限已就绪。' if trusted else SAFE_MESSAGES['startup_accessibility_denied']}
        finally:
            if runtime is not None: runtime.close()
    def request(self,action,body=None):
        body={} if body is None else body
        if action=='status': return self.status()
        if action=='contacts': return self.contacts()
        if action=='contacts.save': return self.save_contacts(body)
        if action=='prompt': return self.prompt()
        if action=='prompt.save': return self.save_prompt(body)
        if action=='permissions': return self.permissions()
        if action=='bot.start': return self.start()
        if action=='bot.stop': return self.stop()
        if action=='selftest': return self.start(selftest=True)
        if action=='clear': return self.clear()
        running=self.status()['state']=='running'
        if action=='cicada': return self.store.snapshot(running)
        if action=='cicada.decide': self.store.decide(body,running=running)
        elif action=='cicada.feedback': self.store.feedback(body)
        elif action=='cicada.feedback.remove': self.store.remove_feedback(body.get('id'))
        else: raise LocalError('unknown_action')
        return self.store.snapshot(running)
    def close(self):
        with self.lock:
            self._closing=True; child=self.child
        if child is not None:
            self.stop()
            try: child.wait(timeout=8)
            except subprocess.TimeoutExpired:
                child.terminate()
                try: child.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    child.kill(); child.wait(timeout=3)


def safe_error(error):
    if isinstance(error,LocalError): return {'code':error.code,'message':SAFE_MESSAGES.get(error.code,error.message)}
    code=getattr(error,'code','local_operation_failed')
    if not isinstance(code,str) or not re.fullmatch('[a-z][a-z0-9_]{0,63}',code): code='local_operation_failed'
    return {'code':code,'message':SAFE_MESSAGES.get(code,SAFE_MESSAGES['local_operation_failed'])}


def main():
    os.umask(0o077)
    if '--bot-worker' in sys.argv:
        from zhiliao_local_worker import run_worker
        return run_worker(selftest='--selftest' in sys.argv)
    service=LocalService()
    output=sys.stdout
    output_lock=threading.Lock()
    # All imported legacy functions see a sink, so JSON frames cannot be polluted by incidental logs.
    sink=open(os.devnull,'w')
    sys.stdout=sink
    pool=ThreadPoolExecutor(max_workers=4,thread_name_prefix='local-rpc')
    def handle(raw):
        identifier=None
        try:
            request=json.loads(raw)
            if (not isinstance(request,dict) or type(request.get('id')) is not int
                    or not isinstance(request.get('action'),str) or len(request['action'])>80
                    or not isinstance(request.get('body',{}),dict)):
                raise LocalError('invalid_request')
            identifier=request['id']
            result=service.request(request['action'],request.get('body'))
            response={'id':identifier,'result':result}
        except Exception as error:
            response={'id':identifier,'error':safe_error(error)}
        try:
            with output_lock:
                output.write(json.dumps(response,ensure_ascii=False,separators=(',',':'))+'\n'); output.flush()
        except (BrokenPipeError,OSError):
            service.close()
    def terminate(*_):
        service.close()
        raise SystemExit(0)
    signal.signal(signal.SIGTERM,terminate)
    signal.signal(signal.SIGINT,terminate)
    try:
        for raw in sys.stdin.buffer:
            if len(raw)>524288:
                handle(b'{}')
            else:
                pool.submit(handle,raw)
    finally:
        service.close()
        pool.shutdown(wait=True,cancel_futures=True)
        sys.stdout=output; sink.close()
    return 0


if __name__=='__main__':
    raise SystemExit(main())
