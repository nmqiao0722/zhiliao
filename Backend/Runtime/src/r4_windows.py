"""Bounded idle cleanup of positively owned, confirmed, empty chat windows."""
import fcntl
import os
import time
from detached_delivery import DetachedTextMixin
from macos.wechat_sender import SenderError


class R4DetachedMixin(DetachedTextMixin):
    _detached_rows_per_turn = 2
    _idle_window_limit = 3
    _idle_window_seconds = 180

    def _metric(self, name, value=None):
        metrics = getattr(self, '_metrics', None)
        if metrics is not None:
            if value is None:
                metrics.increment(name)
            else:
                metrics.observe(name, value)

    def _remember_created_window(self, anchor):
        if anchor['title'] in {'微信', '设置', '文件传输助手', 'File Transfer'}:
            return
        owned = getattr(self, '_owned_chat_windows', {})
        owned[anchor['window_id']] = {'title': anchor['title'], 'last_used': time.monotonic(),
                                     'confirmed': False, 'check_after': 0}
        self._owned_chat_windows = owned

    def _detached_locate(self, target):
        started = time.perf_counter()
        try:
            return super()._detached_locate(target)
        finally:
            self._metric('window_locate_ms', (time.perf_counter()-started)*1000)

    def _detached_call(self, action, anchor=None, **values):
        started = time.perf_counter()
        if action == 'prepare' and anchor is not None:
            entry = getattr(self, '_owned_chat_windows', {}).get(anchor['window_id'])
            if entry is not None:
                entry.update(last_used=time.monotonic(), confirmed=False)
        try:
            return super()._detached_call(action, anchor, **values)
        finally:
            if action == 'prepare':
                self._metric('editor_prepare_ms', (time.perf_counter()-started)*1000)

    def mark_delivery_confirmed(self, target):
        for entry in getattr(self, '_owned_chat_windows', {}).values():
            if entry['title'] == target:
                entry.update(last_used=time.monotonic(), confirmed=True)

    def cleanup_idle_windows(self, protected=()):
        owned = getattr(self, '_owned_chat_windows', {})
        now = time.monotonic()
        candidates = [(identifier, entry) for identifier, entry in owned.items()
            if entry['confirmed'] and entry['title'] not in protected
            and now >= entry['check_after'] and identifier not in getattr(self, '_detached_drafts', {})
            and (len(owned) > self._idle_window_limit or now-entry['last_used'] >= self._idle_window_seconds)]
        if not candidates:
            return
        fd = None
        try:
            # Cleanup is optional and never runs on the urgent reply path.
            # A physical user or another foreground app takes precedence here.
            if self._detached_call('maintenance-ready').get('ready') is not True:
                return
            fd = os.open(self._lock_path, os.O_RDWR | os.O_CREAT, 0o600)
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            rows = self._detached_windows()
            identifier, entry = min(candidates, key=lambda pair: pair[1]['last_used'])
            current = next((row for row in rows if row['window_id'] == identifier), None)
            if current is None or current['title'] != entry['title']:
                owned.pop(identifier, None)
                return
            # Native close-idle requires current ID/full title/focus AND an
            # accessible, empty text editor. Unknown or user drafts stay open.
            self._detached_call('activate', current)
            self._detached_call('close-idle', current)
            if not any(row['window_id'] == identifier for row in self._detached_windows()):
                owned.pop(identifier, None)
                self._metric('idle_window_closed')
            else:
                entry['check_after'] = now+60
        except (SenderError, OSError):
            for _, entry in candidates:
                entry['check_after'] = now+60
            self._metric('idle_window_preserved')
        finally:
            if fd is not None:
                os.close(fd)
