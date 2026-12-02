"""Read-only data-source protocol. Windows are inclusive at both ends.

A cursor is exclusive and advances in (timestamp_ms, sequence, message_id)
order. Read/unread state is intentionally absent from the contract.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from .models import Account, Contact, Cursor, MessagePage


@runtime_checkable
class DataSource(Protocol):
    def health(self) -> Account: ...

    def list_contacts(self) -> tuple[Contact, ...]: ...

    def read_messages(
        self, talker: str, start_ms: int, end_ms: int,
        limit: int = 200, cursor: Cursor | None = None,
    ) -> MessagePage: ...
