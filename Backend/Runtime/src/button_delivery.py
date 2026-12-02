"""One explicit send-button action, independent of WeChat's Return setting."""
from pathlib import Path
import tempfile

from macos import wechat_sender as native


class ButtonDeliveryMixin:
    def _send_prepared_reply(self, bounds, target_name, text):
        # Account/context/baseline reads happen first. No network read is
        # permitted after the final title/foreground proof below.
        self._ensure_user_idle('发送快捷键前')
        current = native._window_bounds(reference=bounds)
        with tempfile.TemporaryDirectory(prefix='wx-r2-send-button-') as directory:
            image = Path(directory) / 'button.png'
            self._capture(current, image)
            result = native._ocr(image, self._ocr_binary)
        labels = {'发送', '发送(s)', '发送（s）', 'send', 'send(s)'}
        buttons = [item for item in result.observations
                   if .55 <= item.x and item.x + item.width <= 1
                   and .80 <= item.y and item.y + item.height <= 1
                   and native._compact(item.text).lower() in labels]
        if len(buttons) != 1:
            raise native.SenderError('发送按钮尚未明确识别，保留重试。', defer_retry=True,
                                     retry_after=1, code='send_button_not_confirmed', phase='send_button')
        button = buttons[0]
        final = native._window_bounds(reference=current)
        if final != current:
            raise native.SenderError('发送按钮识别后窗口移动，重新核对。', defer_retry=True,
                                     retry_after=1, code='wechat_surface_unavailable')
        self._confirm_target_title(final, target_name, '点击发送前')
        if native._frontmost_process() != 'WeChat':
            raise native.SenderError('发送前微信不在前台。', defer_retry=True,
                                     retry_after=1, code='wechat_not_frontmost')
        if callable(self.before_commit):
            self.before_commit()
        try:
            # This label deliberately avoids the legacy button hooks: they
            # would redo network checks and attempt the journal a second time.
            self._click_point(final.x + int((button.x + button.width / 2) * final.width),
                              final.y + int((button.y + button.height / 2) * final.height),
                              '已核对发送控件')
        except Exception:
            raise native.SenderError('发送按钮动作结果待核实，只查询回执。', send_attempted=True,
                                     code='send_result_unconfirmed', phase='send_button') from None
        # A key press / editor-clear OCR is not a delivery receipt. The poller
        # immediately reads outgoing history in parallel; no fixed sleep here.
