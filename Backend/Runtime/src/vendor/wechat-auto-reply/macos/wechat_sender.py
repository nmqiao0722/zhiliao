"""用 macOS 原生界面能力向已确认的微信会话发送一条文字（可含 emoji）。

微信 4.x 不稳定暴露辅助功能树，因此这里不依赖控件路径：
用快捷键搜索会话，用窗口截图 + Vision OCR 确认目标，再按窗口相对位置
点击输入区。任何一个确认步骤失败都会抛出 ``SenderError``，调用方不得发送。

这个模块不读取微信数据库、不注入微信进程，也不使用 Codex Computer Use。
"""

from __future__ import annotations

import json
import fcntl
import logging
import math
import os
import re
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from input_readback import COPY_FOCUSED_INPUT, Readback, verify_input
from filehelper_input import FileHelperInputState, probe_filehelper_input
from filehelper_search import choose_filehelper_result, has_filehelper_title

logger = logging.getLogger("wechat-sender")


class SenderError(RuntimeError):
    """微信界面发送失败，并标记是否已经尝试过最终发送动作。"""

    def __init__(
        self,
        message: str,
        *,
        send_attempted: bool = False,
        defer_retry: bool = False,
        retry_after: float | None = None,
        code: str = "sender_failed",
        native_error_number: int | None = None,
        phase: str | None = None,
    ) -> None:
        super().__init__(message)
        self.send_attempted = send_attempted
        self.defer_retry = defer_retry
        self.retry_after = retry_after
        self.code = code
        self.native_error_number = native_error_number
        self.phase = phase


class DeferredSendError(SenderError):
    """用户正在使用电脑，发送动作应进入持久队列而不是消耗重试次数。"""

    def __init__(self, message: str, *, retry_after: float = 15.0,
                 code: str = "user_busy", phase: str | None = None) -> None:
        super().__init__(message, defer_retry=True, retry_after=retry_after, code=code, phase=phase)


@dataclass(frozen=True)
class WindowBounds:
    x: int
    y: int
    width: int
    height: int
    window_index: int = 0


@dataclass(frozen=True)
class OCRObservation:
    text: str
    x: float
    y: float
    width: float
    height: float
    alternatives: tuple[str, ...] = ()


@dataclass(frozen=True)
class OCRResult:
    width: int
    height: int
    observations: tuple[OCRObservation, ...]
    sidebar_right: float | None = None


_ACTIVATE_AND_SEARCH = r'''
on run argv
if (count of argv) is not 5 then error "微信主窗口已变化"
set chosenIndex to (item 1 of argv) as integer
tell application "System Events"
    if not (exists process "WeChat") then error "微信未运行"
    tell process "WeChat"
        set frontmost to true
        if (count of windows) = 0 then error "微信没有主窗口"
        if chosenIndex < 1 or chosenIndex > (count of windows) then error "微信主窗口已变化"
        set chosenPosition to position of window chosenIndex
        set chosenSize to size of window chosenIndex
        if ((item 1 of chosenPosition) as integer) is not ((item 2 of argv) as integer) then error "微信主窗口已变化"
        if ((item 2 of chosenPosition) as integer) is not ((item 3 of argv) as integer) then error "微信主窗口已变化"
        if ((item 1 of chosenSize) as integer) is not ((item 4 of argv) as integer) then error "微信主窗口已变化"
        if ((item 2 of chosenSize) as integer) is not ((item 5 of argv) as integer) then error "微信主窗口已变化"
        perform action "AXRaise" of window chosenIndex
        keystroke "f" using {command down}
    end tell
end tell
end run
'''

_ACTIVATE_ONLY = r'''
tell application "System Events"
    if not (exists process "WeChat") then error "微信未运行"
    tell process "WeChat"
        set frontmost to true
        if (count of windows) = 0 then error "微信没有主窗口"
    end tell
end tell
'''

# This probes an existing native menu command, not an assumed shortcut or URL.
# Only the fixed internal helper route may call it, and the conversation title
# must still be confirmed from a fresh screenshot before any input is entered.
_OPEN_FILEHELPER_MENU = r'''
on run argv
if (count of argv) is not 5 then error "微信主窗口已变化"
set chosenIndex to (item 1 of argv) as integer
tell application "System Events"
    if not (exists process "WeChat") then error "微信未运行"
    tell process "WeChat"
        set frontmost to true
        if chosenIndex < 1 or chosenIndex > (count of windows) then error "微信主窗口已变化"
        set chosenPosition to position of window chosenIndex
        set chosenSize to size of window chosenIndex
        if ((item 1 of chosenPosition) as integer) is not ((item 2 of argv) as integer) then error "微信主窗口已变化"
        if ((item 2 of chosenPosition) as integer) is not ((item 3 of argv) as integer) then error "微信主窗口已变化"
        if ((item 1 of chosenSize) as integer) is not ((item 4 of argv) as integer) then error "微信主窗口已变化"
        if ((item 2 of chosenSize) as integer) is not ((item 5 of argv) as integer) then error "微信主窗口已变化"
        if not (exists menu bar 1) then return "unavailable"
        set menuCount to count of menu bar items of menu bar 1
        if menuCount > 16 then return "unavailable"
        set matches to {}
        repeat with menuOrdinal from 1 to menuCount
            set barEntry to menu bar item menuOrdinal of menu bar 1
            set barName to name of barEntry
            if barName is in {"微信", "WeChat", "文件", "File", "窗口", "Window", "前往", "Go"} then
                if exists menu 1 of barEntry then
                    set itemCount to count of menu items of menu 1 of barEntry
                    if itemCount > 80 then return "unavailable"
                    repeat with itemOrdinal from 1 to itemCount
                        set candidate to menu item itemOrdinal of menu 1 of barEntry
                        set itemName to name of candidate
                        if itemName is "文件传输助手" or itemName is "File Transfer" then
                            if enabled of candidate then set end of matches to candidate
                        end if
                    end repeat
                end if
            end if
        end repeat
        if (count of matches) is not 1 then return "unavailable"
        perform action "AXPress" of (item 1 of matches)
        return "opened"
    end tell
end tell
end run
'''

_GET_BOUNDS = r'''
tell application "System Events"
    if not (exists process "WeChat") then error "微信未运行"
    tell process "WeChat"
        if (count of windows) = 0 then error "微信没有主窗口"
        set totalWindows to count of windows
        if totalWindows > 40 then error "微信窗口数量异常"
        set outputLines to {"WXWINDOWS1" & tab & (totalWindows as text)}
        repeat with windowOrdinal from 1 to totalWindows
            try
                set candidateWindow to window windowOrdinal
                set p to position of candidateWindow
                set s to size of candidateWindow
                set xPos to (item 1 of p) as integer
                set yPos to (item 2 of p) as integer
                set winWidth to (item 1 of s) as integer
                set winHeight to (item 2 of s) as integer
                set minimizedFlag to 0
                set mainFlag to 0
                set roleFlag to 0
                try
                    if (value of attribute "AXMinimized" of candidateWindow) is true then set minimizedFlag to 1
                end try
                try
                    if (value of attribute "AXMain" of candidateWindow) is true then set mainFlag to 1
                end try
                try
                    set subroleValue to value of attribute "AXSubrole" of candidateWindow
                    if subroleValue is "AXStandardWindow" then
                        set roleFlag to 1
                    else if subroleValue is not "" and subroleValue is not missing value then
                        set roleFlag to -1
                    end if
                end try
                set rowText to (windowOrdinal as text) & tab & (xPos as text) & tab & (yPos as text) & tab & (winWidth as text) & tab & (winHeight as text) & tab & (minimizedFlag as text) & tab & (mainFlag as text) & tab & (roleFlag as text)
                set end of outputLines to rowText
            on error
                set end of outputLines to "SKIP" & tab & (windowOrdinal as text)
            end try
        end repeat
        set AppleScript's text item delimiters to linefeed
        return outputLines as text
    end tell
end tell
'''

_PASTE_ONLY = r'''
tell application "System Events"
    if not (exists process "WeChat") then error "微信未运行"
    tell process "WeChat"
        set frontmost to true
        key code 0 using {command down}
        key code 9 using {command down}
    end tell
end tell
'''

_FILEHELPER_PASTE_INSERT = r'''
tell application "System Events"
    if not (exists process "WeChat") then error number -600
    tell process "WeChat"
        if not frontmost then error number -128
        key code 9 using {command down}
    end tell
end tell
'''

_FILEHELPER_PASTE_REPLACE = r'''
tell application "System Events"
    if not (exists process "WeChat") then error number -600
    tell process "WeChat"
        if not frontmost then error number -128
        key code 0 using {command down}
        key code 9 using {command down}
    end tell
end tell
'''

_FILEHELPER_CLOSE_SEARCH = r'''
tell application "System Events"
    if not (exists process "WeChat") then error number -600
    tell process "WeChat"
        if not frontmost then error number -128
        key code 53
    end tell
end tell
'''

_CLEAR_INPUT = r'''
tell application "System Events"
    tell process "WeChat"
        key code 0 using {command down}
        key code 51
    end tell
end tell
'''

_GET_FRONTMOST_PROCESS = r'''
tell application "System Events"
    try
        return name of first process whose frontmost is true
    on error
        return ""
    end try
end tell
'''

_RESTORE_FRONTMOST_PROCESS = r'''
on run argv
    set targetName to item 1 of argv
    tell application "System Events"
        try
            if exists process targetName then
                set frontmost of process targetName to true
            end if
        end try
    end tell
end run
'''


def _script_phase(script: str) -> str:
    # Static labels only; never include scripts, window names or their output.
    for source, label in (
        (_ACTIVATE_AND_SEARCH, "search"), (_ACTIVATE_ONLY, "activate"),
        (_OPEN_FILEHELPER_MENU, "filehelper_menu"),
        (_FILEHELPER_PASTE_INSERT, "input_paste"),
        (_FILEHELPER_PASTE_REPLACE, "input_paste"),
        (_FILEHELPER_CLOSE_SEARCH, "input"),
        (_GET_BOUNDS, "window_bounds"), (_PASTE_ONLY, "paste"),
        (_CLEAR_INPUT, "clear_input"),
        (_GET_FRONTMOST_PROCESS, "frontmost"),
        (_RESTORE_FRONTMOST_PROCESS, "restore_frontmost"),
        (COPY_FOCUSED_INPUT, "copy_input"),
    ):
        if script == source:
            return label
    return "send_return" if "key code 36" in script else "ui_script"


def _run_osascript(
    script: str,
    *,
    timeout: float = 15.0,
    args: tuple[str, ...] = (),
) -> str:
    phase = _script_phase(script)
    try:
        result = subprocess.run(
            ["/usr/bin/osascript", "-", *args],
            input=script,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise SenderError("macOS 界面脚本超时", code="applescript_timeout", phase=phase) from exc
    except OSError as exc:
        raise SenderError("macOS 界面脚本无法启动", code="applescript_failed", phase=phase) from exc
    if result.returncode != 0:
        detail = result.stderr.strip()
        match = re.search(r"\((-?\d+)\)\s*$", detail)
        number = int(match.group(1)) if match else None
        # Match numeric AppleScript errors across macOS display languages.
        if number == -25211 or "assistive" in detail.lower():
            code, message = "macos_accessibility_denied", "未授予当前运行程序辅助功能权限"
        elif number == -1743:
            code, message = "macos_automation_denied", "当前运行程序没有控制 System Events 的自动化权限"
        elif number in {-2741, -2740, -2743}:
            code, message = "applescript_syntax_error", "macOS 界面脚本语法未通过"
        elif number == -128:
            code, message = "wechat_not_frontmost", "微信未处于前台，已停止界面操作"
        elif number == -600 or "微信未运行" in detail:
            code, message = "wechat_not_running", "微信未运行"
        elif "微信没有主窗口" in detail:
            code, message = "wechat_window_missing", "微信进程在运行但没有主窗口，请先打开微信主窗口"
        elif "微信主窗口已变化" in detail:
            code, message = "window_anchor_lost", "微信主窗口已变化，已停止界面操作"
        elif "微信窗口数量异常" in detail:
            code, message = "window_bounds_invalid", "微信窗口数量无法核对"
        else:
            code, message = "applescript_failed", "微信界面脚本执行失败"
        raise SenderError(message, code=code, native_error_number=number, phase=phase)
    return result.stdout.strip()


def _frontmost_process() -> str:
    try:
        return _run_osascript(_GET_FRONTMOST_PROCESS, timeout=5).strip()
    except SenderError:
        return ""


def _restore_frontmost_process(process_name: str) -> None:
    if not process_name or process_name == "WeChat":
        return
    try:
        _run_osascript(
            _RESTORE_FRONTMOST_PROCESS,
            timeout=5,
            args=(process_name,),
        )
    except SenderError:
        logger.debug("发送完成后无法恢复前台应用：%s", process_name)


def _open_wechat_app() -> None:
    """确保微信主窗口有机会出现；窗口关闭时仅激活进程是不够的。"""

    try:
        result = subprocess.run(
            ["/usr/bin/open", "-a", "WeChat"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise SenderError("无法打开微信应用") from exc
    if result.returncode != 0:
        raise SenderError("无法打开微信应用")


def _bounds_numbers(value):
    parts = value.split("\t") if "\t" in value else value.split(",")
    if len(parts) != 4:
        raise ValueError("invalid bounds field count")
    numbers = tuple(float(part) for part in parts)
    if not all(math.isfinite(n) and abs(n) < 1_000_000 for n in numbers):
        raise ValueError("invalid bounds values")
    return tuple(int(n) for n in numbers)


def _select_window(value, reference=None):
    """Adapt MIT wechat-mac-rpa window_capture._find_window_with_options:
    filter small windows then compare area, over the existing AX transport.
    A search anchor takes precedence over area; title proof remains mandatory.
    """
    try:
        windows = []
        if value.startswith("WXWINDOWS1\t"):
            lines = value.splitlines()
            count = int(lines[0].split("\t")[1])
            if not 0 <= count <= 40 or len(lines) != count + 1:
                raise ValueError("invalid inventory count")
            indexes = set()
            for line in lines[1:]:
                fields = line.split("\t")
                if len(fields) == 2 and fields[0] == "SKIP":
                    index = int(fields[1])
                else:
                    if len(fields) != 8:
                        raise ValueError("invalid inventory row")
                    index = int(fields[0])
                    x, y, width, height = _bounds_numbers("\t".join(fields[1:5]))
                    minimized, main, role = (int(part) for part in fields[5:])
                    if minimized not in {0, 1} or main not in {0, 1} or role not in {-1, 0, 1} or min(width, height) < 0:
                        raise ValueError("invalid inventory flags")
                    windows.append((WindowBounds(x, y, width, height, index), minimized, main, role))
                if index in indexes or not 1 <= index <= count:
                    raise ValueError("invalid inventory index")
                indexes.add(index)
        else:
            x, y, width, height = _bounds_numbers(value)
            windows = [(WindowBounds(x, y, width, height), 0, 1, 0)]
            count = 1
    except (TypeError, ValueError, OverflowError) as exc:
        raise SenderError("无法读取微信窗口位置", code="window_bounds_invalid", phase="window_bounds") from exc
    usable = [item for item in windows if not item[1] and item[3] != -1
              and item[0].width >= 300 and item[0].height >= 300]
    diagnostic = {"window_count": count, "usable_count": len(usable),
                  "small_count": sum(w.width < 300 or w.height < 300 for w, *_ in windows),
                  "minimized_count": sum(item[1] for item in windows),
                  "candidate_sizes": [[w.width, w.height] for w, *_ in windows[:12]]}
    def fail(code):
        error = SenderError("无法唯一核对可操作的微信主窗口", code=code, phase="window_bounds")
        error.window_diagnostic = diagnostic
        raise error
    if reference is not None:
        matches = [item for item in usable if all(abs(a - b) <= 8 for a, b in zip(
            (item[0].x, item[0].y, item[0].width, item[0].height),
            (reference.x, reference.y, reference.width, reference.height)))]
        if len(matches) != 1:
            fail("window_anchor_lost" if not matches else "window_main_ambiguous")
        return matches[0][0]
    if not usable:
        fail("window_size_invalid")
    standard = [item for item in usable if item[3] == 1]
    candidates = standard or usable
    best = max((item[0].width * item[0].height, item[2]) for item in candidates)
    matches = [item for item in candidates if (item[0].width * item[0].height, item[2]) == best]
    if len(matches) != 1:
        fail("window_main_ambiguous")
    return matches[0][0]


def _window_bounds(reference: WindowBounds | None = None) -> WindowBounds:
    # Read-only retries cover animation/swap transients; no stale coordinates,
    # window resizing, dialog dismissal or lowered size threshold.
    for attempt in range(3):
        try:
            return _select_window(_run_osascript(_GET_BOUNDS), reference)
        except SenderError as exc:
            if attempt == 2 or exc.code not in {"window_size_invalid", "window_anchor_lost"}:
                raise
            time.sleep(0.2)


def _clipboard_write(text: str) -> None:
    try:
        result = subprocess.run(
            ["/usr/bin/pbcopy"],
            input=text,
            text=True,
            capture_output=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise SenderError("无法写入系统剪贴板", code="clipboard_failed", phase="clipboard") from exc
    if result.returncode != 0:
        raise SenderError("无法写入系统剪贴板", code="clipboard_failed", phase="clipboard")


def _clipboard_read() -> str:
    try:
        result = subprocess.run(
            ["/usr/bin/pbpaste"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return result.stdout if result.returncode == 0 else ""


def _read_cursor_position(binary: Path) -> tuple[float, float] | None:
    if not binary.is_file() or not os.access(binary, os.X_OK):
        return None
    try:
        result = subprocess.run(
            [str(binary), "position"], capture_output=True, text=True, timeout=3, check=False
        )
        x, y = (float(part) for part in result.stdout.strip().split(","))
        return x, y
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None


def _restore_cursor_position(binary: Path, position: tuple[float, float] | None) -> None:
    if position is None or not binary.is_file() or not os.access(binary, os.X_OK):
        return
    try:
        subprocess.run(
            [str(binary), "move", f"{position[0]:.1f}", f"{position[1]:.1f}"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        logger.debug("恢复鼠标位置失败", exc_info=True)


def _screenshot(bounds: WindowBounds, path: Path) -> None:
    # 截取窗口区域，OCR 坐标天然和下面的窗口相对点击坐标一致。
    try:
        result = subprocess.run(
            [
                "/usr/sbin/screencapture",
                "-x",
                "-R",
                f"{bounds.x},{bounds.y},{bounds.width},{bounds.height}",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise SenderError("无法截取微信窗口，请检查屏幕录制权限") from exc
    if result.returncode != 0 or not path.exists() or path.stat().st_size == 0:
        raise SenderError("无法截取微信窗口，请检查屏幕录制权限")


def _ocr(image: Path, binary: Path, *, mode: str | None = None, words=()) -> OCRResult:
    if not binary.is_file() or not os.access(binary, os.X_OK):
        raise SenderError("完整 OCR 组件缺失，未执行发送，请重新启动以准备组件。",
                          code="ocr_helper_missing", phase="ocr")
    try:
        result = subprocess.run(
            [str(binary), str(image)] + ([mode, json.dumps(list(words), ensure_ascii=False)] if mode else []),
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise SenderError("OCR 执行失败") from exc
    if result.returncode != 0:
        raise SenderError("OCR 执行失败")
    try:
        payload = json.loads(result.stdout)
        observations = tuple(
            OCRObservation(
                text=str(item.get("text", "")),
                x=float(item.get("x", 0)),
                y=float(item.get("y", 0)),
                width=float(item.get("width", 0)),
                height=float(item.get("height", 0)),
                alternatives=tuple(value for value in item.get("alternatives", [])[:3]
                                   if isinstance(value, str)),
            )
            for item in payload.get("observations", [])
            if str(item.get("text", "")).strip()
        )
        return OCRResult(
            width=int(payload["width"]),
            height=int(payload["height"]),
            observations=observations,
            sidebar_right=float(payload["sidebarRight"]) if "sidebarRight" in payload else None,
        )
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise SenderError("OCR 返回格式无效") from exc


def _compact(value: str) -> str:
    return "".join((value or "").split()).casefold()


def _is_emoji_char(char: str) -> bool:
    codepoint = ord(char)
    return (
        0x1F000 <= codepoint <= 0x1FAFF
        or 0x2600 <= codepoint <= 0x27BF
        or codepoint in {0xFE0E, 0xFE0F, 0x200D, 0x20E3}
        or 0x1F3FB <= codepoint <= 0x1F3FF
    )


def _without_emoji(value: str) -> str:
    return "".join(char for char in value if not _is_emoji_char(char))


def _emoji_only(value: str) -> bool:
    return bool(value.strip()) and not _without_emoji(value).strip()


_MEMBER_COUNT_SUFFIX = re.compile(r"[（(]\d+[）)]$")


def _compact_name(value: str) -> str:
    """比较会话名时允许微信标题追加的群成员数量。"""

    compact = re.sub(r"[…⋯·\.]+$", "", _compact(value))
    return _MEMBER_COUNT_SUFFIX.sub("", compact)


def _ocr_name_key(value: str) -> str:
    # Only used with the bot's complete contact collision index. Vision reads
    # a round Latin o as zero; never use general edit-distance/name prefixes.
    return _compact_name(value).replace("o", "0")


def _has_exact(
    observations: Iterable[OCRObservation],
    target: str,
    *,
    x_min: float = 0.0,
    x_max: float = 1.0,
    y_min: float = 0.0,
    y_max: float = 1.0,
    glyph_variants: bool = False,
) -> bool:
    normalize = _ocr_name_key if glyph_variants else _compact_name
    wanted = normalize(target)
    if not wanted:
        return False
    selected = [
        item
        for item in observations
        if x_min <= item.x <= x_max and y_min <= item.y <= y_max
    ]
    if any(normalize(item.text) == wanted for item in selected):
        return True

    # Vision 有时会把一行拆成多个 observation。只接受「同一行拼接后
    # 恰好等于目标」的情况，不能用 substring，否则 Biscoffee2 也会被
    # 当成 Biscoffee，搜索错人时可能造成误发。
    selected.sort(key=lambda item: (item.y, item.x))
    lines: list[list[OCRObservation]] = []
    for item in selected:
        if not lines or abs(item.y - lines[-1][0].y) > 0.045:
            lines.append([item])
        else:
            lines[-1].append(item)
    return any(normalize(" ".join(item.text for item in line)) == wanted for line in lines)


def _find_exact(observations: Iterable[OCRObservation], target: str, *, y_min: float = 0.0, y_max: float = 1.0) -> OCRObservation | None:
    wanted = _compact(target)
    for item in observations:
        if y_min <= item.y <= y_max and _compact(item.text) == wanted:
            return item
    return None


def _find_search_target(
    observations: Iterable[OCRObservation],
    target: str,
    *,
    is_group: bool = False,
) -> OCRObservation | None:
    """找搜索结果中的目标；群聊允许成员数后缀和长名称截断。"""

    wanted = _compact_name(target) if is_group else _compact(target)
    selected = [item for item in observations if 0.03 <= item.y <= 0.82]
    selected.sort(key=lambda item: (item.y, item.x))
    lines: list[list[OCRObservation]] = []
    for item in selected:
        if not lines or abs(item.y - lines[-1][0].y) > 0.045:
            lines.append([item])
        else:
            lines[-1].append(item)

    candidates: list[tuple[int, float, OCRObservation]] = []
    for line in lines:
        line.sort(key=lambda item: item.x)
        for start in range(len(line)):
            combined = ""
            for end in range(start, len(line)):
                combined += line[end].text
                value = _compact_name(combined) if is_group else _compact(combined)
                score = 0
                if value == wanted:
                    score = 4
                elif not is_group and value.endswith(wanted) and len(value) - len(wanted) <= 2:
                    score = 3
                elif is_group:
                    comparable = min(len(value), len(wanted))
                    ratio = comparable / max(len(value), len(wanted), 1)
                    truncated = any(mark in combined for mark in "…⋯·.")
                    if (
                        len(value) >= 6
                        and ratio >= (0.50 if truncated else 0.65)
                        and (wanted.startswith(value) or value.startswith(wanted))
                    ):
                        score = 2
                if score:
                    group = line[start : end + 1]
                    x_min = min(item.x for item in group)
                    y_min = min(item.y for item in group)
                    x_max = max(item.x + item.width for item in group)
                    y_max = max(item.y + item.height for item in group)
                    candidates.append(
                        (
                            score,
                            -y_min,
                            OCRObservation(combined, x_min, y_min, x_max - x_min, y_max - y_min),
                        )
                    )
                if len(value) > len(wanted) + 4:
                    break
    if not candidates:
        return None
    return max(candidates, key=lambda item: (item[0], item[1]))[2]


def _sidebar_fingerprint(observations: Iterable[OCRObservation]) -> tuple[str, ...]:
    """提取当前可见会话列表指纹，用于判断滚轮是否真的翻动。"""

    visible = [
        (_compact_name(item.text), round(item.y, 2))
        for item in observations
        if 0.10 <= item.x <= 0.40 and 0.05 <= item.y <= 0.97 and _compact_name(item.text)
    ]
    visible.sort(key=lambda item: (item[1], item[0]))
    return tuple(f"{text}@{y:.2f}" for text, y in visible)


def _has_name_search_overlay(observations: Iterable[OCRObservation]) -> bool:
    labels = {_compact(item.text) for item in observations
              if 0.10 <= item.x <= 0.55 and 0.05 <= item.y <= 0.35}
    # Identify an existing result panel, never open search to discover one.
    return "联系人" in labels and "搜索网络结果" in labels


def _find_sidebar_target(observations: Iterable[OCRObservation], target: str, *, x_max=0.32,
                         glyph_variants=False) -> OCRObservation | None:
    """Match a unique full name in the sidebar, never a prefix or right header."""
    normalize = _ocr_name_key if glyph_variants else _compact_name
    wanted = normalize(target)
    if not wanted:
        return None
    selected = sorted((item for item in observations
                       if 0.065 <= item.x <= x_max and 0.08 <= item.y <= 0.97),
                      key=lambda item: (item.y, item.x))
    lines = []
    for item in selected:
        if not lines or abs(item.y - lines[-1][0].y) > 0.015:
            lines.append([item])
        else:
            lines[-1].append(item)
    matches = []
    for line in lines:
        line.sort(key=lambda item: item.x)
        found = None
        for start in range(len(line)):
            item = line[start]
            if wanted == normalize(item.text):
                found = OCRObservation(target, item.x, item.y, item.width, item.height)
            combined = ''
            for end in range(start, len(line)):
                combined += line[end].text
                if normalize(combined) == wanted:
                    group = line[start:end + 1]
                    left = min(item.x for item in group)
                    top = min(item.y for item in group)
                    found = OCRObservation(target, left, top,
                        max(item.x + item.width for item in group) - left,
                        max(item.y + item.height for item in group) - top)
        if found is not None:
            matches.append(found)
    return matches[0] if len(matches) == 1 else None


def _contains_text(
    observations: Iterable[OCRObservation],
    target: str,
    *,
    x_min: float = 0.0,
    x_max: float = 1.0,
    y_min: float = 0.0,
    y_max: float = 1.0,
) -> bool:
    wanted = _compact(target)
    if not wanted:
        return False
    selected = [
        item
        for item in observations
        if x_min <= item.x <= x_max and y_min <= item.y <= y_max
    ]
    selected.sort(key=lambda item: (item.y, item.x))
    observed = _compact(" ".join(item.text for item in selected))
    if wanted in observed:
        return True

    # Vision 可能漏掉括号、逗号等标点。仅在去除标点后仍完整包含目标时
    # 通过，避免单个短词误判为已粘贴成功。
    wanted_core = "".join(
        char for char in _without_emoji(wanted)
        if char.isalnum() or "\u4e00" <= char <= "\u9fff"
    )
    observed_core = "".join(char for char in observed if char.isalnum() or "\u4e00" <= char <= "\u9fff")
    return bool(wanted_core and wanted_core in observed_core)


def _find_send_button(observations: Iterable[OCRObservation]) -> OCRObservation | None:
    """只在窗口右下输入区寻找精确的“发送”按钮文字。"""

    candidates = [
        item
        for item in observations
        if 0.60 <= item.y <= 0.99
        and 0.55 <= item.x <= 0.99
        and _compact(item.text).endswith("发送")
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda item: (item.x, item.y))


def _input_region_from_button(button: OCRObservation) -> tuple[float, float, float, float]:
    """根据发送按钮 OCR 框推导输入编辑器的相对区域。"""

    # 输入框在发送按钮左侧、上方；使用按钮实际位置而非窗口固定比例。
    x_min = max(0.20, button.x - 0.66)
    x_max = min(0.95, button.x + 0.02)
    y_min = max(0.45, button.y - 0.30)
    y_max = min(0.99, button.y + 0.01)
    return x_min, x_max, y_min, y_max


def _find_filehelper_send_button(observations: Iterable[OCRObservation]) -> OCRObservation | None:
    labels = {"发送", "发送(s)", "发送（s）", "send", "send(s)"}
    candidates = [item for item in observations
                  if 0.55 <= item.x and item.x + item.width <= 1
                  and 0.85 <= item.y and item.y + item.height <= 1
                  and _compact(item.text) in labels]
    return candidates[0] if len(candidates) == 1 else None


class WeChatSender:
    """带目标会话确认的微信文字发送器。"""

    # 微信的滚轮事件按“行”计数。实测 10 行通常只移动一个会话，
    # 因此每次滚动 35 行，约前进 3～4 个会话，同时仍保留足够的可见
    # 列表重叠，避免目标落在两次 OCR 之间。每一步都会重新 OCR，目标
    # 出现即停止，右侧标题复核仍是发送前的硬门槛。
    _SIDEBAR_SCROLL_STEP = 35
    _SIDEBAR_SCROLL_DELTAS = (_SIDEBAR_SCROLL_STEP,) * 8 + (-_SIDEBAR_SCROLL_STEP,) * 16

    def __init__(
        self,
        *,
        repo_dir: str | Path | None = None,
        settle_seconds: float = 0.8,
        quiet_mode: bool = True,
        only_when_user_idle: bool = True,
        user_idle_seconds: float = 1.5,
        allow_frontmost_switch: bool = True,
        deferred_retry_seconds: float = 15.0,
    ) -> None:
        root = Path(repo_dir) if repo_dir else Path(__file__).resolve().parents[1]
        self._ocr_binary = root / ".build" / "vision-ocr"
        self._click_binary = root / ".build" / "mouse-click"
        self._scroll_binary = root / ".build" / "mouse-scroll"
        self._mouse_state_binary = root / ".build" / "mouse-state"
        self._settle_seconds = settle_seconds
        self._failure_dir = root / "var" / "wechat-sender-failures"
        self._lock_path = root / "var" / "wechat-sender.lock"
        self._quiet_mode = quiet_mode
        self._only_when_user_idle = only_when_user_idle
        self._user_idle_seconds = max(0.0, float(user_idle_seconds))
        self._allow_frontmost_switch = allow_frontmost_switch
        self._deferred_retry_seconds = max(1.0, float(deferred_retry_seconds))
        self._filehelper_search_first = False
        self._filehelper_current_only = False
        self._filehelper_visible_target = None
        self._region_ocr_binary = None
        self._window_probe_binary = None
        self._navigation_words = ()
        self._sidebar_right = 0.34

    def _probe_window(self, bounds, delta=None):
        args = [str(self._window_probe_binary), json.dumps([bounds.x, bounds.y, bounds.width, bounds.height])]
        if delta is not None:
            args.append(str(delta))
        try:
            result = subprocess.run(args, capture_output=True, text=True, timeout=3, check=False)
            state = json.loads(result.stdout)
            if (result.returncode or state.get("ok") is not True
                    or type(state.get("window_id")) is not int or state["window_id"] <= 0
                    or type(state.get("foreground")) is not bool
                    or type(state.get("capture_active")) is not bool
                    or type(state.get("sharing")) is not int):
                raise ValueError("invalid window state")
            return state
        except (OSError, subprocess.TimeoutExpired, ValueError, TypeError, AttributeError) as exc:
            raise SenderError("微信窗口无法核对，没有继续操作", code="wechat_capture_unavailable", phase="capture") from exc

    def _capture(self, bounds, path):
        if self._window_probe_binary is None:
            return _screenshot(bounds, path)
        state = self._probe_window(bounds)
        if not state["foreground"]:
            raise SenderError("读取画面时微信已不在前台", code="wechat_capture_interrupted", phase="capture")
        if state["capture_active"]:
            raise SenderError("微信已有截图操作，稍后重新读取", defer_retry=True, retry_after=1,
                              code="wechat_capture_busy", phase="capture")
        opened = False
        window_id = state["window_id"]
        try:
            if state["sharing"] == 0:
                # WeChat makes its own window readable while its built-in
                # screenshot UI is active. Capture that exact window texture,
                # excluding the dim overlay/magnifier, then cancel the UI.
                _run_osascript('''tell application "System Events"
tell process "WeChat"
if not frontmost then error number -128
key code 0 using {control down, command down}
end tell
end tell''')
                opened = True
                time.sleep(0.12)
                for attempt in range(3):
                    state = self._probe_window(bounds)
                    if state["sharing"] == 1 and state["capture_active"]:
                        break
                    time.sleep(0.04)
                else:
                    raise SenderError("未能读到微信自身画面，不再盲目滚动", code="wechat_capture_unavailable", phase="capture")
            if not state["foreground"] or state["window_id"] != window_id:
                raise SenderError("读取时微信窗口发生变化", code="wechat_capture_interrupted", phase="capture")
            try:
                result = subprocess.run(["/usr/sbin/screencapture", "-x", "-o", "-l", str(window_id), str(path)],
                                        capture_output=True, text=True, timeout=5, check=False)
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise SenderError("无法读取微信窗口画面", code="wechat_capture_unavailable", phase="capture") from exc
            if result.returncode or not path.exists() or path.stat().st_size == 0:
                raise SenderError("微信窗口画面未返回", code="wechat_capture_unavailable", phase="capture")
        finally:
            if opened:
                cleanup = self._probe_window(bounds)
                if cleanup["capture_active"]:
                    if not cleanup["foreground"]:
                        raise SenderError("截图期间前台发生变化，已停止", code="wechat_capture_interrupted", phase="capture")
                    _run_osascript('''tell application "System Events"
tell process "WeChat"
if not frontmost then error number -128
key code 53
end tell
end tell''')
                    for attempt in range(8):
                        final = self._probe_window(bounds)
                        if not final.get("overlay_present", final["capture_active"]):
                            break
                        time.sleep(0.06)
                    else:
                        raise SenderError("微信截图尚未退出，暂不点击会话", defer_retry=True, retry_after=1,
                                          code="wechat_capture_busy", phase="capture")

    def _pane_ocr(self, image, mode):
        if self._region_ocr_binary is None:
            return _ocr(image, self._ocr_binary)
        result = _ocr(image, self._region_ocr_binary, mode=mode, words=self._navigation_words)
        if result.sidebar_right is not None and 0.19 <= result.sidebar_right <= 0.50:
            self._sidebar_right = result.sidebar_right
        return result

    def _user_idle_for(self) -> float | None:
        if not self._mouse_state_binary.is_file() or not os.access(self._mouse_state_binary, os.X_OK):
            return None
        try:
            result = subprocess.run(
                [str(self._mouse_state_binary), "idle"],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
            if result.returncode != 0:
                return None
            return float(result.stdout.strip())
        except (OSError, subprocess.TimeoutExpired, ValueError):
            return None

    def _ensure_user_idle(self, stage: str) -> None:
        if not self._quiet_mode or not self._only_when_user_idle:
            return
        idle_for = self._user_idle_for()
        if idle_for is None:
            # A missing helper is a hard failure: silently switching to the
            # foreground would defeat the user's explicit quiet-send choice.
            raise SenderError("无法确认用户空闲状态，请重新构建 macOS 辅助程序")
        if idle_for + 0.05 < self._user_idle_seconds:
            raise DeferredSendError(
                f"{stage}检测到用户正在操作电脑（空闲 {idle_for:.1f} 秒）",
                retry_after=self._deferred_retry_seconds,
            )

    def _can_restore_user_state(self) -> bool:
        if not self._quiet_mode or not self._only_when_user_idle:
            return True
        idle_for = self._user_idle_for()
        return idle_for is not None and idle_for + 0.05 >= self._user_idle_seconds

    def _click(self, bounds: WindowBounds) -> None:
        if not self._click_binary.is_file() or not os.access(self._click_binary, os.X_OK):
            raise SenderError("找不到鼠标辅助程序，请先运行 build-macos-helpers.sh")
        # 输入区位于微信主窗口下方约 90% 处；坐标基于实时窗口位置和尺寸，
        # 不依赖固定屏幕分辨率或用户的窗口摆放位置。
        x = bounds.x + int(bounds.width * 0.68)
        y = bounds.y + int(bounds.height * 0.91)
        self._click_point(x, y, "微信输入区")

    def _click_point(self, x: int, y: int, label: str) -> None:
        self._ensure_user_idle(f"点击{label}前")
        if self._window_probe_binary is not None:
            self._probe_window(_window_bounds(), f"click:{x}:{y}")
            return
        try:
            result = subprocess.run(
                [str(self._click_binary), str(x), str(y)],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise SenderError(f"无法点击{label}") from exc
        if result.returncode != 0:
            raise SenderError(f"无法点击{label}，请检查辅助功能权限")

    def _scroll_sidebar(self, bounds: WindowBounds, delta: int) -> None:
        """在左侧列表发送独立滚轮事件，不用按住鼠标拖动列表。"""

        self._ensure_user_idle("滚动会话列表前")
        if self._window_probe_binary is not None:
            self._probe_window(bounds, delta)
            return
        if not self._scroll_binary.is_file() or not os.access(self._scroll_binary, os.X_OK):
            raise SenderError("找不到滚动辅助程序，请先运行 build-macos-helpers.sh")
        x = bounds.x + int(bounds.width * 0.20)
        y = bounds.y + int(bounds.height * 0.55)
        try:
            result = subprocess.run(
                [str(self._scroll_binary), str(x), str(y), str(delta)],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise SenderError("无法滚动微信会话列表") from exc
        if result.returncode != 0:
            raise SenderError("无法滚动微信会话列表，请检查辅助功能权限")

    def _save_failure_artifact(
        self,
        image: Path,
        ocr_result: OCRResult,
        *,
        target_name: str,
        reason: str,
    ) -> None:
        """保留最近失败的窗口截图和 OCR 元数据，便于定位布局差异。"""

        try:
            self._failure_dir.mkdir(parents=True, exist_ok=True)
            os.chmod(self._failure_dir, 0o700)
            stamp = time.strftime("%Y%m%d-%H%M%S")
            prefix = self._failure_dir / f"{stamp}-{int(time.time() * 1000) % 1000:03d}"
            shutil.copy2(image, prefix.with_suffix(".png"))
            payload = {
                "target_name": target_name,
                "reason": reason,
                "width": ocr_result.width,
                "height": ocr_result.height,
                "observations": [item.__dict__ for item in ocr_result.observations],
            }
            prefix.with_suffix(".json").write_text(
                json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            os.chmod(prefix.with_suffix(".json"), 0o600)
            logger.info("已保存发送诊断截图：%s.png", prefix)
        except OSError:
            logger.debug("保存发送诊断截图失败", exc_info=True)

    def _confirm_target_title(self, bounds: WindowBounds, target_name: str, phase: str) -> None:
        """只接受窗口顶部的精确标题，避免正文中的同名文字造成错会话。"""

        if self._manual_nonce_active() and target_name == "文件传输助手":
            # The owner explicitly opens this conversation before startup.
            # Only a random internal nonce can use this bootstrap route; the
            # same-account FileHelper database echo is its recipient proof.
            # Real chat content never inherits this exception.
            _window_bounds(reference=bounds)
            if _frontmost_process() != "WeChat":
                raise SenderError("校验时微信已不在前台，没有发送", code="wechat_not_frontmost", phase="frontmost")
            return

        for attempt in range(2):
            with tempfile.TemporaryDirectory(prefix="wxauto-title-") as temp_dir:
                image = Path(temp_dir) / "title.png"
                self._capture(bounds, image)
                title_ocr = self._pane_ocr(image, "title")
                matched = has_filehelper_title(title_ocr.observations, x_min=self._sidebar_right if self._region_ocr_binary else .30) if (
                    self._filehelper_search_first and target_name == "文件传输助手") else _has_exact(
                    title_ocr.observations,
                    target_name,
                    x_min=self._sidebar_right if self._region_ocr_binary else 0.30,
                    x_max=0.90,
                    y_min=0.0,
                    y_max=0.20,
                    glyph_variants=self._region_ocr_binary is not None,
                )
                if matched:
                    return
                if attempt == 0:
                    time.sleep(0.25)
                    continue
                self._save_failure_artifact(
                    image,
                    title_ocr,
                    target_name=target_name,
                    reason=f"{phase}未确认顶部会话标题",
                )
        raise SenderError(f"{phase}未确认到目标标题，已放弃发送", code="title_not_confirmed", phase="title")

    def _sidebar_snapshot(
        self, bounds: WindowBounds, target_name: str
    ) -> tuple[OCRObservation | None, tuple[str, ...]]:
        with tempfile.TemporaryDirectory(prefix="wxauto-sidebar-") as temp_dir:
            image = Path(temp_dir) / "sidebar.png"
            self._capture(bounds, image)
            sidebar_ocr = self._pane_ocr(image, "sidebar")
            folded = [item for item in sidebar_ocr.observations
                      if _compact(item.text) in {"折叠的聊天", "foldedchats"}
                      and 0.075 <= item.y <= 0.16 and item.x < self._sidebar_right]
            if len(folded) == 1:
                header = folded[0]
                self._click_point(bounds.x + int(header.x * bounds.width) - 15,
                                  bounds.y + int((header.y + header.height / 2) * bounds.height),
                                  "返回主会话列表")
                self._scroll_sidebar(bounds, 12000 if self._window_probe_binary is not None else 1200)
                time.sleep(0.18)
                bounds = _window_bounds(reference=bounds)
                self._capture(bounds, image)
                sidebar_ocr = self._pane_ocr(image, "sidebar")
            if _has_name_search_overlay(sidebar_ocr.observations):
                self._ensure_user_idle("退出残留搜索结果前")
                _run_osascript(_FILEHELPER_CLOSE_SEARCH)
                time.sleep(0.25)
                bounds = _window_bounds(reference=bounds)
                self._capture(bounds, image)
                sidebar_ocr = self._pane_ocr(image, "sidebar")
                if _has_name_search_overlay(sidebar_ocr.observations):
                    raise SenderError(
                        "搜索浮层尚未关闭，保留待发消息，稍后重试左侧列表",
                        defer_retry=True, retry_after=self._deferred_retry_seconds,
                        code="sidebar_overlay_pending", phase="sidebar")
        return (
            _find_sidebar_target(sidebar_ocr.observations, target_name,
                                 x_max=self._sidebar_right if self._region_ocr_binary else 0.32,
                                 glyph_variants=self._region_ocr_binary is not None),
            _sidebar_fingerprint(sidebar_ocr.observations),
        )

    def _is_current_target(self, bounds: WindowBounds, target_name: str) -> bool:
        """如果右侧已经是目标会话，避免为了再次定位而打开搜索浮层。"""

        try:
            with tempfile.TemporaryDirectory(prefix="wxauto-current-title-") as temp_dir:
                image = Path(temp_dir) / "current-title.png"
                self._capture(bounds, image)
                title_ocr = self._pane_ocr(image, "title")
            if self._filehelper_search_first and target_name == "文件传输助手":
                visible = _find_sidebar_target(title_ocr.observations, target_name)
                # Unlike the generic sidebar route, no truncated name is enough
                # for this fixed built-in target.
                self._filehelper_visible_target = (bounds, visible) if (
                    visible is not None and _compact_name(visible.text) == _compact_name(target_name)
                ) else None
            if self._filehelper_search_first and target_name == "文件传输助手":
                return has_filehelper_title(title_ocr.observations, x_min=self._sidebar_right if self._region_ocr_binary else .30)
            return _has_exact(
                title_ocr.observations,
                target_name,
                x_min=self._sidebar_right if self._region_ocr_binary else 0.30,
                x_max=0.90,
                y_min=0.0,
                y_max=0.20,
                glyph_variants=self._region_ocr_binary is not None,
            )
        except SenderError as exc:
            if exc.code.startswith("wechat_capture_"):
                raise
            return False

    def _open_filehelper_direct(self, bounds: WindowBounds) -> bool:
        """Use the already-read visible row or an exact existing native menu."""
        visible, self._filehelper_visible_target = self._filehelper_visible_target, None
        if visible is not None and visible[0] == bounds:
            anchor = _window_bounds(reference=bounds)
            item = visible[1]
            self._click_point(anchor.x + int((item.x + item.width / 2) * anchor.width),
                              anchor.y + int((item.y + item.height / 2) * anchor.height), "文件助手会话")
            try:
                self._confirm_target_title(_window_bounds(reference=anchor), "文件传输助手", "进入文件助手后")
                return True
            except SenderError as exc:
                if exc.code != "title_not_confirmed" or exc.send_attempted:
                    raise
        self._ensure_user_idle("打开文件助手前")
        anchor = _window_bounds(reference=bounds)
        try:
            opened = _run_osascript(_OPEN_FILEHELPER_MENU, timeout=3,
                args=tuple(str(value) for value in
                           (anchor.window_index or 1, anchor.x, anchor.y, anchor.width, anchor.height)))
        except SenderError:
            # An unavailable native menu is not a supported shortcut; use the
            # existing anchored search instead, with its normal title checks.
            return False
        if opened.strip() != "opened":
            return False
        try:
            self._confirm_target_title(_window_bounds(reference=anchor), "文件传输助手", "菜单打开文件助手后")
            return True
        except SenderError as exc:
            if exc.code != "title_not_confirmed" or exc.send_attempted:
                raise
            return False

    def _click_sidebar_target(self, bounds: WindowBounds, target_name: str) -> bool:
        # Always begin at the first pinned row. New ordinary conversations
        # rise immediately below pinned chats, so inspect the top before any
        # downward pages. Never resume at an unrelated old scroll position.
        if self._window_probe_binary is not None:
            page = max(65, int((bounds.height - 55) * 0.70))
            top, downward = 12000, (-page,) * 4
        else:
            top = 1200
            downward = tuple(d for d in self._SIDEBAR_SCROLL_DELTAS if d < 0)
        self._scroll_sidebar(bounds, top)
        time.sleep(0.18)
        bounds = _window_bounds(reference=bounds)
        previous_fingerprint: tuple[str, ...] | None = None
        unchanged_by_direction: dict[int, int] = {1: 0, -1: 0}
        blocked_directions = set()
        for attempt, delta in enumerate((None, *downward)):
            if attempt and delta is not None:
                if (1 if delta > 0 else -1) in blocked_directions:
                    continue
                try:
                    self._scroll_sidebar(bounds, delta)
                except SenderError as exc:
                    if exc.code.startswith("wechat_capture_"):
                        raise
                    logger.debug("滚动会话列表失败", exc_info=True)
                    return False
                time.sleep(0.35)
                try:
                    bounds = _window_bounds(reference=bounds)
                except SenderError:
                    return False

            target, fingerprint = self._sidebar_snapshot(bounds, target_name)
            if delta is not None and fingerprint and fingerprint == previous_fingerprint:
                direction = 1 if delta > 0 else -1
                unchanged_by_direction[direction] += 1
                if unchanged_by_direction[direction] >= 2:
                    blocked_directions.add(direction)
                    logger.info("会话列表在当前方向已到边界")
                    continue
            elif delta is not None:
                unchanged_by_direction[1 if delta > 0 else -1] = 0
            previous_fingerprint = fingerprint
            if target is None:
                continue
            # 点击会话名称所在行的稳定区域，不在头像上按压，也不拖动。
            click_ratio = target.x + min(target.width / 2, 0.04)
            click_x = bounds.x + int(click_ratio * bounds.width)
            click_y = bounds.y + int((target.y + target.height / 2) * bounds.height)
            self._click_point(click_x, click_y, "左侧会话列表")
            # 列表 OCR 可能只看到了群名长前缀。点击后重新截图右侧标题，
            # 只有完整标题匹配才算选中了目标；失败也不打开搜索。
            time.sleep(0.25)
            after_click_bounds = _window_bounds(reference=bounds)
            try:
                self._confirm_target_title(after_click_bounds, target_name, "从顶部列表进入后")
                return True
            except SenderError as exc:
                if exc.code != "title_not_confirmed":
                    raise
            # A preview can contain another peer's name, or a new arrival can
            # reorder rows between capture and click. Never type in that chat;
            # inspect the next overlapping page instead of retrying this row.
            logger.warning("左侧候选行标题不符，继续向下检查：%s", target_name)
        return False

    def _input_click_candidates(self, bounds: WindowBounds) -> list[tuple[int, int]]:
        """从实际发送按钮位置推导输入区点击点，兼容窗口移动、缩放和多屏。"""

        try:
            with tempfile.TemporaryDirectory(prefix="wxauto-layout-") as temp_dir:
                image = Path(temp_dir) / "layout.png"
                self._capture(bounds, image)
                layout_ocr = _ocr(image, self._ocr_binary)
            button = _find_send_button(layout_ocr.observations)
        except SenderError:
            button = None
        if button is not None:
            # 发送按钮左侧是编辑器，向左约 18% 窗口宽度取安全点击点。
            x_ratio = max(0.32, min(0.78, button.x - 0.18))
            y_ratio = max(0.60, min(0.92, button.y - 0.08))
            return [(bounds.x + int(bounds.width * x_ratio), bounds.y + int(bounds.height * y_ratio))]
        # 只有按钮 OCR 暂时不可用时才退回少量相对候选点。
        return [
            (bounds.x + int(bounds.width * x_ratio), bounds.y + int(bounds.height * y_ratio))
            for x_ratio, y_ratio in ((0.62, 0.84), (0.68, 0.88), (0.58, 0.90))
        ]

    def _paste_and_confirm(self, bounds: WindowBounds, target_name: str, text: str) -> None:
        if self._filehelper_search_first and target_name == "文件传输助手":
            return self._paste_filehelper_and_confirm(bounds, text)
        # 每次根据当前窗口截图重新估计输入区，窗口移动到外接显示器也不影响。
        for click_x, click_y in self._input_click_candidates(bounds):
            self._confirm_target_title(bounds, target_name, "粘贴前")
            self._click_point(click_x, click_y, "微信输入区")
            _run_osascript(_CLEAR_INPUT)
            _clipboard_write(text)
            _run_osascript(_PASTE_ONLY)
            time.sleep(0.35)
            readback = verify_input(text, write=_clipboard_write, read=_clipboard_read,
                                    run=_run_osascript,
                                    frontmost=lambda: _run_osascript(_GET_FRONTMOST_PROCESS, timeout=5))
            if readback is Readback.MATCHED:
                return
            if readback is Readback.NOT_FRONTMOST:
                raise SenderError("核对输入时微信已不在前台，已停止", code="wechat_not_frontmost", phase="copy_input")
            if readback is Readback.MISMATCH:
                raise SenderError("输入框实际文字与待发送文字不同，已停止", code="input_readback_mismatch", phase="copy_input")
            with tempfile.TemporaryDirectory(prefix="wxauto-ocr-") as temp_dir:
                image = Path(temp_dir) / "draft.png"
                self._capture(bounds, image)
                draft_ocr = _ocr(image, self._ocr_binary)
                # 回复后缀较长时，微信可能把输入内容折成多行；输入区
                # 只要完整包含目标文本即可，联系人标题此前已单独确认。
                button = _find_send_button(draft_ocr.observations)
                if button is not None:
                    x_min, x_max, y_min, y_max = _input_region_from_button(button)
                else:
                    x_min, x_max, y_min, y_max = 0.25, 0.95, 0.60, 0.99
                if _contains_text(
                    draft_ocr.observations,
                    text,
                    x_min=x_min,
                    x_max=x_max,
                    y_min=y_min,
                    y_max=y_max,
                ):
                    return
                self._save_failure_artifact(
                    image,
                    draft_ocr,
                    target_name=target_name,
                    reason="根据发送按钮推导的输入区未识别完整回复",
                )
        raise SenderError("回复未确认进入输入区，已放弃发送", code="input_text_not_confirmed", phase="input_verify")

    def _filehelper_input_candidates(self, bounds: WindowBounds) -> list[tuple[int, int]]:
        if self._manual_nonce_active():
            return [(bounds.x + int(0.60 * bounds.width), bounds.y + int(y * bounds.height))
                    for y in (0.94, 0.90, 0.86)]
        with tempfile.TemporaryDirectory(prefix="wxauto-helper-layout-") as temporary:
            image = Path(temporary) / "layout.png"
            self._capture(bounds, image)
            layout = _ocr(image, self._ocr_binary)
        button = _find_filehelper_send_button(layout.observations)
        ratios = []
        if button is not None:
            x = max(0.42, min(0.78, button.x - 0.18))
            ratios.extend((x, max(0.62, min(0.96, button.y - delta))) for delta in (0.025, 0.06))
        # A short editor can lie entirely below the old .84 candidate. Begin
        # near its bottom, and probe without deleting or pasting any text.
        ratios.extend(((0.60, 0.94), (0.60, 0.90), (0.60, 0.86)))
        return list(dict.fromkeys((bounds.x + int(x * bounds.width), bounds.y + int(y * bounds.height))
                                 for x, y in ratios))

    def _paste_filehelper_and_confirm(self, bounds: WindowBounds, text: str) -> None:
        self._ensure_user_idle("文件助手输入前")
        bounds = _window_bounds(reference=bounds)
        self._confirm_target_title(bounds, "文件传输助手", "定位输入框前")
        if not self._filehelper_current_only:
            _run_osascript(_FILEHELPER_CLOSE_SEARCH)
            bounds = _window_bounds(reference=bounds)
            self._confirm_target_title(bounds, "文件传输助手", "收起搜索后")
        print("文件助手：会话已确认，正在定位底部输入框…", flush=True)
        candidates = self._filehelper_input_candidates(bounds)
        for ordinal, (x, y) in enumerate(candidates, 1):
            current = _window_bounds(reference=bounds)
            self._confirm_target_title(current, "文件传输助手", "填写校验码前")
            self._click_point(x, y, "文件助手输入框")
            state = probe_filehelper_input(text, write=_clipboard_write, read=_clipboard_read,
                run=_run_osascript, frontmost=lambda: _run_osascript(_GET_FRONTMOST_PROCESS, timeout=5))
            if state is FileHelperInputState.NOT_FRONTMOST:
                raise SenderError("输入探测时微信已不在前台", code="wechat_not_frontmost", phase="input")
            if state is FileHelperInputState.OTHER_TEXT:
                # This may be selected chat history or an existing real draft.
                # Try another focus point without deleting/replacing its text.
                print(f"文件助手：输入位置 {ordinal} 尚未确认，未改动已有文字。", flush=True)
                continue
            if state is not FileHelperInputState.MATCHED:
                self._ensure_user_idle("填写文件助手校验码前")
                self._confirm_target_title(_window_bounds(reference=bounds), "文件传输助手", "粘贴校验码前")
                _clipboard_write(text)
                # Only a complete previous internal nonce may be replaced.
                # Empty/unavailable controls receive a plain paste, no Delete.
                replace = _FILEHELPER_PASTE_REPLACE if self._filehelper_current_only else _PASTE_ONLY
                script = replace if state is FileHelperInputState.INTERNAL_DRAFT else _FILEHELPER_PASTE_INSERT
                _run_osascript(script)
                time.sleep(0.2)
            readback = verify_input(text, write=_clipboard_write, read=_clipboard_read,
                run=_run_osascript, frontmost=lambda: _run_osascript(_GET_FRONTMOST_PROCESS, timeout=5))
            if readback is Readback.MATCHED:
                print("文件助手：已从输入框读回完整校验码。", flush=True)
                return
            if readback is Readback.NOT_FRONTMOST:
                raise SenderError("核对输入时微信已不在前台", code="wechat_not_frontmost", phase="copy_input")
            if readback is Readback.MISMATCH:
                raise SenderError("校验码输入回读不一致，没有发送", code="input_readback_mismatch", phase="copy_input")
            # A broad screenshot can contain history or another real draft
            # with this nonce appended. Require an exact fresh editor copy.
            raise SenderError("无法确认校验码已进入输入框，没有发送", code="filehelper_input_unverified", phase="input_verify")
        raise SenderError("文件助手输入位置尚未确认；已有非校验文字未覆盖", code="filehelper_input_occupied", phase="input")

    def _send_filehelper_once(self, bounds: WindowBounds, text: str) -> None:
        """One send action; only the account-bound database echo proves success."""
        current = _window_bounds(reference=bounds)
        self._confirm_target_title(current, "文件传输助手", "发送校验码前")
        button = None
        if not self._manual_nonce_active():
            with tempfile.TemporaryDirectory(prefix="wxauto-helper-send-") as temporary:
                image = Path(temporary) / "send.png"
                self._capture(current, image)
                button = _find_filehelper_send_button(_ocr(image, self._ocr_binary).observations)
        state = verify_input(text, write=_clipboard_write, read=_clipboard_read,
            run=_run_osascript, frontmost=lambda: _run_osascript(_GET_FRONTMOST_PROCESS, timeout=5))
        if state is not Readback.MATCHED:
            code = "wechat_not_frontmost" if state is Readback.NOT_FRONTMOST else "filehelper_input_unverified"
            raise SenderError("发送前无法再次确认完整校验码，没有发送", code=code, phase="copy_input")
        self._ensure_user_idle("发送快捷键前")
        if button is not None:
            try:
                self._click_point(current.x + int((button.x + button.width / 2) * current.width),
                                  current.y + int((button.y + button.height / 2) * current.height), "微信发送按钮")
            except DeferredSendError:
                raise  # The physical-idle guard runs before the click command.
            except SenderError as exc:
                raise SenderError("已尝试点击校验码发送按钮", send_attempted=True,
                                  code="send_result_unconfirmed", phase="send_button") from exc
        else:
            try:
                _run_osascript('''
tell application "System Events"
    tell process "WeChat"
        if not frontmost then error number -128
        key code 36
    end tell
end tell
''')
            except SenderError as exc:
                raise SenderError("已尝试发送校验码", send_attempted=True,
                                  code="send_result_unconfirmed", phase="send_return") from exc
        # A newly sent nonce may now appear in the history. Do not mistake it
        # for a remaining draft and trigger a second send through OCR.
        print("文件助手：已执行一次发送操作，正在核对同账号记录…", flush=True)

    def _draft_present(self, bounds: WindowBounds, text: str) -> bool | None:
        """返回输入区是否仍有回复；None 表示截图/OCR 无法安全判断。"""

        try:
            with tempfile.TemporaryDirectory(prefix="wxauto-send-check-") as temp_dir:
                image = Path(temp_dir) / "after-send.png"
                self._capture(bounds, image)
                result = _ocr(image, self._ocr_binary)
            button = _find_send_button(result.observations)
            if button is None:
                return None
            x_min, x_max, y_min, y_max = _input_region_from_button(button)
            return _contains_text(
                result.observations,
                text,
                x_min=x_min,
                x_max=x_max,
                y_min=y_min,
                y_max=y_max,
            )
        except SenderError:
            logger.warning("发送后无法通过 OCR 判断输入区是否清空")
            return None

    def _post_send_check(self, bounds: WindowBounds, text: str) -> bool | None:
        """发送动作后延迟复查；复查只用于记录，不决定是否重发。"""

        last_status: bool | None = None
        for attempt, pause in enumerate((0.35, 0.55, 0.85), start=1):
            time.sleep(pause)
            last_status = self._draft_present(bounds, text)
            if last_status is False:
                logger.info("发送动作后已确认输入框清空（第 %d 次复查）", attempt)
                return False
            if last_status is True:
                logger.info("发送动作后第 %d 次复查仍识别到输入内容", attempt)
            else:
                logger.info("发送动作后第 %d 次复查暂时无法判断输入区", attempt)
        logger.warning("发送动作已执行，但界面清空状态未确认；不会自动重发")
        return last_status

    def _click_send_button(self, bounds: WindowBounds, target_name: str, text: str) -> None:
        with tempfile.TemporaryDirectory(prefix="wxauto-button-") as temp_dir:
            image = Path(temp_dir) / "button.png"
            self._capture(bounds, image)
            button_ocr = _ocr(image, self._ocr_binary)
            button = _find_send_button(button_ocr.observations)
            if button is None:
                self._save_failure_artifact(
                    image,
                    button_ocr,
                    target_name=target_name,
                    reason="回车后未识别到右下角发送按钮",
                )
                raise SenderError("回车未发送且未识别到发送按钮", send_attempted=True, code="send_button_missing", phase="send_button")
            click_x = bounds.x + int((button.x + button.width / 2) * bounds.width)
            click_y = bounds.y + int((button.y + button.height / 2) * bounds.height)
        try:
            self._confirm_target_title(bounds, target_name, "点击发送按钮前")
            self._click_point(click_x, click_y, "微信发送按钮")
        except SenderError as exc:
            raise SenderError(str(exc), send_attempted=True) from exc
        logger.info("发送按钮已点击，已确认发送动作")
        self._post_send_check(bounds, text)
        logger.info("回车未生效，已改用微信发送按钮完成发送")

    def _search_queries(self, target_name: str, is_group: bool) -> tuple[str, ...]:
        if self._filehelper_search_first and not is_group and target_name == "文件传输助手":
            # The user sees a Chinese built-in function result. Switching to
            # an internal English ID discards that result instead of opening it.
            return (target_name,)
        if not is_group:
            return (target_name,)
        compact = "".join(target_name.split())
        prefix = compact[: max(6, min(10, len(compact)))]
        return tuple(dict.fromkeys((target_name, prefix)))

    def _search_and_select(
        self, bounds: WindowBounds, target_name: str, *, is_group: bool
    ) -> bool:
        """搜索只作为列表兜底；群聊失败时再尝试足够长的名称前缀。"""

        for query in self._search_queries(target_name, is_group):
            anchor = _window_bounds(reference=bounds)
            _run_osascript(_ACTIVATE_AND_SEARCH, args=tuple(str(value) for value in
                (anchor.window_index or 1, anchor.x, anchor.y, anchor.width, anchor.height)))
            time.sleep(self._settle_seconds)
            _run_osascript(_CLEAR_INPUT)
            _clipboard_write(query)
            _run_osascript(_PASTE_ONLY)
            target_observation = None
            current_bounds = bounds
            helper_search = self._filehelper_search_first and target_name == "文件传输助手"
            for _ in range(6 if helper_search else 3):
                time.sleep(0.35)
                current_bounds = _window_bounds(reference=anchor)
                with tempfile.TemporaryDirectory(prefix="wxauto-search-") as temp_dir:
                    image = Path(temp_dir) / "search.png"
                    self._capture(current_bounds, image)
                    search_ocr = _ocr(image, self._ocr_binary)
                if helper_search:
                    target_observation = choose_filehelper_result(search_ocr.observations, query)
                    exact_count = sum(_compact(item.text) == "文件传输助手" for item in search_ocr.observations)
                    function_count = sum("功能" in _compact(item.text) for item in search_ocr.observations)
                    print(f"文件助手识别：完整名称 {exact_count}，功能分类 {function_count}，"
                          f"可点击结果 {int(target_observation is not None)}", flush=True)
                else:
                    target_observation = _find_search_target(
                        search_ocr.observations, target_name, is_group=is_group)
                if target_observation is not None:
                    break
            if target_observation is None:
                if helper_search:
                    print("文件助手：中文结果尚未可靠核对，没有点击，也没有切换英文搜索。", flush=True)
                continue
            click_x = current_bounds.x + int(
                (target_observation.x + target_observation.width / 2) * current_bounds.width
            )
            click_y = current_bounds.y + int(
                (target_observation.y + target_observation.height / 2) * current_bounds.height
            )
            if helper_search:
                print("文件助手：已识别中文结果，正在点击并核对会话标题…", flush=True)
            self._click_point(click_x, click_y, "搜索结果")
            time.sleep(self._settle_seconds)
            try:
                self._confirm_target_title(_window_bounds(reference=anchor), target_name, "搜索进入会话后")
                return True
            except SenderError as exc:
                if exc.code != "title_not_confirmed":
                    raise
                logger.warning("搜索结果标题不匹配，继续尝试：%s", query)
        return False

    def _manual_nonce_active(self) -> bool:
        nonce = getattr(self, "_manual_helper_nonce", None)
        return (self._filehelper_current_only and isinstance(nonce, str)
                and re.fullmatch(r"机器人连接校验：[0-9a-f]{16}", nonce) is not None)

    def send_current_filehelper(self, text: str) -> None:
        """Use the user's already-open helper; never navigate to another chat.

        The owner opens FileHelper before startup. Only an internal nonce may
        use this route, with exact editor readback and one send. AccountGuard
        must then find its exact same-account FileHelper database echo.
        """
        if not isinstance(text, str) or re.fullmatch(r"机器人连接校验：[0-9a-f]{16}", text) is None:
            raise SenderError("手动校验入口只允许内部随机校验码", code="filehelper_nonce_invalid", phase="input")
        previous = self._filehelper_search_first, self._filehelper_current_only
        previous_nonce = getattr(self, "_manual_helper_nonce", None)
        self._manual_helper_nonce = text
        self._filehelper_search_first = self._filehelper_current_only = True
        self._filehelper_visible_target = None
        try:
            return self.send("文件传输助手", text, is_group=False)
        finally:
            self._filehelper_search_first, self._filehelper_current_only = previous
            self._manual_helper_nonce = previous_nonce
            self._filehelper_visible_target = None

    def send_filehelper(self, text: str) -> None:
        """Compatibility entry: use only the helper already opened by the user."""
        return self.send_current_filehelper(text)

    def send(self, target_name: str, text: str, *, is_group: bool = False) -> None:
        if not target_name.strip():
            raise SenderError("目标会话名为空")
        if not text.strip():
            raise SenderError("回复内容为空")

        self._ensure_user_idle("发送前")
        old_clipboard = _clipboard_read()
        previous_frontmost = _frontmost_process()
        cursor_position = _read_cursor_position(self._mouse_state_binary)
        if (
            self._quiet_mode
            and not self._allow_frontmost_switch
            and previous_frontmost != "WeChat"
        ):
            raise DeferredSendError(
                f"当前前台应用是 {previous_frontmost}，已启用不切换前台",
                retry_after=self._deferred_retry_seconds,
                code="frontmost_switch_deferred", phase="frontmost",
            )
        self._lock_path.parent.mkdir(parents=True, exist_ok=True)
        lock_fd = os.open(self._lock_path, os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            os.close(lock_fd)
            raise DeferredSendError(
                "已有另一条消息正在发送",
                retry_after=self._deferred_retry_seconds,
                code="sender_lock_busy", phase="lock",
            ) from exc
        try:
            self._ensure_user_idle("切换微信前")
            # 微信已经有可用主窗口时直接激活，避免每条消息都重复等待
            # ``open -a`` 的启动稳定时间；窗口不存在时仍走完整启动校验。
            activate_main = getattr(self, '_activate_main_window', None)
            if callable(activate_main):
                bounds = activate_main()
            else:
                try:
                    _run_osascript(_ACTIVATE_ONLY, timeout=5)
                except SenderError:
                    if self._filehelper_current_only:
                        raise
                    _open_wechat_app()
                    time.sleep(max(self._settle_seconds, 1.2))
                    _run_osascript(_ACTIVATE_ONLY)
                    time.sleep(self._settle_seconds)
                bounds = _window_bounds()
            if self._filehelper_current_only:
                try:
                    self._confirm_target_title(bounds, target_name, "核对手动打开的文件助手")
                except SenderError as exc:
                    if exc.code != "title_not_confirmed":
                        raise
                    raise SenderError(
                        "请先手动打开文件传输助手；本版不自动寻找或切换会话",
                        code="filehelper_current_not_confirmed", phase="title",
                    ) from exc
                selected_from_sidebar = True
            else:
                selected_from_sidebar = self._is_current_target(bounds, target_name)
            helper_title_confirmed = self._filehelper_search_first and selected_from_sidebar
            if selected_from_sidebar:
                logger.info("当前已在目标会话，跳过列表点击和搜索：%s", target_name)
            elif self._filehelper_search_first:
                raise SenderError(
                    "请先手动打开文件传输助手；本版不自动寻找或切换会话",
                    code="filehelper_current_not_confirmed", phase="title",
                )
            elif not self._filehelper_search_first:
                selected_from_sidebar = self._click_sidebar_target(bounds, target_name)
            if not selected_from_sidebar:
                raise SenderError(
                    "左侧消息列表尚未确认目标会话，保留待发回复，稍后重试；不搜索名字",
                    defer_retry=True, retry_after=self._deferred_retry_seconds,
                    code="sidebar_target_pending", phase="sidebar")
            if not helper_title_confirmed:
                time.sleep(self._settle_seconds)
            bounds = _window_bounds()
            self._confirm_target_title(bounds, target_name, "进入会话后")

            self._paste_and_confirm(bounds, target_name, text)
            prepared_sender = getattr(self, '_send_prepared_reply', None)
            if not self._filehelper_search_first and callable(prepared_sender):
                prepared_sender(bounds, target_name, text)
                return
            self._ensure_user_idle("发送快捷键前")
            if self._filehelper_search_first:
                self._send_filehelper_once(bounds, text)
                return
            # Immediate mode need not wait for physical idle, but must still
            # reject a chat switch after paste/account checks and before Return.
            try:
                self._confirm_target_title(_window_bounds(reference=bounds), target_name, "发送快捷键前")
            except SenderError as exc:
                if exc.code != "title_not_confirmed":
                    raise
                raise SenderError("发送前会话发生变化，保留回复重新定位", defer_retry=True,
                                  retry_after=self._deferred_retry_seconds,
                                  code="title_not_confirmed", phase="title") from exc
            if _frontmost_process() != "WeChat":
                raise SenderError("发送前微信不在前台，保留回复重新定位", defer_retry=True,
                                  retry_after=self._deferred_retry_seconds,
                                  code="wechat_not_frontmost", phase="frontmost")
            # Optional durable-attempt hook belongs after the final target and
            # foreground proof, immediately before the actual send action.
            before_commit = getattr(self, "before_commit", None)
            if callable(before_commit):
                before_commit()
            try:
                _run_osascript(
                    r'''
tell application "System Events"
    tell process "WeChat"
        key code 36
    end tell
end tell
'''
                )
            except SenderError as exc:
                raise SenderError("按回车发送失败", send_attempted=True) from exc
            try:
                time.sleep(0.55)
                remaining = self._draft_present(bounds, text)
                if remaining is True:
                    logger.warning("回车后输入区仍保留回复，尝试点击发送按钮")
                    self._click_send_button(bounds, target_name, text)
                elif remaining is None:
                    logger.warning("已按回车，但界面清空状态未确认；不再重复发送")
                else:
                    logger.info("已向已确认会话按下发送键")
            except SenderError as exc:
                # Return has already been attempted, even when a later idle
                # guard defers the fallback click. Never make this retryable.
                # Account binding must resolve delivery from its exact nonce.
                raise SenderError("已尝试发送，后续界面核验未完成", send_attempted=True,
                                  code="send_result_unconfirmed", phase="post_send") from exc
        finally:
            # 若发送途中用户重新开始操作，不能再覆盖其新前台、光标或剪贴板。
            if self._can_restore_user_state():
                try:
                    _clipboard_write(old_clipboard)
                except SenderError:
                    logger.debug("恢复剪贴板失败")
                _restore_frontmost_process(previous_frontmost)
                _restore_cursor_position(self._mouse_state_binary, cursor_position)
            else:
                logger.info("检测到用户已恢复操作，保留当前前台、鼠标和剪贴板状态")
            fcntl.flock(lock_fd, fcntl.LOCK_UN)
            os.close(lock_fd)
