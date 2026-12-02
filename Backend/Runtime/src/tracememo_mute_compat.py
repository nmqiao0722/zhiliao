"""Narrow local TraceMemo2.5.2 compatibility fix; no key extraction.

Only a user's already-installed, exact upstream app is adapted. The complete
original app is retained for rollback. No upstream application code is shipped.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import struct
import subprocess
import sys
import time
import uuid

VERSION = "2.5.2"
BUNDLE_ID = "com.tracememo.app"
ASAR_SHA256 = "b309f12d379723ff5ddf8174a4a557fe683959cfde590131abd6dc1076216367"
CHUNK_SHA256 = "5a7d346f7d4a0d53170fbf02572e6ab7b7755689913e45f8ea4ad39cc0a95c1d"
LEGACY_PATCHED_ASAR_SHA256 = "75724e4e04d6e34282c30d0035399dfd3cceeec01e07f55fdab64b11452cab3a"
LEGACY_CHUNK_SHA256 = "db76d202be77b109ba059f84a8572db203e6c97a07aed3ed1d36581239c532cc"
PREVIOUS_PATCHED_ASAR_SHA256 = "22327cbcf87d365312a76cbcafa766f683f681cf6978122369544bc888933b20"
PREVIOUS_CHUNK_SHA256 = "172a80c94a9a5cdb592c884da0acc8e4de30ff93e93f1b36f468b234957d754a"
PATCHED_ASAR_SHA256 = "7ad279dbb45607ebf32e56b1bf9b9c6eeb0166c47e3c4daa4cb2fb2997f4d90a"
CURRENT_PATCHED_ASAR_SHA256 = "586e7affe143c49a28e5d3d90174f1d21e6d69918d6a42a0de83e50208c57b75"
CURRENT_CHUNK_SHA256 = "e1e4039c52a926ecac9676b6c64b162076a9361a3f2e2e67a524069db4e008f6"
CHUNK = "out/main/chunks/group-report-service-0Nd0loXK.js"
MARKER = "wechat-private-mute-compat-v2.json"
LEGACY_PATCH_ID = "private-mute-and-bounded-reads-252-v2"
PREVIOUS_PATCH_ID = "private-mute-bounded-reads-live-sessions-252-v3"
CURRENT_PATCH_ID = "private-mute-bounded-live-session-refresh-252-v4"
PATCH_ID = "private-mute-live-contact-names-252-v5"

# Native monitor events can be missed. The contact endpoint already requests
# hydrateStatuses; refresh its session registry at most once every two seconds,
# without allowing concurrent callers to invalidate an in-flight refresh.
_SESSION_REFRESH = '''    if (options.hydrateStatuses && !this.sessionsInFlight
        && Date.now() - (this.liveSessionRegistryReadAt || 0) >= 2000) {
      this.invalidateSessionCache();
      this.liveSessionRegistryReadAt = Date.now();
    }
'''

# The contact list can include a session absent from WechatDb's startup-only
# chatMd5ToUsername map. Refresh from the same canonical session registry before
# every lookup; no display-name fallback and no change to unread/mute metadata.
_SESSION_MAP_REFRESH = '''    for (const session of this.wcdb4Client.getSessions()) {
      const username = session.username;
      if (typeof username === "string" && /^[A-Za-z0-9_.@-]{1,256}$/.test(username)) {
        this.chatMd5ToUsername.set(this.md5(username), username);
      }
    }
'''

# Our replacement uses the existing native read-only status function. Missing
# status remains undefined; clearing before lookup prevents stale false values.
_METHOD = '''  async refreshSessionStatusesAsync() {
    if (this.sessionStatusesInFlight) {
      await this.sessionStatusesInFlight;
      return;
    }
    this.sessionStatusCache.clear();
    if (this.cachedSessions) {
      this.cachedSessions = this.cachedSessions.map((session) => ({
        ...session, isMuted: void 0, isFolded: void 0
      }));
    }
    const sessions = this.cachedSessions;
    if (!sessions?.length || !this.wcdbGetContactStatus) return;
    const usernames = [...new Set(sessions.map((session) => session.username)
      .filter((username) => typeof username === "string" && /^[A-Za-z0-9_.@-]{1,256}$/.test(username)))];
    if (!usernames.length) return;
    const request = (async () => {
      try {
        // Session display-name caches can retain an old remark while the Mac
        // sidebar uses the current contact name. Read the native contact table
        // by canonical username, never infer a shorter name from a prefix.
        if (typeof this.readContactMemberNamesAsync === "function") {
          const names = await this.readContactMemberNamesAsync(usernames);
          if (names instanceof Map && this.cachedSessions) {
            this.cachedSessions = this.cachedSessions.map((session) => {
              const name = names.get(session.username);
              if (!name) return session;
              const remark = typeof name.remark === "string" ? name.remark.trim() : "";
              const nickname = typeof name.wechatNickname === "string" ? name.wechatNickname.trim() : "";
              return {...session, remark, wechatNickname: nickname,
                nickname: remark || nickname || session.nickname};
            });
          }
        }
        const map = await this.callJsonAsync(this.wcdbGetContactStatus, JSON.stringify(usernames));
        for (const username of usernames) {
          const status = map?.[username];
          this.sessionStatusCache.set(username, {
            isFolded: typeof status?.isFolded === "boolean" ? status.isFolded : void 0,
            isMuted: typeof status?.isMuted === "boolean" ? status.isMuted : void 0
          });
        }
        if (this.cachedSessions) {
          this.cachedSessions = this.cachedSessions.map((session) => ({
            ...session, isMuted: void 0, isFolded: void 0,
            ...this.sessionStatusCache.get(session.username)
          }));
        }
        this.sessionStatusesUpdatedAt = Date.now();
      } catch (error) {
        console.warn("[private-mute-compat] contact status unavailable");
      }
    })();
    this.sessionStatusesInFlight = request;
    try {
      await request;
    } finally {
      if (this.sessionStatusesInFlight === request) this.sessionStatusesInFlight = null;
    }
  }
'''

# The pinned HTTP server calls synchronous getMessages. Its normal empty-cursor
# fallback reads all-time history before filtering. This early-return path only
# handles explicitly bounded reads, across every native-discovered shard.
_BOUNDED_READ = '''    if (startTime || endTime) {
      if (!this.wcdbGetMessageTableStats || !this.wcdbExecQuery) {
        throw new Error("Bounded message lookup unavailable");
      }
      const begin = this.normalizeTimestamp(startTime || 0);
      const end = this.normalizeTimestamp(endTime || 0);
      if (!Number.isFinite(begin) || !Number.isFinite(end) || !(begin > 0 || end > 0)
          || (begin > 0 && end > 0 && begin > end)) {
        throw new Error("Invalid bounded message range");
      }
      const stats = this.callJson((handle, output) => this.wcdbGetMessageTableStats(handle, username, output));
      if (!Array.isArray(stats)) throw new Error("Invalid message table inventory");
      let stores = this.parseMessageStores(stats);
      if (stores.length !== stats.length) throw new Error("Incomplete message table inventory");
      const readNames = (dbPath, tableName) => {
        const escaped = tableName.replace(/'/g, "''");
        const sql = `SELECT name FROM sqlite_master WHERE type='table' AND (name='${escaped}' OR name LIKE 'Name2Id%') ORDER BY name DESC`;
        const names = this.callJson((handle, output) => this.wcdbExecQuery(handle, "message", dbPath, sql, output));
        if (!Array.isArray(names) || names.some((row) => !row || typeof row.name !== "string")) {
          throw new Error("Invalid message shard schema");
        }
        return names;
      };
      if (!stores.length) {
        const paths = this.getMessageDatabasePaths(username);
        if (!Array.isArray(paths) || !paths.length) throw new Error("Message shards unavailable");
        const tableName = `Msg_${this.md5(username)}`;
        for (const dbPath of paths) {
          const names = readNames(dbPath, tableName);
          if (names.some((row) => row.name === tableName)) {
            const senderTableName = names.find((row) => /^Name2Id/i.test(row.name))?.name;
            if (!senderTableName) throw new Error("Message sender mapping unavailable");
            stores.push({dbPath, tableName, senderTableName});
          }
        }
      } else {
        const namesByPath = new Map();
        stores = stores.map((store) => {
          if (!namesByPath.has(store.dbPath)) namesByPath.set(store.dbPath, readNames(store.dbPath, store.tableName));
          const senderTableName = namesByPath.get(store.dbPath).find((row) => /^Name2Id/i.test(row.name))?.name;
          if (!senderTableName) throw new Error("Message sender mapping unavailable");
          return {...store, senderTableName};
        });
      }
      const uniqueStores = new Map(stores.map((store) => [JSON.stringify([store.dbPath, store.tableName]), store]));
      const where = [begin > 0 ? `"create_time" >= ${begin}` : "", end > 0 ? `"create_time" <= ${end}` : ""].filter(Boolean);
      const allRows = [];
      for (const store of uniqueStores.values()) {
        const pageSize = maxRows || 5000;
        const direction = maxRows ? "DESC" : "ASC";
        let offset = 0;
        while (true) {
          const sql = `${this.messageTableSelect(store)} WHERE ${where.join(" AND ")} ORDER BY "create_time" ${direction}, "local_id" ${direction} LIMIT ${pageSize} OFFSET ${offset}`;
          const rows = this.callJson((handle, output) => this.wcdbExecQuery(handle, "message", store.dbPath, sql, output));
          if (!Array.isArray(rows) || rows.length > pageSize || rows.some((row) => !row || typeof row !== "object" || Array.isArray(row))) {
            throw new Error("Invalid bounded message result");
          }
          for (const row of rows) {
            const kind = Number(row.local_type);
            if (row.local_type === null || row.local_type === void 0 || row.local_type === ""
                || typeof row.local_type === "boolean" || !Number.isSafeInteger(kind) || kind < 0) {
              throw new Error("Message type unavailable");
            }
            if ((kind & 65535) === 1
                && !(typeof row.sender_username === "string" && row.sender_username.trim())
                && typeof row.computed_is_send !== "boolean" && typeof row.is_send !== "boolean") {
              throw new Error("Message sender unavailable");
            }
          }
          allRows.push(...rows);
          if (maxRows || rows.length < pageSize) break;
          offset += rows.length;
        }
      }
      const current = this.finalizeMessages(username, allRows, startTime, endTime, maxRows);
      const recovered = this.recallJournalEnabled ? this.readRecallJournal(username, startTime, endTime) : [];
      return this.mergeMessageRows(current, recovered, maxRows);
    }
'''


class MuteCompatError(RuntimeError):
    def __init__(self, code, message):
        self.code = code
        super().__init__(message)


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _fail(code, message):
    raise MuteCompatError(code, message)


def _read_asar(data):
    try:
        first, size, payload, length = struct.unpack("<4I", data[:16])
        if first != 4 or size != payload + 4 or size % 4 or not 0 < length <= size - 8:
            raise ValueError()
        if 8 + size > len(data):
            raise ValueError()
        header_bytes = data[16:16 + length]
        header = json.loads(header_bytes)
        if not isinstance(header, dict) or not isinstance(header.get("files"), dict):
            raise ValueError()
        return header, data[8 + size:], header_bytes
    except (ValueError, TypeError, struct.error, UnicodeError):
        _fail("asar_invalid", "TraceMemo 应用包结构无法核对，未修改原应用。")


def _entries(header):
    def walk(node, prefix=""):
        for name, value in node["files"].items():
            path = prefix + name
            if "files" in value:
                yield from walk(value, path + "/")
            elif not value.get("unpacked") and "offset" in value:
                yield path, value
    yield from walk(header)


def _serialize_asar(header, payload):
    raw = json.dumps(header, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    body = struct.pack("<I", len(raw)) + raw
    body += b"\0" * ((-len(body)) % 4)
    header_pickle = struct.pack("<I", len(body)) + body
    return struct.pack("<II", 4, len(header_pickle)) + header_pickle + payload, _sha(raw)


def _patch_asar(data, *, expected_asar=ASAR_SHA256, expected_chunk=CHUNK_SHA256,
                legacy=False, previous=False, current=False):
    if _sha(data) != expected_asar:
        _fail("unsupported_asar", "此 TraceMemo 安装包与已核对版本不同，未修改原应用。")
    header, payload, _ = _read_asar(data)
    entries = list(_entries(header))
    target = [entry for path, entry in entries if path == CHUNK]
    if len(target) != 1:
        _fail("chunk_missing", "TraceMemo 状态组件无法核对，未修改原应用。")
    target = target[0]
    start, size = int(target["offset"]), target["size"]
    old = payload[start:start + size]
    if len(old) != size or _sha(old) != expected_chunk:
        _fail("unsupported_chunk", "TraceMemo 状态组件版本不同，未修改原应用。")
    text = old.decode("utf-8")
    begin, end = "  async refreshSessionStatusesAsync() {\n", "  invalidateSessionCache() {\n"
    if text.count(begin) != 1 or text.count(end) != 1:
        _fail("method_not_unique", "TraceMemo 状态组件定位失败，未修改原应用。")
    left, right = text.index(begin), text.index(end)
    if right <= left:
        _fail("method_order", "TraceMemo 状态组件定位失败，未修改原应用。")
    text = text[:left] + _METHOD + text[right:]
    if not legacy and not previous and not current:
        getter = "  getMessages(username, startTime, endTime, options = {}) {\n"
        getter_end = "  async getMessagesAsync("
        if text.count(getter) != 1 or text.count(getter_end) != 1:
            _fail("message_method_not_unique", "TraceMemo 消息组件定位失败，未修改原应用。")
        getter_start, getter_stop = text.index(getter), text.index(getter_end)
        insert = text.find("    try {\n", getter_start, getter_stop)
        if insert < 0:
            _fail("message_method_missing", "TraceMemo 消息组件定位失败，未修改原应用。")
        text = text[:insert] + _BOUNDED_READ + text[insert:]
    mapping = "  ensureChatTableMapping() {\n"
    if text.count(mapping) != 1:
        _fail("session_mapping_not_unique", "TraceMemo 会话索引定位失败，未修改原应用。")
    if not previous and not current:
        text = text.replace(mapping, mapping + _SESSION_MAP_REFRESH, 1)
    registry = "  async getSessionsAsync(options = {}) {\n"
    if text.count(registry) != 1:
        _fail("session_registry_not_unique", "TraceMemo 联系人刷新组件定位失败，未修改原应用。")
    if not current:
        text = text.replace(registry, registry + _SESSION_REFRESH, 1)
    new = text.encode("utf-8")
    delta = len(new) - size
    for path, entry in entries:
        offset, length = int(entry["offset"]), entry["size"]
        if offset < 0 or length < 0 or offset + length > len(payload):
            _fail("asar_range", "TraceMemo 应用包索引异常，未修改原应用。")
        if path != CHUNK and offset < start + size and offset + length > start:
            _fail("asar_overlap", "TraceMemo 应用包索引重叠，未修改原应用。")
        if offset >= start + size:
            entry["offset"] = str(offset + delta)
    integrity = target.get("integrity", {})
    block_size = integrity.get("blockSize", 4194304)
    if type(block_size) is not int or not 0 < block_size <= 16777216:
        _fail("integrity_invalid", "TraceMemo 完整性信息异常，未修改原应用。")
    target["size"] = len(new)
    target["integrity"] = {"algorithm": "SHA256", "hash": _sha(new), "blockSize": block_size,
                           "blocks": [_sha(new[i:i + block_size]) for i in range(0, len(new), block_size)]}
    return _serialize_asar(header, payload[:start] + new + payload[start + size:])


def _run(args, *, timeout=60):
    try:
        return subprocess.run(args, check=True, capture_output=True, text=True, timeout=timeout).stdout
    except (OSError, subprocess.SubprocessError):
        _fail("native_command_failed", "TraceMemo 本机兼容处理未完成；原应用会保留或还原。")


def _app_info(app):
    try:
        value = plistlib.loads((app / "Contents/Info.plist").read_bytes())
        if value.get("CFBundleIdentifier") != BUNDLE_ID or value.get("CFBundleShortVersionString") != VERSION:
            raise ValueError()
        if app.is_symlink():
            raise ValueError()
        return value
    except (OSError, ValueError, TypeError, plistlib.InvalidFileException):
        _fail("unsupported_app", "需要已核对的 TraceMemo 2.5.2；本次未修改原应用。")


_RUNNING_APPS_SCRIPT = '''function run() {
    ObjC.import('AppKit');
    const applications = $.NSWorkspace.sharedWorkspace.runningApplications;
    const result = [];
    for (let index = 0; index < applications.count; index++) {
        const application = applications.objectAtIndex(index);
        const identifier = ObjC.unwrap(application.bundleIdentifier);
        if (identifier !== 'com.tracememo.app') continue;
        result.push({
            bundle_id: identifier,
            bundle_path: ObjC.unwrap(application.bundleURL.path),
            executable_path: ObjC.unwrap(application.executableURL.path),
            pid: Number(application.processIdentifier)
        });
    }
    return JSON.stringify(result);
}'''


def _active_apps():
    # Process command prefixes also match "TraceMemo Helper (Renderer)" and
    # turn one Electron application into several nested .app bundles. Ask the
    # native application registry for the exact bundle instead. This reads
    # AppKit locally; it does not control System Events or need accessibility.
    output = _run(["/usr/bin/osascript", "-l", "JavaScript", "-e", _RUNNING_APPS_SCRIPT], timeout=15)
    try:
        rows = json.loads(output)
        if not isinstance(rows, list):
            raise ValueError()
        processes = {}
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get("bundle_id"), str):
                raise ValueError()
            if row["bundle_id"] != BUNDLE_ID:
                continue
            bundle, executable, pid = row.get("bundle_path"), row.get("executable_path"), row.get("pid")
            if (not isinstance(bundle, str) or not isinstance(executable, str)
                    or "\0" in bundle or "\0" in executable
                    or type(pid) is not int or pid <= 0):
                raise ValueError()
            app, binary = Path(bundle), Path(executable)
            if not app.is_absolute() or app.suffix != ".app" or not binary.is_absolute():
                raise ValueError()
            app, binary = app.resolve(), binary.resolve()
            if binary != app / "Contents/MacOS/TraceMemo":
                raise ValueError()
            processes.setdefault(app, set()).add(pid)
        if any(len(pids) > 1 for pids in processes.values()):
            _fail("multiple_active_apps", "检测到多个 TraceMemo 主应用进程，请只保留正在连接微信的那一个。")
        return set(processes)
    except MuteCompatError:
        raise
    except (ValueError, TypeError, OSError, RuntimeError):
        _fail("process_inventory_invalid", "TraceMemo 主应用运行状态无法核对，未修改应用；请保留此提示。")


def _discover(home):
    active = _active_apps()
    if len(active) > 1:
        _fail("multiple_active_apps", "检测到多个 TraceMemo，请只保留正在连接微信的那一个。")
    if active:
        app = next(iter(active))
        _app_info(app)
        return app
    candidates = {p.resolve() for p in (Path(home) / "Applications/TraceMemo.app", Path("/Applications/TraceMemo.app")) if p.exists()}
    if len(candidates) != 1:
        _fail("app_ambiguous", "未能唯一定位 TraceMemo 2.5.2，请先打开正在使用的 TraceMemo。")
    app = next(iter(candidates))
    _app_info(app)
    return app


def _quit(app):
    if app not in _active_apps():
        return
    _run(["/usr/bin/osascript", "-e", 'tell application id "com.tracememo.app" to quit'], timeout=20)
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if app not in _active_apps():
            return
        time.sleep(.2)
    _fail("quit_timeout", "TraceMemo 尚未正常退出，未替换原应用；请关闭它后重试。")


def _open(app):
    _run(["/usr/bin/open", str(app)], timeout=20)


def _marker(app, *, legacy=False, previous=False, current=False):
    try:
        value = json.loads((app / "Contents/Resources" / MARKER).read_text("utf-8"))
        expected_id = LEGACY_PATCH_ID if legacy else PREVIOUS_PATCH_ID if previous else CURRENT_PATCH_ID if current else PATCH_ID
        expected_sha = LEGACY_PATCHED_ASAR_SHA256 if legacy else PREVIOUS_PATCHED_ASAR_SHA256 if previous else CURRENT_PATCHED_ASAR_SHA256 if current else PATCHED_ASAR_SHA256
        if value.get("patch_id") != expected_id or value.get("asar_sha256") != expected_sha:
            raise ValueError()
        return value
    except (OSError, ValueError, TypeError):
        _fail("marker_invalid", "TraceMemo 兼容标记无法核对，未修改原应用。")


def inspect_private_mute_support(home):
    """Experimental startup only inspects the shared reader; never patch it."""
    if sys.platform != 'darwin':
        _fail('mac_required', '此实验版需要在 Mac 上运行。')
    app = _discover(home)
    _app_info(app)
    try:
        digest = _sha((app / 'Contents/Resources/app.asar').read_bytes())
    except OSError:
        _fail('asar_unreadable', '无法核对现有数据读取组件，没有修改它。')
    if digest != PATCHED_ASAR_SHA256:
        _fail('shared_reader_not_compatible', '现有数据读取组件与本实验版不匹配。本版不会修改共享组件，请保留提示；原版文件仍保留。')
    value = _marker(app)
    _run(['/usr/bin/codesign', '--verify', '--deep', '--strict', str(app)])
    return {'status': 'already_patched', 'app': str(app), 'backup': value.get('backup'), 'restarted': False}


def ensure_private_mute_support(home):
    """Adapt exact local2.5.2 app once; return safe status, never API secrets."""
    if sys.platform != "darwin":
        _fail("mac_required", "TraceMemo 兼容处理需要在这台 Mac 上运行。")
    app = _discover(home)
    info = _app_info(app)
    asar = app / "Contents/Resources/app.asar"
    try:
        original = asar.read_bytes()
    except OSError:
        _fail("asar_unreadable", "无法读取 TraceMemo 应用组件，未修改原应用。")
    digest = _sha(original)
    if digest == PATCHED_ASAR_SHA256:
        value = _marker(app)
        _run(["/usr/bin/codesign", "--verify", "--deep", "--strict", str(app)])
        return {"status": "already_patched", "app": str(app), "backup": value.get("backup"), "restarted": False}
    original_backup = None
    if digest in {LEGACY_PATCHED_ASAR_SHA256, PREVIOUS_PATCHED_ASAR_SHA256, CURRENT_PATCHED_ASAR_SHA256}:
        legacy = digest == LEGACY_PATCHED_ASAR_SHA256
        current = digest == CURRENT_PATCHED_ASAR_SHA256
        previous_value = _marker(app, legacy=legacy, previous=not legacy and not current, current=current)
        original_backup = Path(previous_value.get("backup", ""))
        if (original_backup.parent != app.parent or original_backup.is_symlink()
                or not re.fullmatch(r"\.TraceMemo-private-mute-backup-[0-9-]+-[a-f0-9]{8}\.app", original_backup.name)):
            _fail("backup_invalid", "原版 TraceMemo 备份无法核对，未修改当前应用。")
        _app_info(original_backup)
        if _sha((original_backup / "Contents/Resources/app.asar").read_bytes()) != ASAR_SHA256:
            _fail("backup_changed", "原版 TraceMemo 备份无法核对，未修改当前应用。")
        _run(["/usr/bin/codesign", "--verify", "--deep", "--strict", str(original_backup)])
        patched, header_hash = _patch_asar(
            original, expected_asar=digest,
            expected_chunk=LEGACY_CHUNK_SHA256 if legacy else CURRENT_CHUNK_SHA256 if current else PREVIOUS_CHUNK_SHA256,
            legacy=legacy, previous=not legacy and not current, current=current)
    else:
        patched, header_hash = _patch_asar(original)
    if _sha(patched) != PATCHED_ASAR_SHA256:
        _fail("patch_integrity", "兼容组件完整性校验失败，未修改原应用。")
    _run(["/usr/bin/codesign", "--verify", "--deep", "--strict", str(app)])
    token = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:8]
    stage = app.parent / (".TraceMemo-private-mute-stage-" + token + ".app")
    backup = app.parent / (".TraceMemo-private-mute-backup-" + token + ".app")
    cleanup_stage = True
    try:
        _run(["/usr/bin/ditto", str(app), str(stage)], timeout=120)
        _app_info(stage)
        staged_asar = stage / "Contents/Resources/app.asar"
        if _sha(staged_asar.read_bytes()) != digest:
            _fail("copy_changed", "TraceMemo 复制校验失败，未修改原应用。")
        staged_asar.write_bytes(patched)
        integrity = info.get("ElectronAsarIntegrity")
        if not isinstance(integrity, dict) or "Resources/app.asar" not in integrity:
            _fail("plist_integrity_missing", "TraceMemo 完整性配置无法核对，未修改原应用。")
        integrity["Resources/app.asar"] = {"algorithm": "SHA256", "hash": header_hash}
        (stage / "Contents/Info.plist").write_bytes(plistlib.dumps(info, sort_keys=False))
        (stage / "Contents/Resources" / MARKER).write_text(json.dumps({
            "patch_id": PATCH_ID, "asar_sha256": PATCHED_ASAR_SHA256,
            "backup": str(original_backup or backup), "original_asar_sha256": ASAR_SHA256,
        }, ensure_ascii=False), "utf-8")
        _run(["/usr/bin/codesign", "--force", "--sign", "-", "--preserve-metadata=identifier,entitlements,requirements,flags,runtime", str(stage)], timeout=120)
        _run(["/usr/bin/codesign", "--verify", "--deep", "--strict", str(stage)])
        _quit(app)
        # Recheck after the long copy/sign phase: never replace a changed app.
        if _sha(asar.read_bytes()) != digest:
            _fail("original_changed", "TraceMemo 在处理期间发生更新，未替换原应用。")
        os.replace(app, backup)
        os.replace(stage, app)
        _open(app)
        return {"status": "patched", "app": str(app), "backup": str(backup), "restarted": True}
    except BaseException as exc:
        # Inspect filesystem state instead of a flag set after rename: Ctrl+C
        # can arrive after the OS moved the bundle but before Python resumes.
        if backup.exists():
            try:
                if app.exists():
                    _quit(app)
                    os.replace(app, stage)
                os.replace(backup, app)
                _open(app)
            except BaseException:
                # Keep every complete bundle if even rollback is interrupted.
                cleanup_stage = False
                _fail("rollback_failed", "TraceMemo 还原未完成；完整原应用保留在同目录隐藏备份中，请勿删除。")
        if not isinstance(exc, Exception) or isinstance(exc, MuteCompatError):
            raise
        _fail("patch_failed", "TraceMemo 兼容处理未完成；原应用已保留或还原。")
    finally:
        if cleanup_stage and app.exists() and stage.exists():
            shutil.rmtree(stage)


def restore_private_mute_support(home):
    if sys.platform != "darwin":
        _fail("mac_required", "还原需要在这台 Mac 上运行。")
    app = _discover(home)
    _app_info(app)
    try:
        digest = _sha((app / "Contents/Resources/app.asar").read_bytes())
    except OSError:
        _fail("asar_unreadable", "无法读取 TraceMemo 应用组件，未修改当前应用。")
    if digest == ASAR_SHA256:
        # An accidental/repeated restore is a successful no-op only for the
        # exact supported original, including its complete signed resources.
        _run(["/usr/bin/codesign", "--verify", "--deep", "--strict", str(app)])
        return {"status": "already_original", "app": str(app)}
    if digest != PATCHED_ASAR_SHA256:
        _fail("patched_changed", "TraceMemo 已改变，未自动还原。")
    value = _marker(app)
    backup = Path(value.get("backup", ""))
    if (backup.parent != app.parent or not re.fullmatch(r"\.TraceMemo-private-mute-backup-[0-9-]+-[a-f0-9]{8}\.app", backup.name)
            or backup.is_symlink() or not backup.exists()):
        _fail("backup_invalid", "完整原应用备份无法核对，未修改当前应用。")
    _app_info(backup)
    if _sha((backup / "Contents/Resources/app.asar").read_bytes()) != ASAR_SHA256:
        _fail("backup_changed", "原应用备份完整性无法核对，未修改当前应用。")
    _run(["/usr/bin/codesign", "--verify", "--deep", "--strict", str(backup)])
    _quit(app)
    removed = app.parent / (".TraceMemo-private-mute-restored-" + uuid.uuid4().hex + ".app")
    try:
        os.replace(app, removed)
        os.replace(backup, app)
    except BaseException:
        # The replacement may already have completed when cancellation is
        # delivered. Restore only when the usual application path is absent.
        if not app.exists() and removed.exists():
            try:
                os.replace(removed, app)
            except BaseException:
                _fail("restore_rollback_failed", "还原被中断；完整应用仍保留在同目录隐藏备份中，请勿删除。")
        raise
    _open(app)
    return {"status": "restored", "app": str(app), "adapted_backup": str(removed)}


if __name__ == "__main__":
    try:
        result = restore_private_mute_support(Path.home()) if sys.argv[1:] == ["--restore"] else ensure_private_mute_support(Path.home())
        if result["status"] == "already_original":
            print("当前已经是原版，无需恢复。")
        else:
            print("TraceMemo 私聊免打扰兼容：" + result["status"])
    except MuteCompatError as error:
        print(str(error))
        print("诊断编号：" + error.code)
        raise SystemExit(1)
