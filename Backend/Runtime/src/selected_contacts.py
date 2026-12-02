"""Account-scoped opt-in recipients, hot-reloaded without extra API calls."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import time
import math


class SelectionError(RuntimeError):
    pass


def valid_id(value):
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_.@-]{1,256}", value) is not None


class ContactSelection:
    def __init__(self, data_dir, account_id):
        if not valid_id(account_id):
            raise SelectionError("联系人勾选名单的账号无法核对。")
        self.account = hashlib.sha256(account_id.encode()).hexdigest()
        self.path = Path(data_dir) / "selected-contacts" / (self.account + ".json")
        self._stamp = None
        self._selected = frozenset()
        self._since = {}

    @property
    def exists(self):
        return self.path.is_file() and not self.path.is_symlink()

    def selected(self):
        try:
            if self.path.is_symlink():
                raise ValueError()
            info = self.path.stat()
            stamp = (info.st_ino, info.st_mtime_ns, info.st_size)
            if stamp == self._stamp:
                return self._selected
            if info.st_size > 128 * 1024:
                raise ValueError()
            value = json.loads(self.path.read_text("utf-8"))
            if (not isinstance(value, dict) or set(value) != {"version", "account", "talkers", "since"}
                    or type(value["version"]) is not int or value["version"] != 1
                    or value["account"] != self.account or not isinstance(value["talkers"], list)
                    or len(value["talkers"]) > 2000 or not all(valid_id(x) for x in value["talkers"])
                    or len(set(value["talkers"])) != len(value["talkers"])
                    or not isinstance(value["since"], dict) or set(value["since"]) != set(value["talkers"])
                    or not all(type(t) in (int, float) and math.isfinite(t) and 0 < t < 1e12
                               for t in value["since"].values())):
                raise ValueError()
            self._since = value["since"]
            self._selected, self._stamp = frozenset(value["talkers"]), stamp
            return self._selected
        except FileNotFoundError:
            self._selected, self._stamp = frozenset(), None
            return self._selected
        except (OSError, ValueError, TypeError):
            self._selected, self._stamp = frozenset(), None
            raise SelectionError("联系人勾选名单无法读取，已停止发送。请重新打开“选择自动回复联系人”保存名单。") from None

    def allows(self, talker):
        return talker in self.selected()

    def allows_message(self, talker, timestamp):
        # WeChat timestamps have whole-second precision. The existing startup
        # baseline and processed-ID ledger still prevent historical replay.
        return self.allows(talker) and timestamp >= math.floor(self._since[talker])

    def save(self, talkers):
        talkers = sorted(set(talkers))
        if len(talkers) > 2000 or not all(valid_id(x) for x in talkers):
            raise SelectionError("勾选名单格式无法核对，没有保存。")
        try:
            previous = self.selected()
        except SelectionError:
            previous = frozenset()
        now = time.time()
        since = {talker: self._since[talker] if talker in previous else now for talker in talkers}
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path.parent.chmod(0o700)
        fd, temporary = tempfile.mkstemp(prefix=".selection-", dir=self.path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump({"version": 1, "account": self.account, "talkers": talkers, "since": since}, stream)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.path)
            self._stamp = None
        finally:
            Path(temporary).unlink(missing_ok=True)
