"""Classify a fresh FileHelper input copy without clearing or inserting text.

Reuses the unchanged MIT-derived COPY_FOCUSED_INPUT primitive and normalization
from input_readback; see that module and InputReadback-LICENSE.txt for attribution.
Only a complete internal self-test nonce is eligible for draft replacement.
"""
from enum import Enum
import re
import secrets
from typing import Callable

from input_readback import COPY_FOCUSED_INPUT, _normalize


class FileHelperInputState(Enum):
    EMPTY_OR_UNAVAILABLE = "empty_or_unavailable"
    MATCHED = "matched"
    INTERNAL_DRAFT = "internal_draft"
    OTHER_TEXT = "other_text"
    NOT_FRONTMOST = "not_frontmost"


_SELF_TEST_TEXT = re.compile(r"机器人连接校验：[0-9a-f]{16}")


def probe_filehelper_input(expected: str, *, write: Callable[[str], None],
                           read: Callable[[], str], run: Callable[[str], str],
                           frontmost: Callable[[], str]) -> FileHelperInputState:
    """Return only a state from a new copy event; never expose copied contents.

    A missing copy event cannot distinguish an empty editor from another control.
    The caller must verify its subsequent paste before sending. Native exceptions
    propagate unchanged so their original diagnostic codes remain available.
    """
    if not isinstance(expected, str) or _SELF_TEST_TEXT.fullmatch(expected) is None:
        raise ValueError("invalid FileHelper self-test text")
    if frontmost() != "WeChat":
        return FileHelperInputState.NOT_FRONTMOST

    sentinel = "wx-filehelper-input-probe-" + secrets.token_hex(16)
    write(sentinel)
    run(COPY_FOCUSED_INPUT)
    actual = _normalize(read())
    if not actual or actual == sentinel:
        return FileHelperInputState.EMPTY_OR_UNAVAILABLE
    if actual == expected:
        return FileHelperInputState.MATCHED
    if _SELF_TEST_TEXT.fullmatch(actual) is not None:
        return FileHelperInputState.INTERNAL_DRAFT
    return FileHelperInputState.OTHER_TEXT
