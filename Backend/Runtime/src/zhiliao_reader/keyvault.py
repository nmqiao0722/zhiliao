"""Independent, account-bound storage of an already verified DB passphrase.

Construction performs no Keychain access. The default backend addresses only
the R8-owned service and one derived account. It never updates/deletes an item,
reads other applications' credentials, changes ACLs, or shows an OS dialog.
The module has no file writer, credential discovery, import, or network path.
"""
from __future__ import annotations

from contextlib import contextmanager
import ctypes as C
import hashlib
import hmac
import json
from pathlib import Path
from typing import Iterator, Protocol

from .errors import DataConflict, ReaderError, SourceUnavailable, ValidationError
from .models import validate_identifier

SERVICE = "com.zhiliaolab.r8.database-passphrase"
_ACCOUNT_PREFIX = "native-v1-"
_NOT_FOUND = -25300
_DUPLICATE = -25299
_AUTH_ERRORS = {-25308, -25293, -128}
_SAFE_BACKEND_CODES = frozenset({
    "keyvault_authorization_required", "keyvault_operation_failed",
    "keyvault_platform_unavailable", "keyvault_entry_ambiguous",
    "keyvault_stored_key_invalid", "keyvault_entry_unverified",
})


def account_fingerprint(account_root: Path, self_id: str) -> str:
    """Bind a canonical absolute source location and explicit owner identity.

    The source directory need not currently exist; future loads remain usable
    while WeChat/TraceMemo are closed. The caller supplies the expected owner,
    which must still be independently verified by the native account guard.
    """
    validate_identifier(self_id)
    if not isinstance(account_root, Path) or not account_root.is_absolute() or ".." in account_root.parts or "\0" in str(account_root) or account_root == Path("/"):
        raise ValidationError(code="invalid_keyvault_account")
    try:
        canonical = str(account_root.resolve(strict=False))
    except (OSError, RuntimeError, ValueError):
        raise ValidationError(code="invalid_keyvault_account") from None
    payload = json.dumps(["zhiliao-native-key-v1", canonical, self_id], separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(payload.encode("ascii")).hexdigest()


def _account(value: str) -> str:
    if not isinstance(value, str) or len(value) != len(_ACCOUNT_PREFIX) + 64 or not value.startswith(_ACCOUNT_PREFIX) or any(char not in "0123456789abcdef" for char in value[len(_ACCOUNT_PREFIX):]):
        raise ValidationError(code="invalid_keyvault_account")
    return value


def _key(value: object, *, supplied: bool = False) -> bytes:
    if not isinstance(value, (bytes, bytearray)) or len(value) != 32:
        if supplied:
            raise ValidationError(code="invalid_keyvault_key")
        raise SourceUnavailable(code="keyvault_stored_key_invalid")
    return bytes(value)


class KeyVaultBackend(Protocol):
    def read(self, account: str) -> bytes | None: ...
    def add_if_absent(self, account: str, key: bytes) -> bool: ...


def _status(status: int) -> None:
    if status in _AUTH_ERRORS:
        raise SourceUnavailable(code="keyvault_authorization_required")
    raise SourceUnavailable(code="keyvault_operation_failed")


def _backend_error(exc: Exception) -> None:
    code = exc.code if isinstance(exc, ReaderError) and exc.code in _SAFE_BACKEND_CODES else "keyvault_operation_failed"
    raise SourceUnavailable(code=code) from None


class _AppleAPI:
    """Minimal CoreFoundation/Security bridge; instantiated only on use."""
    def __init__(self) -> None:
        try:
            self.security = C.CDLL("/System/Library/Frameworks/Security.framework/Security")
            self.cf = C.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
            ptr = C.c_void_p
            definitions = {
                "CFDictionaryCreateMutable": (ptr, [ptr, C.c_long, ptr, ptr]),
                "CFDictionarySetValue": (None, [ptr, ptr, ptr]),
                "CFDictionaryGetValue": (ptr, [ptr, ptr]),
                "CFDictionaryGetTypeID": (C.c_ulong, []),
                "CFStringCreateWithCString": (ptr, [ptr, C.c_char_p, C.c_uint32]),
                "CFDataCreate": (ptr, [ptr, ptr, C.c_long]),
                "CFRelease": (None, [ptr]),
                "CFArrayGetCount": (C.c_long, [ptr]),
                "CFArrayGetValueAtIndex": (ptr, [ptr, C.c_long]),
                "CFArrayGetTypeID": (C.c_ulong, []),
                "CFDataGetTypeID": (C.c_ulong, []),
                "CFGetTypeID": (C.c_ulong, [ptr]),
                "CFDataGetLength": (C.c_long, [ptr]),
                "CFDataGetBytePtr": (ptr, [ptr]),
            }
            for name, (result, arguments) in definitions.items():
                function = getattr(self.cf, name)
                function.restype, function.argtypes = result, arguments
            self.security.SecItemCopyMatching.argtypes = [ptr, C.POINTER(ptr)]
            self.security.SecItemCopyMatching.restype = C.c_int32
            self.security.SecItemAdd.argtypes = [ptr, C.POINTER(ptr)]
            self.security.SecItemAdd.restype = C.c_int32
        except (OSError, AttributeError):
            raise SourceUnavailable(code="keyvault_platform_unavailable") from None

    def constant(self, name: str):
        library = self.cf if name.startswith("kCF") else self.security
        try:
            value = C.c_void_p.in_dll(library, name).value
        except (ValueError, OSError):
            raise SourceUnavailable(code="keyvault_platform_unavailable") from None
        if not value:
            raise SourceUnavailable(code="keyvault_platform_unavailable")
        return value

    @contextmanager
    def query(self, account: str, *, adding: bool, persistent_ref=None) -> Iterator[int]:
        dictionary = self.cf.CFDictionaryCreateMutable(None, 0, None, None)
        strings = []
        try:
            if not dictionary:
                raise SourceUnavailable(code="keyvault_operation_failed")
            for name, value in (("kSecAttrService", SERVICE), ("kSecAttrAccount", account)):
                string = self.cf.CFStringCreateWithCString(None, value.encode("utf-8"), 0x08000100)
                if not string:
                    raise SourceUnavailable(code="keyvault_operation_failed")
                strings.append(string)
                self.cf.CFDictionarySetValue(dictionary, self.constant(name), string)
            fields = [
                ("kSecClass", "kSecClassGenericPassword"),
                ("kSecUseAuthenticationUI", "kSecUseAuthenticationUIFail"),
                ("kSecAttrSynchronizable", "kCFBooleanFalse"),
            ]
            if not adding:
                if persistent_ref is None:
                    # macOS rejects MatchLimitAll combined with ReturnData.
                    # Enumerate attributes/references for the exact tuple, then
                    # read the one pinned reference without widening the query.
                    fields += [("kSecReturnAttributes", "kCFBooleanTrue"),
                               ("kSecReturnPersistentRef", "kCFBooleanTrue"),
                               ("kSecMatchLimit", "kSecMatchLimitAll")]
                else:
                    self.cf.CFDictionarySetValue(dictionary, self.constant("kSecValuePersistentRef"), persistent_ref)
                    fields += [("kSecReturnData", "kCFBooleanTrue"), ("kSecMatchLimit", "kSecMatchLimitOne")]
            for name, value in fields:
                self.cf.CFDictionarySetValue(dictionary, self.constant(name), self.constant(value))
            yield dictionary
        finally:
            if dictionary:
                self.cf.CFRelease(dictionary)
            for string in strings:
                self.cf.CFRelease(string)


class MacOSKeychainBackend:
    """Only exact R8-owned items; never a CLI or interactive fallback."""
    def read(self, account: str) -> bytes | None:
        _account(account)
        api = _AppleAPI()
        attributes, result = C.c_void_p(), C.c_void_p()
        try:
            with api.query(account, adding=False) as query:
                status = api.security.SecItemCopyMatching(query, C.byref(attributes))
            if status == _NOT_FOUND:
                return None
            if status != 0:
                _status(status)
            if not attributes.value or api.cf.CFGetTypeID(attributes) != api.cf.CFArrayGetTypeID() or api.cf.CFArrayGetCount(attributes) != 1:
                raise SourceUnavailable(code="keyvault_entry_ambiguous")
            entry = api.cf.CFArrayGetValueAtIndex(attributes, 0)
            if not entry or api.cf.CFGetTypeID(entry) != api.cf.CFDictionaryGetTypeID():
                raise SourceUnavailable(code="keyvault_entry_unverified")
            reference = api.cf.CFDictionaryGetValue(entry, api.constant("kSecValuePersistentRef"))
            if not reference or api.cf.CFGetTypeID(reference) != api.cf.CFDataGetTypeID() or not 1 <= api.cf.CFDataGetLength(reference) <= 4096:
                raise SourceUnavailable(code="keyvault_entry_unverified")
            with api.query(account, adding=False, persistent_ref=reference) as query:
                status = api.security.SecItemCopyMatching(query, C.byref(result))
            if status != 0:
                _status(status)
            if not result.value or api.cf.CFGetTypeID(result) != api.cf.CFDataGetTypeID() or api.cf.CFDataGetLength(result) != 32:
                raise SourceUnavailable(code="keyvault_stored_key_invalid")
            value = api.cf.CFDataGetBytePtr(result)
            if not value:
                raise SourceUnavailable(code="keyvault_stored_key_invalid")
            return C.string_at(value, 32)
        finally:
            if result.value:
                api.cf.CFRelease(result)
            if attributes.value:
                api.cf.CFRelease(attributes)

    def add_if_absent(self, account: str, key: bytes) -> bool:
        _account(account)
        key = _key(key, supplied=True)
        api = _AppleAPI()
        buffer = C.create_string_buffer(key)
        data = None
        try:
            data = api.cf.CFDataCreate(None, buffer, 32)
            if not data:
                raise SourceUnavailable(code="keyvault_operation_failed")
            with api.query(account, adding=True) as query:
                api.cf.CFDictionarySetValue(query, api.constant("kSecValueData"), data)
                status = api.security.SecItemAdd(query, None)
            if status == _DUPLICATE:
                return False
            if status != 0:
                _status(status)
            return True
        finally:
            C.memset(buffer, 0, C.sizeof(buffer))
            if data:
                api.cf.CFRelease(data)


class IndependentKeyVault:
    """One account's verified 32-byte binary DB passphrase, no legacy imports."""
    def __init__(self, account_root: Path, self_id: str, *, backend: KeyVaultBackend | None = None) -> None:
        self.account_fingerprint = account_fingerprint(account_root, self_id)
        self._account = _ACCOUNT_PREFIX + self.account_fingerprint
        self._backend = MacOSKeychainBackend() if backend is None else backend

    def __repr__(self) -> str:
        return "<IndependentKeyVault service=" + SERVICE + " account=" + self.account_fingerprint + ">"

    def _read(self) -> bytes | None:
        try:
            value = self._backend.read(self._account)
            return None if value is None else _key(value)
        except Exception as exc:
            _backend_error(exc)

    def load(self) -> bytes:
        key = self._read()
        if key is None:
            raise SourceUnavailable(code="keyvault_key_not_found")
        return key

    def store_if_absent(self, key: bytes | bytearray) -> str:
        """Return 'created' or 'existing'; races/conflicts never overwrite.

        The caller must first verify this material against the native DBs.
        Successful storage is followed by a readback, even on an add race.
        """
        key = _key(key, supplied=True)
        existing = self._read()
        if existing is not None:
            if not hmac.compare_digest(existing, key):
                raise DataConflict(code="keyvault_key_conflict")
            return "existing"
        try:
            created = self._backend.add_if_absent(self._account, key)
        except Exception as exc:
            _backend_error(exc)
        if type(created) is not bool:
            raise SourceUnavailable(code="keyvault_write_unverified")
        stored = self._read()
        if stored is None:
            raise SourceUnavailable(code="keyvault_write_unverified")
        if not hmac.compare_digest(stored, key):
            raise DataConflict(code="keyvault_key_conflict")
        return "created" if created else "existing"
