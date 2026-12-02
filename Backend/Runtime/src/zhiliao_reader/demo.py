"""Offline synthetic integration exercise; never a native-reader readiness test."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path
import sqlite3
import tempfile

from .comparison import compare_sources
from .errors import AccountMismatch, DataConflict
from .models import Account, Contact, Cursor, Message, MessagePage, validate_window
from .schemas import FIXTURE_DDL, FIXTURE_LAYOUT_ID
from .snapshot import create_candidate_snapshot
from .sqlite_reader import SQLiteSnapshotDataSource, SnapshotShard


_ACCOUNT = "synthetic_self"
_PEER_ONE = "synthetic_peer_one"
_PEER_TWO = "synthetic_peer_two"
_CONTACTS = (
    Contact(_PEER_ONE, "Synthetic one", (), "private", False),
    Contact(_PEER_TWO, "Synthetic two", (), "private", False),
    Contact("synthetic_muted", "Synthetic muted", (), "private", True),
    Contact("synthetic_unknown", "Synthetic unknown", (), "private", None),
)


def _message(shard: str, identity: str, peer: str, sequence: int, direction: str, body: str) -> Message:
    return Message(_ACCOUNT, peer, shard + ":" + identity, sequence, 1000,
                   direction, _ACCOUNT if direction == "outgoing" else peer, body)


# An independent, explicit expectation includes repeated raw IDs in two shards,
# simultaneous messages in two conversations, both directions, and a WAL row.
_EXPECTED = (
    _message("a", "same", _PEER_ONE, 1, "incoming", "synthetic-one"),
    _message("a", "reply", _PEER_ONE, 2, "outgoing", "synthetic-reply-one"),
    _message("a", "first", _PEER_TWO, 1, "incoming", "synthetic-two"),
    _message("b", "same", _PEER_ONE, 3, "incoming", "synthetic-three"),
    _message("b", "reply", _PEER_TWO, 3, "outgoing", "synthetic-reply-two"),
    _message("a", "wal-only", _PEER_TWO, 2, "incoming", "synthetic-wal-only"),
)


@dataclass(frozen=True)
class _Oracle:
    """Expected records in memory, independent of the SQL/snapshot reader."""

    def health(self) -> Account:
        return Account(_ACCOUNT, True, "synthetic_oracle")

    def list_contacts(self) -> tuple[Contact, ...]:
        return _CONTACTS

    def read_messages(self, talker: str, start_ms: int, end_ms: int,
                      limit: int = 200, cursor: Cursor | None = None) -> MessagePage:
        validate_window(start_ms, end_ms, limit, cursor)
        selected = tuple(sorted((item for item in _EXPECTED
                                 if item.talker == talker
                                 and start_ms <= item.timestamp_ms <= end_ms
                                 and (cursor is None or item.sort_key > cursor.sort_key)),
                                key=lambda item: item.sort_key))
        page = selected[:limit]
        complete = len(selected) <= limit
        return MessagePage(page, None if complete else Cursor.from_message(page[-1]), complete)


def _insert(connection: sqlite3.Connection, message: Message) -> None:
    connection.execute("INSERT INTO messages VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", (
        message.account_id, message.talker, message.message_id.split(":", 1)[1],
        message.sequence, message.timestamp_ms, message.direction,
        message.sender_id, message.content, message.message_type,
    ))


def _create_fixture(path: Path, shard: str) -> None:
    connection = sqlite3.connect(path)
    try:
        connection.executescript(FIXTURE_DDL)
        connection.execute("INSERT INTO reader_metadata VALUES (?, 1, ?)", (FIXTURE_LAYOUT_ID, _ACCOUNT))
        for contact in _CONTACTS:
            connection.execute("INSERT INTO contacts VALUES (?, ?, ?, ?, ?)", (
                contact.talker, contact.name, "[]", contact.kind,
                None if contact.muted is None else int(contact.muted),
            ))
        for message in _EXPECTED[:-1]:
            if message.message_id.startswith(shard + ":"):
                _insert(connection, message)
        connection.commit()
    finally:
        connection.close()
    path.chmod(0o600)


def _source_state(paths: tuple[Path, ...]) -> tuple:
    state = []
    for path in paths:
        for item in (path, Path(str(path) + "-wal")):
            if item.exists():
                info = item.stat()
                state.append((item.name, info.st_size, info.st_mtime_ns, info.st_ctime_ns,
                              hashlib.sha256(item.read_bytes()).digest()))
    return tuple(state)


def _require(condition: bool) -> None:
    if not condition:
        raise DataConflict(code="synthetic_demo_mismatch")


def run_demo() -> dict:
    """Exercise DB+WAL copy, contract, pagination and comparisons offline.

    All databases, messages and contacts are newly generated synthetic fixtures
    in a private temporary directory and are removed before this returns. The
    report contains fixed labels and counts, never records, IDs or paths.
    """
    with tempfile.TemporaryDirectory(prefix="zhiliao-reader-demo-") as temporary:
        # macOS commonly returns /var aliases. Choose the canonical directory
        # before making the explicit lab/source paths checked by the reader.
        root = Path(temporary).resolve()
        original, lab = root / "synthetic-source", root / "lab"
        original.mkdir(mode=0o700)
        lab.mkdir(mode=0o700)
        paths = (original / "a.db", original / "b.db")
        for path, shard in zip(paths, ("a", "b")):
            _create_fixture(path, shard)

        writer = sqlite3.connect(paths[0])
        try:
            _require(writer.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal")
            writer.execute("PRAGMA wal_autocheckpoint=0")
            database_before_wal = paths[0].read_bytes()
            _insert(writer, _EXPECTED[-1])
            writer.commit()
            # The committed row is absent from the main DB bytes and only
            # present in the live WAL; keep writer open throughout the exercise.
            _require(paths[0].read_bytes() == database_before_wal)
            _require(Path(str(paths[0]) + "-wal").stat().st_size > 0)
            before = _source_state(paths)
            snapshots = tuple(create_candidate_snapshot(path, lab_root=lab, name=shard)
                              for path, shard in zip(paths, ("a", "b")))
            shards = tuple(SnapshotShard(snapshot.database, shard)
                           for snapshot, shard in zip(snapshots, ("a", "b")))
            source = SQLiteSnapshotDataSource(_ACCOUNT, shards, lab_root=lab)
            contacts = source.list_contacts()
            _require(set(contacts) == set(_CONTACTS))
            collected = []
            page_count = 0
            comparison_matches = 0
            for talker in (_PEER_ONE, _PEER_TWO):
                cursor = None
                for _ in range(len(_EXPECTED) + 1):
                    page = source.read_messages(talker, 1000, 1000, limit=1, cursor=cursor)
                    page_count += 1
                    collected.extend(page.messages)
                    if page.complete:
                        break
                    _require(page.next_cursor is not None)
                    _require(cursor is None or page.next_cursor.sort_key > cursor.sort_key)
                    cursor = page.next_cursor
                else:
                    raise DataConflict(code="synthetic_demo_mismatch")
                comparison = compare_sources(source, _Oracle(), talker, 1000, 1000, limit=1)
                _require(comparison["status"] == "match")
                comparison_matches += 1

            _require(set(collected) == set(_EXPECTED))
            _require(len(collected) == len(_EXPECTED))
            rejected = 0
            try:
                SQLiteSnapshotDataSource("synthetic_other_account", shards, lab_root=lab).health()
            except AccountMismatch:
                rejected = 1
            _require(rejected == 1)
            _require(_source_state(paths) == before)
            return {
                "report_version": 1, "mode": "synthetic_only", "native_ready": False,
                "counts": {
                    "shards": len(shards), "candidate_snapshots": len(snapshots),
                    "contacts": len(contacts),
                    "private_contacts": sum(item.kind == "private" for item in contacts),
                    "unmuted_contacts": sum(item.muted is False for item in contacts),
                    "muted_contacts": sum(item.muted is True for item in contacts),
                    "unknown_mute_contacts": sum(item.muted is None for item in contacts),
                    "contacts_with_messages": len({item.talker for item in collected}),
                    "messages": len(collected),
                    "incoming": sum(item.direction == "incoming" for item in collected),
                    "outgoing": sum(item.direction == "outgoing" for item in collected),
                    "paginated_pages": page_count,
                    "unique_message_ids": len({item.message_id for item in collected}),
                    "missing_messages": len(set(_EXPECTED) - set(collected)),
                    "duplicates": len(collected) - len(set(collected)),
                    "same_timestamp_messages": sum(item.timestamp_ms == 1000 for item in collected),
                    "wal_only_committed_messages": 1,
                    "wal_only_read_messages": sum(item == _EXPECTED[-1] for item in collected),
                    "account_mismatch_rejections": rejected,
                    "comparison_matches": comparison_matches,
                    "source_files_changed": 0,
                },
                "blockers": ["native_schema_pending_validation", "encrypted_read_unverified"],
            }
        finally:
            writer.close()
