"""Bind the dedicated account using local metadata and a FileHelper round trip.

Only the public raw-message contract is reused. No account secrets are decrypted,
and neither private chat records nor the local configuration bytes are persisted.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import tempfile
import time
from typing import Callable

_UPSTREAM = Path(__file__).resolve().parent / "vendor" / "wechat-auto-reply"
if str(_UPSTREAM) not in sys.path:
    sys.path.insert(0, str(_UPSTREAM))
from macos.tracememo_poller import Conversation, TraceMemoError
from macos.wechat_sender import DeferredSendError, SenderError

_HELPER = Conversation("filehelper", "文件传输助手", False)
_HASHED_HELPER = Conversation(hashlib.md5(b"filehelper").hexdigest(), _HELPER.name, False)
_CONFIG = "Library/Containers/com.tencent.xinWeChat/Data/Documents/xwechat_files/all_users/config/global_config"
_LIMIT = 8 * 1024 * 1024
_STOPPED = "机器人已停止，没有继续发送。"
_HELPER_MISSING = "无法核对文件传输助手记录，请保持专用账号登录微信，并在独立实验版检查连接后重试。"
_STAGES = {
    "local": ("读取本地登录信息", "无法读取微信本机登录信息，请确认已登录 Mac 微信专用机器人账号，并允许运行程序读取本机配置后重试。"),
    "api": ("独立数据库连接", "无法读取独立微信数据库，请确认微信已登录，并在独立实验版检查连接状态后重试。"),
    "identity": ("读取本人标识", "读取本人账号标识失败，请确认独立实验版绑定专用账号，并保持微信登录后重试。"),
    "binding": ("核对专用账号", "无法核对已绑定的专用账号，本次已停止；请重新启动后重试。"),
    "selftest": ("文件助手校验", "文件传输助手校验失败，本次已停止；请保持微信主窗口可用后重试。"),
}


class AccountError(RuntimeError):
    """Fixed local guidance; never include upstream errors or private records."""

    def __init__(self, message: str, *, code: str = "account_check_failed", http_status: int | None = None):
        super().__init__(message)
        self.code = code if isinstance(code, str) and re.fullmatch(r"[a-z][a-z0-9_]{0,63}", code) else "account_check_failed"
        self.http_status = http_status if type(http_status) is int and 100 <= http_status <= 599 else None
        self.diagnostic = {}


def _causes(exc):
    """Inspect causal metadata privately; never interpolate an upstream error."""
    seen = set()
    while isinstance(exc, BaseException) and id(exc) not in seen:
        seen.add(id(exc))
        yield exc
        exc = exc.__cause__


def trace_http_status(exc) -> int | None:
    """Recover HTTP status even when the existing reader wraps HTTPError."""
    for cause in _causes(exc):
        if isinstance(cause, AccountError) and cause.http_status is not None:
            return cause.http_status
        status = getattr(getattr(cause, "response", None), "status_code", None)
        if type(status) is int and 100 <= status <= 599:
            return status
        # The reader handles these statuses before raise_for_status(), without
        # attaching a response. Match only its exact, typed constants.
        if isinstance(cause, TraceMemoError):
            if cause.args in (("独立读取 Token 无效或已轮换",), ("未找到 独立读取 API Token",)):
                return 401
            if cause.args == ("独立读取 数据库尚未就绪",):
                return 503
    return None


_SENDER_GUIDANCE = {
    "filehelper_visual_unavailable": ("filehelper_visual_unavailable", "文件传输助手的本机文字识别暂不可用，请重试。"),
    "filehelper_sidebar_unverified": ("filehelper_sidebar_unverified", "无法确认画面里的微信聊天列表。请保持微信停留在聊天页后重试。"),
    "filehelper_visual_ambiguous": ("filehelper_visual_ambiguous", "左栏文字识别出多个同名目标，校验已停止。"),
    "filehelper_visual_changed": ("filehelper_visual_changed", "定位时左栏发生变化，请稍后重试。"),
    "filehelper_visual_timeout": ("filehelper_visual_timeout", "自动定位文件传输助手超时，请确认微信聊天页可见后再试。"),
    "filehelper_visual_not_found": ("filehelper_visual_not_found", "已检查微信左栏，但没有找到可核对的文件传输助手会话。请确认 独立读取 已同步该会话。"),
    "capture_os_unsupported": ("capture_os_unsupported", "当前 macOS 无法使用微信左栏画面定位。可检查 macOS 更新后再试。"),
    "startup_sidebar_not_found": ("startup_sidebar_not_found", "在微信左栏未找到可核对的文件传输助手，已停止。请确认微信停留在聊天页，独立读取 已同步文件传输助手会话。"),
    "startup_sidebar_unavailable": ("startup_sidebar_unavailable", "微信左栏暂时无法读取。请回到微信的聊天页并确认辅助功能权限后重试。"),
    "startup_sidebar_ambiguous": ("startup_sidebar_ambiguous", "微信左栏有多个同名目标，未继续发送校验码。"),
    "startup_sidebar_changed": ("startup_sidebar_changed", "微信会话列表在定位时发生变化，请让聊天列表保持稳定后重试。"),
    "startup_main_unavailable": ("startup_main_unavailable", "找不到唯一的微信聊天主窗口。请保持微信主窗口可见后重试。"),
    "startup_filehelper_not_opened": ("startup_filehelper_not_opened", "已定位文件传输助手，但微信未打开可核对的目标窗口。请确认微信聊天页可正常切换后重试。"),
    "startup_filehelper_lookup_timeout": ("startup_filehelper_lookup_timeout", "自动定位文件传输助手未在时限内完成，本次未发送。请确认微信主窗口可见后重试。"),
    "startup_filehelper_ambiguous": ("startup_filehelper_ambiguous", "发现重名的文件传输助手窗口，未继续发送校验码。"),
    "startup_accessibility_denied": ("startup_accessibility_denied", "请在系统设置的辅助功能中允许智了操作微信，再重试。"),
    "filehelper_detached_not_open": ("filehelper_detached_not_open", "请在微信左栏双击文件传输助手，让它独立弹出，再启动 R3；本次没有输入或发送。"),
    "detached_ax_ambiguous": ("detached_ax_ambiguous", "多个辅助功能窗口同时匹配目标，本次已停止，没有输入或发送。"),
    "detached_ax_unavailable": ("detached_ax_unavailable", "未在时限内读到与微信目标窗口唯一对应的辅助功能信息，没有输入或发送。请保留诊断编号后重试。"),
    "detached_focus_application": ("detached_focus_application", "微信没有切到前台，校验码尚未写入。请关闭挡在前面的系统对话框后重试。"),
    "detached_focus_window_order": ("detached_focus_window_order", "微信已切到前台，但目标聊天窗口未置前，校验码尚未写入。"),
    "detached_focus_accessibility": ("detached_focus_accessibility", "目标窗口已置前，但系统没有确认它的输入焦点，校验码尚未写入。"),
    "detached_focus_changed": ("detached_focus_changed", "微信窗口焦点已变化，校验已暂停。请让微信聊天窗口保持可用后重试。"),
    "detached_target_changed": ("detached_target_changed", "微信窗口名称或编号已变化，校验已暂停。请回到微信聊天页后重试。"),
    "detached_user_draft": ("detached_user_draft", "文件助手里已有未发送草稿，机器人没有覆盖。请保留或手动处理草稿后重新启动。"),
    "detached_input_mismatch": ("detached_input_mismatch", "独立文件助手输入文字未能逐字回读一致，没有按发送键。请保留诊断编号。"),
    "detached_control_unavailable": ("detached_control_unavailable", "独立窗口操作没有返回可核验结果，请保留诊断编号。"),
    "window_capture_blank": ("window_capture_blank", "系统返回的微信窗口画面为空，已停止，没有发送。不能据此断定某个设置仍开启；请保留这个诊断编号。"),
    "window_capture_unavailable": ("window_capture_unavailable", "现代窗口捕获没有返回可验证画面，已停止，没有发送。请保留诊断编号。"),
    "screen_permission_missing": ("screen_permission_missing", "当前微信没有提供左栏控件。请在「提示词工作室」打开「屏幕录制权限」，允许智了读取窗口后重新启动。"),
    "capture_helper_missing": ("capture_helper_missing", "现代窗口读取组件未准备好，没有发送。重新从完整 R3 入口启动。"),
    "wechat_window_capture_failed": ("wechat_window_capture_failed", "微信窗口画面读取失败，没有继续发送。请保持微信主窗口打开并检查屏幕录制权限。"),
    "wechat_capture_hidden": ("wechat_capture_hidden", "微信主窗口开启了截图/屏幕共享隐藏，机器人看不到聊天画面，没有发送。请在微信“设置 → 通用”关闭隐藏主窗口的保护选项后重新启动。"),
    "wechat_window_not_visible": ("wechat_window_not_visible", "微信已打开，但实际窗口尚未显示到前台或被其他窗口遮挡；没有发送。请保持微信主窗口可见后重新启动。"),
    "wechat_surface_unavailable": ("wechat_surface_unavailable", "无法核对微信实际窗口，本次没有发送。请保持 Mac 微信主窗口打开，重新启动后重试。"),
    "macos_accessibility_denied": ("macos_accessibility_denied", "文件助手校验需要辅助功能权限，请在“系统设置 → 隐私与安全性 → 辅助功能”中允许运行本程序的终端，再重试。"),
    "macos_automation_denied": ("macos_automation_denied", "界面脚本被系统拒绝，请在“系统设置 → 隐私与安全性 → 自动化 → 终端”中允许“System Events（系统事件）”，再重试。"),
    "applescript_syntax_error": ("applescript_syntax_error", "微信界面脚本未能解析，本次已停止。请把下方 BOT_DIAGNOSTIC 诊断行反馈给当前对话。"),
    "applescript_timeout": ("applescript_timeout", "微信界面脚本执行超时，本次已停止。请保持微信主窗口打开，再重试。"),
    "applescript_failed": ("applescript_failed", "微信界面脚本执行失败，本次已停止。请把下方 BOT_DIAGNOSTIC 诊断行反馈给当前对话。"),
    "window_bounds_invalid": ("window_bounds_invalid", "无法核对微信主窗口位置，本次已停止。请保持微信主窗口打开，再重试。"),
    "window_size_invalid": ("window_size_invalid", "没有找到尺寸可核对的微信聊天主窗口，本次已停止。请回到带会话列表的主窗口；若仍失败，反馈下方 BOT_DIAGNOSTIC 诊断行。"),
    "window_anchor_lost": ("window_anchor_lost", "操作过程中原微信主窗口已无法核对，本次已停止。请反馈下方 BOT_DIAGNOSTIC 诊断行。"),
    "window_main_ambiguous": ("window_main_ambiguous", "多个微信窗口无法唯一核对为聊天主窗口，本次已停止。请反馈下方 BOT_DIAGNOSTIC 诊断行。"),
    "clipboard_failed": ("clipboard_failed", "剪贴板操作未完成，本次已停止。请把下方 BOT_DIAGNOSTIC 诊断行反馈给当前对话。"),
    "search_target_not_found": ("search_target_not_found", "未能可靠找到文件传输助手，本次已停止。请打开微信主窗口中的文件传输助手，再重试。"),
    "filehelper_current_not_confirmed": ("filehelper_current_not_confirmed", "当前窗口未确认是文件传输助手，没有搜索、切换会话或发送。请在 Mac 微信手动点开文件传输助手，让右侧顶部显示该名称后重新启动。"),
    "title_not_confirmed": ("title_not_confirmed", "未能可靠确认微信会话标题，本次已停止。请打开微信主窗口中的文件传输助手，再重试。"),
    "input_readback_mismatch": ("input_readback_mismatch", "从微信输入框读回的文字与校验码不一致，本次已停止，没有按发送键。请把下方 BOT_DIAGNOSTIC 诊断行反馈给当前对话。"),
    "input_text_not_confirmed": ("input_text_not_confirmed", "未能确认校验码已进入微信输入框，本次已停止，没有按发送键。请把下方 BOT_DIAGNOSTIC 诊断行反馈给当前对话。"),
    "filehelper_input_unverified": ("filehelper_input_unverified", "文件助手已打开，但未能从输入框完整读回校验码，本次没有发送。请反馈下方 BOT_DIAGNOSTIC 诊断行。"),
    "filehelper_input_occupied": ("filehelper_input_occupied", "文件助手输入位置未确认，已有其他文字未覆盖。请保留已有草稿，并反馈下方 BOT_DIAGNOSTIC 诊断行。"),
    "send_button_missing": ("send_button_missing", "未能核对微信发送状态，本次已停止。请把下方 BOT_DIAGNOSTIC 诊断行反馈给当前对话。"),
    "send_result_unconfirmed": ("send_result_unconfirmed", "已尝试发送，但后续界面核验未完成；不会自动重发。请反馈下方 BOT_DIAGNOSTIC 诊断行。"),
    "wechat_not_frontmost": ("wechat_not_frontmost", "核对输入时微信已不在前台，本次已停止，没有按发送键。请保持微信主窗口在前台，再重试。"),
    "wechat_not_running": ("wechat_window_unavailable", "文件助手校验需要微信主窗口，请打开 Mac 微信并登录专用机器人账号后重试。"),
    "wechat_window_missing": ("wechat_window_unavailable", "文件助手校验需要微信主窗口，请打开 Mac 微信并登录专用机器人账号后重试。"),
}
_SAFE_PHASES = frozenset({
    "activate", "window_bounds", "bounds", "search", "search_target", "title", "confirm_title",
    "input", "input_paste", "paste", "clear_input", "input_readback", "readback", "copy_input",
    "clipboard", "send", "send_key", "send_button", "frontmost", "restore", "script", "unknown",
    "restore_frontmost", "send_return", "ui_script", "input_verify", "post_send", "capture", "window", "scope",
})
_SAFE_TYPES = frozenset({"AccountError", "SenderError", "DeferredSendError", "TraceMemoError", "HTTPError",
                         "RuntimeError", "ValueError", "TypeError", "KeyError", "OSError", "PermissionError",
                         "FileNotFoundError", "TimeoutError", "TimeoutExpired", "CalledProcessError",
                         "JSONDecodeError", "UnicodeDecodeError", "AttributeError", "IndexError"})
_ROOT = Path(__file__).resolve().parent
_TRUSTED_FILES = frozenset({
    _ROOT / "bot_account.py", _ROOT / "start_draft.py", _ROOT / "input_readback.py",
    _ROOT / "detached_delivery.py", _ROOT / "startup_filehelper.py",
    _ROOT / "vendor/wechat-auto-reply/macos/wechat_sender.py",
    _ROOT / "vendor/wechat-auto-reply/macos/tracememo_poller.py",
})


def _safe_window_diagnostic(value) -> dict:
    """Retain only bounded counts and pixel dimensions, never window identity."""
    if not isinstance(value, dict):
        return {}
    result = {}
    for key in ("window_count", "usable_count", "small_count", "minimized_count"):
        number = value.get(key)
        if type(number) is int and 0 <= number <= 1_000_000:
            result[key] = number
    sizes = value.get("candidate_sizes")
    if isinstance(sizes, list) and len(sizes) <= 12:
        valid = [list(pair) for pair in sizes
                 if isinstance(pair, list) and len(pair) == 2
                 and all(type(n) is int and 0 <= n <= 1_000_000 for n in pair)]
        if valid:
            result["candidate_sizes"] = valid
    return result


def _diagnostic_metadata(exc, stage: str) -> dict:
    """Only typed identifiers and trusted source locations; never exception text."""
    report = {"version": 1, "stage": stage if stage in _STAGES else "api"}
    chain = list(_causes(exc))
    report["exception_type"] = next((type(c).__name__ for c in reversed(chain)
                                     if type(c).__name__ in _SAFE_TYPES), "OtherError")
    senders = [c for c in chain if isinstance(c, SenderError)]
    if senders:
        report["send_attempted"] = any(getattr(c, "send_attempted", False) is True for c in senders)
        for cause in senders:
            code = getattr(cause, "code", None)
            if isinstance(code, str) and code in _SENDER_GUIDANCE:
                report["sender_code"] = code
            number = getattr(cause, "native_error_number", None)
            if type(number) is int and -32768 <= number <= 32767:
                report["native_error_number"] = number
            phase = getattr(cause, "phase", None)
            if isinstance(phase, str) and phase in _SAFE_PHASES:
                report["sender_phase"] = phase
            window = _safe_window_diagnostic(getattr(cause, "window_diagnostic", None))
            if window:
                report["window_diagnostic"] = window
    frames = []
    for cause in chain:
        tb = cause.__traceback__
        while tb is not None:
            code = tb.tb_frame.f_code
            try:
                file = Path(code.co_filename).resolve()
            except (OSError, ValueError):
                file = None
            if file in _TRUSTED_FILES and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,79}", code.co_name):
                frame = {"file": file.name, "function": code.co_name, "line": tb.tb_lineno}
                if frame not in frames:
                    frames.append(frame)
            tb = tb.tb_next
    if frames:
        report["frames"] = frames[-8:]
    return report


def _translate_account_error(exc, stage: str) -> AccountError:
    """Translate failures into fixed, redacted guidance for the entry point."""
    if isinstance(exc, AccountError):
        return exc
    stage = stage if stage in _STAGES else "api"
    status = trace_http_status(exc)
    label, guidance = _STAGES[stage]
    if status == 401:
        return AccountError("独立读取 API Token 无效或已轮换，请重新填写 独立读取 当前的 API Token 后重试。", code="trace_auth_failed", http_status=401)
    if status == 503:
        return AccountError("独立读取 数据库尚未就绪，请在 独立读取 中连接专用机器人账号，等待加载完成后重试。", code="trace_not_ready", http_status=503)
    for cause in _causes(exc):
        if not isinstance(cause, SenderError):
            continue
        detail = cause.args[0] if cause.args and isinstance(cause.args[0], str) else ""
        if "辅助功能权限" in detail:
            return AccountError("文件助手校验需要辅助功能权限，请在“系统设置 → 隐私与安全性 → 辅助功能”中允许运行本程序的终端，再重试。", code="macos_accessibility_denied")
        if "屏幕录制权限" in detail or "无法截取微信窗口" in detail:
            return AccountError("文件助手校验无法截取微信窗口，请在“系统设置 → 隐私与安全性 → 屏幕与系统音频录制”（或“屏幕录制”）中允许运行本程序的终端，再重试。", code="macos_screen_recording_denied")
        if detail in ("OCR 执行失败", "OCR 返回格式无效") or "找不到 OCR 辅助程序" in detail:
            return AccountError("文件助手校验的文字识别辅助程序不可用，请重新运行启动程序以构建辅助程序，再打开微信主窗口重试。", code="macos_ocr_failed")
        if detail == "无法确认用户空闲状态，请重新构建 macOS 辅助程序" or "找不到鼠标辅助程序" in detail or "找不到滚动辅助程序" in detail:
            return AccountError("文件助手校验所需的 macOS 辅助程序不可用，请重新运行启动程序，等待辅助程序构建完成后重试。", code="macos_helper_missing")
        if detail in ("微信进程在运行但没有主窗口，请先打开微信主窗口", "微信未运行", "无法打开微信应用"):
            return AccountError("文件助手校验需要微信主窗口，请打开 Mac 微信并登录专用机器人账号后重试。", code="wechat_window_unavailable")
    return AccountError(label + "失败；" + guidance, code=stage + ("_http_failed" if status else "_failed"), http_status=status)



def account_error_from_exception(exc, stage: str) -> AccountError:
    error = _translate_account_error(exc, stage)
    if not isinstance(exc, AccountError):
        for cause in _causes(exc):
            if not isinstance(cause, SenderError):
                continue
            code = getattr(cause, "code", None)
            if isinstance(code, str) and code in _SENDER_GUIDANCE:
                safe_code, guidance = _SENDER_GUIDANCE[code]
                error = AccountError(guidance, code=safe_code, http_status=trace_http_status(exc))
                break
    metadata = _diagnostic_metadata(exc, stage)
    # A previously translated error can cross bind/check wrappers; retain its
    # original, already-redacted sender details rather than losing the cause.
    if isinstance(exc, AccountError) and exc.diagnostic:
        metadata.update(exc.diagnostic)
    metadata["code"] = error.code
    if error.http_status is not None:
        metadata["http_status"] = error.http_status
    error.diagnostic = metadata
    return error


def persist_account_diagnostic(data_dir: Path, error: AccountError) -> None:
    """Atomic, best-effort report; reporting must never mask the real failure."""
    temporary = None
    try:
        data_dir = Path(data_dir)
        data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        data_dir.chmod(0o700)
        fd, temporary = tempfile.mkstemp(prefix=".sender-diagnostic-", dir=data_dir)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            os.fchmod(handle.fileno(), 0o600)
            json.dump(error.diagnostic, handle, ensure_ascii=True, sort_keys=True)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, data_dir / "sender-diagnostic.json")
    except Exception:
        pass
    finally:
        if temporary is not None:
            try:
                os.unlink(temporary)
            except OSError:
                pass


class AccountGuard:
    def __init__(self, client, data_dir: Path):
        self.client, self.data_dir = client, Path(data_dir)
        self._wxid = self._proof = self._nonce = None
        self._since = 0
        self._helper = _HELPER

    def _stop(self):
        if (self.data_dir / "STOP").exists():
            raise AccountError(_STOPPED, code="stopped")

    @staticmethod
    def _snapshot():
        result = subprocess.run(["/usr/bin/pgrep", "-x", "WeChat"],
                                capture_output=True, text=True, timeout=3, check=False)
        pids = result.stdout.split()
        if result.returncode != 0 or len(pids) != 1 or not pids[0].isdigit() or int(pids[0]) <= 0:
            raise AccountError("请只打开一个微信主程序，并登录专用机器人账号后重试。", code="wechat_process_ambiguous")
        profile = Path.home() / _CONFIG
        if not profile.is_file() or not 4 < profile.stat().st_size <= _LIMIT:
            raise AccountError("未找到可核对的微信本机配置，请登录 Mac 微信 4.1 专用机器人账号后重试。", code="local_profile_missing")
        with profile.open("rb") as handle:
            content = handle.read(_LIMIT + 1)
        if not 4 < len(content) <= _LIMIT:
            raise AccountError("微信本机配置不完整，请登录 Mac 微信专用机器人账号后重试。", code="local_profile_invalid")
        return pids[0], hashlib.sha256(content).digest()

    def _unchanged(self, proof):
        if self._snapshot() != proof:
            raise AccountError("微信进程或登录配置已变化，机器人已停止；请核对专用账号后重新启动。", code="local_account_changed")

    def _ready(self):
        health = self.client.health()
        if not isinstance(health, dict) or health.get("ok") is not True or health.get("ready") is not True:
            raise AccountError("独立读取 尚未就绪，机器人已停止；请连接已绑定的专用机器人账号后重试。", code="trace_not_ready", http_status=503)

    def _warm_cache(self):
        payload = self.client._get("/contact", _timeout=30)
        if (not isinstance(payload, dict) or not isinstance(payload.get("contacts"), list)
                or not all(isinstance(row, dict) for row in payload["contacts"])):
            raise AccountError("独立读取 联系人响应格式无法核对，请等待 独立读取 加载完成后重试。", code="trace_contacts_invalid")
        return payload

    @staticmethod
    def _reject_helper_collision(payload):
        from bot_adapter import _contact_name_keys, load_contact_rows

        reserved = _contact_name_keys(_HELPER.name)
        for row in load_contact_rows(None, payload=payload):
            if row["talker"] in {_HELPER.talker, _HASHED_HELPER.talker}:
                continue
            if any(reserved & _contact_name_keys(name) for name in [row["name"], *row["aliases"]]):
                raise AccountError("有其他会话使用文件传输助手这个名称，无法唯一核对。请修改同名会话备注后重试。",
                                   code="filehelper_name_collision")

    def _raw(self, conversation, start, end):
        records = self.client.raw_chatlog(conversation, start, end)
        if not isinstance(records, list) or not all(isinstance(row, dict) for row in records):
            raise AccountError("独立读取 消息响应格式无法核对，账号校验已停止；请等待 独立读取 加载完成后重试。", code="trace_messages_invalid")
        return records

    def _helper_records(self, start, end):
        try:
            return self._raw(self._helper, start, end)
        except Exception as exc:
            if trace_http_status(exc) != 404:
                raise
            if self._helper.talker != "filehelper":
                raise AccountError(_HELPER_MISSING, code="filehelper_missing", http_status=404) from None
        # 独立读取 accepts the stable MD5 table route when the plain contact
        # name cannot be resolved. No other failure permits a fallback.
        try:
            records = self._raw(_HASHED_HELPER, start, end)
        except Exception as exc:
            if trace_http_status(exc) == 404:
                raise AccountError(_HELPER_MISSING, code="filehelper_missing", http_status=404) from None
            raise
        self._helper = _HASHED_HELPER
        return records

    def _candidate(self):
        now = int(time.time())
        conversations, seen = [self._helper], {"filehelper", _HASHED_HELPER.talker}
        for item in self.client.recent_conversations(limit=8):
            if item.is_group or item.talker.endswith("@chatroom"):
                continue
            if item.talker not in seen:
                conversations.append(item)
                seen.add(item.talker)
            if len(conversations) == 8:
                break
        ids = set()
        for index, conversation in enumerate(conversations):
            if index == 0:
                records = self._helper_records(now - 172800, now)
            else:
                try:
                    records = self._raw(conversation, now - 172800, now)
                except Exception as exc:
                    if trace_http_status(exc) == 404:
                        continue
                    raise
            for row in records:
                value = row.get("senderId")
                if row.get("isSender") is True and isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{3,128}", value):
                    ids.add(value)
        if not ids:
            raise AccountError("无法核对账号，请先用专用机器人账号给“文件传输助手”发送“开始”，再在 独立读取 中打开该会话后重试。", code="self_id_missing")
        if len(ids) != 1:
            raise AccountError("检测到多个本人账号标识，已停止；请让 独立读取 仅连接专用机器人账号后重试。", code="self_id_conflict")
        return ids.pop()

    def _marker(self, wxid, start, end):
        matching = [row for row in self._helper_records(start, end) if row.get("content") == self._nonce]
        if any(row.get("isSender") is not True or row.get("senderId") != wxid for row in matching):
            raise AccountError("文件传输助手的本人校验消息不一致，已停止；请确认微信和 独立读取 均连接专用机器人账号后重试。", code="selftest_identity_mismatch")
        return bool(matching)

    def _send_selftest(self, sender, proof, *, automatic=False) -> SenderError | None:
        """Return an attempted-send failure for readback, never for a resend.

        A UI failure after Return does not establish whether WeChat delivered
        the nonce. Only its exact same-account database echo can resolve that
        uncertainty. Deferred retries remain limited to definitely unattempted
        sends; an attempted inner cause is conservative evidence as well.
        """
        def check():
            self._stop()
            self._unchanged(proof)

        method = "send_startup_filehelper" if automatic else "send_current_filehelper"
        send = getattr(sender, method, None)
        if not callable(send):
            if automatic:
                raise AccountError("自动定位组件未就绪，请从完整的智了应用启动。",
                                   code="filehelper_auto_route_unavailable")
            raise AccountError(
                "手动文件助手启动组件未就绪，本次没有搜索或发送。请使用完整更新包入口。",
                code="filehelper_manual_route_unavailable",
            )
        deadline = time.monotonic() + 20
        first = True
        while True:
            check()
            if not first and time.monotonic() >= deadline:
                raise AccountError("文件助手校验等待电脑空闲超时，已停止；请暂时停止操作鼠标和键盘，再重新启动。", code="selftest_busy_timeout")
            first = False
            try:
                result = send(self._nonce, check=check) if automatic else send(self._nonce)
            except SenderError as exc:
                if any(isinstance(cause, SenderError) and cause.send_attempted is True
                       for cause in _causes(exc)):
                    return exc
                if not isinstance(exc, DeferredSendError) or exc.send_attempted is not False:
                    raise
                self._stop()
                self._unchanged(proof)
                remaining = deadline - time.monotonic()
                if remaining > 0:
                    time.sleep(min(0.5, remaining))
                continue
            if result is False:
                raise AccountError("文件传输助手校验消息未完成发送，本次已停止；请打开微信主窗口后重试。", code="selftest_send_failed")
            return

    def _save(self, wxid):
        self.data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.data_dir.chmod(0o700)
        fd, temporary = tempfile.mkstemp(prefix=".account-", dir=self.data_dir)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump({"wxid": wxid}, handle)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, self.data_dir / "account.json")
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

    def bind(self, sender, confirm: Callable[[str], bool], *, automatic=False) -> str:
        stage = "local"
        try:
            self._stop()
            if self._wxid:
                self.check()
                return self._wxid
            print(_STAGES[stage][0], flush=True)
            proof = self._snapshot()
            stage = "api"
            print(_STAGES[stage][0], flush=True)
            self._ready()
            contacts = self._warm_cache()
            stage = "identity"
            print(_STAGES[stage][0], flush=True)
            wxid = self._candidate()
            stage = "binding"
            print(_STAGES[stage][0], flush=True)
            path = self.data_dir / "account.json"
            existing = path.exists()
            stored = json.loads(path.read_text(encoding="utf-8")) if existing else None
            if existing:
                if not isinstance(stored, dict) or stored != {"wxid": wxid}:
                    raise AccountError("当前账号与已绑定的专用机器人账号不一致，已停止；请切回已绑定账号。", code="bound_account_mismatch")
            elif confirm(wxid) is not True:
                raise AccountError("未确认绑定专用机器人账号，已停止，没有发送校验消息。", code="binding_cancelled")
            self._stop()
            self._unchanged(proof)
            self._nonce = "机器人连接校验：" + secrets.token_hex(8)
            self._since = int(time.time()) - 2
            stage = "selftest"
            print(_STAGES[stage][0], flush=True)
            if automatic:
                self._reject_helper_collision(contacts)
                attempted_error = self._send_selftest(sender, proof, automatic=True)
            else:
                attempted_error = self._send_selftest(sender, proof)
            if attempted_error is not None:
                print("已尝试发送校验码，正在从同一账号核对结果；不会重复发送。", flush=True)
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                self._stop()
                self._unchanged(proof)
                now = int(time.time()) + 1
                found = self._marker(wxid, now - 120, now)
                self._stop()
                self._unchanged(proof)
                if found and time.monotonic() <= deadline:
                    if not existing:
                        self._save(wxid)
                    self._proof, self._wxid = proof, wxid
                    return wxid
                time.sleep(max(0, min(0.5, deadline - time.monotonic())))
            if attempted_error is not None:
                raise AccountError(
                    "已尝试发送文件助手校验码，但未能从同一账号读回，本次已停止且没有重复发送。请反馈下方 BOT_DIAGNOSTIC 诊断行。",
                    code="selftest_send_unconfirmed",
                ) from attempted_error
            raise AccountError("未收到文件传输助手的本人校验消息，已停止；请核对微信与 独立读取 的专用账号后重试。", code="selftest_echo_timeout")
        except Exception as exc:
            error = account_error_from_exception(exc, stage)
            persist_account_diagnostic(self.data_dir, error)
            raise error from None

    def check(self) -> None:
        stage = "local"
        try:
            self._stop()
            if not self._wxid:
                raise AccountError("机器人账号尚未完成绑定，已停止，没有继续发送。", code="account_unbound")
            self._unchanged(self._proof)
            stage = "api"
            self._ready()
            stage = "selftest"
            if not self._marker(self._wxid, self._since, int(time.time()) + 1):
                raise AccountError("文件传输助手的本人校验消息已无法核对，已停止；请确认 独立读取 仍连接专用机器人账号后重试。", code="selftest_proof_missing")
            self._stop()
            self._unchanged(self._proof)
        except Exception as exc:
            error = account_error_from_exception(exc, stage)
            persist_account_diagnostic(self.data_dir, error)
            raise error from None
