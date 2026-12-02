"""Explicit schema contracts and content-free inspection.

The fixture schema proves reader behavior; it does not describe a current
WeChat installation. The WeChat 4 candidate is metadata-only and never readable.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any

from .errors import UnsupportedSchema

FIXTURE_LAYOUT_ID = "lab_fixture_v1"
WECHAT4_CANDIDATE_ID = "wechat4_candidate_v1"

# Deliberately synthetic, versioned tables. These must never be presented as a
# verified WeChat schema. Only tests / explicitly prepared lab snapshots use it.
FIXTURE_DDL = """
PRAGMA user_version = 1;
CREATE TABLE reader_metadata (
    layout_id TEXT NOT NULL, schema_version INTEGER NOT NULL,
    account_id TEXT NOT NULL
);
CREATE TABLE contacts (
    talker TEXT PRIMARY KEY, name TEXT NOT NULL,
    aliases_json TEXT NOT NULL, kind TEXT NOT NULL, muted INTEGER
);
CREATE TABLE messages (
    account_id TEXT NOT NULL, talker TEXT NOT NULL,
    message_id TEXT PRIMARY KEY, sequence INTEGER NOT NULL,
    timestamp_ms INTEGER NOT NULL, direction TEXT NOT NULL,
    sender_id TEXT NOT NULL, content TEXT NOT NULL,
    message_type TEXT NOT NULL DEFAULT 'text'
);
CREATE INDEX message_window ON messages(talker, timestamp_ms, sequence, message_id);
"""

_FIXTURE_COLUMNS = {
    "reader_metadata": {
        "layout_id": "TEXT", "schema_version": "INTEGER", "account_id": "TEXT",
    },
    "contacts": {
        "talker": "TEXT", "name": "TEXT", "aliases_json": "TEXT",
        "kind": "TEXT", "muted": "INTEGER",
    },
    "messages": {
        "account_id": "TEXT", "talker": "TEXT", "message_id": "TEXT",
        "sequence": "INTEGER", "timestamp_ms": "INTEGER", "direction": "TEXT",
        "sender_id": "TEXT", "content": "TEXT", "message_type": "TEXT",
    },
}


@dataclass(frozen=True, slots=True)
class ColumnInfo:
    name: str
    declared_type: str
    not_null: bool
    primary_key_position: int


@dataclass(frozen=True, slots=True)
class TableInfo:
    name: str
    columns: tuple[ColumnInfo, ...]


@dataclass(frozen=True, slots=True)
class SafeCatalog:
    shard_id: str
    header_kind: str
    user_version: int
    tables: tuple[TableInfo, ...]


@dataclass(frozen=True, slots=True)
class SchemaFeatures:
    layout_id: str
    status: str
    matched: bool
    missing_features: tuple[str, ...]


def quote_identifier(name: str) -> str:
    """Quote only database-supplied identifiers; query values use parameters."""
    return '"' + name.replace('"', '""') + '"'


def inspect_catalog(connection: Any, shard_id: str, header_kind: str) -> SafeCatalog:
    # SQL definitions, rows, account names, and message text are excluded.
    names = connection.execute(
        "SELECT name FROM sqlite_schema WHERE type='table' ORDER BY name"
    ).fetchall()
    tables = tuple(
        TableInfo(row[0], tuple(
            ColumnInfo(item[1], item[2], bool(item[3]), int(item[5]))
            for item in connection.execute(
                "PRAGMA table_info(" + quote_identifier(row[0]) + ")"
            ).fetchall()
        ))
        for row in names
    )
    return SafeCatalog(
        shard_id, header_kind,
        int(connection.execute("PRAGMA user_version").fetchone()[0]), tables,
    )


def require_fixture_schema(catalog: SafeCatalog) -> None:
    if catalog.user_version != 1:
        raise UnsupportedSchema()
    tables = {table.name: table for table in catalog.tables}
    for name, columns in _FIXTURE_COLUMNS.items():
        if name not in tables:
            raise UnsupportedSchema()
        actual = {item.name: item.declared_type.upper() for item in tables[name].columns}
        if any(actual.get(column) != kind for column, kind in columns.items()):
            raise UnsupportedSchema()
    for table_name, key in (("contacts", "talker"), ("messages", "message_id")):
        keys = tuple(item.name for item in tables[table_name].columns if item.primary_key_position)
        if keys != (key,):
            raise UnsupportedSchema()


def probe_wechat4_features(catalog: SafeCatalog) -> SchemaFeatures:
    """Check explicit candidate features without claiming verified semantics.

    Candidate evidence: R7's source-level bounded-query implementation names
    Msg_<MD5(talker)>, create_time/local_id/local_type/real_sender_id and a
    Name2Id*.user_name sender map. It does not establish current DB version,
    text decoding, sender semantics, contact status, encryption, or completeness.
    """
    tables = {table.name: {column.name for column in table.columns} for table in catalog.tables}
    required = {"create_time", "local_id", "local_type", "real_sender_id"}
    messages = [columns for name, columns in tables.items()
                if re.fullmatch(r"Msg_[0-9a-f]{32}", name)]
    missing = []
    if not messages or not all(required <= columns for columns in messages):
        missing.append("message_table_columns")
    if not any(name.startswith("Name2Id") and "user_name" in columns for name, columns in tables.items()):
        missing.append("sender_mapping_columns")
    return SchemaFeatures(
        WECHAT4_CANDIDATE_ID, "pending_validation", not missing, tuple(missing),
    )
