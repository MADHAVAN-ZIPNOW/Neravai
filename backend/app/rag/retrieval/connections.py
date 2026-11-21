"""Database connections for retrieval. Each search gets its own connection from a provider (so tests can substitute one, and a pool can
replace it later), put into read-only mode with a statement timeout: a thread cannot be killed, so Postgres itself cancels a slow query."""
from typing import Any, ContextManager, Protocol

from app.db.connection import db


class ConnectionProvider(Protocol):
    def connection(self) -> ContextManager[Any]: ...


class PostgresConnections:
    """The existing psycopg connection helper: one connection and one transaction per search."""

    def connection(self) -> ContextManager[Any]:
        return db()


def prepare_connection(conn: Any, timeout_ms: float) -> None:
    """Read-only transaction, and Postgres cancels any statement that runs longer than `timeout_ms` (set for this transaction only)."""
    if conn is None:  # tests with fake retrievers use no connection
        return
    conn.execute("SET TRANSACTION READ ONLY")
    conn.execute("SELECT set_config('statement_timeout', %s, true)", (str(max(1, int(timeout_ms))),))
