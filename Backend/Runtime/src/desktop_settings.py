"""Local configuration for the desktop shell. Never starts or sends."""
import getpass
import json
from pathlib import Path
import sys

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from launch_experiment import experiment_data_dir
from v31_prompt import V31Prompt
from custom_prompt_store import CustomPromptStore, MAX_REQUEST_BYTES, PromptStoreError

ROOT = Path(__file__).resolve().parent


def inspect():
    data = experiment_data_dir(Path.home(), v31=True)
    from native_bridge import connection_status
    return {**connection_status(), **prompt_settings(data)}


def prompt_settings(data):
    default = V31Prompt(ROOT, use_owner_examples=True)
    snapshot = CustomPromptStore(data).snapshot(default.system_prompt)
    return _prompt_settings(default, snapshot)


def _prompt_settings(default, snapshot):
    policy = (V31Prompt(ROOT, use_owner_examples=True, system_override=snapshot.prompt)
              if snapshot.is_custom else default)
    return {'fingerprint': policy.policy_fingerprint[:12], 'prompt': snapshot.prompt,
            'default_prompt': default.system_prompt, 'revision': snapshot.revision,
            'is_custom': snapshot.is_custom}


def store_prompt():
    raw = sys.stdin.buffer.read(MAX_REQUEST_BYTES + 1)
    if len(raw) > MAX_REQUEST_BYTES:
        return {'error': '输入过长，请适当精简提示词后保存。'}
    try:
        value = json.loads(raw)
    except (ValueError, UnicodeError, RecursionError):
        return {'error': '提示词输入格式有误，请重新载入后保存。'}
    if not isinstance(value, dict) or set(value) != {'prompt', 'revision'}:
        return {'error': '提示词输入格式有误，请重新载入后保存。'}
    data = experiment_data_dir(Path.home(), v31=True)
    default = V31Prompt(ROOT, use_owner_examples=True)
    snapshot = CustomPromptStore(data).save(value['prompt'], value['revision'], default_prompt=default.system_prompt)
    return {'saved': True, **_prompt_settings(default, snapshot)}


def permissions():
    from navigation_ocr import desktop_detached_control, detached_accessibility

    data = experiment_data_dir(Path.home(), v31=True)
    if data.is_symlink():
        return {'error': '本机数据目录无法核对。'}
    from native_bridge import open_native_runtime, native_client, require_startup_prerequisites
    runtime = None
    try:
        runtime = open_native_runtime()
        native_client(runtime).health()
        require_startup_prerequisites(runtime)
        return {'trusted': detached_accessibility(desktop_detached_control(ROOT, data))}
    except Exception:
        return {'error': '独立读取的发送验收尚未完成，暂不检查发送权限。'}
    finally:
        if runtime is not None:
            runtime.close()


def store_secret():
    from start_draft import _vault, MODEL_SERVICE, MODEL_ACCOUNT

    raw = sys.stdin.buffer.read(8193)
    if len(raw) > 8192:
        return {'error': '输入过长，请检查是否复制了完整密钥。'}
    value = json.loads(raw)
    if not isinstance(value, dict) or set(value) != {'kind', 'secret'}:
        return {'error': '密钥输入格式有误。'}
    kind = value['kind']
    secret = value['secret']
    if kind != 'model' or not isinstance(secret, str):
        return {'error': '密钥输入格式有误。'}
    secret = secret.strip()
    if not 12 <= len(secret) <= 4096 or any(ch.isspace() or not ch.isprintable() for ch in secret):
        return {'error': '密钥长度或格式有误，请重新复制。'}
    _vault().set_password(MODEL_SERVICE, MODEL_ACCOUNT, secret)
    return {'saved': True}


def main():
    try:
        if sys.argv[1:] == ['inspect']:
            output = inspect()
        elif sys.argv[1:] == ['status']:
            from native_bridge import connection_status
            output = connection_status()
        elif sys.argv[1:] == ['permissions']:
            output = permissions()
        elif sys.argv[1:] == ['store']:
            output = store_secret()
        elif sys.argv[1:] == ['store-prompt']:
            output = store_prompt()
        else:
            output = {'error': '未知设置操作。'}
    except PromptStoreError as error:
        output = {'error': str(error)}
    except Exception:
        output = {'error': ('发送组件权限暂时无法检查。' if sys.argv[1:] == ['permissions']
                            else '本机设置暂不可用。若系统弹出钥匙串提示，请允许访问后重试。')}
    print(json.dumps(output, ensure_ascii=False))


if __name__ == '__main__':
    main()
