"""Legal-issue notifications: the schedule, the checks that stop invented developments, duplicate detection, storage in the existing audit_log, and the
merge with the chat notifications in the bell. Claude is replaced by a fake that returns what a real search run would (tool results + a final JSON reply).
The database tests use HISTORY_TEST_DATABASE_URL like test_answer_history_db.py: ONE outer transaction, rolled back, no schema change."""
import json
import os
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import psycopg
import pytest
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.core.claude_subscription import ClaudeCallError
from app.search.access import UNRESTRICTED
from app.services import legal_issues as li
from app.services import notifications as n
from app.workers import issue_monitor
from tests.test_answer_history_db import ALICE, BOB, make_chat, session, talk  # noqa: F401 - `session` is the fixture

NOW = datetime(2026, 11, 30, 14, 0, tzinfo=li.IST)  # 2:00 PM India time
TODAY = NOW.date()
URL = "https://www.livelaw.in/high-court/madras-high-court/thiruparankundram-deepathoon-division-bench-order-123456/"
OTHER = "https://www.thehindu.com/news/cities/Madurai/deepathoon-stay-1.ece"
needs_database = pytest.mark.skipif(not os.environ.get("HISTORY_TEST_DATABASE_URL"), reason="set HISTORY_TEST_DATABASE_URL to run the database tests")


def fake_claude(developments, pages=(URL,), error=None):
    """A run_query that behaves like a search run: a tool result with the pages found, then the final JSON reply."""
    async def run_query(prompt, options):
        if error:
            raise error
        block = SimpleNamespace(tool_use_id="t1", content="Search results:\n" + "\n".join(f"- {page}" for page in pages))
        own_text = SimpleNamespace(text="I also saw https://made-up.example/never-returned")  # Claude's own words are not evidence
        result = SimpleNamespace(is_error=False, structured_output=None, stop_reason="end_turn", result=json.dumps({"developments": developments}))
        return [SimpleNamespace(content=[own_text]), SimpleNamespace(content=[block]), result]
    return run_query


# ---- pure rules ------------------------------------------------------------------------------------------------------------------------

def test_three_checks_a_day_in_india_time():
    def at(hour, minute=0):
        return datetime(2026, 11, 30, hour, minute, tzinfo=li.IST)
    assert li.CHECK_HOURS == (6, 13, 20)
    assert li.latest_due_slot(at(5, 59)) is None and li.latest_due_slot(at(6)) == "2026-11-30T06" and li.latest_due_slot(at(12, 59)) == "2026-11-30T06"
    assert li.latest_due_slot(at(13)) == "2026-11-30T13" and li.latest_due_slot(at(23, 59)) == "2026-11-30T20"
    assert li.latest_due_slot(datetime(2026, 11, 30, 0, 30, tzinfo=timezone.utc)) == "2026-11-30T06"  # 06:00 IST == 00:30 UTC


def test_the_same_page_written_differently_has_one_fingerprint():
    variants = [URL, URL.rstrip("/"), URL.replace("https://www.", "http://"), URL + "?utm_source=x#top", URL.upper()]
    assert len({li.url_fingerprint(v) for v in variants}) == 1
    assert li.url_fingerprint(URL) != li.url_fingerprint("https://www.livelaw.in/other-story-1/")
    assert li.title_fingerprint("Stay  granted!") == li.title_fingerprint("stay granted")


def test_only_tool_results_count_as_evidence_not_claudes_own_text():
    received = [SimpleNamespace(content=[SimpleNamespace(text="see https://made-up.example/x")]),
                SimpleNamespace(content=[SimpleNamespace(tool_use_id="t", content=[{"type": "text", "text": f"hit {URL}?a=1"}])])]
    assert li.tool_evidence_urls(received) == {li.canonical_url(URL)}


def test_a_garbled_reply_gives_no_developments():
    assert li.parse_developments("sorry, I could not search") == [] and li.parse_developments('{"developments": "x"}') == []
    assert li.parse_developments('```json\n{"developments": [{"title": "a"}, 5]}\n```') == [{"title": "a"}]


# ---- database: storing, duplicates, nothing-new, read state, scheduler ----------------------------------------------------------------

@pytest.fixture
def issue_db(monkeypatch):
    """legal_issues.db() on a connection that is rolled back at the end (the module normally commits)."""
    url = os.environ["HISTORY_TEST_DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://")
    conn = psycopg.connect(url, row_factory=dict_row)

    @contextmanager
    def fake_db():
        yield conn

    monkeypatch.setattr(li, "db", fake_db)
    try:
        yield conn
    finally:
        conn.rollback()
        conn.close()


def updates(user=ALICE):
    return li.list_updates(user, 50)


@needs_database
def test_read_state_is_per_user_and_persists(issue_db):
    discovered = disc(96)
    run_disc([discovered], "2099-08-01T06")
    item = next(i for i in updates()[0] if i["source_url"] == discovered["source_url"])
    update_id = int(item["id"].split(":")[1])
    base_a, base_b = updates(ALICE)[1], updates(BOB)[1]
    assert li.mark_read(ALICE, update_id) and li.mark_read(ALICE, update_id)  # twice is fine
    assert updates(ALICE)[1] == base_a - 1 and updates(BOB)[1] == base_b  # Bob still has it unread
    assert next(i for i in updates(ALICE)[0] if i["id"] == item["id"])["unread"] is False
    reads = issue_db.execute("SELECT count(*) AS c FROM audit_log WHERE action = 'legal_update_read' AND actor = %s AND target = %s", (ALICE, str(update_id))).fetchone()
    assert reads["c"] == 1
    assert li.mark_read(ALICE, 987654321) is False  # no such update
    li.mark_all_read(BOB)
    assert updates(BOB)[1] == 0 and updates(ALICE)[1] == base_a - 1


@needs_database
def test_the_bell_merges_issue_updates_with_chat_notifications(issue_db, session):  # noqa: F811
    chat = make_chat(session, title="Rent dispute")
    talk(session, chat, "Limitation for a cheque complaint?", "One month from the cause of action.")
    run_disc([disc(97)], "2099-08-02T06")
    base = n.list_notifications(session, ALICE, UNRESTRICTED, 50)
    kinds = [i["kind"] for i in base["items"]]
    assert "chat" in kinds and "issue" in kinds
    assert base["unread"] == sum(1 for i in base["items"] if i["unread"]) and n.unread_count(session, ALICE) == base["unread"]
    n.mark_read(session, ALICE, chat)  # the chat notification works exactly as before
    assert n.list_notifications(session, ALICE, UNRESTRICTED, 50)["unread"] == base["unread"] - 1
    n.mark_all_read(session, ALICE)
    after = n.list_notifications(session, ALICE, UNRESTRICTED, 50)
    assert after["unread"] == 0 and all(not i["unread"] for i in after["items"])
    others = n.list_notifications(session, BOB, UNRESTRICTED, 50)["items"]
    assert others and all(i["kind"] == "issue" for i in others)  # Bob has no chats: he sees only the issue updates, and Alice's chat is not his


@needs_database
def test_the_scheduler_runs_a_slot_once(issue_db, monkeypatch):
    calls = []

    def fake_discovery(slot, run_query=None, now=None):
        calls.append(slot)
        li.record_check(slot, "ok", 0, 0)

    monkeypatch.setattr(li, "run_discovery", fake_discovery)
    day = "2099-06-01T"  # a day no real check ever used
    early, mid, late = (datetime(2099, 6, 1, hour, 0, tzinfo=li.IST) for hour in (5, 6, 13))
    assert issue_monitor.run_due(early) == 0 and calls == []  # before the first check of the day
    assert issue_monitor.run_due(mid) == 1 and calls == [day + "06"]  # the one general discovery run, nothing else
    assert issue_monitor.run_due(mid + timedelta(minutes=30)) == 0  # the same slot is not run again ...
    assert issue_monitor.run_due(mid + timedelta(hours=5)) == 0 and calls == [day + "06"]  # ... also after a restart: the record is in the database
    assert issue_monitor.run_due(late) == 1 and calls == [day + "06", day + "13"]


@needs_database
def test_a_failed_slot_is_recorded_so_it_is_not_repeated_after_a_restart(issue_db, monkeypatch):
    real = li.run_discovery
    monkeypatch.setattr(li, "run_discovery", lambda slot, run_query=None, now=None: real(slot, run_query=fake_claude([], error=ClaudeCallError("claude_rate_limited")), now=now))
    mid = datetime(2099, 6, 2, 6, 0, tzinfo=li.IST)
    assert issue_monitor.run_due(mid) == 1 and li.slot_done("2099-06-02T06")
    assert issue_monitor.run_due(mid + timedelta(minutes=1)) == 0  # not retried until the next slot


# ---- automatic discovery ---------------------------------------------------------------------------------------------------------------

def disc(i=0, **extra):
    """A discovered development about an issue nobody listed anywhere; every i gives a different issue, headline and link."""
    return {"issue_name": f"Kestrel{i} Landmark{i} dispute", "issue_keywords": [f"kestrel{i}", f"landmark{i}"], "issue_background": "A test dispute.",
            "area": "property", "category": "order", "significance": "high", "title": f"Supreme Court stays the kestrel{i} order in the landmark{i} dispute",
            "summary": f"The Supreme Court stayed the High Court order in the kestrel{i} matter; the landmark{i} petition is listed next month.",
            "court_or_authority": "Supreme Court of India", "source_url": f"https://www.livelaw.in/top-stories/kestrel{i}-landmark{i}-stay-{i}00",
            "source_name": "LiveLaw", "published_date": (datetime.now(li.IST).date() - timedelta(days=1)).isoformat(), **extra}


def disc_pages(*items):
    return tuple(item["source_url"] for item in items)


def found(items, today=None, tracked=()):
    pages = {li.canonical_url(url) for url in disc_pages(*items)}
    return li.validate_discovery(items, pages, today or datetime.now(li.IST).date(), list(tracked))


def run_disc(items, slot, now=None, **kw):
    pages = kw.pop("pages", disc_pages(*items))
    return li.run_discovery(slot, run_query=fake_claude(items, pages=pages, **kw), now=now or datetime.now(timezone.utc))


@pytest.mark.parametrize("url,ok", [
    ("https://www.livelaw.in/top-stories/x-1", True), ("https://livelaw.in/x", True), ("https://www.barandbench.com/news/x", True),
    ("https://www.scobserver.in/reports/x/", True), ("https://www.thehindu.com/news/x.ece", True), ("https://indianexpress.com/article/x/", True),
    ("https://www.newindianexpress.com/states/x", True), ("https://www.ptinews.com/story/x", True), ("https://www.aninews.in/news/x", True),
    ("https://www.supremecourt.gov.in/x.pdf", True), ("https://main.sci.gov.in/judgment/x", True), ("https://hcmadras.tn.gov.in/x", True),
    ("https://delhihighcourt.nic.in/x", True), ("https://tnreginet.gov.in/x", True),
    ("https://livelaw.in.evil.com/x", False), ("https://notlivelaw.in/x", False), ("https://evil.com/livelaw.in/x", False),
    ("https://evil.com/?u=https://www.livelaw.in/x", False), ("https://livelaw.in@evil.com/x", False), ("http://thehindu.com.fake.org/x", False),
    ("https://www.thenewsminute.com/x", False), ("https://www.etvbharat.com/x", False), ("ftp://www.livelaw.in/x", False), ("javascript:alert(1)", False), ("", False),
])
def test_trusted_source_is_decided_by_the_real_hostname(url, ok):
    assert li.trusted_host(url) is ok


def test_an_issue_nobody_listed_is_discovered_and_kept_with_its_description():
    item = disc(1)
    [accepted] = found([item])
    assert accepted["issue_name"] == "Kestrel1 Landmark1 dispute" and accepted["target"] == "kestrel1-landmark1-dispute" and accepted["origin"] == "discovery"
    assert accepted["issue"]["keywords"] == ["kestrel1", "landmark1"] and accepted["issue"]["area"] == "property"
    assert accepted["source_url"] == item["source_url"] and accepted["published_date"] == item["published_date"]


@pytest.mark.parametrize("change,why", [
    ({"source_url": "https://www.thenewsminute.com/x-1"}, "a host that is not trusted"),
    ({"source_url": "https://livelaw.in.evil.com/x-1"}, "a trusted name inside an untrusted host"),
    ({"source_name": "LiveLaw", "source_url": "https://evil.com/livelaw"}, "Claude names a trusted source but the link is another host"),
    ({"significance": "medium"}, "not high significance"), ({"significance": None}, "no significance"), ({"area": "astrology"}, "not a legal area"),
    ({"category": "gossip"}, "not a legal event"),
    ({"title": "Chief Minister attacks opposition", "summary": "Rally speech in the capital on Sunday."}, "political news with no legal step"),
    ({"title": "Film star sparks kestrel1 landmark1 row", "summary": "Fans react on social media to the kestrel1 landmark1 trailer."}, "entertainment, no legal term"),
    ({"issue_keywords": ["unrelatedword"]}, "keywords that the item does not mention"), ({"issue_keywords": []}, "no keywords"),
    ({"issue_name": ""}, "no issue name"), ({"issue_name": "!!!"}, "no usable issue name"),
    ({"published_date": (datetime.now(li.IST).date() - timedelta(days=9)).isoformat()}, "older than 7 days"),
    ({"published_date": (datetime.now(li.IST).date() + timedelta(days=1)).isoformat()}, "a future date"), ({"published_date": "soon"}, "not a date"),
])
def test_discovery_drops_what_is_untrusted_irrelevant_or_not_significant(change, why):
    assert found([disc(1, **change)]) == [], why


def test_a_link_no_tool_returned_is_dropped_even_on_a_trusted_host():
    item = disc(1)
    assert li.validate_discovery([item], {li.canonical_url("https://www.livelaw.in/other")}, datetime.now(li.IST).date(), []) == []


def test_a_development_is_matched_to_its_issue_by_name_or_shared_keywords_with_one_rule_for_every_issue():
    tracked = [{"key": "kestrel1-landmark1-dispute", "name": "Kestrel1 Landmark1 dispute", "keywords": ["kestrel1", "landmark1"], "background": "", "area": "property"}]
    same_name = found([disc(1, issue_keywords=["kestrel1", "else"])], tracked=tracked)[0]
    assert same_name["target"] == "kestrel1-landmark1-dispute" and "issue" not in same_name  # not discovered again
    reworded = found([disc(1, issue_name="The Kestrel matter", issue_keywords=["kestrel1", "landmark1"])], tracked=tracked)[0]
    assert reworded["target"] == "kestrel1-landmark1-dispute" and reworded["issue_name"] == "Kestrel1 Landmark1 dispute"
    one_shared = found([disc(1, issue_name="Another name", issue_keywords=["kestrel1", "zzz"], title="Supreme Court stays kestrel1 zzz order",
                             summary="The Supreme Court stayed the kestrel1 zzz order.")], tracked=tracked)[0]
    assert one_shared["target"] == "another-name" and "issue" in one_shared  # one shared word is not enough


@needs_database
def test_discovery_notifies_for_a_new_issue_with_its_source_and_saves_the_issue(issue_db):
    item = disc(11)
    before = updates()[1]
    assert run_disc([item], "2099-01-01T06") == {"status": "ok", "found": 1, "new": 1}
    items, unread = updates()
    bell = next(i for i in items if i["source_url"] == item["source_url"])
    assert unread == before + 1 and bell["title"] == "Kestrel11 Landmark11 dispute" and bell["kind"] == "issue" and bell["unread"] is True
    assert bell["published_at"] == item["published_date"] and bell["source_name"] == "LiveLaw" and bell["category"] == "Order"
    rows = issue_db.execute("SELECT detail FROM audit_log WHERE action = 'legal_issue' AND target = 'kestrel11-landmark11-dispute'").fetchall()
    assert len(rows) == 1 and rows[0]["detail"]["keywords"] == ["kestrel11", "landmark11"]
    assert li.slot_done("2099-01-01T06")


@needs_database
def test_discovery_never_notifies_twice_and_never_rediscovers_the_issue(issue_db):
    item = disc(12)
    run_disc([item], "2099-01-01T06")
    unread = updates()[1]
    assert run_disc([item], "2099-01-01T13")["new"] == 0  # the same development in the next run
    assert run_disc([disc(12, source_url=item["source_url"] + "?utm=1")], "2099-01-01T20")["new"] == 0  # same page, tracking added
    other = disc(12, source_url="https://www.thehindu.com/news/national/kestrel12-stay.ece")
    assert run_disc([other], "2099-01-02T06")["new"] == 0  # another outlet, same headline
    assert updates()[1] == unread
    follow = disc(12, title="Supreme Court reserves verdict in the kestrel12 landmark12 dispute", source_url="https://www.livelaw.in/top-stories/kestrel12-verdict-9",
                  summary="The Supreme Court reserved its verdict in the kestrel12 matter after the landmark12 hearing.", issue_name="Kestrel12 matter (SC)")
    assert run_disc([follow], "2099-01-02T13")["new"] == 1  # a real new step in the tracked issue ...
    count = issue_db.execute("SELECT count(*) AS c FROM audit_log WHERE action = 'legal_issue' AND target LIKE 'kestrel12%'").fetchone()["c"]
    assert count == 1  # ... filed under the same issue, which was not saved again
    assert issue_db.execute("SELECT count(DISTINCT target) AS c FROM audit_log WHERE action = 'legal_update' AND detail ->> 'title' LIKE '%%kestrel12%%'").fetchone()["c"] == 1


@needs_database
def test_a_run_notifies_at_most_five(issue_db):
    items = [disc(20 + i) for i in range(8)]
    if li.discovered_today(datetime.now(timezone.utc)) > li.MAX_PER_DAY - 5:
        pytest.skip("real notifications already use today's limit")
    outcome = run_disc(items, "2099-02-01T06")
    assert outcome["new"] == li.MAX_PER_RUN == 5 and outcome["found"] == 8


@needs_database
def test_a_day_notifies_at_most_ten_and_then_claude_is_not_even_asked(issue_db):
    now = datetime.now(timezone.utc)
    base = li.discovered_today(now)
    if base > 5:
        pytest.skip("real notifications already use today's limit")
    for i in range(5 - base):  # bring today's count to exactly five
        li.store_new(found([disc(30 + i)]))
    assert li.discovered_today(now) == 5
    assert run_disc([disc(40 + i) for i in range(8)], "2099-03-01T06")["new"] == 5  # a full run: today is now at ten
    assert li.discovered_today(now) == 10
    outcome = li.run_discovery("2099-03-01T13", run_query=fake_claude([], error=ClaudeCallError("must_not_be_asked")), now=now)
    assert outcome == {"status": "ok:daily-limit", "found": 0, "new": 0}  # the limit is used up: Claude was not called


@needs_database
def test_only_stored_unique_notifications_count_towards_the_limits(issue_db):
    item = disc(70)
    run_disc([item], "2099-04-01T06")
    used = li.discovered_today(datetime.now(timezone.utc))
    for slot in ("2099-04-01T13", "2099-04-01T20", "2099-04-02T06"):
        assert run_disc([item], slot)["new"] == 0  # duplicates are not stored ...
    assert li.discovered_today(datetime.now(timezone.utc)) == used  # ... so they do not use up the day


@needs_database
def test_nothing_new_or_nothing_valid_notifies_nobody(issue_db):
    before = updates()[1]
    assert run_disc([], "2099-05-01T06") == {"status": "ok", "found": 0, "new": 0}
    bad = [disc(80, significance="medium"), disc(81, source_url="https://evil.com/livelaw.in/x"), disc(82, title="Minister says opposition is afraid", summary="Politics.")]
    assert run_disc(bad, "2099-05-01T13") == {"status": "ok", "found": 0, "new": 0}
    failed = li.run_discovery("2099-05-01T20", run_query=fake_claude([], error=ClaudeCallError("claude_rate_limited")), now=datetime.now(timezone.utc))
    assert failed["status"] == "error:claude_rate_limited"
    assert updates()[1] == before and li.slot_done("2099-05-01T20")


@needs_database
def test_an_issue_is_inactive_after_thirty_days_but_its_records_stay_and_a_new_step_brings_it_back(issue_db):
    now = datetime.now(timezone.utc)
    old = now - timedelta(days=40)
    issue_db.execute("INSERT INTO audit_log (actor, action, target, detail, created_at) VALUES ('issue-monitor', 'legal_issue', 'kestrel90-landmark90-dispute', %s, %s)",
                     (Jsonb({"name": "Kestrel90 Landmark90 dispute", "keywords": ["kestrel90", "landmark90"], "background": "", "area": "property"}), old))
    issue_db.execute("INSERT INTO audit_log (actor, action, target, detail, created_at) VALUES ('issue-monitor', 'legal_update', 'kestrel90-landmark90-dispute', %s, %s)",
                     (Jsonb({"title": "Old step in kestrel90", "summary": "x", "source_url": "https://www.livelaw.in/old-90", "fp_url": "old90", "fp_title": "old90t"}), old))

    def keys(tracked):
        return [t["key"] for t in tracked]

    assert "kestrel90-landmark90-dispute" not in keys(li.list_tracked(now))  # inactive: no longer searched for
    assert "kestrel90-landmark90-dispute" in keys(li.list_tracked(now, active_only=False))  # but still known (no rediscovery duplicate)
    assert issue_db.execute("SELECT count(*) AS c FROM audit_log WHERE target = 'kestrel90-landmark90-dispute'").fetchone()["c"] == 2  # nothing was deleted
    revived = disc(90, title="Supreme Court hears kestrel90 landmark90 appeal", summary="The Supreme Court heard the kestrel90 appeal in the landmark90 dispute.")
    assert run_disc([revived], "2099-06-10T06")["new"] == 1
    assert "kestrel90-landmark90-dispute" in keys(li.list_tracked(now))  # a new development makes it active again
    assert issue_db.execute("SELECT count(*) AS c FROM audit_log WHERE action = 'legal_issue' AND target = 'kestrel90-landmark90-dispute'").fetchone()["c"] == 1
    assert "Kestrel90 Landmark90 dispute" in li.discovery_prompt(now.astimezone(li.IST).date(), li.list_tracked(now), [], 5)[1]


def test_the_discovery_prompt_asks_for_indian_legal_developments_of_seven_days_in_every_area():
    system, prompt = li.discovery_prompt(TODAY, [{"name": "Tracked issue", "keywords": ["alpha", "beta"]}], ["Earlier headline"], 5)
    assert "INDIA" in prompt and "2026-11-23" in prompt and "- Tracked issue (alpha, beta)" in prompt and "- Earlier headline" in prompt
    assert all(area in prompt for area in li.AREAS) and len(li.AREAS) == 17 and "Do NOT report political statements" in prompt and "never guess" in system
    assert "LiveLaw" in prompt and "gov.in" in prompt


@needs_database
def test_thiruparankundram_is_discovered_like_any_other_issue_and_followed_by_the_same_rule(issue_db):
    first = disc(0, issue_name="Thiruparankundram Deepathoon dispute", issue_keywords=["thiruparankundram", "deepathoon"], source_url=URL,
                 title="Madras High Court Division Bench stays the Thiruparankundram Deepathoon order",
                 summary="A Division Bench of the Madras High Court stayed the single judge's direction on the Deepathoon at Thiruparankundram.")
    if li.discovered_today(datetime.now(timezone.utc)) > li.MAX_PER_DAY - 2:
        pytest.skip("real notifications already use today's limit")
    assert run_disc([first], "2099-09-01T06")["new"] == 1  # found by the general search: no special case, a new issue like any other
    assert issue_db.execute("SELECT count(*) AS c FROM audit_log WHERE action = 'legal_issue' AND target = 'thiruparankundram-deepathoon-dispute'").fetchone()["c"] == 1
    follow = disc(0, issue_name="Hill lamp case", issue_keywords=["thiruparankundram", "deepathoon"], source_url="https://www.barandbench.com/news/deepathoon-sc-notice",
                  title="Supreme Court issues notice in the Thiruparankundram Deepathoon appeal",
                  summary="The Supreme Court issued notice on the appeal about the Deepathoon at Thiruparankundram.")
    assert run_disc([follow], "2099-09-01T13")["new"] == 1  # a later development joins the same issue by shared keywords
    targets = issue_db.execute("SELECT DISTINCT target FROM audit_log WHERE action = 'legal_update' AND detail ->> 'issue_name' LIKE 'Thiruparankundram%%'").fetchall()
    assert [t["target"] for t in targets] == ["thiruparankundram-deepathoon-dispute"]
    assert issue_db.execute("SELECT count(*) AS c FROM audit_log WHERE action = 'legal_issue' AND target LIKE 'thiruparankundram%%'").fetchone()["c"] == 1


@needs_database
def test_old_rows_of_the_removed_dedicated_check_still_show_in_the_bell_and_chat_notifications_still_work(issue_db, session):  # noqa: F811
    issue_db.execute("INSERT INTO audit_log (actor, action, target, detail) VALUES ('issue-monitor', 'legal_update', 'legacy-lamp-case', %s)",
                     (Jsonb({"title": "Legacy headline", "summary": "Legacy summary.", "category": "order", "source_url": "https://www.livelaw.in/legacy-1",
                             "source_name": "LiveLaw", "published_date": "2026-11-28", "fp_url": "legacy-u", "fp_title": "legacy-t"}),))
    legacy = next(i for i in updates()[0] if i["question"] == "Legacy headline")
    assert legacy["title"] == "Legacy Lamp Case" and legacy["kind"] == "issue" and legacy["source_url"] == "https://www.livelaw.in/legacy-1"
    chat = make_chat(session, title="Rent dispute")
    talk(session, chat, "Limitation for a cheque complaint?", "One month from the cause of action.")
    run_disc([disc(95)], "2099-07-01T06")
    shown = n.list_notifications(session, ALICE, UNRESTRICTED, 50)
    assert {"chat", "issue"} <= {i["kind"] for i in shown["items"]}
    titles = [i["title"] for i in shown["items"] if i["kind"] == "issue"]
    assert "Legacy Lamp Case" in titles and "Kestrel95 Landmark95 dispute" in titles
    assert shown["unread"] == sum(1 for i in shown["items"] if i["unread"])
    n.mark_read(session, ALICE, chat)
    assert n.list_notifications(session, ALICE, UNRESTRICTED, 50)["unread"] == shown["unread"] - 1
    n.mark_all_read(session, ALICE)
    assert n.list_notifications(session, ALICE, UNRESTRICTED, 50)["unread"] == 0
