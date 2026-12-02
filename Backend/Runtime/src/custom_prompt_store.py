"""Private, atomic local storage for the owner's complete reply system prompt."""
from dataclasses import dataclass
import fcntl
import hashlib
import json
import os
from pathlib import Path
import stat
import tempfile

from draft_data import DraftDataError


MAX_PROMPT_BYTES = 65536
_MAX_FILE_BYTES = MAX_PROMPT_BYTES * 6 + 1024
MAX_REQUEST_BYTES = MAX_PROMPT_BYTES * 6 + 4096


class PromptStoreError(DraftDataError):
    pass


def validate_prompt(value):
    if not isinstance(value, str) or not value.strip():
        raise PromptStoreError('提示词不能为空，请填写后再保存。')
    try:
        encoded = value.encode('utf-8')
    except UnicodeError:
        raise PromptStoreError('提示词包含无法保存的字符，请重新输入。') from None
    if len(encoded) > MAX_PROMPT_BYTES:
        raise PromptStoreError('提示词超过 64 KB，请适当精简后保存。')
    if any(ord(ch) < 32 and ch not in '\n\r\t' for ch in value):
        raise PromptStoreError('提示词包含不可见控制字符，请删除后再保存。')
    return value


@dataclass(frozen=True)
class PromptSnapshot:
    prompt: str
    revision: str
    is_custom: bool


def _snapshot(prompt, default):
    custom = prompt != default
    source = ('custom\0' if custom else 'default\0') + prompt
    return PromptSnapshot(prompt, hashlib.sha256(source.encode('utf-8')).hexdigest(), custom)


class CustomPromptStore:
    def __init__(self, data_dir):
        self.data_dir = Path(data_dir)
        self.path = self.data_dir / 'reply-system-prompt.json'
        self.lock_path = self.data_dir / 'reply-system-prompt.lock'

    def _directory(self, *, create=False):
        if self.data_dir.is_symlink():
            raise PromptStoreError('提示词目录无法核对，请检查本机数据目录。')
        if create:
            self.data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        if self.data_dir.exists() and not self.data_dir.is_dir():
            raise PromptStoreError('提示词目录不可用，请检查本机数据目录。')

    def snapshot(self, default_prompt):
        validate_prompt(default_prompt)
        self._directory()
        try:
            fd = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except FileNotFoundError:
            return _snapshot(default_prompt, default_prompt)
        except OSError:
            raise PromptStoreError('自定义提示词文件无法读取，请检查文件权限和链接。') from None
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_size > _MAX_FILE_BYTES:
                raise PromptStoreError('自定义提示词文件过大或格式异常，请保留文件并检查。')
            with os.fdopen(fd, 'rb') as stream:
                fd = None
                raw = stream.read(_MAX_FILE_BYTES + 1)
            if len(raw) > _MAX_FILE_BYTES:
                raise PromptStoreError('自定义提示词文件过大，请保留文件并检查。')
            value = json.loads(raw)
            if (not isinstance(value, dict) or set(value) != {'version', 'prompt'}
                    or type(value['version']) is not int or value['version'] != 1):
                raise ValueError()
            return _snapshot(validate_prompt(value['prompt']), default_prompt)
        except PromptStoreError:
            raise
        except (OSError, ValueError, UnicodeError, RecursionError):
            raise PromptStoreError('自定义提示词文件损坏，未替换现有规则。请检查本机提示词文件。') from None
        finally:
            if fd is not None:
                os.close(fd)

    def save(self, prompt, revision, *, default_prompt):
        validate_prompt(prompt)
        if not isinstance(revision, str) or len(revision) != 64:
            raise PromptStoreError('提示词版本无法核对，请重新载入后保存。')
        self._directory(create=True)
        lock_fd = None
        temporary = None
        try:
            lock_fd = os.open(self.lock_path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
            if not stat.S_ISREG(os.fstat(lock_fd).st_mode):
                raise PromptStoreError('提示词保存锁无法核对，请稍后重试。')
            os.fchmod(lock_fd, 0o600)
            fcntl.flock(lock_fd, fcntl.LOCK_EX)
            current = self.snapshot(default_prompt)
            if current.revision != revision:
                raise PromptStoreError('提示词已被其他窗口修改，请复制草稿后重新载入，核对后再保存。')
            next_snapshot = _snapshot(prompt, default_prompt)
            if next_snapshot == current:
                return current
            if not next_snapshot.is_custom:
                self.path.unlink(missing_ok=True)
            else:
                fd, temporary = tempfile.mkstemp(prefix='.reply-system-prompt-', dir=self.data_dir)
                with os.fdopen(fd, 'w', encoding='utf-8') as stream:
                    json.dump({'version': 1, 'prompt': prompt}, stream, ensure_ascii=False)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(temporary, self.path)
                temporary = None
            directory_fd = os.open(self.data_dir, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
            return next_snapshot
        except PromptStoreError:
            raise
        except OSError:
            raise PromptStoreError('提示词未能保存，请检查本机目录权限后重试。') from None
        finally:
            if temporary is not None:
                Path(temporary).unlink(missing_ok=True)
            if lock_fd is not None:
                os.close(lock_fd)
