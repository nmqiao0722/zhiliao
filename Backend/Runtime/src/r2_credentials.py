"""R4 credential namespace; originals are read-only migration sources."""
import getpass
from mac_dialogs import LocalSetupError

TRACE_SERVICE = 'com.wxauto.r4.tracememo-api-token'
MODEL_SERVICE = 'com.wxauto.r4.deepseek-api-key'
ORIGINAL_SERVICES = {
    TRACE_SERVICE: 'com.wxauto.r3.tracememo-api-token',
    MODEL_SERVICE: 'com.wxauto.r3.deepseek-api-key',
}


def seed_credentials(vault):
    """Only called on explicit live launch; never modify an old service."""
    account = getpass.getuser()
    try:
        for destination, source in ORIGINAL_SERVICES.items():
            if vault.get_password(destination, account):
                continue
            value = vault.get_password(source, account)
            if value:
                vault.set_password(destination, account, value)
    except Exception:
        raise LocalSetupError('R4 独立密钥未能准备好，旧版密钥没有修改。') from None
