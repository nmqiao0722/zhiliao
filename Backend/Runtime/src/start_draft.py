#!/usr/bin/env python3
"""Foreground entry for the explicitly bound, dedicated private-chat bot."""
from __future__ import annotations

import getpass
import json
import logging
import signal
import os
import re
import subprocess
import tempfile
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parent
UPSTREAM = ROOT / "vendor" / "wechat-auto-reply"
sys.path.insert(0, str(UPSTREAM))

from core.llm_openai import LLMConfigError, OpenAICompatibleReplyWriter
from macos.tracememo_poller import DraftWriter, PollerLock, PollState, TraceMemoError
from macos.wechat_sender import WeChatSender, SenderError
from draft_data import DraftDataError
from mac_dialogs import Cancelled, LocalSetupError, dialog, secret
from bot_account import AccountError
from bot_adapter import PrivatePoller, load_contact_rows
from r4_engine import R4Engine as BotEngine, ordered_messages
from owner_fact_dialog import ask_owner_fact
from queue_control import CLEAR_REQUEST, ClearRequested
from contact_cards import ContactCardStore
from selected_contacts import ContactSelection, SelectionError
from contact_selector import choose_contacts
from navigation_ocr import prepare_region_ocr, prepare_window_probe, prepare_sender_ocr, prepare_window_capture
from navigation_ocr import desktop_detached_control, detached_accessibility, prepare_detached_control
from window_capture import capture_window
from parallel_delivery import ReceiptLedger
from r4_state import R4State as PipelineState
from r4_poller import R4Poller as ExperimentalPoller
from fast_navigation import SidebarNavigationMixin
from performance_metrics import PerformanceMetrics
from button_delivery import ButtonDeliveryMixin
from r4_windows import R4DetachedMixin as DetachedTextMixin
from conversation_learning import ConversationLearning
from launch_experiment import experiment_data_dir
from native_bridge import (ReaderError, open_native_runtime, native_client,
                           require_startup_prerequisites, make_account_guard)

# Upstream logs contain conversation names and messages; this entry emits counts.
logging.disable(logging.CRITICAL)


class GuardedSender(DetachedTextMixin, ButtonDeliveryMixin, SidebarNavigationMixin, WeChatSender):
    before_send = None
    before_commit = None
    last_error_code = ""

    def __init__(self, *args, native_runtime=None, **kwargs):
        if native_runtime is None:
            raise LocalSetupError("独立实验版发送器只能由已核对的独立读取启动流程创建。")
        require_startup_prerequisites(native_runtime)
        self._native_runtime = native_runtime
        self._native_account_guard = None
        super().__init__(*args, **kwargs)

    def _activate_main_window(self):
        from macos.wechat_sender import _window_bounds
        bounds = _window_bounds()
        self._probe_window(bounds, 'activate')
        return bounds

    def _capture(self, bounds, path):
        if getattr(self, '_window_capture_binary', None) is not None:
            return capture_window(self, bounds, path)
        raise SenderError('现代窗口捕获组件未准备好，没有继续。',
                          code='capture_helper_missing', phase='capture')

    def _sender_status(self, status, code='', phase=''):
        code = code if isinstance(code, str) and re.fullmatch(r'[a-z][a-z0-9_]{0,63}', code) else ''
        phase = phase if isinstance(phase, str) and re.fullmatch(r'[a-z][a-z0-9_]{0,63}', phase) else ''
        if status == 'blocked' and code != getattr(self, '_reported_block_code', None):
            self._reported_block_code = code
            startup = callable(getattr(self, '_startup_filehelper_check', None))
            prefix = '启动校验未完成：' if startup else '发送前未完成：'
            suffix = '。' if startup else '；回复保留重试。'
            print(prefix + (phase or 'send') + '（' + (code or 'sender_failed') + '）' + suffix, flush=True)
        path = getattr(self, '_diagnostic_path', None)
        if path is not None:
            temporary = path.with_suffix('.tmp')
            try:
                fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                os.fchmod(fd, 0o600)
                with os.fdopen(fd, 'w') as stream:
                    json.dump({'version': 1, 'status': status, 'code': code, 'phase': phase,
                               'at': time.time()}, stream)
                os.replace(temporary, path)
            except OSError:
                pass  # Optional diagnosis must not interrupt delivery.

    def send_startup_filehelper(self, text, *, check):
        require_startup_prerequisites(self._native_runtime)
        def verified_check():
            require_startup_prerequisites(self._native_runtime)
            check()
        _desktop_event("wechat_focus_requested")
        return super().send_startup_filehelper(text, check=verified_check)

    def send_current_filehelper(self, text):
        require_startup_prerequisites(self._native_runtime)
        return super().send_current_filehelper(text)

    def _detached_call(self, action, anchor=None, **values):
        if (getattr(self, '_native_selftest_capture_anchor', False) and action == 'send'
                and isinstance(anchor, dict) and anchor.get('title') == '文件传输助手'):
            self._native_selftest_anchor = {**anchor, 'bounds': list(anchor['bounds'])}
        return super()._detached_call(action, anchor, **values)

    def _record_startup_navigation_failure(self, code):
        """Save bounded window metadata only; never retry navigation or input."""
        directory = getattr(self, '_startup_data_dir', None)
        binary = getattr(self, '_detached_binary', None)
        if directory is None or binary is None:
            return
        temporary = None
        try:
            result = subprocess.run([str(binary)], input='{"action":"anchor-diagnostics"}',
                                    capture_output=True, text=True, timeout=2)
            if result.returncode or len(result.stdout) > 262144:
                return
            value = json.loads(result.stdout)
            if not isinstance(value, dict) or value.get('action') != 'anchor-diagnostics':
                return
            # The helper redacts every non-system window title and emits no
            # messages, editor text, clipboard contents or account identifiers.
            fd, temporary = tempfile.mkstemp(prefix='.navigation-', dir=directory)
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, 'w') as stream:
                json.dump({'version': 1, 'code': code, 'at': time.time(),
                           'failure_snapshot': getattr(self, '_detached_failure_snapshot', None),
                           'window_metadata': value}, stream)
            os.replace(temporary, Path(directory) / 'sender-navigation-diagnostic.json')
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
        finally:
            if temporary is not None:
                Path(temporary).unlink(missing_ok=True)

    def send(self, *args, **kwargs):
        if not callable(getattr(self, '_startup_filehelper_check', None)):
            if self._native_account_guard is None:
                raise AccountError("独立实验版尚未完成启动回执核对，没有发送。", code="native_startup_nonce_missing")
            self._native_account_guard.check()
        require_startup_prerequisites(self._native_runtime)
        self.last_error_code = ""
        self._sender_status('preparing')
        try:
            result = super().send(*args, **kwargs)
        except SenderError as error:
            if callable(getattr(self, '_startup_filehelper_check', None)):
                self._record_startup_navigation_failure(error.code)
            self.last_error_code = error.code
            self._sender_status('result_unknown' if error.send_attempted else 'blocked',
                                error.code, error.phase)
            if (not callable(getattr(self, '_startup_filehelper_check', None))
                    and not self._filehelper_search_first and not error.send_attempted and not error.defer_retry):
                raise SenderError('发送动作前未完成核对，保留重试。', defer_retry=True,
                                  retry_after=1, code=error.code or 'pre_send_retry',
                                  phase=error.phase) from None
            raise
        self._sender_status('action_completed')
        self._reported_block_code = None
        return result

    def _can_restore_user_state(self):
        # Immediate sending must not restore an obsolete clipboard/frontmost
        # state over fresh physical user input after the operation finishes.
        if self._quiet_mode:
            idle = self._user_idle_for()
            return idle is not None and idle + 0.05 >= self._user_idle_seconds
        return True

    def _ensure_user_idle(self, stage):
        super()._ensure_user_idle(stage)
        if stage == "发送快捷键前" and self.before_send is not None:
            self.before_send()

    def _click_point(self, x, y, label):
        if label in {"发送按钮", "微信发送按钮"} and self.before_send is not None:
            self.before_send()
        if label in {"发送按钮", "微信发送按钮"} and self.before_commit is not None:
            self.before_commit()
        return super()._click_point(x, y, label)


def _vault():
    from keyring.backends.macOS import Keyring
    return Keyring()  # Explicit native backend; no plaintext fallback.


from model_credentials import model_environment_key, model_keychain_account, model_keychain_service

MODEL_SERVICE = model_keychain_service()
MODEL_ACCOUNT = model_keychain_account()


def credential_services(*, v31=False):
    return None, MODEL_SERVICE


def confirm_account(wxid: str, *, v31=False) -> bool:
    return dialog(
        "独立实验版专用账号：" + wxid
        + "\n\n本入口使用独立微信数据库读取与独立配置。启动后，勾选的个人私聊全部自动回复，已读和免打扰不影响。"
        "未勾选和群聊不回复。每次启动先给自己的文件传输助手发送一条校验码，并从同一账号的新数据库副本读回。",
        ("取消", "绑定并启动"), default_button="取消",
    ) == "绑定并启动"


def _desktop_event(event, **data):
    print("DESKTOP_EVENT " + json.dumps({"event": event, **data}, ensure_ascii=False), flush=True)


def run_loop(poller, guard, stop_file: Path, *, status=None) -> None:
    read_wait_code = None
    temporary_reads = {'snapshot_busy', 'snapshot_deadline_exceeded', 'native_runtime_deadline_exceeded',
                       'cipher_query_deadline_exceeded', 'cipher_query_busy'}
    while not stop_file.exists():
        started = time.monotonic()
        try:
            if CLEAR_REQUEST.is_set():
                raise ClearRequested()
            guard()
            stats = poller.tick()
            if read_wait_code is not None:
                print("独立读取已恢复，继续处理新消息。", flush=True)
                read_wait_code = None
            if getattr(getattr(poller, '_sender', None), 'last_error_code', '') in {
                    'wechat_capture_hidden', 'window_capture_blank', 'window_capture_unavailable',
                    'screen_permission_missing', 'capture_helper_missing'}:
                raise LocalSetupError('微信画面不可读，机器人已停止，没有继续重试。请保留具体诊断编号；不单凭旧共享标记要求修改设置。')
        except ClearRequested:
            CLEAR_REQUEST.clear()
            (stop_file.parent / "CLEAR_QUEUE").unlink(missing_ok=True)
            poller.clear_delivery_cache()
            print("已取消未发送任务并清理定位缓存，继续接收新消息。", flush=True)
            if status:
                status("cleared")
            continue
        except (AccountError, ReaderError) as error:
            code = getattr(error, 'code', '')
            if code not in temporary_reads:
                raise
            recover = getattr(poller, 'recover_read_contention', None)
            if callable(recover):
                recover()
            # A disposable read can be busy while WeChat commits a message.
            # Keep queues and receipts intact and retry the outer read only.
            # This branch never retries an input/Return action.
            if read_wait_code != code:
                print("微信数据库正在更新，暂缓读取后自动继续（" + code + "）。", flush=True)
                read_wait_code = code
            if status:
                status('reader_wait', code=code)
            time.sleep(0.25)
            continue
        queued = poller.queue_status()
        if (not isinstance(queued, dict)
                or any(type(queued.get(name)) is not int or not 0 <= queued[name] <= 1_000_000
                       for name in ("pending", "deferred", "retry", "next_check_seconds"))):
            raise DraftDataError("自动待发队列状态无法核对，本次停止。")
        pending = queued["pending"]
        queue_note = (f"（暂缓 {queued['deferred']}，重试 {queued['retry']}；自动重试，无需逐条确认）"
                      if pending else "")
        if pending and hasattr(poller, "pending_reason_summary"):
            queue_note += " 原因：" + poller.pending_reason_summary()
        coverage = getattr(stats, "monitor_total", stats.conversations_scanned)
        if type(coverage) is not int or not 0 <= coverage <= 1_000_000:
            raise DraftDataError("消息监测范围无法核对，本次停止。")
        if status:
            status("scan", scanned=stats.conversations_scanned, coverage=coverage,
                   incoming=stats.new_messages, sent=stats.sent, pending=pending,
                   deferred=queued["deferred"], retry=queued["retry"],
                   unknown=getattr(stats, "delivery_unknown", 0),
                   failed=stats.send_failures + stats.errors)
        print(f"扫描 {stats.conversations_scanned}/{coverage}，新消息 {stats.new_messages}，"
              f"已回复 {stats.sent}，自动待发 {pending}{queue_note}，"
              f"自然结束 {getattr(stats, 'natural_ends', 0)}，"
              f"结果待核实 {getattr(stats, 'delivery_unknown', 0)}，"
              f"后补确认 {getattr(stats, 'late_confirmations', 0)}，"
              f"跳过 {getattr(stats, 'skipped', 0)}，失败 {stats.send_failures + stats.errors}", flush=True)
        engine = getattr(poller, "_engine", None)
        timing = engine.take_timings() if engine is not None and hasattr(engine, "take_timings") else {}
        if timing.get("model_calls", 0):
            timings = {"首个读取": getattr(stats, "scan_first_result_ms", 0),
                       "模型": timing.get("model_ms", 0), "上下文": timing.get("context_ms", 0),
                       "发送含核对": getattr(stats, "send_ms", 0)}
            if any(type(value) is not int or not 0 <= value <= 10_000_000 for value in timings.values()):
                raise DraftDataError("回复耗时统计无法核对，本次停止。")
            print("耗时 " + "，".join(f"{name} {value / 1000:.2f}秒" for name, value in timings.items())
                  + f"；模型调用 {timing['model_calls']} 次", flush=True)
        if engine is not None and hasattr(engine, 'take_reference_stats'):
            evidence = engine.take_reference_stats()
            if evidence['renders']:
                print(f"本轮生成参考：本人原话 {evidence['bootstrap']} 例，认可改稿 {evidence['approved']} 例，"
                      f"相关联系人记忆 {evidence['memories']} 项。", flush=True)
        interval = 0.5
        while not stop_file.exists():
            remaining = interval - (time.monotonic() - started)
            if remaining <= 0:
                break
            time.sleep(min(1, remaining))


def main(*, _offline_test=False, _live_experiment=False, _v31=False, _desktop=False,
         _native_selftest_only=False, _native_startup_check_only=False) -> int:
    if _native_selftest_only or _native_startup_check_only:
        if not (_live_experiment and _v31):
            print("仅校验入口需要显式的独立实验版启动参数，没有启动。")
            return 1
        _desktop = True
    if not (_offline_test or _live_experiment):
        print("请从“智了·独立实验版”点击启动；此程序不会直接自动启动。")
        return 0
    if _live_experiment and not _v31:
        print("请从“智了·独立实验版”启动。")
        return 1
    if sys.platform != "darwin":
        print("此入口仅供 Mac 本机运行。")
        return 1
    os.umask(0o077)
    lock = None
    poller = None
    contact_cards = None
    learning = None
    runtime = None
    selection = None
    can_clear = False
    CLEAR_REQUEST.clear()
    def request_clear(*_):
        CLEAR_REQUEST.set()
        if can_clear:
            raise ClearRequested()
    old_quit_handler = signal.signal(signal.SIGQUIT, request_clear)
    try:
        import certifi
        engine_class = BotEngine
        confirm = confirm_account
        profile_label = 'R8 独立实验版'
        if _v31:
            from v31_engine import V31Engine
            engine_class = V31Engine
            def confirm(wxid):
                return confirm_account(wxid, v31=True)
        os.environ.setdefault("SSL_CERT_FILE", certifi.where())
        configure = os.environ.get("WECHAT_DRAFT_CONFIGURE") == "1"
        data_dir = experiment_data_dir(Path.home(), v31=_v31)
        runtime = open_native_runtime()
        client = native_client(runtime)
        # Independent read health and calibrated DND/identity proofs precede
        # any permission probe, sender creation, or FileHelper nonce.
        client.health()
        require_startup_prerequisites(runtime)
        if data_dir.is_symlink():
            raise LocalSetupError("独立实验版数据目录必须是独立目录，请检查本机配置。")
        data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        data_dir.chmod(0o700)
        stop_file = data_dir / "STOP"
        if stop_file.exists():
            print("独立实验版已停止。请在应用中点击启动。")
            return 0
        lock = PollerLock(data_dir / "runtime.lock")
        lock.acquire()
        desktop_sender = None
        if _desktop:
            print("检查独立实验版发送组件的辅助功能权限…", flush=True)
            desktop_sender = desktop_detached_control(ROOT, data_dir)
            if not detached_accessibility(desktop_sender):
                raise AccountError("独立实验版发送组件未获得辅助功能权限，请在应用中检查后重试。",
                                   code="startup_accessibility_denied")
        model_key = None
        if not _native_selftest_only:
            model_key = model_environment_key() if not configure else None
            if model_key is None or not model_key:
                vault = _vault()
                model_key = secret(vault, MODEL_SERVICE, "配置 DeepSeek API Key",
                                   "粘贴 DeepSeek API Key，保存在这台 Mac 的钥匙串中。", force=configure,
                                   account=MODEL_ACCOUNT)
            if configure:
                print("DeepSeek 本机密钥已更新。请重新从独立实验版启动。")
                return 0
        print("独立读取已就绪；正在准备同账号启动校验。", flush=True)
        sender = GuardedSender(repo_dir=UPSTREAM, quiet_mode=True, only_when_user_idle=False,
                              user_idle_seconds=1.5, allow_frontmost_switch=True,
                              deferred_retry_seconds=1, settle_seconds=0.3, native_runtime=runtime)
        sender._lock_path = data_dir / "sender.lock"
        sender._failure_dir = data_dir / "sender-failures"
        sender._diagnostic_path = data_dir / 'sender-status.json'
        print("正在准备独立聊天窗口发送组件（首次编译后复用）…", flush=True)
        # Live text delivery must not depend on capture/OCR preparation or
        # screenshot permissions. Keep legacy preparation for offline tests.
        if not _live_experiment:
            sender._region_ocr_binary = prepare_region_ocr(ROOT, data_dir)
            sender._window_probe_binary = prepare_window_probe(ROOT, data_dir)
            sender._ocr_binary = prepare_sender_ocr(ROOT, data_dir)
            sender._window_capture_binary = prepare_window_capture(ROOT, data_dir)
        sender._detached_binary = desktop_sender or prepare_detached_control(ROOT, data_dir)
        sender._detached_enabled = True
        sender._focus_existing_enabled = True
        if _desktop:
            sender._startup_data_dir = data_dir
        # Start at the first pinned row, then scan down through new chats.
        # The native helper uses bounded overlapping pixel pages.
        sender._SIDEBAR_SCROLL_DELTAS = (1200, -35, -35, -35)
        if _desktop:
            print("启动时自动从微信左栏定位文件传输助手，并核对同账号的校验回执。", flush=True)
        else:
            print("文字发送使用独立聊天窗口，不依赖截图。首次请双击文件传输助手让它独立弹出；只发送一次核对码并读回同账号记录。联系人窗口从左栏打开，不搜索名字。", flush=True)
        selftest_baseline = None
        if _native_selftest_only:
            from native_selftest import capture_window_baseline
            selftest_baseline = capture_window_baseline(sender)
            sender._native_selftest_capture_anchor = True
        account = make_account_guard(client, data_dir, runtime)
        # The native profile is an explicitly bound R8 profile; this only saves
        # its account metadata in R8's own directory, never a legacy profile.
        if not (data_dir / "account.json").exists():
            account._save(runtime.account_id)
        bind_options = {"automatic": True} if _desktop else {}
        bound_account = account.bind(sender, confirm, **bind_options)
        sender._native_account_guard = account
        if _native_selftest_only:
            require_startup_prerequisites(runtime)
            account.check()
            from native_selftest import cleanup_verified_selftest_window
            def selftest_cleanup_check():
                require_startup_prerequisites(runtime)
                account.check()
            cleanup = cleanup_verified_selftest_window(
                sender, selftest_baseline, nonce_verified=True, check=selftest_cleanup_check)
            print("文件助手校验窗口清理：" + cleanup, flush=True)
            print("原生文件助手校验已通过：本人新校验码已从同账号数据库读回。仅校验入口已退出，没有启动自动回复。", flush=True)
            _desktop_event("native_selftest_verified", cleanup=cleanup)
            return 0

        def guarded():
            if stop_file.exists():
                raise KeyboardInterrupt()
            if CLEAR_REQUEST.is_set() or (data_dir / "CLEAR_QUEUE").exists():
                CLEAR_REQUEST.set()
                if can_clear:
                    (data_dir / "CLEAR_QUEUE").unlink(missing_ok=True)
                    raise ClearRequested()
            account.check()
            require_startup_prerequisites(runtime)

        guarded()
        selection = ContactSelection(data_dir, bound_account)
        if not selection.exists:
            selection.save(runtime.selected_talkers)
        if not selection.exists:
            print("首次使用勾选名单：请在窗口里勾选要自动回复的人并保存。", flush=True)
            if _desktop:
                _desktop_event("contacts_required")
                deadline = time.monotonic() + 600
                while not selection.exists:
                    if stop_file.exists():
                        raise KeyboardInterrupt()
                    if time.monotonic() >= deadline:
                        print("等待保存联系人已超时，请保存后重新启动。", flush=True)
                        return 1
                    time.sleep(0.3)
                guarded()
                _desktop_event("contacts_saved")
            else:
                contact_options = {'v31': True} if _v31 else {}
                if not choose_contacts(selection, lambda: load_contact_rows(client), bound_account, **contact_options):
                    print("未保存联系人名单，机器人没有启动。")
                    return 0
        print(f"已加载勾选名单：{len(selection.selected())} 人；未勾选的人不扫描、不回复。", flush=True)
        writer = OpenAICompatibleReplyWriter(base_url="https://api.deepseek.com", api_key=model_key,
                                            model="deepseek-flash", timeout=30, vision_enabled=False)
        writer._json_mode = True
        if not _v31:
            try:
                contact_cards = ContactCardStore(data_dir / "contact-cards", account_id=bound_account,
                                                secrets=(model_key,))
            except (OSError, ValueError):
                print("联系人卡存储暂不可用，继续即时回复。", flush=True)
        try:
            learning = ConversationLearning(data_dir / 'learning', account_id=bound_account,
                                             secrets=(model_key,), owner_examples_enabled=True)
        except (OSError, ValueError):
            policy_version = 'V31' if _v31 else 'V30'
            print(f'学习记录暂不可用，继续按 {policy_version} 即时回复。', flush=True)
        prompt_options = {}
        if _v31:
            from custom_prompt_store import CustomPromptStore
            prompt_options['prompt_store'] = CustomPromptStore(data_dir)
        engine = engine_class(client, writer, ROOT, guarded, ask_owner=ask_owner_fact,
                              contact_cards=contact_cards, learning=learning, **prompt_options)
        prompt_policy = engine.prepare_prompt()
        if contact_cards is not None:
            print("已启用联系人卡：按人独立记忆，仅供回复参考。", flush=True)
        if prompt_policy is not None:
            fingerprint = prompt_policy.policy_fingerprint[:12]
            if _v31:
                print(f"R8 独立实验版已加载 V31 分条提示词，规则指纹 {fingerprint}。", flush=True)
                print("deepseek-flash，非思考模式，temperature=0.8，每次可发一至三条。", flush=True)
            else:
                print(f"R4 已加载 V30 + 本人最新补丁，规则指纹 {fingerprint}。", flush=True)
            if prompt_policy.use_owner_examples:
                print('A 已启用：参考本人确认原话和明确认可的改稿。', flush=True)
        state = PipelineState(data_dir / "state.json")
        # Keep explicitly queued unsent private replies. PrivatePoller will
        # verify their source fingerprint or re-read/regenerate legacy entries.
        for talker, entries in list(state.retry_state.items()):
            for identifier, meta in list(entries.items()):
                if (not isinstance(meta, dict) or meta.get("is_group") is not False
                        or not isinstance(meta.get("chat_name"), str) or not meta["chat_name"].strip()
                        or type(meta.get("message_timestamp")) not in (int, float)
                        or not 0 < meta["message_timestamp"] <= 1e12):
                    state.clear_retry(talker, identifier)
        state.save()
        metrics = PerformanceMetrics(data_dir / 'performance.json')
        sender._metrics = metrics
        poller = ExperimentalPoller(
            client, engine, allowed_names=set(), allowed_talkers=set(), sender=sender, send_all=True,
            state=state, drafts=DraftWriter(data_dir / "pending-replies.jsonl"),
            # Native snapshots already serialize acquisition. More fetch workers
            # only queue behind the same disk/KDF work and starve the short
            # account/receipt reads. Model generation remains concurrent.
            merge_window_seconds=1, replay_offline=False, fetch_workers=1, style_profiles=None,
            contacts_provider=lambda: load_contact_rows(client), account_guard=guarded,
            selection=selection, selected_only=True,
            generation_workers=4,
            receipt_store=ReceiptLedger(data_dir / "delivery-receipts.sqlite3", account_id=bound_account),
            metrics=metrics,
        )
        print("正在核对联系人范围…", flush=True)
        contact_stats = poller.prepare()
        if (not isinstance(contact_stats, dict)
                or any(type(contact_stats.get(name)) is not int or contact_stats[name] < 0
                       for name in ("rows", "eligible_private", "skipped_rows", "duplicate_rows",
                                    "muted_private", "unknown_mute"))):
            raise DraftDataError("联系人检查结果无法核对，本次停止。")
        print(f"联系人检查完成：记录 {contact_stats['rows']}，"
              f"已读取个人好友 {contact_stats.get('available_private', contact_stats['eligible_private'])}，"
              f"当前勾选回复 {contact_stats['eligible_private']}，"
              f"跳过记录 {contact_stats['skipped_rows']}，"
              f"重复记录 {contact_stats['duplicate_rows']}，"
              f"免打扰已开启 {contact_stats['muted_private']}，"
              f"状态未知 {contact_stats['unknown_mute']}。", flush=True)
        if _native_startup_check_only:
            guarded()
            print("连接检测通过：文件助手校验码已发出并原生读回，提示词、模型配置和联系人范围已就绪。没有开启联系人自动回复。", flush=True)
            _desktop_event("native_startup_verified")
            return 0
        print("机器人已运行：勾选的个人私聊全部自动回复；已读、免打扰不影响，多人按队列轮流回复。按 Control+C 停止。", flush=True)
        print('运行中可在独立实验版的联系人页面修改名单，保存即生效。取消勾选会取消该人的待发。', flush=True)
        print("当前通过 Mac 微信界面即时发送；生成后直接切到微信发送，不再等待键鼠空闲。账号、联系人和输入内容仍会核对。", flush=True)
        can_clear = True
        print("清理快捷键：在机器人终端按 Control+\\，取消待发并清理定位缓存。", flush=True)
        if _desktop:
            _desktop_event("running")
            run_loop(poller, guarded, stop_file, status=_desktop_event)
        else:
            run_loop(poller, guarded, stop_file)
        print("机器人已停止。")
        return 0
    except (Cancelled, KeyboardInterrupt):
        print("机器人已停止。")
        return 0
    except AccountError as exc:
        print(str(exc))
        print("诊断编号：" + getattr(exc, "code", "account_check_failed"))
        diagnostic = getattr(exc, "diagnostic", None)
        if isinstance(diagnostic, dict) and diagnostic:
            print("BOT_DIAGNOSTIC " + json.dumps(diagnostic, ensure_ascii=True, sort_keys=True), flush=True)
    except (LocalSetupError, DraftDataError, SelectionError) as exc:
        print(str(exc))  # These exception types contain fixed, redacted guidance.
    except LLMConfigError as exc:
        messages = {401: "DeepSeek 密钥无效。", 402: "DeepSeek API 余额不足。",
                    403: "DeepSeek 账户没有权限。", 404: "DeepSeek 模型不可用。"}
        print(messages.get(exc.status_code, "模型请求失败，机器人已停止。"))
    except ReaderError as exc:
        print("独立微信数据库读取未完成，自动回复已停止，没有继续发送。")
        print("诊断编号：" + exc.code)
    except TraceMemoError:
        print("独立读取返回无法核对的消息，自动回复已停止。")
    except Exception:
        print("机器人已停止。错误编号：BOT-START-01；请反馈此编号，不要反馈密钥或聊天内容。")
    finally:
        can_clear = False
        signal.signal(signal.SIGQUIT, old_quit_handler)
        if poller is not None and hasattr(poller, "close"):
            poller.close()
        if contact_cards is not None:
            contact_cards.close()
        if learning is not None:
            learning.close()
        if lock is not None:
            lock.release()
        if runtime is not None:
            runtime.close()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
