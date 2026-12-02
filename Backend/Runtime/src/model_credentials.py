"""User-configurable model credential location; no credentials in source."""
import getpass
import os


def model_keychain_service():
    return os.environ.get('ZHILIAO_MODEL_KEYCHAIN_SERVICE', '').strip() or 'com.zhiliao.public.deepseek-api-key'


def model_keychain_account():
    return os.environ.get('ZHILIAO_MODEL_KEYCHAIN_ACCOUNT', '').strip() or getpass.getuser()


def model_environment_key():
    # An explicit environment variable is convenient for development. Values
    # never enter status responses, logs, source files or the public demo.
    return os.environ.get('DEEPSEEK_API_KEY', '').strip()
