"""Startup-only fallback for a WeChat sidebar without accessible row labels."""
from dataclasses import dataclass
import json
import math
from pathlib import Path
import re
import subprocess
import tempfile
import time

from mac_dialogs import LocalSetupError
from macos.wechat_sender import SenderError
from navigation_ocr import prepare_region_ocr, prepare_window_capture


_TITLE = '文件传输助手'
_ROOT = Path(__file__).resolve().parent
_CAPTURE_ERRORS = {
    'screen_permission_missing', 'capture_os_unsupported', 'window_capture_blank',
    'window_anchor_lost', 'wechat_not_frontmost', 'window_capture_unavailable',
}
_SEARCH_LABELS = {'联系人', '搜索网络结果', '搜索聊天记录', '聊天记录', '搜索结果'}
_TIME_LABEL = re.compile(r'(?:刚刚|昨天|前天|星期[一二三四五六日天]|周[一二三四五六日天]|'
                         r'(?:上午|下午)?\d{1,2}[:：]\d{2}|\d{1,2}[月/.-]\d{1,2}日?)')


def _fail(code, message):
    raise SenderError(message, code=code, phase='sidebar')


@dataclass(frozen=True)
class _TextBox:
    text: str
    x: float
    y: float
    width: float
    height: float

    @property
    def center(self):
        return self.x + self.width / 2, self.y + self.height / 2


@dataclass(frozen=True)
class _Sidebar:
    right: float
    boxes: tuple[_TextBox, ...]
    titles: tuple[_TextBox, ...]

    @property
    def fingerprint(self):
        return tuple(sorted((box.text, round(box.y, 3)) for box in self.titles))


def _number(value):
    return type(value) in (int, float) and -1e12 <= value <= 1e12 and math.isfinite(value)


def _run_json(args, deadline, maximum, *, capture=False):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        _fail('filehelper_visual_timeout', '自动定位文件传输助手已到时限。')
    try:
        result = subprocess.run(args, capture_output=True, timeout=min(maximum, remaining), check=False)
        if len(result.stdout) > 1_000_000:
            raise ValueError()
        data = json.loads(result.stdout)
        if not isinstance(data, dict):
            raise ValueError()
    except (OSError, ValueError, subprocess.TimeoutExpired, RecursionError):
        _fail('filehelper_visual_unavailable', '文件传输助手的左栏画面暂时无法核对。')
    if result.returncode or (capture and data.get('ok') is not True):
        reason = data.get('reason')
        code = reason if capture and isinstance(reason, str) and reason in _CAPTURE_ERRORS else 'filehelper_visual_unavailable'
        _fail(code, '文件传输助手的左栏画面暂时无法核对。')
    return data


def _row_title(box, boxes, width, height):
    if not (max(48, .066 * width) <= box.x * width and 8 <= box.height * height <= 24
            and .085 <= box.center[1] <= .94 and not _TIME_LABEL.fullmatch(box.text)):
        return False
    # Chat names sit above the preview in the same left-aligned text lane.
    # Timestamp and neighboring rows corroborate that lane independently.
    preview, timestamp, neighbor = False, False, False
    for other in boxes:
        if other is box:
            continue
        vertical = (other.center[1] - box.center[1]) * height
        aligned = abs(other.x - box.x) * width <= 9
        if aligned and 11 <= vertical <= 31 and other.height <= box.height * 1.1:
            preview = True
        if (abs(vertical) <= 7 and (other.x - box.x - box.width) * width >= 3
                and _TIME_LABEL.fullmatch(other.text)):
            timestamp = True
        if aligned and 49 <= abs(vertical) <= 81 and .75 * box.height <= other.height <= 1.25 * box.height:
            neighbor = True
    return (preview and (timestamp or neighbor)) or (timestamp and neighbor)


def _sidebar(payload, capture, width, height):
    pixel_width, pixel_height = capture.get('width'), capture.get('height')
    right = payload.get('sidebarRight')
    if (type(pixel_width) is not int or type(pixel_height) is not int
            or not 200 < pixel_width < 20000 or not 200 < pixel_height < 20000
            or payload.get('width') != pixel_width or payload.get('height') != pixel_height
            or abs((pixel_width / pixel_height) / (width / height) - 1) > .012
            or not _number(right) or not .2 <= right <= .49
            # region-ocr returns this fixed divider if its edge search did
            # not find evidence. Its default is insufficient for a click.
            or abs(right - math.floor(pixel_width * .34) / pixel_width) < 1e-9):
        _fail('filehelper_sidebar_unverified', '未能核对微信左栏的位置。')
    raw = payload.get('observations')
    if not isinstance(raw, list) or len(raw) > 512:
        _fail('filehelper_sidebar_unverified', '微信左栏文字坐标无法核对。')
    boxes = []
    for item in raw:
        if not isinstance(item, dict) or not isinstance(item.get('text'), str) or len(item['text']) > 2048:
            _fail('filehelper_sidebar_unverified', '微信左栏文字坐标无法核对。')
        values = [item.get(key) for key in ('x', 'y', 'width', 'height')]
        if not all(_number(value) for value in values):
            _fail('filehelper_sidebar_unverified', '微信左栏文字坐标无法核对。')
        x, y, w, h = values
        text = ''.join(item['text'].split())
        if text and .064 <= x < x+w <= right and .074 <= y < y+h <= .99:
            boxes.append(_TextBox(text, x, y, w, h))
    if any(box.text in _SEARCH_LABELS and box.y <= .37 for box in boxes):
        _fail('filehelper_sidebar_unverified', '请先退出微信现有的搜索或结果浮层。')
    titles = tuple(box for box in boxes if _row_title(box, boxes, width, height))
    return _Sidebar(right, tuple(boxes), titles)


def _candidate(sidebar):
    exact = [box for box in sidebar.boxes if box.text == _TITLE]
    if len(exact) > 1:
        _fail('filehelper_visual_ambiguous', '左栏有多个文件传输助手文字，未能确认唯一会话。')
    return exact[0] if exact and exact[0] in sidebar.titles else None


def _tools(sender):
    cached = getattr(sender, '_startup_visual_tools', None)
    if cached is not None:
        return cached
    data_dir = getattr(sender, '_startup_data_dir', None)
    if data_dir is None:
        _fail('filehelper_visual_unavailable', '启动定位组件没有准备好。')
    try:
        capture = prepare_window_capture(_ROOT, data_dir)
        ocr = prepare_region_ocr(_ROOT, data_dir)
    except (LocalSetupError, OSError, subprocess.TimeoutExpired):
        _fail('filehelper_visual_unavailable', '启动定位组件没有准备好。')
    sender._startup_visual_tools = (capture, ocr)
    return sender._startup_visual_tools


def open_filehelper_visually(sender, main):
    """Locate one exact sidebar row and request opening only, with no text action."""
    bounds = main.get('bounds')
    identifier = main.get('window_id')
    if (main.get('title') not in {'微信', 'WeChat'} or type(identifier) is not int or identifier <= 0
            or not isinstance(bounds, list) or len(bounds) != 4 or not all(_number(v) for v in bounds)
            or bounds[2] < 300 or bounds[3] < 300):
        _fail('filehelper_sidebar_unverified', '微信主窗口无法核对。')
    capture_tool, ocr_tool = _tools(sender)
    sender._startup_filehelper_check()
    sender._detached_call('activate', main)
    width, height = bounds[2:]
    deadline = time.monotonic() + 10

    with tempfile.TemporaryDirectory(prefix='wxauto-helper-sidebar-') as directory:
        image = Path(directory) / 'window.png'

        def frame():
            sender._detached_call('verify', main)
            image.unlink(missing_ok=True)
            capture = _run_json([str(capture_tool), str(identifier), json.dumps(bounds), str(image)],
                                deadline, 4, capture=True)
            sender._detached_call('verify', main)
            if (capture.get('window_id') != identifier or capture.get('mode') != 'desktop-window-rect'
                    or not image.is_file() or not 0 < image.stat().st_size <= 32 * 1024 * 1024):
                _fail('filehelper_sidebar_unverified', '采集画面与当前微信主窗口不一致。')
            recognized = _run_json([str(ocr_tool), str(image), 'sidebar', '[]'], deadline, 3)
            sender._detached_call('verify', main)
            return _sidebar(recognized, capture, width, height)

        def scroll(sidebar, delta):
            if not sidebar.titles:
                _fail('filehelper_sidebar_unverified', '微信左栏没有可核对的会话列表。')
            x = min(sidebar.right - .025, max(.12, sidebar.right * .66))
            sender._startup_filehelper_check()
            sender._detached_call('startup-scroll', main, x=x, y=.55, delta=delta)
            time.sleep(.16)

        sidebar = frame()
        tried_pages = set()
        for page in range(9):
            candidate = _candidate(sidebar)
            if candidate is not None:
                second = frame()
                confirmed = _candidate(second)
                if (confirmed is None or abs(second.right - sidebar.right) * width > 3
                        or abs(confirmed.center[0] - candidate.center[0]) * width > 4
                        or abs(confirmed.center[1] - candidate.center[1]) * height > 4):
                    _fail('filehelper_visual_changed', '文件传输助手会话的位置发生变化。')
                x, y = confirmed.center
                sender._startup_filehelper_check()
                return sender._detached_call('open-filehelper-point', main, x=x, y=y)
            if page == 8 or (page > 1 and sidebar.fingerprint in tried_pages):
                break
            tried_pages.add(sidebar.fingerprint)
            scroll(sidebar, 1200 if page == 0 else -min(800, max(35, int(height * .72))))
            sidebar = frame()
    _fail('filehelper_visual_not_found', '没有在可核对的左栏范围内找到文件传输助手。')
