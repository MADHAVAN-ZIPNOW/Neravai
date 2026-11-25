"""The Neo4j connection: lazy initialisation, verification, sessions, graceful failure and clean shutdown.

The neo4j package is imported only when a connection is really needed, so health checks without a probe and unit tests work without it.
Failures become a GraphUnavailable with a short CODE: the text of a driver error can hold a server address or a query.
Nothing in the application opens a connection unless a caller asks for one: importing this module does not connect."""
import atexit
import logging
import threading
from contextlib import contextmanager
from typing import Iterator, Optional

from app.kg.graphstore import config

log = logging.getLogger("app.kg.graph")


class GraphUnavailable(Exception):
    """Neo4j cannot be used right now. `code` is an ERROR_CODE (never text)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


_driver = None
_lock = threading.Lock()


def translate(error: Exception) -> GraphUnavailable:
    """Map a driver exception to a code. Anything unexpected is GRAPH_ERROR."""
    name = type(error).__name__
    if name in ("AuthError", "Forbidden"):
        return GraphUnavailable("GRAPH_AUTH_FAILED")
    if name in ("ServiceUnavailable", "SessionExpired", "ConnectionResetError", "TimeoutError", "OSError", "ConnectionRefusedError"):
        return GraphUnavailable("GRAPH_UNAVAILABLE")
    return GraphUnavailable("GRAPH_ERROR")


def get_driver():
    """The shared driver, created on first use. Raises GraphUnavailable when it cannot be created."""
    global _driver
    with _lock:
        if _driver is not None:
            return _driver
        if not config.password():
            raise GraphUnavailable("GRAPH_NOT_CONFIGURED")
        try:
            from neo4j import GraphDatabase
        except ImportError as error:
            raise GraphUnavailable("GRAPH_DRIVER_MISSING") from error
        try:
            _driver = GraphDatabase.driver(config.uri(), auth=(config.user(), config.password()),
                                           connection_timeout=config.connect_timeout(),
                                           max_transaction_retry_time=config.tx_retry_seconds())
        except Exception as error:  # noqa: BLE001
            raise translate(error) from error
        atexit.register(close)
        return _driver


def verify(driver=None) -> dict:
    """Connectivity check for health screens and the CLI. Never raises, never includes the password or error text."""
    try:
        driver = driver or get_driver()
        driver.verify_connectivity()
        return {"ok": True, "database": config.database()}
    except GraphUnavailable as error:
        return {"ok": False, "error_code": error.code}
    except Exception as error:  # noqa: BLE001
        return {"ok": False, "error_code": translate(error).code}


@contextmanager
def session(driver=None) -> Iterator:
    """A session on the configured database. Driver failures surface as GraphUnavailable."""
    driver = driver or get_driver()
    try:
        with driver.session(database=config.database()) as opened:
            yield opened
    except GraphUnavailable:
        raise
    except Exception as error:  # noqa: BLE001
        translated = translate(error)
        if translated.code == "GRAPH_ERROR":
            raise
        raise translated from error


def close() -> None:
    """Close the shared driver. Safe to call twice; also runs at interpreter exit."""
    global _driver
    with _lock:
        driver, _driver = _driver, None
    if driver is not None:
        try:
            driver.close()
        except Exception:  # noqa: BLE001
            log.warning("closing the Neo4j driver failed")


def reset_for_tests(driver: Optional[object] = None) -> None:
    global _driver
    _driver = driver
