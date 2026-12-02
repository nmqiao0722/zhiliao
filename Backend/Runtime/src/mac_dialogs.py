from __future__ import annotations
import getpass
import subprocess
class Cancelled(Exception): pass
class LocalSetupError(Exception): pass

def apple_literal(text: str) -> str:
    """Escape data as an AppleScript string, never interpolate it as code."""
    text = str(text).replace("\x00", "")
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"').replace("\r", "\\r").replace("\n", "\\n").replace("\t", "\\t") + '"'


def run_applescript(script: str) -> str:
    result = subprocess.run(["/usr/bin/osascript", "-"], input=script,
                            capture_output=True, text=True, timeout=3600)
    if result.returncode:
        if "-128" in result.stderr:
            raise Cancelled()
        raise LocalSetupError("系统对话框未能打开。请保留终端中的错误编号，不要发送密钥。")
    return result.stdout.rstrip("\r\n")


def dialog(message: str, buttons: tuple[str, ...] = ("取消", "继续"), *, hidden: bool = False,
           default_button: str | None = None) -> str:
    default_button = default_button or buttons[-1]
    if default_button not in buttons:
        raise LocalSetupError("本机对话框按钮设置无效，已停止。")
    button_values = "{" + ", ".join(apple_literal(b) for b in buttons) + "}"
    entry = ' default answer "" with hidden answer' if hidden else ""
    response = "text returned of r" if hidden else "button returned of r"
    return run_applescript(
        'set r to display dialog ' + apple_literal(message)
        + ' with title "专用微信机器人"' + entry + ' buttons ' + button_values
        + ' default button ' + apple_literal(default_button)
        + (' cancel button "取消"' if "取消" in buttons else "")
        + '\nreturn ' + response
    )


def secret(vault: object, service: str, title: str, instructions: str, *, force: bool = False,
           account: str | None = None) -> str:
    account = account or getpass.getuser()
    try:
        existing = vault.get_password(service, account)
    except Exception:
        raise LocalSetupError("未能读取 Mac 钥匙串。请在本机系统提示中允许访问后重试。") from None
    if existing and not force:
        return existing.strip()
    value = dialog(title + "\n\n" + instructions
                   + "\n\n仅在这台 Mac 的登录钥匙串保存，输入不会在终端显示。", hidden=True).strip()
    if len(value) < 12 or any(ch.isspace() for ch in value):
        raise LocalSetupError("输入长度或格式不完整，请重新运行并粘贴完整密钥。")
    try:
        vault.set_password(service, account, value)
    except Exception:
        raise LocalSetupError("密钥未能保存到 Mac 钥匙串，本次停止。") from None
    return value
