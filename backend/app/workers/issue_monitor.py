"""The scheduler for issue notifications: a small loop (its own container, `issue-monitor` in docker-compose) that wakes every minute and runs each
legal discovery once per slot (06:00, 13:00 and 20:00 India time, see app/services/legal_issues.py). A slot that already ran (a row in audit_log)
is never run again, so a restart does not repeat it, and a slot missed while the service was down runs as soon as it starts.
ISSUE_MONITOR=off stops it from searching. Nothing here is a notification: only a genuinely new, verified development becomes one."""
import logging
import os
import time
from datetime import datetime, timezone

from app.core.claude_subscription import token_ready
from app.core.logging_setup import setup_logging
from app.services import legal_issues

logger = logging.getLogger("issue-monitor")
TICK_SECONDS = 60


def enabled() -> bool:
    return (os.environ.get("ISSUE_MONITOR") or "on").strip().lower() not in ("0", "off", "false", "no")


def run_due(now: datetime) -> int:
    """Runs the discovery of the latest passed slot unless it already ran (recorded in audit_log, so also after a restart). Returns 1 if it ran, else 0."""
    slot = legal_issues.latest_due_slot(now)
    if slot is None or legal_issues.slot_done(slot):
        return 0
    legal_issues.run_discovery(slot, now=now)
    return 1


def main() -> None:
    setup_logging()
    if not enabled():
        logger.info("ISSUE_MONITOR is off: not checking")
    elif not token_ready():
        logger.error("CLAUDE_CODE_OAUTH_TOKEN is not set: issue checks cannot run")
    logger.info("issue monitor started: legal discovery at %s India time", ", ".join(f"{h:02d}:00" for h in legal_issues.CHECK_HOURS))
    while True:
        try:
            if enabled() and token_ready():
                run_due(datetime.now(timezone.utc))
        except Exception as error:  # noqa: BLE001 - the database may be starting: try again next minute
            logger.warning("issue monitor tick failed: %s", type(error).__name__)
        time.sleep(TICK_SECONDS)


if __name__ == "__main__":
    main()
