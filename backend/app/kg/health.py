"""KG health check. By default it only reports configuration: it does NOT open a connection, so calling it can never start, wake or load
anything. Pass probe=True (or `python -m app.kg.health --probe`) to test the connection to an already running Neo4j.

It never raises and never returns the password, the connection URI or driver error text: only flags, names and short ERROR_CODEs."""
import sys
import time
from typing import Any, Callable, Dict, Optional

from app.kg import settings
from app.kg.graphstore import driver as graph_driver
from app.kg.graphstore.schema import SCHEMA_VERSION


def kg_health(probe: bool = False, driver: Optional[Any] = None, clock: Callable[[], float] = time.perf_counter) -> Dict[str, Any]:
    report: Dict[str, Any] = {"enabled": False, "graph_enabled": False, "kg_env": None, "database": None, "schema_version": SCHEMA_VERSION,
                              "configured": False, "reachable": None, "latency_ms": None, "error_code": None}
    try:
        config = settings.load()
    except settings.KgSettingsError:
        report["error_code"] = "KG_SETTINGS_INVALID"
        return report
    report.update(enabled=config.enabled, graph_enabled=config.graph_enabled, kg_env=config.kg_env, database=config.database,
                  configured=bool(settings.password()))
    if not probe:
        return report
    if driver is None and not report["configured"]:
        report.update(reachable=False, error_code="GRAPH_NOT_CONFIGURED")
        return report
    started = clock()
    result = graph_driver.verify(driver)
    report.update(reachable=bool(result.get("ok")), latency_ms=round((clock() - started) * 1000, 1), error_code=result.get("error_code"))
    return report


if __name__ == "__main__":
    import json
    print(json.dumps(kg_health(probe="--probe" in sys.argv), indent=2))
