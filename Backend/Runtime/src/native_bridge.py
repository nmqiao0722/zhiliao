"""R8-only native connection. This module never creates a sender or uses HTTP."""
from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parent
RESEARCH_ROOT = ROOT.parent.parent
if not (ROOT / "zhiliao_reader").is_dir():
    # Source execution uses the adjacent, independently maintained R8 reader.
    sys.path.insert(0, str(RESEARCH_ROOT / "src"))

from zhiliao_reader.errors import ReaderError, SourceUnavailable
from zhiliao_reader.legacy_compat import NativeCompatibilityClient
from zhiliao_reader.native_runtime import NativeRuntime


def native_data_dir(home=None):
    from zhiliao_local_paths import data_dir
    return data_dir(home)


def open_native_runtime():
    profile = native_data_dir()
    bundled = ROOT.parent / "native/libsqlcipher.dylib"
    library = bundled if bundled.is_file() else RESEARCH_ROOT / "vendor/native/libsqlcipher.dylib"
    return NativeRuntime(profile, lab_root=profile / "reader-cache", library_path=library, selected_only=True)


def native_client(runtime):
    return NativeCompatibilityClient(runtime.provider_factory,
                                     expected_account=runtime.account_id,
                                     identity_guard=runtime.identity_guard, max_rows=5000)


def require_startup_prerequisites(runtime):
    """Nonce is deliberately absent: this gate runs before its first send."""
    from mac_dialogs import LocalSetupError
    if runtime.identity_guard(runtime.account_id) is not True:
        raise LocalSetupError("当前微信账号无法核对，独立实验版没有发送。诊断编号：native_identity_unverified")
    if getattr(runtime, "startup_prerequisites_ready", False) is not True:
        raise LocalSetupError("独立读取尚未完成账号和消息标识验收；自动发送未启用，也没有发送启动校验码。诊断编号：native_startup_not_attested")


def connection_status():
    runtime = None
    try:
        runtime = open_native_runtime()
        client = native_client(runtime)
        ready = client.health().get("ready") is True
        prerequisites = getattr(runtime, "startup_prerequisites_ready", False) is True
        return {"bound": True, "native_read_ready": ready,
                "startup_prerequisites_ready": prerequisites,
                "automatic_reply_ready": getattr(runtime, "automatic_reply_ready", False) is True,
                "native_status": ("独立读取已连接；启动时核对发送回执" if prerequisites
                                  else "独立读取已连接；自动发送验收未完成"),
                "connection_code": "native_read_ready" if ready else "native_read_not_ready"}
    except ReaderError as error:
        return {"bound": False, "native_read_ready": False,
                "startup_prerequisites_ready": False, "automatic_reply_ready": False,
                "native_status": "独立读取未就绪，请保留诊断编号。", "connection_code": error.code}
    except Exception:
        return {"bound": False, "native_read_ready": False,
                "startup_prerequisites_ready": False, "automatic_reply_ready": False,
                "native_status": "独立读取连接尚未完成。", "connection_code": "native_connection_unavailable"}
    finally:
        if runtime is not None:
            runtime.close()


def make_account_guard(client, data_dir, runtime):
    from bot_account import (AccountGuard, AccountError, account_error_from_exception,
                             persist_account_diagnostic)

    transient_receipts = frozenset({"snapshot_busy", "snapshot_deadline_exceeded",
                                   "native_runtime_deadline_exceeded", "cipher_query_deadline_exceeded", "cipher_query_busy"})

    def reader_error(error):
        return AccountError("独立数据库回执无法核对，已停止；请保留诊断编号。", code=error.code)

    class NativeAccountGuard(AccountGuard):
        _native_receipt_poll_active = False
        _native_receipt_transient = False
        _native_binding = False
        _native_receipt_deadline = None

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._native_last_verified_monotonic = None
            self._native_verified_session = None

        def _remember_verified_session(self):
            self._native_verified_session = (self._wxid, self._proof, self._nonce,
                                             self._since, runtime.account_id)
            self._native_last_verified_monotonic = time.monotonic()

        def _clear_verified_session(self):
            self._native_last_verified_monotonic = None
            self._native_verified_session = None

        def bind(self, *args, **kwargs):
            self._clear_verified_session()
            self._native_binding = True
            self._native_receipt_poll_active = self._native_receipt_transient = False
            try:
                result = super().bind(*args, **kwargs)
                self._remember_verified_session()
                return result
            except Exception:
                self._clear_verified_session()
                raise
            finally:
                self._native_binding = False
                self._native_receipt_poll_active = self._native_receipt_transient = False
                self._native_receipt_deadline = None

        def _unchanged(self, proof):
            receipt_wait = (self._native_binding and self._native_receipt_poll_active
                            and self._native_receipt_transient and not self._wxid)
            if receipt_wait:
                # A failed disposable copy clears read_ready. While the base
                # bind loop is waiting for its already-attempted nonce, pinned
                # login/profile/attestation/library and original local proof
                # still must hold. This branch cannot authorize another send.
                if runtime.identity_guard(runtime.account_id) is not True:
                    raise AccountError("微信身份或独立读取配置已变化，已停止。", code="native_identity_unverified")
            else:
                if self._wxid:
                    readiness = getattr(runtime, "readiness", None)
                    read_ready = (readiness.get("read_ready") if isinstance(readiness, Mapping)
                                  else getattr(runtime, "read_ready", False))
                    if read_ready is not True:
                        # A disposable copy failure clears readiness, without
                        # invalidating the pinned account or an earlier nonce.
                        # Recover only through a fresh guarded health read.
                        self._ready()
                require_startup_prerequisites(runtime)
            return super()._unchanged(proof)

        def check(self):
            verified_at = self._native_last_verified_monotonic
            session = (self._wxid, self._proof, self._nonce, self._since, runtime.account_id)
            age = None if verified_at is None else time.monotonic() - verified_at
            cached = (bool(self._wxid and self._nonce) and self._proof is not None
                      and self._native_verified_session == session
                      and age is not None and 0 <= age < 15)
            if not cached:
                try:
                    super().check()
                except Exception:
                    self._clear_verified_session()
                    raise
                self._remember_verified_session()
                return
            try:
                # Cache only the same session's confirmed startup nonce. STOP,
                # login/profile/attestation and the original local proof still
                # gate every call; a lost read-ready flag needs fresh health.
                self._stop()
                self._unchanged(self._proof)
                self._stop()
                if not 0 <= time.monotonic() - verified_at < 15:
                    # A readiness recovery may itself cross the cache expiry.
                    # Never extend old nonce proof by time spent recovering.
                    super().check()
                    self._remember_verified_session()
            except Exception as exc:
                self._clear_verified_session()
                error = account_error_from_exception(exc, "local")
                persist_account_diagnostic(self.data_dir, error)
                raise error from None

        def _ready(self):
            if runtime.identity_guard(runtime.account_id) is not True:
                raise AccountError("当前微信与独立读取账号不一致，已停止。", code="native_identity_unverified")
            try:
                health = self.client.health()
            except ReaderError as error:
                raise reader_error(error) from None
            if (not isinstance(health, dict) or health.get("ok") is not True
                    or health.get("ready") is not True or health.get("accountId") != runtime.account_id):
                raise AccountError("独立微信数据库尚未就绪，已停止。", code="native_read_not_ready")

        def _candidate(self):
            self._ready()
            return runtime.account_id

        def _warm_cache(self):
            try:
                return super()._warm_cache()
            except ReaderError as error:
                raise reader_error(error) from None

        def _helper_records(self, start, end):
            startup_wait = self._native_binding and self._native_receipt_poll_active and not self._wxid
            remaining = (self._native_receipt_deadline - time.monotonic()
                         if startup_wait and self._native_receipt_deadline is not None else 2.0)
            if remaining <= 0:
                return []
            try:
                # One bounded snapshot per outer-loop probe; no inner sleep,
                # retry or send. The inherited 15-second loop owns scheduling.
                records = self.client.raw_receipt_chatlog(self._helper, start, end,
                                                         timeout=min(2.0, remaining))
                if not isinstance(records, list) or not all(isinstance(row, dict) for row in records):
                    raise AccountError("独立数据库回执格式无法核对，已停止。", code="native_receipt_invalid")
                self._native_receipt_transient = False
                return records
            except ReaderError as error:
                if startup_wait and isinstance(error, SourceUnavailable) and error.code in transient_receipts:
                    self._native_receipt_transient = True
                    return []
                raise reader_error(error) from None

        def _marker(self, wxid, start, end):
            matching = [row for row in self._helper_records(start, end) if row.get("content") == self._nonce]
            if any(row.get("isSender") is not True or row.get("senderId") != wxid for row in matching):
                raise AccountError("文件传输助手校验码的本人身份不一致，已停止。", code="selftest_identity_mismatch")
            # Local pending rows (zero/missing server ID) do not prove delivery.
            return any(type(row.get("serverId")) is int and row["serverId"] > 0 for row in matching)

        def _send_selftest(self, sender, proof, **kwargs):
            require_startup_prerequisites(runtime)
            result = super()._send_selftest(sender, proof, **kwargs)
            self._native_receipt_deadline = time.monotonic() + 15
            self._native_receipt_poll_active = True
            return result

    return NativeAccountGuard(client, data_dir)
