"""Conservative cleanup restricted to a successfully verified test's own window."""
from __future__ import annotations


def capture_window_baseline(sender):
    try:
        value = sender._detached_call("anchor-diagnostics")
        rows = value.get("cg_windows")
        if (value.get("wechat_process_count") != 1 or value.get("cg_omitted") != 0
                or not isinstance(rows, list) or not rows or value.get("cg_window_count") != len(rows)):
            return None
        ids = [row.get("window_id") for row in rows if isinstance(row, dict)]
        if len(ids) != len(rows) or len(set(ids)) != len(ids) or any(type(i) is not int or i <= 0 for i in ids):
            return None
        return frozenset(ids)
    except Exception:
        return None


def cleanup_verified_selftest_window(sender, baseline, *, nonce_verified, check):
    # A failed, attempted or still-unverified nonce must retain its window.
    if nonce_verified is not True:
        return "preserved_nonce_unverified"
    if not isinstance(baseline, frozenset):
        return "preserved_inventory_unverified"
    anchor = getattr(sender, "_native_selftest_anchor", None)
    if (not isinstance(anchor, dict) or anchor.get("title") != "文件传输助手"
            or type(anchor.get("window_id")) is not int):
        return "preserved_anchor_unverified"
    identifier = anchor["window_id"]
    if identifier in baseline:
        return "preserved_preexisting"
    try:
        rows = sender._detached_windows()
        current = [row for row in rows if row["window_id"] == identifier]
        if not current:
            return "already_closed"
        # Only the exact window used by this test is owned. Neither a new
        # same-name window nor changed geometry is grounds to close anything.
        if len(current) != 1 or current[0] != anchor or sum(row["title"] == "文件传输助手" for row in rows) != 1:
            return "preserved_anchor_changed"
        check()
        sender._detached_call("activate", current[0])
        refreshed = sender._detached_windows()
        if [row for row in refreshed if row["window_id"] == identifier] != [anchor]:
            return "preserved_anchor_changed"
        check()
        # Unlike an unconditional close, this existing route also requires a
        # freshly verified empty editor, preserving a user's new draft.
        sender._detached_call("close-idle", anchor)
        if not any(row["window_id"] == identifier for row in sender._detached_windows()):
            return "closed_verified_test_window"
    except Exception:
        return "preserved_cleanup_unverified"
    return "preserved_cleanup_unverified"
