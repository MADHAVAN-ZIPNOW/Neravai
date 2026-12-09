"""Issue-based legal intelligence notifications (no new table, no migration, no new dependency).

There is ONE general mechanism and no issue is special: three times a day (06:00, 13:00, 20:00 India time) the issue monitor
(app/workers/issue_monitor.py) calls run_discovery, which asks Claude, with the web search the general chat already uses, for the most significant NEW
legal developments in India across AREAS, and for new steps in the issues it found earlier. Nobody enters an issue name, keyword or subscription.
Nothing Claude says is believed on its own (see validate_discovery):

  * every item must carry a source link whose real hostname is trusted, and that link must appear in what the search / fetch tools actually returned;
  * its date must be real, not in the future and not older than DISCOVERY_DAYS; it must be rated high significance and read as a legal event;
  * a development whose link OR headline was notified before is dropped (duplicate), however many outlets repeat it.

What survives is stored in the existing `audit_log` table (global rows, action 'legal_update'; a newly discovered issue is one 'legal_issue' row).
Who has read it is one 'legal_update_read' row per user and update. Each run leaves a 'legal_issue_check' row (slot, found, new): it only prevents
running a slot twice and is never shown. A run that finds nothing new stores nothing, so it can never notify. The bell merges these rows with the chat
notifications (app/services/notifications.py). No client text is ever sent to Claude.
"""
import hashlib
import json
import logging
import os
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple
from urllib.parse import urlsplit

from psycopg.types.json import Jsonb

from app.core.claude_subscription import ClaudeCallError, RunQuery, final_result, run_sync, sdk_query, subscription_options
from app.db.connection import db

log = logging.getLogger("app.issues")

IST = timezone(timedelta(hours=5, minutes=30))
CHECK_HOURS = (6, 13, 20)  # three checks a day, India time
SHOW_DAYS = 60
TIMEOUT_S = 420.0
WEB_TURNS = 30
ACTOR = "issue-monitor"
DISCOVERY_KEY = "discovery"  # the target of the discovery check rows (see run_discovery)
DISCOVERY_DAYS = 7
MAX_PER_RUN = 5  # new discovered notifications per run ...
MAX_PER_DAY = 10  # ... and per India-time day; only stored, unique ones count
INACTIVE_DAYS = 30  # a discovered issue with no development for this long is no longer searched for (its rows are kept)
MAX_TRACKED = 15  # discovered issues named to Claude in one run
AREAS = ("constitutional", "criminal", "civil", "property", "employment", "labour", "corporate", "commercial", "family", "consumer", "taxation",
         "environmental", "intellectual property", "administrative", "service law", "human rights", "pil")
# Sources a DISCOVERED development may come from. The real hostname of the link is checked (see trusted_host), never the name Claude gives.
TRUSTED_DOMAINS = ("supremecourt.gov.in", "sci.gov.in", "gov.in", "nic.in", "livelaw.in", "barandbench.com", "scobserver.in", "thehindu.com",
                   "indianexpress.com", "newindianexpress.com", "ptinews.com", "aninews.in")
LEGAL_TERMS = re.compile(r"\b(court|bench|judge|justice|tribunal|petition|writ|appeal|order|judgment|verdict|ruling|hearing|bail|stay|notice|"
                         r"supreme|high court|collegium|pil|contempt|review|sentence|acquit|convict)", re.I)
CATEGORIES = {"judgment": "Judgment", "order": "Order", "hearing": "Hearing", "petition": "Petition", "government_action": "Government action",
              "status_change": "Status change"}
LOCK_KEY = 7_101_001


# ---- the schedule ----------------------------------------------------------------------------------------------------------------------

def latest_due_slot(now: datetime) -> Optional[str]:
    """The newest check time of today (India time) that has already passed, e.g. '2026-11-30T13'; None before the first one."""
    local = now.astimezone(IST)
    due = [hour for hour in CHECK_HOURS if hour <= local.hour]
    return f"{local.date().isoformat()}T{max(due):02d}" if due else None


def slot_done(slot: str) -> bool:
    """True when the discovery run of this slot was already recorded (also after a restart): a slot never runs twice."""
    with db() as conn:
        return conn.execute("SELECT 1 FROM audit_log WHERE action = 'legal_issue_check' AND target = %s AND detail ->> 'slot' = %s LIMIT 1",
                            (DISCOVERY_KEY, slot)).fetchone() is not None


# ---- fingerprints ----------------------------------------------------------------------------------------------------------------------

def canonical_url(url: str) -> str:
    """The same page written differently (www, tracking query, fragment, trailing slash, scheme) gives the same text."""
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower()
    host = host[4:] if host.startswith("www.") else host
    return f"{host}{parts.path.rstrip('/')}".lower()


def trusted_host(url: str) -> bool:
    """True when the link's own hostname is a trusted domain or a subdomain of one ('www.livelaw.in' yes; 'livelaw.in.evil.com', 'notlivelaw.in' and
    'evil.com/livelaw.in' no). Only http(s) links count."""
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower().rstrip(".")
    return parts.scheme in ("http", "https") and any(host == domain or host.endswith("." + domain) for domain in TRUSTED_DOMAINS)


def url_fingerprint(url: str) -> str:
    return hashlib.sha256(canonical_url(url).encode()).hexdigest()[:32]


def title_fingerprint(title: str) -> str:
    return hashlib.sha256(re.sub(r"[\W_]+", "", title.lower()).encode()).hexdigest()[:32]


# ---- asking Claude and checking the answer ---------------------------------------------------------------------------------------------

def tool_evidence_urls(received: List[Any]) -> Set[str]:
    """Canonical links of every page the search / fetch tools returned in this run. Text Claude wrote itself is NOT evidence."""
    urls: Set[str] = set()
    for message in received:
        content = getattr(message, "content", None)
        if not isinstance(content, list):
            continue
        for block in content:
            if getattr(block, "tool_use_id", None) is None:
                continue
            body = getattr(block, "content", "")
            text = body if isinstance(body, str) else json.dumps(body, default=str)
            urls.update(canonical_url(found) for found in re.findall(r"https?://[^\s\"'<>\\)\]]+", text))
    return urls


def parse_developments(reply: str) -> List[dict]:
    from app.petition.services.claude_petition_client import first_json_object
    try:
        data = json.loads(first_json_object(reply))
    except ValueError:
        return []
    items = data.get("developments") if isinstance(data, dict) else None
    return [item for item in items if isinstance(item, dict)] if isinstance(items, list) else []


# ---- storing (duplicates are dropped here) ---------------------------------------------------------------------------------------------

def known_titles(limit: int = 30) -> List[str]:
    """Headlines already notified (any issue, newest first): Claude is told not to report them again."""
    with db() as conn:
        rows = conn.execute("SELECT detail ->> 'title' AS title FROM audit_log WHERE action = 'legal_update' ORDER BY id DESC LIMIT %s", (limit,)).fetchall()
    return [row["title"] for row in rows if row["title"]]


def store_new(developments: List[dict], limit: Optional[int] = None) -> List[dict]:
    """Inserts the developments not seen before (same link OR same headline, under ANY issue) and returns them, at most `limit` of them (duplicates do
    not use up the limit). Each development carries its issue's `target` and, when the issue is new, an `issue` (its description, saved with it in the
    same transaction). One transaction under an advisory lock, so two runs can never both insert the same development."""
    stored: List[dict] = []
    with db() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (LOCK_KEY,))
        for item in developments:
            if limit is not None and len(stored) >= limit:
                break
            fp_url, fp_title = url_fingerprint(item["source_url"]), title_fingerprint(item["title"])
            if conn.execute("SELECT 1 FROM audit_log WHERE action = 'legal_update' AND (detail ->> 'fp_url' = %s OR detail ->> 'fp_title' = %s) LIMIT 1",
                            (fp_url, fp_title)).fetchone():
                continue
            target, issue = item["target"], item.get("issue")
            detail = {key: value for key, value in item.items() if key not in ("target", "issue")}
            row = conn.execute("INSERT INTO audit_log (actor, action, target, detail) VALUES (%s, 'legal_update', %s, %s) RETURNING id",
                               (ACTOR, target, Jsonb({**detail, "fp_url": fp_url, "fp_title": fp_title}))).fetchone()
            if issue and conn.execute("SELECT 1 FROM audit_log WHERE action = 'legal_issue' AND target = %s LIMIT 1", (target,)).fetchone() is None:
                conn.execute("INSERT INTO audit_log (actor, action, target, detail) VALUES (%s, 'legal_issue', %s, %s)", (ACTOR, target, Jsonb(issue)))
            stored.append({**item, "id": row["id"]})
    return stored


def record_check(slot: str, status: str, found: int, new: int) -> None:
    with db() as conn:
        conn.execute("INSERT INTO audit_log (actor, action, target, detail) VALUES (%s, 'legal_issue_check', %s, %s)",
                     (ACTOR, DISCOVERY_KEY, Jsonb({"slot": slot, "status": status, "found": found, "new": new})))


# ---- automatic discovery of issues -----------------------------------------------------------------------------------------------------
# The one check per slot: Claude looks for the most significant NEW legal developments in India of the last DISCOVERY_DAYS days, in any area of AREAS,
# and for new steps in the issues it found earlier. The link must be a page a tool returned, the date real, duplicates are dropped and, because the search
# is open, more: the link's real hostname must be trusted, the item must be rated high significance, must
# read as a legal event, and name an issue with keywords that the item itself mentions. A discovered issue is saved (audit_log, 'legal_issue') together
# with its first stored development; later developments of it are matched to it by name or keywords. It stops being searched for after INACTIVE_DAYS
# without a development, but its rows stay and a new development brings it back.

def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:60]


def list_tracked(now: datetime, active_only: bool = True) -> List[dict]:
    """Discovered issues, most recently active first: {key, name, keywords, background, area, last_activity}. Inactive ones only if asked."""
    with db() as conn:
        rows = conn.execute(
            "SELECT i.target, i.detail, greatest(i.created_at, coalesce((SELECT max(u.created_at) FROM audit_log u WHERE u.action = 'legal_update' "
            "AND u.target = i.target), i.created_at)) AS last_activity FROM audit_log i WHERE i.action = 'legal_issue' ORDER BY last_activity DESC").fetchall()
    cutoff = now - timedelta(days=INACTIVE_DAYS)
    return [{"key": row["target"], "name": (row["detail"] or {}).get("name", row["target"]), "keywords": list((row["detail"] or {}).get("keywords", [])),
             "background": (row["detail"] or {}).get("background", ""), "area": (row["detail"] or {}).get("area", ""), "last_activity": row["last_activity"]}
            for row in rows if not active_only or row["last_activity"] >= cutoff]


def discovery_prompt(today: date, tracked: List[dict], known: Iterable[str], allowed_today: int) -> Tuple[str, str]:
    since = today - timedelta(days=DISCOVERY_DAYS)
    system = ("You are a legal research assistant for advocates in India. You can search and read the web. You report only developments that a page "
              "you actually opened or saw in search results confirms. You never guess a case name, a number, a date or the content of an order. "
              "Reply with exactly one JSON object and nothing else.")
    tracking = "\n".join(f"- {t['name']} ({', '.join(t['keywords'][:4])})" for t in tracked[:MAX_TRACKED]) or "- (none yet)"
    recent = "\n".join(f"- {title}" for title in list(known)[:30]) or "- (none yet)"
    prompt = f"""Today is {today.isoformat()}. Find the most significant NEW legal developments in INDIA published from {since.isoformat()} to {today.isoformat()}.
Areas: {", ".join(AREAS)}.
Look at Supreme Court and High Court judgments and orders, constitution benches, important hearings, review / contempt / curative petitions and PILs, and
government legal actions (notifications, ordinances, prosecutions, orders that courts or lawyers will deal with).

Only report a development that is a real LEGAL step: a court or tribunal order or judgment, a hearing with an outcome, a petition filed or heard, or a
government action with legal force. Do NOT report political statements, party politics, elections, crime reports with no legal step, entertainment, sports,
business news or opinion pieces. Report at most {min(MAX_PER_RUN, max(allowed_today, 1))} items, the most significant first, and rate each one's significance:
"high" only for a development many advocates would need to know (a Supreme Court ruling, a constitutional or nationwide impact, a major High Court order).
Use these sources only: Supreme Court and High Court websites, government sites (gov.in, nic.in), LiveLaw, Bar & Bench, SCObserver, The Hindu, Indian Express,
New Indian Express, PTI, ANI.

Issues already being tracked (report their new developments under the SAME issue name):
{tracking}
Already notified (do not report these again, nor another article about the same development):
{recent}

If nothing significant and new is confirmed by a page, return {{"developments": []}}. That is a normal result.
Return:
{{"developments": [{{"issue_name": "short name of the issue or case, max 80 characters, in English",
"issue_keywords": ["2 to 6 distinctive words or names that identify the issue; each must appear in the title or summary"],
"issue_background": "one sentence on what the issue is",
"area": "one of: {' | '.join(AREAS)}",
"category": "judgment|order|hearing|petition|government_action|status_change",
"significance": "high|medium", "title": "short headline, max 140 characters",
"summary": "2-3 plain sentences: what changed, which court or authority, what it means. Only facts stated on the page.",
"court_or_authority": "who decided or acted", "source_url": "the exact page URL", "source_name": "publisher or court",
"published_date": "YYYY-MM-DD"}}]}}"""
    return system, prompt


def match_issue(item: dict, tracked: List[dict]) -> Tuple[str, str, Optional[dict]]:
    """(target key, issue name, description if the issue is NEW). An issue with the same name (slug) or two shared keywords is the same issue;
    anything else is a newly discovered one. The same rule for every issue."""
    name, keywords = item["issue_name"], {k.lower() for k in item["issue_keywords"]}
    for known in tracked:
        if known["key"] == slug(name) or len(keywords & {k.lower() for k in known["keywords"]}) >= 2:
            return known["key"], known["name"], None
    return slug(name), name, {"name": name, "keywords": item["issue_keywords"], "background": item["issue_background"], "area": item["area"]}


def validate_discovery(candidates: List[dict], evidence: Set[str], today: date, tracked: List[dict]) -> List[dict]:
    """The developments that pass every check, best first (newest date first). Fails closed."""
    accepted: List[dict] = []
    for item in candidates:
        category, url, area = item.get("category"), str(item.get("source_url") or "").strip(), str(item.get("area") or "").strip().lower()
        title, summary = " ".join(str(item.get("title") or "").split()), " ".join(str(item.get("summary") or "").split())
        name = " ".join(str(item.get("issue_name") or "").split())[:80]
        keywords = [" ".join(str(k).split())[:40] for k in item.get("issue_keywords") or [] if isinstance(k, str) and k.strip()][:6]
        try:
            published = date.fromisoformat(str(item.get("published_date") or ""))
        except ValueError:
            continue
        if str(item.get("significance") or "").lower() != "high" or category not in CATEGORIES or area not in AREAS:
            continue
        if not (title and summary and name and keywords and slug(name)):
            continue
        if not trusted_host(url) or canonical_url(url) not in evidence:  # the real hostname, and a page a tool really returned
            continue
        if published > today or published < today - timedelta(days=DISCOVERY_DAYS):
            continue
        text_lower = f"{title} {summary}".lower()
        if not LEGAL_TERMS.search(text_lower) or not any(keyword.lower() in text_lower for keyword in keywords):
            continue
        clean = {"category": category, "title": title[:140], "summary": summary[:600], "source_url": url,
                 "source_name": (" ".join(str(item.get("source_name") or "").split()) or urlsplit(url).hostname or "")[:80],
                 "published_date": published.isoformat(), "area": area, "significance": "high", "origin": "discovery",
                 "court_or_authority": " ".join(str(item.get("court_or_authority") or "").split())[:100]}
        target, issue_name, issue = match_issue({**clean, "issue_name": name, "issue_keywords": keywords,
                                                 "issue_background": " ".join(str(item.get("issue_background") or "").split())[:300]}, tracked)
        accepted.append({**clean, "issue_name": issue_name, "target": target, **({"issue": issue} if issue else {})})
    return sorted(accepted, key=lambda d: d["published_date"], reverse=True)


def discovered_today(now: datetime) -> int:
    start = now.astimezone(IST).replace(hour=0, minute=0, second=0, microsecond=0)
    with db() as conn:
        return conn.execute("SELECT count(*) AS c FROM audit_log WHERE action = 'legal_update' AND detail ->> 'origin' = 'discovery' AND created_at >= %s",
                            (start,)).fetchone()["c"]


def run_discovery(slot: str, run_query: Optional[RunQuery] = None, now: Optional[datetime] = None) -> Dict[str, Any]:
    """The check of one slot. Never raises (a failed run is recorded and the next slot tries again), records the run, notifies only for stored unique
    developments, at most MAX_PER_RUN, and no more than MAX_PER_DAY a day (when that is used up Claude is not even asked)."""
    now = now or datetime.now(timezone.utc)
    today = now.astimezone(IST).date()
    try:
        room = MAX_PER_DAY - discovered_today(now)
        if room <= 0:
            outcome = {"status": "ok:daily-limit", "found": 0, "new": 0}
        else:
            from app.petition.services.claude_petition_client import current_model
            tracked_all = list_tracked(now, active_only=False)
            system, prompt = discovery_prompt(today, [t for t in tracked_all if t["last_activity"] >= now - timedelta(days=INACTIVE_DAYS)],
                                              known_titles(), room)
            options = subscription_options(current_model(), system, os.environ.get("PETITION_CLAUDE_EFFORT") or "medium",
                                           tools=("WebSearch", "WebFetch"), max_turns=WEB_TURNS)
            received = run_sync(run_query or sdk_query, prompt, options, TIMEOUT_S)
            result = final_result(received)
            reply = result.result if isinstance(result.result, str) else ""
            accepted = validate_discovery(parse_developments(reply), tool_evidence_urls(received), today, tracked_all)
            stored = store_new(accepted, limit=min(MAX_PER_RUN, room))
            outcome = {"status": "ok", "found": len(accepted), "new": len(stored)}
    except ClaudeCallError as error:
        log.warning("discovery failed code=%s", error.code)
        outcome = {"status": f"error:{error.code}", "found": 0, "new": 0}
    except Exception as error:  # noqa: BLE001
        log.warning("discovery failed error=%s", type(error).__name__)
        outcome = {"status": f"error:{type(error).__name__}", "found": 0, "new": 0}
    try:
        record_check(slot, outcome["status"], outcome["found"], outcome["new"])
    except Exception as error:  # noqa: BLE001
        log.warning("discovery not recorded error=%s", type(error).__name__)
    log.info("discovery slot=%s status=%s found=%s new=%s", slot, outcome["status"], outcome["found"], outcome["new"])
    return outcome


# ---- what the bell shows ---------------------------------------------------------------------------------------------------------------

_SELECT = """SELECT a.id, a.target, a.detail, a.created_at,
       EXISTS (SELECT 1 FROM audit_log r WHERE r.action = 'legal_update_read' AND r.actor = %(user)s AND r.target = a.id::text) AS is_read
FROM audit_log a WHERE a.action = 'legal_update' AND a.created_at > now() - make_interval(days => %(days)s)"""


def _item(row: dict) -> dict:
    detail = row["detail"] or {}
    return {"id": f"issue:{row['id']}", "title": detail.get("issue_name") or row["target"].replace("-", " ").title(), "kind": "issue", "question": detail.get("title", ""),
            "preview": detail.get("summary", ""), "hidden": False, "at": row["created_at"], "unread": not row["is_read"],
            "category": CATEGORIES.get(detail.get("category", ""), ""), "source_url": detail.get("source_url"),
            "source_name": detail.get("source_name"), "published_at": detail.get("published_date")}


def list_updates(user: str, limit: int) -> Tuple[List[dict], int]:
    """(newest updates as bell items, how many of ALL shown updates this user has not read)."""
    with db() as conn:
        rows = conn.execute(_SELECT + " ORDER BY a.id DESC", {"user": user, "days": SHOW_DAYS}).fetchall()
    return [_item(row) for row in rows[:limit]], sum(1 for row in rows if not row["is_read"])


def mark_read(user: str, update_id: int) -> bool:
    """False when there is no such update. Reading twice writes nothing the second time."""
    with db() as conn:
        if conn.execute("SELECT 1 FROM audit_log WHERE id = %s AND action = 'legal_update'", (update_id,)).fetchone() is None:
            return False
        conn.execute("INSERT INTO audit_log (actor, action, target) SELECT %(user)s, 'legal_update_read', %(id)s::text WHERE NOT EXISTS "
                     "(SELECT 1 FROM audit_log WHERE action = 'legal_update_read' AND actor = %(user)s AND target = %(id)s::text)",
                     {"user": user, "id": str(update_id)})
    return True


def mark_all_read(user: str) -> None:
    with db() as conn:
        conn.execute("INSERT INTO audit_log (actor, action, target) SELECT %(user)s, 'legal_update_read', a.id::text FROM audit_log a "
                     "WHERE a.action = 'legal_update' AND NOT EXISTS (SELECT 1 FROM audit_log r WHERE r.action = 'legal_update_read' "
                     "AND r.actor = %(user)s AND r.target = a.id::text)", {"user": user})
