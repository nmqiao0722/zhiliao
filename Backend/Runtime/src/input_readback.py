"""Verify the focused WeChat input without sending or logging its contents.

Adapted from MIT wq19901103wq/wechat-mac-rpa, commit
35a83ae9bcf5ea8f320040ded0f815c830843bd0, message_sender.py:
_clear_clipboard, _verify, _clipboard_text_matches, _send_return (Right only).
See InputReadback-LICENSE.txt. Only this primitive is reused; no RPA framework.
"""
from enum import Enum
import secrets
from typing import Callable


class Readback(Enum):
    MATCHED = "matched"
    UNAVAILABLE = "unavailable"
    MISMATCH = "mismatch"
    NOT_FRONTMOST = "not_frontmost"


COPY_FOCUSED_INPUT = '''
tell application "System Events"
    if not (exists process "WeChat") then error number -600
    tell process "WeChat"
        if not frontmost then error number -128
        key code 0 using {command down}
        delay 0.15
        key code 8 using {command down}
        delay 0.2
        key code 124
    end tell
end tell
'''


def _normalize(value: str) -> str:
    return value.replace("\r\n", "\n").replace("\r", "\n").strip()


def verify_input(expected: str, *, write: Callable[[str], None],
                 read: Callable[[], str], run: Callable[[str], str],
                 frontmost: Callable[[], str]) -> Readback:
    """Require a *new* copy event. Old paste-buffer contents are never proof.

    The script rechecks frontmost just before selecting. It never activates an
    application, pastes, deletes, presses Return or includes private text.
    Native failures propagate so callers retain their numeric error codes.
    """
    if frontmost() != "WeChat":
        return Readback.NOT_FRONTMOST
    sentinel = "wx-input-readback-" + secrets.token_hex(16)
    while sentinel == expected:
        sentinel = "wx-input-readback-" + secrets.token_hex(16)
    write(sentinel)
    run(COPY_FOCUSED_INPUT)
    actual = read()
    if not actual or actual == sentinel:
        return Readback.UNAVAILABLE
    if _normalize(actual) == _normalize(expected):
        return Readback.MATCHED
    return Readback.MISMATCH
