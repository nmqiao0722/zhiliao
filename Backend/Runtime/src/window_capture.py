"""Modern exact-window capture; legacy sharing flags never decide readability."""
import json
import subprocess
from macos.wechat_sender import SenderError


def capture_window(sender, bounds, path):
    state = sender._probe_window(bounds)
    if not state['foreground'] or state.get('overlay_present', state['capture_active']):
        raise SenderError('微信前台或截图浮层状态发生变化，没有继续。',
                          code='wechat_capture_interrupted', phase='capture')
    arguments = [str(sender._window_capture_binary), str(state['window_id']),
                 json.dumps([bounds.x, bounds.y, bounds.width, bounds.height]), str(path)]
    try:
        result = subprocess.run(arguments, capture_output=True, text=True, timeout=5, check=False)
        data = json.loads(result.stdout)
        if not isinstance(data, dict):
            raise ValueError()
        if result.returncode or data.get('ok') is not True:
            reasons = {'screen_permission_missing', 'window_anchor_lost', 'window_capture_blank',
                       'capture_write_failed', 'window_capture_unavailable'}
            code = data.get('reason')
            raise SenderError('窗口画面不可读，没有继续识别或发送。',
                              code=code if code in reasons else 'window_capture_unavailable', phase='capture')
        if data.get('window_id') != state['window_id']:
            raise SenderError('返回的画面与当前窗口不一致。', code='wechat_capture_interrupted', phase='capture')
        after = sender._probe_window(bounds)
        if (after['window_id'] != state['window_id'] or not after['foreground']
                or after.get('overlay_present', after['capture_active'])):
            raise SenderError('读取画面时窗口发生变化。', code='wechat_capture_interrupted', phase='capture')
        if not path.is_file() or not path.stat().st_size:
            raise ValueError()
    except (OSError, subprocess.TimeoutExpired, ValueError, TypeError):
        raise SenderError('窗口捕获暂时不可用，没有继续发送。',
                          code='window_capture_unavailable', phase='capture') from None
