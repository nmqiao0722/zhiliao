"""Read-only, account-bound reader of explicitly supplied lab snapshots.

No production discovery, key extraction, custom SQL endpoint, or body logging.
The optional SQLCipher driver is imported only when explicitly requested.
"""

from __future__ import annotations

from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
import importlib
import json
from pathlib import Path
import re
import sqlite3
import stat
from typing import Any, Callable, Iterator, Sequence

from .errors import (
    AccountMismatch, DataConflict, IncompleteRead, InvalidCursor, ReaderError,
    SourceUnavailable, UnsupportedSchema, ValidationError,
)
from .models import (
    Account, Contact, Cursor, Message, MessagePage, validate_identifier,
    validate_window,
)
from .schemas import (
    FIXTURE_LAYOUT_ID, SafeCatalog, inspect_catalog, probe_wechat4_features,
    require_fixture_schema,
)

_SQLITE_HEADER = b"SQLite format 3\x00"
_SHARD_ID = re.compile(r"[A-Za-z0-9_-]{1,64}\Z", re.ASCII)
ConnectionFactory = Callable[[Path], Any]


def _reject_symbolic_components(path: Path) -> None:
    """Do not silently follow a lab path or sidecar through symbolic links."""
    absolute = path.expanduser().absolute()
    for component in (absolute, *absolute.parents):
        try:
            mode = component.lstat().st_mode
        except FileNotFoundError:
            continue
        except OSError:
            raise SourceUnavailable(code="unsafe_snapshot_path") from None
        if stat.S_ISLNK(mode):
            raise SourceUnavailable(code="snapshot_symbolic_path")


@dataclass(frozen=True, slots=True)
class SnapshotShard:
    path: Path
    shard_id: str

    def __post_init__(self) -> None:
        if not isinstance(self.path, Path) or not isinstance(self.shard_id, str) or not _SHARD_ID.fullmatch(self.shard_id):
            raise ValidationError(code="invalid_snapshot_shard")


def sqlite_connection_factory(path: Path) -> sqlite3.Connection:
    # immutable=1 would silently ignore a copied nonempty WAL. Ordinary ro mode
    # uses the lab's copied WAL and may create only a lab-local shared-memory file.
    return sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)


class SQLCipherConnectionFactory:
    """Optional SQLCipher 4 connection; the raw 32-byte key stays in memory.

    A driver is never installed automatically. Raw keys deliberately exclude
    passphrases and ambiguous encoding / KDF inference. Other cipher versions
    need a separately verified connection factory and fixture.
    """

    def __init__(self, key: bytes | bytearray) -> None:
        if not isinstance(key, (bytes, bytearray)) or len(key) != 32:
            raise ValidationError(code="invalid_sqlcipher_key")
        self._key = bytes(key)
        self._driver: Any = None
        for name in ("sqlcipher3.dbapi2", "pysqlcipher3.dbapi2"):
            try:
                self._driver = importlib.import_module(name)
                break
            except ImportError:
                pass
        if self._driver is None:
            raise SourceUnavailable(code="sqlcipher_driver_unavailable")

    def __call__(self, path: Path) -> Any:
        connection = None
        try:
            connection = self._driver.connect(path.as_uri() + "?mode=ro", uri=True)
            version = connection.execute("PRAGMA cipher_version").fetchone()
            if not version or not isinstance(version[0], str) or not version[0].strip():
                raise SourceUnavailable(code="sqlcipher_driver_not_capable")
            # PRAGMA does not accept bound parameters. The only interpolated
            # value is hex generated from an exactly 32-byte in-memory raw key.
            connection.execute('PRAGMA key = "x\'' + self._key.hex() + '\'"')
            connection.execute("PRAGMA cipher_compatibility = 4")
            return connection
        except ReaderError:
            if connection is not None:
                connection.close()
            raise
        except Exception:
            if connection is not None:
                connection.close()
            raise SourceUnavailable(code="sqlcipher_open_failed") from None


class SQLiteSnapshotDataSource:
    """One expected account across explicitly enumerated, stable lab shards.

    ``lab_root`` must be a dedicated lab directory, never a production data/app
    directory. The caller can add protected roots; common macOS app and WeChat
    locations are always protected. Shard IDs must remain stable across reads:
    public message IDs are ``shard_id:source_message_id``.
    """

    def __init__(
        self, account_id: str, shards: Sequence[SnapshotShard], *,
        lab_root: Path, layout_id: str = FIXTURE_LAYOUT_ID,
        connection_factory: ConnectionFactory | None = None,
        sqlcipher_key: bytes | bytearray | None = None,
        forbidden_roots: Sequence[Path] = (),
    ) -> None:
        self.account_id = validate_identifier(account_id)
        if not isinstance(lab_root, Path) or not shards:
            raise ValidationError(code="invalid_snapshot_configuration")
        _reject_symbolic_components(lab_root)
        self.lab_root = lab_root.expanduser().resolve()
        home = Path.home()
        support = home / "Library/Application Support"
        protected = (
            Path("/Applications"), home / "Applications",
            home / "Library/Containers/com.tencent.xinWeChat",
            home / "Library/Containers/com.tencent.xinWeChat/Data",
            home / "Library/Containers/com.tencent.WeChat",
            home / "Library/Group Containers/5A4RE8SF68.com.tencent.xinWeChat",
            support / "WeChat", support / "com.tencent.xinWeChat",
            support / "TraceMemo", support / "tracememo",
            home / ".config/wechat", home / ".local/share/wechat",
            home / "Documents/WeChat Files", home / "Documents/xwechat_files",
            home / "微信机器人实验版/20261111-R7-智了",
            *support.glob("WeChat-Persona-Bot*"),
            *(home / "Library/Group Containers").glob("*com.tencent.xinWeChat*"),
            *forbidden_roots,
        )
        self._protected = tuple(path.expanduser().resolve() for path in protected)
        # Both ancestor overlap and descendant overlap are rejected. Otherwise a
        # caller could designate /Users or a production parent as its "lab".
        if any(self.lab_root.is_relative_to(path) or path.is_relative_to(self.lab_root) for path in self._protected):
            raise SourceUnavailable(code="unsafe_lab_root")
        if self.lab_root.is_relative_to(support):
            relative = self.lab_root.relative_to(support)
            if relative.parts and relative.parts[0].startswith("WeChat-Persona-Bot"):
                raise SourceUnavailable(code="unsafe_lab_root")
        self.shards = tuple(shards)
        if any(not isinstance(item, SnapshotShard) for item in self.shards):
            raise ValidationError(code="invalid_snapshot_configuration")
        if len({item.shard_id for item in self.shards}) != len(self.shards):
            raise ValidationError(code="duplicate_shard_id")
        if len({item.path.expanduser().resolve() for item in self.shards}) != len(self.shards):
            raise ValidationError(code="duplicate_snapshot_path")
        if connection_factory is not None and sqlcipher_key is not None:
            raise ValidationError(code="ambiguous_connection_factory")
        self._factory = connection_factory or (
            SQLCipherConnectionFactory(sqlcipher_key) if sqlcipher_key is not None
            else sqlite_connection_factory
        )
        self.layout_id = layout_id
        self._generation: tuple[Any, ...] | None = None

    def _checked_path(self, path: Path) -> Path:
        _reject_symbolic_components(path)
        resolved = path.expanduser().resolve()
        if not resolved.is_relative_to(self.lab_root) or resolved == self.lab_root:
            raise SourceUnavailable(code="snapshot_outside_lab")
        if any(resolved.is_relative_to(root) for root in self._protected):
            raise SourceUnavailable(code="protected_snapshot_path")
        if not resolved.is_file():
            raise SourceUnavailable(code="snapshot_missing")
        if resolved.stat().st_nlink != 1:
            raise SourceUnavailable(code="snapshot_must_be_independent_copy")
        for suffix in ("-wal", "-shm", "-journal"):
            sidecar = Path(str(resolved) + suffix)
            _reject_symbolic_components(sidecar)
            if not sidecar.resolve().is_relative_to(self.lab_root):
                raise SourceUnavailable(code="snapshot_sidecar_outside_lab")
            try:
                info = sidecar.lstat()
            except FileNotFoundError:
                continue
            # SQLite's read-only mode can write the copied shared-memory file.
            # A hardlinked sidecar would still share those writes with a source.
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise SourceUnavailable(code="snapshot_must_be_independent_copy")
            if suffix == "-journal" and info.st_size:
                raise IncompleteRead(code="snapshot_has_rollback_journal")
        return resolved

    @staticmethod
    def _fingerprint(path: Path) -> tuple[Any, ...]:
        result = []
        for candidate in (path, Path(str(path) + "-wal")):
            if candidate.exists():
                stat = candidate.stat()
                result.append((stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns))
            else:
                result.append(None)
        return tuple(result)

    def _generation_signature(self) -> tuple[Any, ...]:
        return tuple(
            (shard.shard_id, str(path), self._fingerprint(path))
            for shard in self.shards
            for path in (self._checked_path(shard.path),)
        )

    @contextmanager
    def _generation_guard(self) -> Iterator[None]:
        # Every instance represents one immutable lab generation. Checking only
        # during a page cannot detect late inserts before a previous cursor.
        # Shared-memory sidecars are intentionally excluded: a read may create
        # one in the lab without modifying either the database or copied WAL.
        before = self._generation_signature()
        if self._generation is not None and before != self._generation:
            raise IncompleteRead(code="snapshot_generation_changed")
        yield
        after = self._generation_signature()
        if before != after or (self._generation is not None and after != self._generation):
            raise IncompleteRead(code="snapshot_generation_changed")
        self._generation = after

    @contextmanager
    def _open(self, shard: SnapshotShard) -> Iterator[tuple[Any, SafeCatalog]]:
        connection = None
        try:
            path = self._checked_path(shard.path)
            before = self._fingerprint(path)
            with path.open("rb") as stream:
                header_kind = "sqlite3" if stream.read(16) == _SQLITE_HEADER else "encrypted_or_not_sqlite"
            connection = self._factory(path)
            connection.execute("PRAGMA query_only = ON")
            connection.execute("PRAGMA trusted_schema = OFF")
            connection.execute("BEGIN")
            catalog = inspect_catalog(connection, shard.shard_id, header_kind)
            yield connection, catalog
            if before != self._fingerprint(path):
                raise IncompleteRead(code="snapshot_changed_during_read")
        except ReaderError:
            raise
        except Exception:
            # Drivers can include SQL / key material or corrupt page bytes in
            # exception text. Do not propagate their messages or chained errors.
            raise SourceUnavailable(code="snapshot_open_or_read_failed") from None
        finally:
            if connection is not None:
                try:
                    connection.close()
                except Exception:
                    pass

    def _verify(self, connection: Any, catalog: SafeCatalog) -> None:
        if self.layout_id != FIXTURE_LAYOUT_ID:
            code = "native_schema_pending_validation" if self.layout_id == "wechat4_candidate_v1" else "unsupported_schema"
            raise UnsupportedSchema(code=code)
        require_fixture_schema(catalog)
        rows = connection.execute(
            "SELECT layout_id, schema_version, account_id FROM reader_metadata LIMIT 2"
        ).fetchall()
        if len(rows) != 1 or rows[0][0] != FIXTURE_LAYOUT_ID or type(rows[0][1]) is not int or rows[0][1] != 1:
            raise UnsupportedSchema()
        if rows[0][2] != self.account_id:
            raise AccountMismatch()
        # Metadata alone is insufficient: detect a mixed-account message shard
        # without selecting any message bodies.
        if connection.execute(
            "SELECT 1 FROM messages WHERE account_id IS NULL OR account_id != ? LIMIT 1",
            (self.account_id,),
        ).fetchone() is not None:
            raise AccountMismatch()
        # SQLite has dynamic storage types even with declared column types.
        # Reject malformed time / ordering values before predicates could hide
        # them and incorrectly claim a complete window.
        if connection.execute(
            "SELECT 1 FROM messages WHERE "
            "typeof(timestamp_ms) != 'integer' OR timestamp_ms < 0 OR "
            "timestamp_ms > 253402300799999 OR typeof(sequence) != 'integer' OR sequence < 0 OR "
            "typeof(message_id) != 'text' OR typeof(talker) != 'text' OR "
            "typeof(direction) != 'text' OR typeof(sender_id) != 'text' OR "
            "typeof(content) != 'text' OR typeof(message_type) != 'text' LIMIT 1"
        ).fetchone() is not None:
            raise ValidationError(code="invalid_message_storage")

    @contextmanager
    def _sessions(self) -> Iterator[tuple[tuple[SnapshotShard, Any], ...]]:
        with self._generation_guard(), ExitStack() as stack:
            sessions = []
            for shard in self.shards:
                connection, catalog = stack.enter_context(self._open(shard))
                self._verify(connection, catalog)
                sessions.append((shard, connection))
            yield tuple(sessions)

    def health(self) -> Account:
        with self._sessions():
            return Account(self.account_id, True, "sqlite_lab_snapshot")

    def safe_catalog(self) -> tuple[SafeCatalog, ...]:
        """Only headers, table names, column names/types, and schema versions."""
        catalogs = []
        with self._generation_guard():
            for shard in self.shards:
                with self._open(shard) as (_, catalog):
                    catalogs.append(catalog)
        return tuple(catalogs)

    def native_schema_features(self) -> tuple[Any, ...]:
        return tuple(probe_wechat4_features(item) for item in self.safe_catalog())

    def list_contacts(self) -> tuple[Contact, ...]:
        contacts: dict[str, Contact] = {}
        with self._sessions() as sessions:
            for _, connection in sessions:
                for row in connection.execute(
                    "SELECT talker, name, aliases_json, kind, muted FROM contacts ORDER BY talker"
                ):
                    try:
                        aliases = json.loads(row[2])
                        if not isinstance(aliases, list) or any(not isinstance(item, str) for item in aliases):
                            raise ValidationError(code="invalid_contact_aliases")
                        if row[4] is None:
                            muted = None
                        elif type(row[4]) is int and row[4] in (0, 1):
                            muted = bool(row[4])
                        else:
                            raise ValidationError(code="invalid_mute")
                        contact = Contact(row[0], row[1], tuple(aliases), row[3], muted)
                    except (TypeError, ValueError):
                        raise ValidationError(code="invalid_contact_record") from None
                    previous = contacts.get(contact.talker)
                    if previous is not None and previous != contact:
                        raise DataConflict(code="conflicting_contacts")
                    contacts[contact.talker] = contact
        return tuple(contacts[key] for key in sorted(contacts))

    def read_messages(
        self, talker: str, start_ms: int, end_ms: int,
        limit: int = 200, cursor: Cursor | None = None,
    ) -> MessagePage:
        validate_identifier(talker)
        validate_window(start_ms, end_ms, limit, cursor)
        if cursor is not None and not any(cursor.message_id.startswith(item.shard_id + ":") for item in self.shards):
            raise InvalidCursor()
        results = []
        with self._sessions() as sessions:
            if cursor is not None:
                cursor_shard, source_id = cursor.message_id.split(":", 1)
                connection = next(item[1] for item in sessions if item[0].shard_id == cursor_shard)
                row = connection.execute(
                    "SELECT timestamp_ms, sequence FROM messages "
                    "WHERE account_id = ? AND talker = ? AND message_id = ?",
                    (self.account_id, talker, source_id),
                ).fetchone()
                if row is None or tuple(row) != (cursor.timestamp_ms, cursor.sequence):
                    raise InvalidCursor()
            for shard, connection in sessions:
                prefix = shard.shard_id + ":"
                parameters: list[Any] = [self.account_id, talker, start_ms, end_ms]
                query = (
                    "SELECT account_id, talker, message_id, sequence, timestamp_ms, "
                    "direction, sender_id, content, message_type FROM messages "
                    "WHERE account_id = ? AND talker = ? AND timestamp_ms >= ? AND timestamp_ms <= ? "
                )
                if cursor is not None:
                    query += "AND (timestamp_ms, sequence, ? || message_id) > (?, ?, ?) "
                    parameters.extend((prefix, *cursor.sort_key))
                query += "ORDER BY timestamp_ms, sequence, message_id COLLATE BINARY LIMIT ?"
                parameters.append(limit + 1)
                for row in connection.execute(query, tuple(parameters)):
                    validate_identifier(row[2])
                    message = Message(row[0], row[1], prefix + row[2], row[3], row[4], row[5], row[6], row[7], row[8])
                    if message.account_id != self.account_id or message.talker != talker:
                        raise AccountMismatch()
                    if message.direction == "outgoing" and message.sender_id != self.account_id:
                        raise ValidationError(code="inconsistent_sender_direction")
                    if message.direction == "incoming" and message.sender_id == self.account_id:
                        raise ValidationError(code="inconsistent_sender_direction")
                    results.append(message)
        results.sort(key=lambda item: item.sort_key)
        messages = tuple(results[:limit])
        complete = len(results) <= limit
        return MessagePage(messages, None if complete else Cursor.from_message(messages[-1]), complete)
