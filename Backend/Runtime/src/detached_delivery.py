"""Pixel-independent, account-guarded delivery to exact detached chat titles.

No capture/search/model call is permitted here. A window binding is a locator,
never permission: current ID, full title, foreground and editor are rechecked.
"""
import fcntl
import json
import math
import os
import re
import subprocess
import time

from macos import wechat_sender as native


_FILEHELPER = "文件传输助手"
_MAIN_TITLES = {"微信", "WeChat"}


class DetachedTextMixin:
    _detached_enabled = False
    _send_shortcut = 'enter'  # Observed in this Mac's WeChat Settings, 2026-11-04.

    def _detached_call(self, action, anchor=None, **values):
        request = {'action': action, **values}
        if anchor is not None:
            request['anchor'] = anchor
        timeout = {"open-filehelper": 8, "activate": 3, "focus-existing": 3}.get(action, 2)
        deadline = getattr(self, '_startup_navigation_deadline', None)
        if deadline is not None:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise native.SenderError('文件助手自动定位已到时限。',
                    code='startup_filehelper_lookup_timeout', phase='sidebar')
            timeout = min(timeout, remaining)
        try:
            result = subprocess.run([str(self._detached_binary)], input=json.dumps(request),
                capture_output=True, text=True, timeout=timeout)
            value = json.loads(result.stdout)
        except (OSError, subprocess.TimeoutExpired, ValueError, TypeError) as error:
            if (action == 'open-filehelper' or
                    (isinstance(error, subprocess.TimeoutExpired) and deadline is not None
                     and time.monotonic() >= deadline)):
                raise native.SenderError('文件助手自动定位未完成。', code='startup_filehelper_lookup_timeout',
                                         phase='sidebar') from None
            raise native.SenderError('独立窗口操作未返回，稍后核对。', code='detached_control_unavailable',
                                     phase='window', defer_retry=True, retry_after=1) from None
        if result.returncode or not isinstance(value, dict) or value.get('ok') is not True:
            # Native failures may contain a redacted snapshot of the exact
            # failed identity check. Keep it separate from user-facing text.
            snapshot = value.get('failure_snapshot') if isinstance(value, dict) else None
            self._detached_failure_snapshot = snapshot if isinstance(snapshot, dict) else None
            code = value.get('reason', 'detached_control_failed') if isinstance(value, dict) else 'detached_control_failed'
            if not isinstance(code, str) or not code.isidentifier() or len(code) > 64:
                code = 'detached_control_failed'
            raise native.SenderError('独立窗口未通过本轮核对，保留待发。', code=code,
                                     phase='window', defer_retry=True, retry_after=1)
        return value

    def _detached_windows(self, *, startup=False):
        action = 'startup-windows' if startup else 'windows'
        rows = self._detached_call(action).get('windows')
        if not isinstance(rows, list) or len(rows) > 512:
            raise native.SenderError('窗口列表无法核对。', code='detached_inventory_invalid', phase='window')
        for row in rows:
            if (not isinstance(row, dict) or set(row) != {'window_id', 'title', 'bounds'}
                    or type(row['window_id']) is not int or row['window_id'] <= 0
                    or not isinstance(row['title'], str) or len(row['title']) > 1024
                    or not isinstance(row['bounds'], list) or len(row['bounds']) != 4
                    or any(type(n) not in (int, float) or not math.isfinite(n) or abs(n) > 100000
                           for n in row['bounds'])
                    or row['bounds'][2] < 300 or row['bounds'][3] < 300):
                raise native.SenderError('窗口标识无法核对。', code='detached_inventory_invalid', phase='window')
        return rows

    @staticmethod
    def _unique_target(rows, target):
        matches = [row for row in rows if row['title'] == target]
        if len(matches) > 1:
            raise native.SenderError('出现重名窗口，不能自动发送。', code='detached_target_ambiguous', phase='title')
        return matches[0] if matches else None

    def _activate_detached_anchor(self, anchor):
        """Wait for the same opening window to settle before any editor input."""
        for attempt in range(3):
            try:
                self._detached_call('activate', anchor)
                return anchor
            except native.SenderError as error:
                if error.code != 'detached_target_changed' or attempt == 2:
                    raise
                current = self._unique_target(self._detached_windows(), anchor['title'])
                if current is None or current['window_id'] != anchor['window_id']:
                    raise
                # Qt briefly changes geometry or loses the title during an
                # opening animation. Require two stable samples of the same
                # ID/title, even if its frame has already returned unchanged.
                deadline = time.monotonic() + .4
                startup_deadline = getattr(self, '_startup_navigation_deadline', None)
                if startup_deadline is not None:
                    deadline = min(deadline, startup_deadline)
                while time.monotonic() < deadline:
                    time.sleep(.05)
                    sampled = self._unique_target(self._detached_windows(), anchor['title'])
                    if sampled is None or sampled['window_id'] != anchor['window_id']:
                        raise
                    if sampled['bounds'] == current['bounds']:
                        anchor = sampled
                        break
                    current = sampled
                else:
                    raise

    def _close_rejected_windows(self, rows, target):
        pending = getattr(self, '_detached_rejected_windows', {})
        for identifier, owned in list(pending.items()):
            complete = False
            for attempt in range(3):
                current = next((row for row in rows if row['window_id'] == identifier), None)
                if current is None or current['title'] == target:
                    complete = True
                    break
                if current['title'] != owned['title']:
                    break
                failure = None
                try:
                    self._detached_call('activate', current)
                    self._detached_call('close-created', current)
                except native.SenderError as error:
                    failure = error
                try:
                    rows = self._detached_windows()
                except native.SenderError:
                    break
                if not any(row['window_id'] == identifier for row in rows):
                    complete = True
                    break
                # A new Qt window changes geometry during its opening
                # animation. Retry only the same ID/title with freshly read
                # bounds; send checks retain their strict original anchor.
                if (failure is None or failure.code not in
                        {'detached_target_changed', 'detached_focus_changed', 'detached_focus_application',
                         'detached_focus_window_order', 'detached_focus_accessibility'}):
                    break
            if not complete:
                # Never silently open the next row while this one remains.
                raise native.SenderError('刚打开的非目标窗口尚未关闭，先清理再继续查找。',
                    code='sidebar_cleanup_pending', phase='sidebar', defer_retry=True, retry_after=1) from None
            pending.pop(identifier, None)
        self._detached_rejected_windows = pending
        return rows

    def _resolve_unsettled_open(self, rows, target):
        pending = getattr(self, '_detached_unsettled_open', None)
        if pending is None:
            return rows
        before, started = pending
        created = [row for row in rows if row['window_id'] not in before and row['title'] not in _MAIN_TITLES | {'设置'}]
        if len(created) > 1:
            raise native.SenderError('刚才同时出现多个窗口，暂停打开更多窗口。',
                code='sidebar_cleanup_pending', phase='sidebar', defer_retry=True, retry_after=1)
        if not created and time.monotonic()-started < 1:
            raise native.SenderError('等待刚点击的会话窗口完成打开。',
                code='sidebar_open_pending', phase='sidebar', defer_retry=True, retry_after=1)
        rejected = getattr(self, '_detached_rejected_windows', {})
        remember = getattr(self, '_remember_created_window', None)
        if remember is not None:
            for row in created:
                if row['title'] == target:
                    remember(row)
        rejected.update({row['window_id']: row for row in created if row['title'] != target})
        self._detached_rejected_windows = rejected
        self._detached_unsettled_open = None
        return self._close_rejected_windows(rows, target)

    def send_startup_filehelper(self, text, *, check):
        """Desktop startup may navigate only for its own freshly generated nonce."""
        if (not self._detached_enabled or not callable(check) or not isinstance(text, str)
                or not re.fullmatch(r"机器人连接校验：[0-9a-f]{16}", text)):
            raise native.SenderError("自动校验入口只允许内部校验码。", code="filehelper_nonce_invalid", phase="input")
        previous = getattr(self, "_startup_filehelper_check", None)
        self._startup_filehelper_check = check
        try:
            return self.send(_FILEHELPER, text, is_group=False)
        finally:
            self._startup_filehelper_check = previous

    def _locate_startup_filehelper(self, rows):
        previous_deadline = getattr(self, '_startup_navigation_deadline', None)
        deadline = time.monotonic() + 20
        self._startup_navigation_deadline = deadline
        try:
            try:
                target = self._unique_target(rows, _FILEHELPER)
            except native.SenderError:
                raise native.SenderError('文件助手窗口重名。', code='startup_filehelper_ambiguous',
                                         phase='title') from None
            if target is not None:
                return target
            existing = self._focus_existing_window(_FILEHELPER)
            if existing is not None:
                return existing
            main_windows = [row for row in rows if row['title'] in _MAIN_TITLES]
            if len(main_windows) != 1:
                raise native.SenderError('微信主窗口无法核对。', code='startup_main_unavailable', phase='sidebar')
            main = main_windows[0]
            self._startup_filehelper_check()
            try:
                self._detached_call('open-filehelper', main)
            except native.SenderError as error:
                if error.code not in {'startup_sidebar_unavailable', 'startup_sidebar_not_found',
                                      'startup_filehelper_lookup_timeout'}:
                    raise
                # Start with the pinned rows and reuse the normal exact-child
                # traversal. Main-window screen capture may be unavailable.
                self._detached_scan_row = self._detached_scan_count = 0
                refreshes = 0
                while time.monotonic() < deadline:
                    self._startup_filehelper_check()
                    rows = self._detached_windows()
                    try:
                        rows = self._resolve_unsettled_open(rows, _FILEHELPER)
                        target = self._unique_target(rows, _FILEHELPER)
                        if target is not None:
                            return target
                        current_main = [row for row in rows if row['title'] in _MAIN_TITLES]
                        if (len(current_main) != 1 or current_main[0]['window_id'] != main['window_id']
                                or current_main[0]['title'] != main['title']):
                            raise native.SenderError('原微信主窗口已无法核对。',
                                code='detached_target_changed', phase='sidebar')
                        main = current_main[0]
                        return self._scan_detached_sidebar(_FILEHELPER, rows)
                    except native.SenderError as scan_error:
                        if scan_error.code == 'detached_target_changed' and refreshes < 2:
                            fresh = self._detached_windows()
                            same_main = [row for row in fresh if row['title'] in _MAIN_TITLES]
                            if (len(same_main) != 1 or same_main[0]['window_id'] != main['window_id']
                                    or same_main[0]['title'] != main['title']
                                    or same_main[0]['bounds'] == main['bounds']):
                                raise
                            main = same_main[0]
                            refreshes += 1
                            continue
                        if scan_error.code not in {'sidebar_scan_progress', 'sidebar_open_pending'}:
                            raise
                        if scan_error.code == 'sidebar_open_pending':
                            time.sleep(min(.05, max(0, deadline - time.monotonic())))
                raise native.SenderError('文件助手自动定位已到时限。',
                    code='startup_filehelper_lookup_timeout', phase='sidebar')
            opened_deadline = min(deadline, time.monotonic() + .8)
            while True:
                matches = [row for row in self._detached_windows() if row['title'] == _FILEHELPER]
                if len(matches) > 1:
                    raise native.SenderError('文件助手窗口重名。', code='startup_filehelper_ambiguous', phase='title')
                if matches:
                    return matches[0]
                if time.monotonic() >= opened_deadline:
                    raise native.SenderError('没有出现已核对的文件助手窗口。', code='startup_filehelper_not_opened',
                                             phase='title')
                time.sleep(.05)
        finally:
            self._startup_navigation_deadline = previous_deadline

    def _detached_locate(self, target):
        if target == _FILEHELPER and callable(getattr(self, '_startup_filehelper_check', None)):
            return self._locate_startup_filehelper(self._detached_windows(startup=True))
        rows = self._detached_windows()
        rows = self._resolve_unsettled_open(rows, target)
        window = self._unique_target(rows, target)
        if window is not None:
            getattr(self, '_detached_rejected_windows', {}).pop(window['window_id'], None)
            return window
        existing = self._focus_existing_window(target)
        if existing is not None:
            return existing
        if self._filehelper_current_only or self._filehelper_search_first:
            raise native.SenderError('请双击文件传输助手，打开独立聊天窗口。',
                code='filehelper_detached_not_open', phase='title')
        return self._scan_detached_sidebar(target, rows)

    def _focus_existing_window(self, target):
        # Synthetic legacy senders without the packaged capability keep their
        # existing path. The R8 entry enables this only for its own new helper.
        if getattr(self, '_focus_existing_enabled', False) is not True:
            return None
        startup_check = getattr(self, '_startup_filehelper_check', None)
        if callable(startup_check):
            startup_check()
        value = self._detached_call('focus-existing', target_title=target)
        if value.get('found') is False:
            return None
        anchor = value.get('anchor')
        if (value.get('found') is not True or not isinstance(anchor, dict)
                or set(anchor) != {'window_id', 'title', 'bounds'} or anchor.get('title') != target
                or type(anchor.get('window_id')) is not int or anchor['window_id'] <= 0
                or not isinstance(anchor.get('bounds'), list) or len(anchor['bounds']) != 4
                or any(type(n) not in (int, float) or not math.isfinite(n) or abs(n) > 100000 for n in anchor['bounds'])
                or anchor['bounds'][2] < 300 or anchor['bounds'][3] < 300):
            raise native.SenderError('现有聊天窗口身份无法确认，没有输入或发送。',
                                     code='existing_window_identity_invalid', phase='window')
        return anchor

    def _scan_detached_sidebar(self, target, rows):
        startup_check = getattr(self, '_startup_filehelper_check', None)
        if callable(startup_check):
            startup_check()
        rows = self._close_rejected_windows(rows, target)
        # Only missing bindings need sidebar work. Scan four rows per turn,
        # then yield to other contacts. A fresh exact child title proves each
        # result even when arrivals reorder the list while it is clicked.
        main_windows = [row for row in rows if row['title'] in _MAIN_TITLES]
        if len(main_windows) != 1:
            raise native.SenderError('微信主窗口不在当前桌面。', code='sidebar_main_not_open',
                phase='sidebar', defer_retry=True, retry_after=1)
        main = main_windows[0]
        missing = getattr(self, '_detached_missing_rows', {})
        costs = getattr(self, '_detached_navigation_cost', {})
        first = getattr(self, '_detached_navigation_started', {})
        first.setdefault(target, time.monotonic())
        self._detached_navigation_started = first
        startup_deadline = getattr(self, '_startup_navigation_deadline', None)
        if (missing.get(target, 0) >= 128
                or (startup_deadline is None and costs.get(target, 0) >= 8)
                or time.monotonic()-first[target] >= 20):
            raise native.SenderError('已完成有界左栏查找，目标仍未出现。', code='sidebar_discovery_exhausted',
                phase='sidebar', defer_retry=True, retry_after=1)
        started = time.monotonic()
        visible = max(1, math.ceil((main['bounds'][3]-98)/65))
        # A cold traversal is shared by all pending peers. At most 96 rows
        # precede a top refresh, so arrivals cannot be ignored forever.
        cursor = getattr(self, '_detached_scan_row', 0)
        scanned = getattr(self, '_detached_scan_count', 0)
        if scanned >= 96:
            cursor = scanned = 0
        if cursor == 0:
            main = self._activate_detached_anchor(main)
            self._detached_call('scroll-top', main)
        elif cursor >= visible:
            main = self._activate_detached_anchor(main)
            self._detached_call('scroll', main, delta=-max(65, (visible-1)*65))
            cursor = 1
            self._detached_scan_row = cursor
        for _ in range(min(getattr(self, '_detached_rows_per_turn', 4), visible)):
            if callable(startup_check):
                startup_check()
            deadline = getattr(self, '_startup_navigation_deadline', None)
            if deadline is not None and time.monotonic() >= deadline:
                raise native.SenderError('文件助手自动定位已到时限。',
                    code='startup_filehelper_lookup_timeout', phase='sidebar')
            previous_ids = {row['window_id'] for row in rows}
            main = self._activate_detached_anchor(main)
            self._detached_unsettled_open = (previous_ids, time.monotonic())
            opened = self._detached_call('open-row', main, row=cursor)
            # Advance once the row was clicked, including a failed cleanup;
            # retrying must finish that cleanup rather than reopen the row.
            cursor += 1
            scanned += 1
            self._detached_scan_row = cursor
            self._detached_scan_count = scanned
            if opened.get('settled') is not True:
                raise native.SenderError('等待刚点击的会话窗口完成打开。',
                    code='sidebar_open_pending', phase='sidebar', defer_retry=True, retry_after=1)
            rows = self._detached_windows()
            window = self._unique_target(rows, target)
            created_rows = [row for row in rows if row['window_id'] not in previous_ids
                            and row['title'] not in _MAIN_TITLES | {'设置'}]
            if len(created_rows) > 1:
                raise native.SenderError('刚才同时出现多个窗口，暂停打开更多窗口。',
                    code='sidebar_cleanup_pending', phase='sidebar', defer_retry=True, retry_after=1)
            remember = getattr(self, '_remember_created_window', None)
            if remember is not None:
                for row in created_rows:
                    if row['title'] == target:
                        remember(row)
            rejected = getattr(self, '_detached_rejected_windows', {})
            for created in created_rows:
                if created['title'] != target:
                    rejected[created['window_id']] = created
            self._detached_rejected_windows = rejected
            self._detached_unsettled_open = None
            rows = self._close_rejected_windows(rows, target)
            window = self._unique_target(rows, target)
            missing[target] = missing.get(target, 0) + 1
            self._detached_missing_rows = missing
            if window is not None:
                missing.pop(target, None)
                costs.pop(target, None)
                return window
            if cursor >= visible:
                main = self._activate_detached_anchor(main)
                self._detached_call('scroll', main, delta=-max(65, (visible-1)*65))
                cursor = 1  # One overlapping row across pages.
            self._detached_scan_row = cursor
            self._detached_scan_count = scanned
        costs[target] = costs.get(target, 0) + max(0, time.monotonic()-started)
        self._detached_navigation_cost = costs
        raise native.SenderError('本轮左栏已检查，先处理其他联系人，随后继续。',
            code='sidebar_scan_progress', phase='sidebar', defer_retry=True, retry_after=.5)

    def invalidate_navigation_cache(self):
        # Clear only a still-identical bot draft whose send was never attempted.
        # A user's edited draft or an uncertain attempt is never removed.
        for anchor, text in getattr(self, '_detached_drafts', {}).values():
            try:
                self._detached_call('activate', anchor)
                self._detached_call('clear-owned', anchor, text=text)
            except native.SenderError:
                pass
        self._detached_drafts = {}
        self._detached_scan_row = 0
        self._detached_scan_count = 0
        self._detached_missing_rows = {}
        self._detached_navigation_cost = {}
        self._detached_navigation_started = {}
        self._detached_tasks = {}
        return super().invalidate_navigation_cache()

    def send(self, target_name, text, *, is_group=False):
        if not self._detached_enabled:
            return super().send(target_name, text, is_group=is_group)
        if (is_group or not isinstance(target_name, str) or not target_name.strip()
                or target_name in _MAIN_TITLES | {'设置', '公众号'}
                or not isinstance(text, str) or not text.strip() or len(text.encode()) > 12000):
            raise native.SenderError('仅向已核对的个人聊天发送非空文字。', code='detached_scope_invalid', phase='scope')
        self._ensure_user_idle('发送前')
        # A failed old task must not exhaust every future message from a peer.
        # The poller supplies the source message key, independently of wording.
        identity = getattr(self, '_delivery_key', None) or ('text', text)
        tasks = getattr(self, '_detached_tasks', {})
        if tasks.get(target_name) != identity:
            for name in ('_detached_missing_rows', '_detached_navigation_cost', '_detached_navigation_started'):
                getattr(self, name, {}).pop(target_name, None)
            tasks[target_name] = identity
            self._detached_tasks = dict(list(tasks.items())[-512:])
        self._lock_path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self._lock_path, os.O_CREAT | os.O_RDWR, 0o600)
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise native.DeferredSendError('另一条消息正在发送。', retry_after=.5, code='sender_lock_busy') from None
            anchor = self._detached_locate(target_name)
            anchor = self._activate_detached_anchor(anchor)
            startup_check = getattr(self, '_startup_filehelper_check', None)
            if callable(startup_check):
                startup_check()
            drafts = getattr(self, '_detached_drafts', {})
            previous = drafts.get(anchor['window_id'])
            previous_text = previous[1] if previous and previous[0] == anchor else None
            prepared = self._detached_call('prepare', anchor, text=text, previous_text=previous_text)
            if prepared.get('input_matched') is not True:
                raise native.SenderError('输入框文字未回读一致。', code='detached_input_mismatch', phase='input_verify')
            if prepared.get('inserted') is not False or previous_text == text:
                drafts[anchor['window_id']] = (anchor, text)
            self._detached_drafts = drafts
            # Global switch, selection, current peer context and receipt
            # baseline are checked before the final local proof, never after.
            if callable(getattr(self, 'before_send', None)):
                try:
                    self.before_send()
                except native.SenderError as error:
                    if error.code == 'draft_superseded' and drafts.get(anchor['window_id']) == (anchor, text):
                        try:
                            self._detached_call('clear-owned', anchor, text=text)
                        except native.SenderError:
                            pass
                        else:
                            drafts.pop(anchor['window_id'], None)
                    raise
            current = self._unique_target(self._detached_windows(), target_name)
            if current != anchor:
                raise native.SenderError('粘贴后目标窗口已变化。', code='detached_target_changed', phase='title')
            self._detached_call('verify', anchor)
            if callable(startup_check):
                startup_check()
            if callable(getattr(self, 'before_commit', None)):
                self.before_commit()
            drafts.pop(anchor['window_id'], None)
            try:
                result = self._detached_call('send', anchor, text=text, shortcut=self._send_shortcut)
                if result.get('attempted') is not True:
                    raise RuntimeError('unconfirmed native action')
            except Exception:
                # A transport timeout may hide a completed key action. Only
                # the same-account outgoing record can resolve this attempt.
                raise native.SenderError('发送结果待同账号记录核实，不重复发送。', send_attempted=True,
                    code='send_result_unconfirmed', phase='send') from None
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)
