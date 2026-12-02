"""Local JSON bridge for the R6 native panel and R8 独立实验版's account-scoped list."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import fcntl
import getpass
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import time

from selected_contacts import ContactSelection, SelectionError, valid_id
from native_bridge import ReaderError


_MAX_INPUT = 256 * 1024
_MAX_SELECTION = 2000
_MAX_ROWS = 3000
_HEX = re.compile(r"[0-9a-f]{64}")


class PanelError(RuntimeError):
    """A fixed, safe error suitable for displaying in the desktop panel."""


def _digest(value):
    data = json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode("ascii")).hexdigest()


def _read_binding(data_dir):
    path = data_dir / "account.json"
    if data_dir.is_symlink() or path.is_symlink():
        raise PanelError("账号绑定无法核对，请检查 R8 独立实验版 本机配置。")
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as handle:
            info = os.fstat(handle.fileno())
            raw = handle.read(4097) if stat.S_ISREG(info.st_mode) and info.st_size <= 4096 else b""
    except FileNotFoundError:
        raise PanelError("请先启动机器人完成 R8 独立实验版 账号绑定，再刷新联系人。") from None
    try:
        data = json.loads(raw) if len(raw) <= 4096 else None
    except (ValueError, RecursionError):
        data = None
    if not isinstance(data, dict) or set(data) != {"wxid"} or not valid_id(data["wxid"]):
        raise PanelError("账号绑定无法核对，请检查 R8 独立实验版 本机配置。")
    return data["wxid"]


def _connect():
    # All operations below are native, read-only, and independent of a sender.
    from native_bridge import open_native_runtime, native_client, native_data_dir
    from bot_adapter import load_contact_rows
    from contact_selector import catalog
    runtime = open_native_runtime()
    try:
        data_dir = native_data_dir()
        wxid = runtime.account_id
        client = native_client(runtime)
        if runtime.identity_guard(wxid) is not True:
            raise PanelError("当前微信与独立读取账号不一致，请核对后刷新。")
        rows = load_contact_rows(client)
        items = catalog(rows, wxid, selected_only=True)
        from core.models import normalize_chat_name
        from draft_data import _personal_contact
        primary_names, blocked = {}, set()
        for row in rows:
            talker = row.get("talker")
            if not valid_id(talker):
                continue
            primary_names.setdefault(talker, set()).add(normalize_chat_name(row["name"]))
            if (re.fullmatch(r"(?:Unknown|Group)_[0-9a-fA-F]{32}", talker)
                    or not _personal_contact(row) or row.get("_not_personal")):
                blocked.add(talker)
        for item in items:
            if not item["status"] and (item["talker"] in blocked or len(primary_names[item["talker"]]) != 1):
                item["status"] = "联系人资料不一致，暂不发送"
        # Only the explicitly selected IDs already held in R8's native profile
        # seed this new R8 UI list. No legacy profile or queued task is read.
        selection = ContactSelection(data_dir, wxid)
        if not selection.exists:
            selection.save(runtime.selected_talkers)
        proof = _digest([runtime.account_id, list(runtime.selected_talkers), dict(runtime.selected_since)])
        def verify():
            if runtime.identity_guard(wxid) is not True:
                raise PanelError("微信账号或独立配置已变化，请重新刷新联系人。")
        verify()
        return selection, items, proof, verify, runtime
    except Exception:
        runtime.close()
        raise


def _snapshot(selection, items, proof):
    chosen = selection.selected()
    # Include first-selection times as well as IDs. A remove-and-reselect
    # elsewhere is an actual new permission boundary, even if IDs are equal.
    exists = selection.exists
    revision = _digest([selection.account, proof, exists, {talker: selection._since[talker] for talker in chosen}])
    visible, mapping, selected = [], {}, []
    for item in items[:_MAX_ROWS]:
        talker = item["talker"]
        identifier = _digest([selection.account, talker])
        status = item["status"]
        name = item["name"][:160].encode("utf-8", "replace").decode("utf-8")
        visible.append({"id": identifier, "name": name, "status": status})
        mapping[identifier] = (talker, status)
        if talker in chosen:
            selected.append(identifier)
    return ({
        "contacts": visible, "selected": selected, "revision": revision,
        "hidden_selected": len(chosen) - len(selected),
        "omitted_contacts": max(0, len(items) - len(visible)),
        "total_contacts": len(items),
        "selection_exists": exists,
    }, mapping, chosen)


@contextmanager
def _desktop_lock(selection):
    path = selection.path.with_suffix(".desktop.lock")
    if path.parent.is_symlink() or path.parent.parent.is_symlink():
        raise PanelError("名单目录无法核对，请检查本机设置。")
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise PanelError("名单锁无法核对，请检查本机设置。")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise PanelError("另一个窗口正在保存名单，请刷新后重试。") from None
        yield
    finally:
        os.close(fd)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError()
        result[key] = value
    return result


def _read_changes(handle):
    try:
        raw = handle.read(_MAX_INPUT + 1)
        if len(raw) > _MAX_INPUT:
            raise ValueError()
        value = json.loads(raw, object_pairs_hook=_unique_object)
        if (not isinstance(value, dict) or set(value) != {"revision", "changes"}
                or not isinstance(value["revision"], str) or not _HEX.fullmatch(value["revision"])
                or not isinstance(value["changes"], dict) or len(value["changes"]) > _MAX_ROWS
                or any(not _HEX.fullmatch(key) or type(enabled) is not bool
                       for key, enabled in value["changes"].items())):
            raise ValueError()
        return value
    except (ValueError, RecursionError):
        raise PanelError("收到的名单修改无法核对，请刷新后重试。") from None


def _apply_changes(selection, items, proof, verify, request):
    with _desktop_lock(selection):
        snapshot, mapping, chosen = _snapshot(selection, items, proof)
        if request["revision"] != snapshot["revision"]:
            raise PanelError("账号或名单已变化，请刷新后重新勾选。")
        updated = set(chosen)
        for identifier, enabled in request["changes"].items():
            if identifier not in mapping:
                raise PanelError("联系人列表已变化，请刷新后重新勾选。")
            talker, status = mapping[identifier]
            if enabled and talker not in chosen and status:
                raise PanelError("该联系人暂不能开启自动回复，请刷新状态。")
            if enabled:
                updated.add(talker)
            else:
                updated.discard(talker)
        if len(updated) > _MAX_SELECTION:
            raise PanelError("已达到 2000 人的名单上限，请减少勾选后保存。")
        verify()
        current, _, _ = _snapshot(selection, items, proof)
        if current["revision"] != snapshot["revision"]:
            raise PanelError("名单已变化，请刷新后重新勾选。")
        if updated != chosen or not snapshot["selection_exists"]:
            selection.save(updated)
        return _snapshot(selection, items, proof)[0]


def main():
    parser = argparse.ArgumentParser(description="独立实验版本机联系人面板")
    parser.add_argument("action", choices=["list", "save"])
    args = parser.parse_args()
    snapshot, error, code = None, None, None
    runtime = None
    try:
        request = _read_changes(sys.stdin.buffer) if args.action == "save" else None
        selection, items, proof, verify, runtime = _connect()
        if request is None:
            snapshot = _snapshot(selection, items, proof)[0]
        else:
            snapshot = _apply_changes(selection, items, proof, verify, request)
    except PanelError as exc:
        error = str(exc)
    except SelectionError:
        error = "无法读取或保存 R8 独立实验版 名单，请检查本机名单配置。"
    except ReaderError as exc:
        code = (exc.code if isinstance(exc.code, str)
                and re.fullmatch(r"[a-z][a-z0-9_]{0,63}", exc.code) else "native_contact_read_failed")
        temporary = code in {"snapshot_busy", "snapshot_deadline_exceeded", "native_runtime_deadline_exceeded",
                             "cipher_query_deadline_exceeded", "cipher_query_busy"}
        error = ("微信数据库正在更新，请稍后刷新。诊断编号：" if temporary
                 else "联系人读取无法核对，请保留诊断编号：") + code
    except Exception:
        error = "联系人操作未完成，请确认独立读取连接后重试。"
    finally:
        if runtime is not None:
            runtime.close()
    print(json.dumps({"snapshot": snapshot, "error": error, "code": code}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
