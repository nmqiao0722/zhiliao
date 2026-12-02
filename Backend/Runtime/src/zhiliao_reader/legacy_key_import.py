"""Explicit, in-memory import of one account's existing TraceMemo DB key.

No startup/discovery/Keychain call occurs on import. The only supported Keychain
service is TraceMemo Safe Storage. A background query fails if authentication
would be required; it never requests an OS dialog or changes access controls.
Only the specified encrypted database-key entry is read, never AI/API keys.
"""

from __future__ import annotations

import ctypes as C
import hashlib
import os
from pathlib import Path
import re
import stat
import subprocess
from typing import Callable

from .errors import SourceUnavailable, ValidationError


def _framework(name: str):
    try:
        return C.CDLL("/System/Library/Frameworks/" + name + ".framework/" + name)
    except OSError:
        raise SourceUnavailable(code="key_import_platform_unavailable") from None


def _read_storage_password(*, allow_authorization_dialog: bool) -> bytes:
    """Read only an existing, unambiguous matching service; never create one."""
    security, cf = _framework("Security"), _framework("CoreFoundation")
    ptr = C.c_void_p
    cf.CFDictionaryCreateMutable.argtypes = [ptr, C.c_long, ptr, ptr]
    cf.CFDictionaryCreateMutable.restype = ptr
    cf.CFDictionarySetValue.argtypes = [ptr, ptr, ptr]
    cf.CFStringCreateWithCString.argtypes = [ptr, C.c_char_p, C.c_uint32]
    cf.CFStringCreateWithCString.restype = ptr
    cf.CFRelease.argtypes = [ptr]
    cf.CFArrayGetCount.argtypes = [ptr]
    cf.CFArrayGetCount.restype = C.c_long
    cf.CFArrayGetValueAtIndex.argtypes = [ptr, C.c_long]
    cf.CFArrayGetValueAtIndex.restype = ptr
    cf.CFGetTypeID.argtypes = [ptr]
    cf.CFGetTypeID.restype = C.c_ulong
    cf.CFArrayGetTypeID.restype = C.c_ulong
    cf.CFDataGetTypeID.restype = C.c_ulong
    cf.CFDataGetLength.argtypes = [ptr]
    cf.CFDataGetLength.restype = C.c_long
    cf.CFDataGetBytePtr.argtypes = [ptr]
    cf.CFDataGetBytePtr.restype = ptr
    security.SecItemCopyMatching.argtypes = [ptr, C.POINTER(ptr)]
    security.SecItemCopyMatching.restype = C.c_int32
    def sec(name):
        return ptr.in_dll(security, name).value
    query = cf.CFDictionaryCreateMutable(None, 0, None, None)
    service = cf.CFStringCreateWithCString(None, b"TraceMemo Safe Storage", 0x08000100)
    result = ptr()
    try:
        for key, value in (
            (sec("kSecClass"), sec("kSecClassGenericPassword")),
            (sec("kSecAttrService"), service),
            (sec("kSecReturnData"), ptr.in_dll(cf, "kCFBooleanTrue").value),
            (sec("kSecMatchLimit"), sec("kSecMatchLimitAll")),
            (sec("kSecUseAuthenticationUI"), sec("kSecUseAuthenticationUIAllow" if allow_authorization_dialog else "kSecUseAuthenticationUIFail")),
        ):
            cf.CFDictionarySetValue(query, key, value)
        status = security.SecItemCopyMatching(query, C.byref(result))
        if status != 0:
            code = "legacy_storage_password_not_found" if status == -25300 else "legacy_storage_authorization_required"
            raise SourceUnavailable(code=code)
        if not result.value or cf.CFGetTypeID(result) != cf.CFArrayGetTypeID() or cf.CFArrayGetCount(result) != 1:
            raise SourceUnavailable(code="legacy_storage_password_ambiguous")
        data = cf.CFArrayGetValueAtIndex(result, 0)
        if cf.CFGetTypeID(data) != cf.CFDataGetTypeID():
            raise SourceUnavailable(code="legacy_storage_password_invalid")
        length = cf.CFDataGetLength(data)
        if not 1 <= length <= 1024:
            raise SourceUnavailable(code="legacy_storage_password_invalid")
        return C.string_at(cf.CFDataGetBytePtr(data), length)
    finally:
        if result.value:
            cf.CFRelease(result)
        cf.CFRelease(service)
        cf.CFRelease(query)


def read_tracememo_storage_password_without_ui() -> bytes:
    """Background mode never displays a Keychain authorization dialog."""
    return _read_storage_password(allow_authorization_dialog=False)


def _unique_storage_account_without_ui() -> str:
    """Check exact-service attributes only before invoking the legacy client.

    No credential data is requested. The returned account attribute is used
    only to scope the next OS query, never placed in a report or exception.
    """
    security, cf = _framework("Security"), _framework("CoreFoundation")
    ptr = C.c_void_p
    class CFRange(C.Structure):
        _fields_ = [("location", C.c_long), ("length", C.c_long)]
    definitions = {
        "CFDictionaryCreateMutable": (ptr, [ptr, C.c_long, ptr, ptr]),
        "CFDictionarySetValue": (None, [ptr, ptr, ptr]),
        "CFDictionaryGetValue": (ptr, [ptr, ptr]),
        "CFDictionaryGetTypeID": (C.c_ulong, []),
        "CFStringCreateWithCString": (ptr, [ptr, C.c_char_p, C.c_uint32]),
        "CFStringGetTypeID": (C.c_ulong, []),
        "CFStringGetLength": (C.c_long, [ptr]),
        "CFStringGetBytes": (C.c_long, [ptr, CFRange, C.c_uint32, C.c_uint8, C.c_bool, ptr, C.c_long, C.POINTER(C.c_long)]),
        "CFArrayGetCount": (C.c_long, [ptr]),
        "CFArrayGetValueAtIndex": (ptr, [ptr, C.c_long]),
        "CFArrayGetTypeID": (C.c_ulong, []),
        "CFGetTypeID": (C.c_ulong, [ptr]),
        "CFRelease": (None, [ptr]),
    }
    for name, (result_type, arguments) in definitions.items():
        function = getattr(cf, name)
        function.restype, function.argtypes = result_type, arguments
    security.SecItemCopyMatching.argtypes = [ptr, C.POINTER(ptr)]
    security.SecItemCopyMatching.restype = C.c_int32
    sec = lambda name: ptr.in_dll(security, name).value
    query = cf.CFDictionaryCreateMutable(None, 0, None, None)
    service = cf.CFStringCreateWithCString(None, b"TraceMemo Safe Storage", 0x08000100)
    result = ptr()
    try:
        for key, value in (
            (sec("kSecClass"), sec("kSecClassGenericPassword")),
            (sec("kSecAttrService"), service),
            (sec("kSecReturnAttributes"), ptr.in_dll(cf, "kCFBooleanTrue").value),
            (sec("kSecMatchLimit"), sec("kSecMatchLimitAll")),
            (sec("kSecUseAuthenticationUI"), sec("kSecUseAuthenticationUIFail")),
        ):
            cf.CFDictionarySetValue(query, key, value)
        status = security.SecItemCopyMatching(query, C.byref(result))
        if status != 0:
            raise SourceUnavailable(code="legacy_storage_attributes_unverified")
        if not result.value or cf.CFGetTypeID(result) != cf.CFArrayGetTypeID() or cf.CFArrayGetCount(result) != 1:
            raise SourceUnavailable(code="legacy_storage_password_ambiguous")
        attributes = cf.CFArrayGetValueAtIndex(result, 0)
        if not attributes or cf.CFGetTypeID(attributes) != cf.CFDictionaryGetTypeID():
            raise SourceUnavailable(code="legacy_storage_attributes_unverified")
        account = cf.CFDictionaryGetValue(attributes, sec("kSecAttrAccount"))
        if not account or cf.CFGetTypeID(account) != cf.CFStringGetTypeID():
            raise SourceUnavailable(code="legacy_storage_attributes_unverified")
        length = cf.CFStringGetLength(account)
        if not 1 <= length <= 256:
            raise SourceUnavailable(code="legacy_storage_attributes_unverified")
        output, used = C.create_string_buffer(1024), C.c_long()
        converted = cf.CFStringGetBytes(account, CFRange(0, length), 0x08000100, 0, False, output, len(output), C.byref(used))
        if converted != length or not 1 <= used.value <= 1024:
            raise SourceUnavailable(code="legacy_storage_attributes_unverified")
        try:
            value = output.raw[:used.value].decode("utf-8")
        except UnicodeError:
            raise SourceUnavailable(code="legacy_storage_attributes_unverified") from None
        if any(ord(char) < 32 or ord(char) == 127 for char in value):
            raise SourceUnavailable(code="legacy_storage_attributes_unverified")
        return value
    finally:
        if result.value:
            cf.CFRelease(result)
        cf.CFRelease(service)
        cf.CFRelease(query)


def request_tracememo_storage_password_authorization() -> bytes:
    """Explicit one-time migration action, only after user authorization.

    The OS owns authentication. No password is collected by this module, and
    cancellation leaves the existing credential and application's ACL intact.
    """
    try:
        return _read_storage_password(allow_authorization_dialog=True)
    except SourceUnavailable as exc:
        if exc.code != "legacy_storage_authorization_required":
            raise
    # Some macOS legacy-Keychain entries do not offer interactive authorization
    # through SecItemCopyMatching. The OS's own client uses the legacy API.
    # Output is captured in memory and is never passed to the terminal/logger.
    account = _unique_storage_account_without_ui()
    try:
        result = subprocess.run(
            ["/usr/bin/security", "find-generic-password", "-s", "TraceMemo Safe Storage", "-a", account, "-w"],
            capture_output=True, timeout=120, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise SourceUnavailable(code="legacy_storage_authorization_required") from None
    if result.returncode != 0 or not 1 <= len(result.stdout) <= 1025:
        raise SourceUnavailable(code="legacy_storage_authorization_required")
    # The client writes exactly one trailing LF after the credential.
    password = result.stdout[:-1] if result.stdout.endswith(b"\n") else result.stdout
    if not 1 <= len(password) <= 1024:
        raise SourceUnavailable(code="legacy_storage_password_invalid")
    return password


def decrypt_v10_database_key(encrypted: bytes, storage_password: bytes) -> bytes:
    """Pinned Chromium macOS v10 format, no plaintext/unknown-format fallback."""
    if not isinstance(encrypted, bytes) or not 19 <= len(encrypted) <= 4099 or encrypted[:3] != b"v10" or (len(encrypted) - 3) % 16:
        raise ValidationError(code="legacy_key_format_unsupported")
    if not isinstance(storage_password, bytes) or not 1 <= len(storage_password) <= 1024:
        raise ValidationError(code="legacy_storage_password_invalid")
    try:
        crypto = C.CDLL("/usr/lib/system/libcommonCrypto.dylib")
    except OSError:
        raise SourceUnavailable(code="key_import_platform_unavailable") from None
    crypto.CCCrypt.argtypes = [C.c_uint32, C.c_uint32, C.c_uint32, C.c_void_p, C.c_size_t,
                              C.c_void_p, C.c_void_p, C.c_size_t, C.c_void_p, C.c_size_t, C.POINTER(C.c_size_t)]
    crypto.CCCrypt.restype = C.c_int32
    derived = hashlib.pbkdf2_hmac("sha1", storage_password, b"saltysalt", 1003, 16)
    output = C.create_string_buffer(len(encrypted))
    size = C.c_size_t()
    try:
        status = crypto.CCCrypt(1, 0, 1, derived, 16, b" " * 16, encrypted[3:], len(encrypted)-3,
                               output, len(output), C.byref(size))
        if status != 0 or size.value != 64:
            raise SourceUnavailable(code="legacy_key_decrypt_failed")
        text = output.raw[:size.value]
        if not re.fullmatch(b"[0-9a-fA-F]{64}", text):
            raise SourceUnavailable(code="legacy_key_decrypt_failed")
        return bytes.fromhex(text.decode("ascii"))
    finally:
        C.memset(output, 0, len(output))


def import_database_key(
    key_file: Path, *, account_root: Path,
    password_provider: Callable[[], bytes] = read_tracememo_storage_password_without_ui,
) -> bytes:
    """Read one explicitly supplied entry and return raw32 bytes in memory.

    Filename must match TraceMemo's documented-by-installed-code account-root
    hash. Caller must verify the key against each candidate encrypted DB; this
    importer does not assume all databases use this same key.
    """
    if not isinstance(key_file, Path) or not isinstance(account_root, Path) or not key_file.is_absolute() or not account_root.is_absolute() or ".." in key_file.parts or ".." in account_root.parts:
        raise ValidationError(code="invalid_key_import_path")
    expected = hashlib.sha256(str(account_root).lower().encode()).hexdigest() + ".bin"
    if key_file.name != expected or key_file.parent.name != "database-keys":
        raise ValidationError(code="legacy_key_account_path_mismatch")
    for path in (key_file, *key_file.parents):
        if path.is_symlink():
            raise ValidationError(code="unsafe_key_import_path")
    descriptor = None
    try:
        before = key_file.lstat()
        if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or not 19 <= before.st_size <= 4099:
            raise ValidationError(code="unsafe_key_import_path")
        descriptor = os.open(key_file, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        signature = lambda info: (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
        if signature(before) != signature(os.fstat(descriptor)):
            raise SourceUnavailable(code="legacy_key_file_changed")
        encrypted = os.read(descriptor, 4100)
        if signature(before) != signature(os.fstat(descriptor)) or signature(before) != signature(key_file.lstat()):
            raise SourceUnavailable(code="legacy_key_file_changed")
    except OSError:
        raise SourceUnavailable(code="legacy_key_file_unavailable") from None
    finally:
        if descriptor is not None:
            os.close(descriptor)
    return decrypt_v10_database_key(encrypted, password_provider())
