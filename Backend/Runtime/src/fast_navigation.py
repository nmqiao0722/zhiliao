"""Reuse only the just-read sidebar; never cache send permission or search names.

Uses the bundled MIT sender's OCR/name helpers and preserves all post-click,
input and final title/account checks. Startup file-helper behavior is unchanged.
"""
from dataclasses import dataclass
from pathlib import Path
import tempfile
import time

from macos import wechat_sender as native


@dataclass(frozen=True)
class _VisibleRow:
    bounds: object
    target: str
    item: object
    captured_at: float
    window_id: int


class SidebarNavigationMixin:
    _sidebar_frame_ttl = 2.0
    _sidebar_budget_seconds = 6.0

    def _metric(self, name):
        metrics = getattr(self, '_metrics', None)
        if metrics is not None:
            metrics.increment(name)

    def invalidate_navigation_cache(self):
        self._r2_visible_row = None

    def _is_current_target(self, bounds, target_name):
        self.invalidate_navigation_cache()
        if self._filehelper_search_first or self._filehelper_current_only or self._window_probe_binary is None:
            return super()._is_current_target(bounds, target_name)
        try:
            captured_at = time.monotonic()
            with tempfile.TemporaryDirectory(prefix='wx-r2-current-') as directory:
                image = Path(directory) / 'window.png'
                self._capture(bounds, image)
                title = self._pane_ocr(image, 'title')
                if native._has_exact(title.observations, target_name,
                        x_min=self._sidebar_right if self._region_ocr_binary else .30,
                        x_max=.90, y_min=0, y_max=.20,
                        glyph_variants=self._region_ocr_binary is not None):
                    return True
                sidebar = self._pane_ocr(image, 'sidebar')
            observations = sidebar.observations
            if native._has_name_search_overlay(observations) or any(
                    native._compact(item.text) in {'折叠的聊天', 'foldedchats'} for item in observations):
                return False
            item = native._find_sidebar_target(observations, target_name,
                    x_max=self._sidebar_right if self._region_ocr_binary else .32,
                    glyph_variants=self._region_ocr_binary is not None)
            if item is not None:
                state = self._probe_window(bounds)
                if state['foreground'] and not state['capture_active']:
                    self._r2_visible_row = _VisibleRow(bounds, target_name, item, captured_at, state['window_id'])
            return False
        except native.SenderError as error:
            if (error.code.startswith(('wechat_capture_', 'window_capture_'))
                    or error.code in {'screen_permission_missing', 'capture_helper_missing', 'capture_write_failed'}):
                raise
            return False

    def _click_sidebar_target(self, bounds, target_name):
        deadline = time.monotonic() + self._sidebar_budget_seconds
        frame = getattr(self, '_r2_visible_row', None)
        self.invalidate_navigation_cache()
        if frame is not None:
            fresh = (frame.target == target_name and frame.bounds == bounds
                     and 0 <= time.monotonic() - frame.captured_at <= self._sidebar_frame_ttl)
            if fresh:
                anchor = native._window_bounds(reference=bounds)
                state = self._probe_window(anchor)
                fresh = (anchor == bounds and state['window_id'] == frame.window_id
                         and state['foreground'] and not state['capture_active'])
            if fresh:
                item = frame.item
                self._click_point(bounds.x + int((item.x + min(item.width / 2, .04)) * bounds.width),
                    bounds.y + int((item.y + item.height / 2) * bounds.height), '左侧会话列表')
                time.sleep(.25)
                try:
                    self._confirm_target_title(native._window_bounds(reference=bounds), target_name, 'R3可见会话进入后')
                    self._metric('sidebar_fast_hit')
                    return True
                except native.SenderError as error:
                    if error.code != 'title_not_confirmed':
                        raise
            self._metric('sidebar_fast_rejected')
        self._metric('sidebar_fallback')
        self._r2_navigation_deadline = deadline
        try:
            # Existing top/pinned-first overlapping scan; no global name search.
            return super()._click_sidebar_target(bounds, target_name)
        finally:
            self._r2_navigation_deadline = None

    def _sidebar_snapshot(self, bounds, target_name):
        self._check_navigation_deadline()
        result = super()._sidebar_snapshot(bounds, target_name)
        self._check_navigation_deadline()
        return result

    def _check_navigation_deadline(self):
        deadline = getattr(self, '_r2_navigation_deadline', None)
        if deadline is not None and time.monotonic() > deadline:
            raise native.SenderError('本轮左栏定位已到时限，先处理其他联系人。', defer_retry=True,
                retry_after=1, code='sidebar_budget_exhausted', phase='sidebar')
