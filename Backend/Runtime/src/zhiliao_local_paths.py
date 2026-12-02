"""Isolated public-build state; legacy migration is explicit and opt-in."""
from __future__ import annotations
import fcntl
import hashlib
import json
import os
from pathlib import Path
import stat
import tempfile


def data_dir(home=None):
    return Path(home or Path.home()) / 'Library/Application Support/Zhiliao-Public-Local'


def private_directory(path):
    path = Path(path)
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError('local_data_unavailable')
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.chmod(0o700)
    return path


def read_private(path, maximum=2_000_000):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_size > maximum:
            raise ValueError('local_file_invalid')
        with os.fdopen(fd, 'rb') as stream:
            fd = None
            raw = stream.read(maximum+1)
        if len(raw) > maximum:
            raise ValueError('local_file_invalid')
        return raw
    finally:
        if fd is not None:
            os.close(fd)


def atomic_private(path, raw):
    path = Path(path)
    private_directory(path.parent)
    fd, temporary = tempfile.mkstemp(prefix='.import-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(raw); stream.flush(); os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def import_profile(home=None, *, allow_legacy=False):
    """An explicit allowlist excludes state, queues, receipts, learning and keys."""
    if not allow_legacy and os.environ.get('ZHILIAO_IMPORT_LEGACY_PROFILE') != '1':
        return {'imported': False, 'code': 'legacy_import_disabled'}
    home = Path(home or Path.home())
    target = private_directory(data_dir(home))
    source = home / 'Library/Application Support/Zhiliao-R8-Native'
    lease = os.open(target/'profile-import.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(lease, fcntl.LOCK_EX)
        marker = target/'profile-import.json'
        if marker.exists():
            return json.loads(read_private(marker))
        if source.is_symlink() or not (source/'native-profile.json').is_file():
            return {'imported': False, 'code': 'native_profile_missing'}
        files = ['native-profile.json', 'native-attestation.json', 'account.json', 'reply-system-prompt.json']
        selected = source/'selected-contacts'
        if selected.is_dir() and not selected.is_symlink():
            files += ['selected-contacts/'+p.name for p in selected.iterdir()
                      if p.is_file() and len(p.stem) == 64 and all(c in '0123456789abcdef' for c in p.stem)
                      and p.suffix == '.json']
        copied = 0
        for relative in files:
            old, new = source/relative, target/relative
            if old.is_file() and not new.exists():
                raw = read_private(old)
                json.loads(raw)
                atomic_private(new, raw)
                copied += 1
        report = {'imported': True, 'files': copied, 'queued_messages_imported': 0, 'secrets_exported': 0}
        atomic_private(marker, json.dumps(report).encode())
        return report
    finally:
        os.close(lease)


def bound_account(path=None):
    try:
        value = json.loads(read_private(Path(path or data_dir())/'account.json', 4096))
        account = value['wxid']
        if set(value) != {'wxid'} or not isinstance(account, str) or not account or len(account)>256:
            return None
        return account
    except (OSError, ValueError, KeyError, TypeError):
        return None


def peer_id(account, talker):
    raw = json.dumps([account, talker], ensure_ascii=True, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(raw.encode('ascii')).hexdigest()


class R8RuntimeLease:
    """Only hold the existing R8 lock. Never stop or alter the old process."""
    def __init__(self, home=None):
        self.path = Path(home or Path.home())/'Library/Application Support/Zhiliao-R8-Native/runtime.lock'
        self.fd = None
    def __enter__(self):
        try:
            self.fd = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            info = os.fstat(self.fd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
                raise OSError()
            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (OSError, BlockingIOError):
            self.__exit__()
            raise RuntimeError('existing_bot_running') from None
        return self
    def __exit__(self, *_):
        if self.fd is not None:
            os.close(self.fd); self.fd = None
