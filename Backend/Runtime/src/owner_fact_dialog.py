"""Ask the owner for one missing fact in a bounded, local macOS dialog.

This module has no chat transport, persistence, clipboard, or credential access.
The caller must recheck account, conversation and mute guards after it returns.
"""
from __future__ import annotations

import re
import subprocess
import sys
import unicodedata

from mac_dialogs import apple_literal


class OwnerFactDialogError(RuntimeError):
    """A local dialog failed; messages never contain its private input/output."""


_TITLE = "仅本人核实（不会发送对方）"
_GUIDANCE = "填写事实后重新核对原消息；选择稍后则本条不发。"
_ERROR = "本机事实核实对话框未能打开，本条已跳过；请稍后重试。"
_OK = "OWNER_FACT_OK_V1"
_TIMEOUT = "OWNER_FACT_TIMEOUT_V1"
_CANCEL = "OWNER_FACT_CANCEL_V1"

# Model/incoming text cannot turn this fact-only input into a secret request.
_SECRET_REQUEST = re.compile(
    r"密钥|秘钥|密码|口令|验证码|令牌|私钥|助记词|凭证|钥匙串|安全码|恢复码|登录码"
    r"|api[\s_-]*key|access[\s_-]*token|secret|password|passphrase|credential"
    r"|bearer|keychain|private[\s_-]*key|one[\s_-]*time[\s_-]*(?:code|password)"
    r"|\b(?:keys?|tokens?|api|otp|pin|authorization|authentication)\b"
    r"|(?:seed|recovery)[\s_-]*phrase|(?:security|verification|login)[\s_-]*code",
    re.I,
)
_CREDENTIAL = re.compile(
    r"sk-[A-Za-z0-9_-]{8,}|Bearer\s+\S{6,}"
    r"|gh[pousr]_[A-Za-z0-9]{16,}|github_pat_[A-Za-z0-9_]{16,}"
    r"|xox[baprs]-[A-Za-z0-9-]{10,}|(?:AKIA|ASIA)[A-Z0-9]{16}"
    r"|-----BEGIN [A-Z ]*(?:PRIVATE KEY|CERTIFICATE)-----"
    r"|eyJ[\w-]{10,}\.[\w-]{10,}\."
    r"|(?:api[_ -]?key|access[_ -]?token|secret|password)\s*[:=]\s*\S{8,}"
    r"|(?:密码|验证码|口令|密钥|令牌|私钥|助记词)\s*(?:是|为|[:：=])?\s*[A-Za-z0-9_-]{4,}"
    r"|(?:密码|验证码|口令|密钥|令牌|私钥|助记词)\s*(?:是|为|[:：=])\s*\S{4,}",
    re.I,
)


def _safe_text(value: object, limit: int) -> str | None:
    if not isinstance(value, str):
        return None
    # Check before trimming: hidden/control characters are never repaired away.
    if any(unicodedata.category(c) in {"Cc", "Cf", "Cs"} or c in "\u2028\u2029"
           for c in value):
        return None
    text = value.strip()
    return text if text and len(text) <= limit else None


def ask_owner_fact(question: str, contact_name: str | None = None) -> str | None:
    """Return one trimmed fact, or None on dismissal, timeout or unsafe input.

    Only Darwin can open the dialog. It uses an empty, visible input and has a
    hard 60-second subprocess deadline. Execution failures raise a fixed-message
    OwnerFactDialogError; no question, answer or native error is included.
    """
    question = _safe_text(question, 80)
    if (sys.platform != "darwin" or question is None
            or _SECRET_REQUEST.search(question) or _CREDENTIAL.search(question)):
        return None
    label = _safe_text(contact_name, 256) if contact_name is not None else None
    title = _TITLE + (" · " + label[:40] if label else "")

    # apple_literal is the existing, audited data-string encoder. No shell or
    # other app is involved; all dynamic data is passed through stdin literals.
    script = (
        "set r to display dialog " + apple_literal(question + "\n\n" + _GUIDANCE)
        + " with title " + apple_literal(title)
        + ' default answer "" buttons {"稍后", "提供事实"}'
        + ' default button "提供事实" cancel button "稍后" giving up after 60\n'
        + "if gave up of r then return " + apple_literal(_TIMEOUT) + "\n"
        + 'if button returned of r is not "提供事实" then return '
        + apple_literal(_CANCEL) + "\n"
        + "return " + apple_literal(_OK) + " & linefeed & text returned of r\n"
    )
    try:
        result = subprocess.run(
            ["/usr/bin/osascript", "-"], input=script, capture_output=True,
            text=True, encoding="utf-8", timeout=60, check=False,
        )
    except subprocess.TimeoutExpired:
        return None
    except (OSError, subprocess.SubprocessError, UnicodeError):
        raise OwnerFactDialogError(_ERROR) from None

    if result.returncode:
        if re.search(r"(?:^|[\s(])-128(?:[)\s]|$)", result.stderr or ""):
            return None
        raise OwnerFactDialogError(_ERROR) from None

    # text=True already normalizes process line endings. Remove its final LF
    # only, so a trailing control in an unexpected/mock response stays invalid.
    output = result.stdout
    if not isinstance(output, str):
        return None
    if output.endswith("\n"):
        output = output[:-1]
    prefix = _OK + "\n"
    if not output.startswith(prefix):
        return None
    answer = _safe_text(output[len(prefix):], 300)
    if answer is None or _CREDENTIAL.search(answer):
        return None
    return answer
