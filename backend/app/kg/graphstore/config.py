"""Neo4j connection settings for the graph store: thin readers over app.kg.settings so there is one place that validates them.
The password is never logged or returned."""
from app.kg import settings


def enabled() -> bool:
    """Writing to Neo4j is off unless KG_GRAPH_ENABLED is set. Health checks and dry runs never need it."""
    return settings.load().graph_enabled


def uri() -> str:
    return settings.load().neo4j_uri


def user() -> str:
    return settings.load().neo4j_user


def password() -> str:
    return settings.password()


def database() -> str:
    return settings.load().database


def kg_env() -> str:
    return settings.load().kg_env


def connect_timeout() -> float:
    return settings.load().connect_timeout


def tx_retry_seconds() -> float:
    """How long the driver keeps retrying a transaction that failed for a transient reason (deadlock, leader change)."""
    return settings.load().tx_retry_seconds
