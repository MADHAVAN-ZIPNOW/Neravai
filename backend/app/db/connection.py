from contextlib import contextmanager
from typing import Iterator

import psycopg
from psycopg.rows import dict_row

from app.core.config import settings


@contextmanager
def db() -> Iterator[psycopg.Connection]:
    """One transaction: commits on clean exit, rolls back on exception."""
    with psycopg.connect(settings.database_url, row_factory=dict_row) as conn:
        yield conn
