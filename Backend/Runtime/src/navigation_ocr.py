"""Compile the bundled Apple Vision helper once, before polling starts."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
from mac_dialogs import LocalSetupError


def prepare_region_ocr(root, data_dir):
    return _prepare(root, data_dir, 'region_ocr.swift', 'region-ocr')


def prepare_window_probe(root, data_dir):
    return _prepare(root, data_dir, 'window_probe.swift', 'window-probe')


def prepare_detached_control(root, data_dir):
    return _prepare(root, data_dir, 'detached_control.swift', 'detached-control')


def desktop_detached_control(root, data_dir):
    local_helper = Path(root).parent.parent / 'Helpers' / 'detached-control'
    if (Path(root) / 'zhiliao_local.py').is_file() and local_helper.is_file() and not local_helper.is_symlink() and os.access(local_helper, os.X_OK):
        return local_helper
    contents = Path(root).parents[2]
    if contents.name != 'Contents' or contents.parent.suffix != '.app':
        return prepare_detached_control(root, data_dir)
    helper = contents / 'Helpers' / 'detached-control'
    if not helper.is_file() or helper.is_symlink() or not os.access(helper, os.X_OK):
        raise LocalSetupError('应用的发送组件缺失，请从完整的智了打开。')
    return helper


def detached_accessibility(helper):
    try:
        result = subprocess.run([str(helper)], input='{"action":"check-accessibility"}',
                                capture_output=True, text=True, timeout=3, check=True)
        value = json.loads(result.stdout)
        if not isinstance(value, dict) or value.get('ok') is not True or type(value.get('trusted')) is not bool:
            raise ValueError()
    except (OSError, ValueError, subprocess.SubprocessError):
        raise LocalSetupError('无法检查发送组件的辅助功能权限，请重新打开智了后重试。') from None
    return value['trusted']


def prepare_window_capture(root, data_dir):
    return _prepare(root, data_dir, 'window_capture.swift', 'window-capture')


def prepare_sender_ocr(root, data_dir):
    source = Path(root) / 'vendor/wechat-auto-reply/macos/vision_ocr.swift'
    return _prepare(root, data_dir, 'vision_ocr.swift', 'vision-ocr', source=source)


def _prepare(root, data_dir, filename, executable, *, source=None):
    source = Path(source) if source is not None else Path(root) / 'native' / filename
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    folder = Path(data_dir) / 'native-tools' / digest
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    target = folder / executable
    if target.is_file() and not target.is_symlink() and os.access(target, os.X_OK):
        return target
    fd, temporary = tempfile.mkstemp(prefix='.compile-', dir=folder)
    os.close(fd)
    try:
        result = subprocess.run(['/usr/bin/xcrun', 'swiftc', '-parse-as-library', '-O', str(source), '-o', temporary]
                                if executable == 'window-capture' else
                                ['/usr/bin/xcrun', 'swiftc', '-O', str(source), '-o', temporary],
                                capture_output=True, timeout=90)
        if result.returncode:
            raise LocalSetupError('微信识别组件编译未完成，请确认已安装 Apple 命令行工具后重新启动。')
        os.chmod(temporary, 0o700)
        os.replace(temporary, target)
        return target
    finally:
        Path(temporary).unlink(missing_ok=True)
