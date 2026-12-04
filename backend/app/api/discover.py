"""GET /api/discover?topic=all|india|tn|courts: news cards on Indian and Tamil Nadu politics and on the courts, for the mobile app's Discover tab
and its daily notifications.

The server reads public RSS feeds (The Hindu, Times of India, Google News searches), keeps the political stories, removes repeats, and answers
with title, source, link, picture (when the feed has one) and time. Results are cached for FEED_CACHE_SECONDS so the phones never hit the
publishers directly and a slow feed cannot slow the app. Only headlines and links are passed on; each card opens the publisher's own page.
"""
import hashlib
import html
import logging
import re
import threading
import time
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException

from app.api.auth import current_user

log = logging.getLogger("discover")
router = APIRouter(prefix="/api", tags=["discover"])

FEED_CACHE_SECONDS = 600
FEED_TIMEOUT_S = 12
MAX_PER_TOPIC = 40
USER_AGENT = "Mozilla/5.0 (compatible; LawyerAI-Discover/1.0)"
GOOGLE = "https://news.google.com/rss/search?q={q}&hl=en-IN&gl=IN&ceid=IN:en"

# (topic, source, url, filter)  filter: "politics" keeps political stories, "court" keeps court stories, None keeps everything.
# Sources with pictures come first in spirit: Google News has no pictures, so it only fills gaps.
FEEDS = [
    ("india", "The Hindu", "https://www.thehindu.com/news/national/feeder/default.rss", "politics"),
    ("india", "Indian Express", "https://indianexpress.com/section/political-pulse/feed/", None),
    ("india", "Hindustan Times", "https://www.hindustantimes.com/feeds/rss/india-news/rssfeed.xml", "politics"),
    ("india", "Times of India", "https://timesofindia.indiatimes.com/rssfeeds/-2128936835.cms", "politics"),
    ("india", "Google News", GOOGLE.format(q="India+politics+when:2d"), None),
    ("tn", "The Hindu", "https://www.thehindu.com/news/national/tamil-nadu/feeder/default.rss", "politics"),
    ("tn", "Times of India", "https://timesofindia.indiatimes.com/rssfeeds/2950623.cms", "politics"),
    ("tn", "DT Next", "https://www.dtnext.in/feed", "tn_politics"),
    ("tn", "Google News", GOOGLE.format(q="Tamil+Nadu+politics+when:3d"), None),
    ("tn", "Google News", GOOGLE.format(q="DMK+OR+AIADMK+OR+TVK+OR+Stalin+when:3d"), None),
    ("courts", "Bar & Bench", "https://www.barandbench.com/feed", None),
    ("courts", "The Hindu", "https://www.thehindu.com/news/national/feeder/default.rss", "court"),
    ("courts", "The Hindu", "https://www.thehindu.com/news/national/tamil-nadu/feeder/default.rss", "court"),
    ("courts", "Hindustan Times", "https://www.hindustantimes.com/feeds/rss/india-news/rssfeed.xml", "court"),
    ("courts", "Google News", GOOGLE.format(q="Supreme+Court+judgment+India+when:2d"), None),
    ("courts", "Google News", GOOGLE.format(q="Madras+High+Court+when:3d"), None),
]
POLITICS = re.compile(
    r"politic|minister|chief minister|\bcm\b|party|parties|\bbjp\b|congress|dmk|aiadmk|tvk|\bpmk\b|\bvck\b|election|poll\b|polls|vote|voter|mla|\bmp\b|assembly|"
    r"parliament|lok sabha|rajya sabha|governor|opposition|alliance|cabinet|stalin|vijay|modi|rahul|kharge|annamalai|palaniswami|udhayanidhi|"
    r"seat|rally|campaign|manifesto|bypoll|speaker|delimitation|union government|centre", re.I)
COURT = re.compile(
    r"court|judge|judgment|judgement|verdict|bench|\bpil\b|petition|bail|tribunal|justice|cji|collegium|stay order|acquit|convict|sentenc|"
    r"\bed\b|enforcement directorate|cbi|writ|hearing|order", re.I)
TAMIL_NADU = re.compile(r"tamil nadu|tn|chennai|madurai|coimbatore|salem|trichy|tiruchi|tirunelveli|madras|puducherry|dmk|aiadmk|tvk|stalin|vijay|annamalai|palaniswami|udhayanidhi|thirupparankundram|kanniyakumari|cuddalore", re.I)
COURT_STRONG = re.compile(
    r"supreme court|high court|\bcourt\b|\bjudge|judgment|judgement|verdict|\bbench\b|\bpil\b|tribunal|collegium|\bbail\b|acquit|convict|sentenc|\bcji\b|justice ", re.I)
JOB_ADS = re.compile(r"hir(e|ing)|vacanc|looking to|internship|walk-in|career opportunit|applications? (invited|open)", re.I)
FILTERS = {"politics": POLITICS, "court": COURT}


def assign_topic(item: dict, origin: str) -> str:
    """Every story belongs to exactly one tab: Courts when it is about a court or judge, else Tamil Nadu when it is about Tamil Nadu, else India."""
    if origin == "courts" and item["source"] == "Bar & Bench":
        return "courts"
    if COURT_STRONG.search(item["title"]):
        return "courts"
    if TAMIL_NADU.search(item["title"]) or (origin == "tn" and item["source"] in ("DT Next", "Times of India")):
        return "tn"
    return "india"
IMAGE = re.compile(r'<img[^>]+src=["\']([^"\']+)["\']', re.I)
TAGS = re.compile(r"<[^>]+>")
NS = {"media": "http://search.yahoo.com/mrss/"}

_cache: Dict[str, object] = {"at": 0.0, "items": []}
_lock = threading.Lock()


def _fetch(url: str) -> Optional[bytes]:
    try:
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(request, timeout=FEED_TIMEOUT_S) as response:
            return response.read(3_000_000)
    except Exception as error:  # noqa: BLE001 - one feed down must not take the page down
        log.warning("discover feed failed url=%s error=%s", url.split("?")[0], type(error).__name__)
        return None


def _when(text: str) -> float:
    try:
        parsed = parsedate_to_datetime(text)
        return (parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)).timestamp()
    except Exception:  # noqa: BLE001
        return 0.0


def _image(item: ET.Element) -> Optional[str]:
    for tag in ("media:content", "media:thumbnail"):
        node = item.find(tag, NS)
        if node is not None and (node.get("url") or "").startswith("http"):
            return node.get("url")
    enclosure = item.find("enclosure")
    if enclosure is not None and (enclosure.get("type") or "").startswith("image") and (enclosure.get("url") or "").startswith("http"):
        return enclosure.get("url")
    found = IMAGE.search(item.findtext("description") or "")
    return found.group(1) if found and found.group(1).startswith("http") else None


def _read_feed(topic: str, source: str, url: str, keep: Optional[str]) -> List[dict]:
    body = _fetch(url)
    if not body:
        return []
    try:
        root = ET.fromstring(body)
    except ET.ParseError:
        return []
    items = []
    for node in root.iter("item"):
        title = html.unescape(TAGS.sub("", node.findtext("title") or "")).strip()
        link = (node.findtext("link") or "").strip()
        if not title or not link.startswith("http"):
            continue
        if keep == "tn_politics":   # a regional paper that also carries national news: keep Tamil Nadu politics only
            if not (POLITICS.search(title) and TAMIL_NADU.search(title)):
                continue
        elif keep and not FILTERS[keep].search(title):
            continue
        publisher = source
        if source == "Google News":  # Google titles end with " - Publisher"
            title, _, tail = title.rpartition(" - ")
            title, publisher = (title, tail) if title else (tail, source)
        items.append({"title": title, "source": publisher, "url": link, "image": _image(node), "published": _when(node.findtext("pubDate") or ""), "topic": topic})
    return items


OG_IMAGE = re.compile(r'<meta[^>]+(?:property|name)=["\'](?:og:image|twitter:image)["\'][^>]*content=["\']([^"\']+)["\']|<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\'](?:og:image|twitter:image)["\']', re.I)
_og_cache: Dict[str, str] = {}   # article url -> picture url ("" = none found), kept for the life of the server
MAX_PAGE_PEEKS = 30
PAGE_PEEK_BYTES = 120_000
PAGE_PEEK_TIMEOUT_S = 5


def _peek_picture(url: str) -> str:
    """The article's own social-share picture (og:image), read from the first part of its page."""
    if url in _og_cache:
        return _og_cache[url]
    picture = ""
    try:
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(request, timeout=PAGE_PEEK_TIMEOUT_S) as response:
            head = response.read(PAGE_PEEK_BYTES).decode("utf-8", "ignore")
        found = OG_IMAGE.search(head)
        candidate = html.unescape((found.group(1) or found.group(2)) if found else "")
        picture = candidate if candidate.startswith("http") else ""
    except Exception:  # noqa: BLE001 - no picture is fine
        picture = ""
    _og_cache[url] = picture
    return picture


def _add_pictures(items: List[dict]) -> None:
    """Fills in pictures for the newest stories that have none, from the publishers' own pages (Google News links cannot be read this way)."""
    missing = [i for i in items if not i["image"] and "news.google.com" not in i["url"]][:MAX_PAGE_PEEKS]
    if not missing:
        return
    with ThreadPoolExecutor(max_workers=8) as pool:
        for item, picture in zip(missing, pool.map(lambda i: _peek_picture(i["url"]), missing)):
            item["image"] = picture or None


PICTURE_BOOST_S = 6 * 3600   # a story with a picture ranks as if it were six hours newer


def _refresh() -> List[dict]:
    with ThreadPoolExecutor(max_workers=len(FEEDS)) as pool:
        results = list(pool.map(lambda feed: _read_feed(*feed), FEEDS))
    everything = [i for batch in results for i in batch if not JOB_ADS.search(i["title"])]   # no hiring ads, only news
    everything.sort(key=lambda i: i["published"], reverse=True)
    _add_pictures(everything)
    seen, merged = set(), []
    for item in sorted(everything, key=lambda i: i["published"] + (PICTURE_BOOST_S if i["image"] else 0), reverse=True):
        key = re.sub(r"\W+", " ", item["title"].lower())[:80]   # a story appears once, in one tab
        if key in seen:
            continue
        seen.add(key)
        item["topic"] = assign_topic(item, item["topic"])
        item["id"] = hashlib.sha1(item["url"].encode()).hexdigest()[:12]
        item["published"] = datetime.fromtimestamp(item["published"], timezone.utc).isoformat() if item["published"] else None
        merged.append(item)
    return merged


def _items() -> List[dict]:
    with _lock:
        if time.monotonic() - float(_cache["at"]) > FEED_CACHE_SECONDS or not _cache["items"]:
            fresh = _refresh()
            if fresh or not _cache["items"]:
                _cache["items"] = fresh
            _cache["at"] = time.monotonic()
        return _cache["items"]  # type: ignore[return-value]


@router.get("/discover", summary="List Discover news cards",
    description=(
        "Returns cached news cards on Indian and Tamil Nadu politics and the courts, for the mobile Discover tab. Any signed-in user; topic must be all, india, tn or courts (422 otherwise)."
    ),
    responses={401: {"description": "Missing or invalid credentials."}, 422: {"description": "topic must be all, india, tn or courts."}})
def discover(topic: str = "all", _user: dict = Depends(current_user)) -> dict:
    if topic not in ("all", "india", "tn", "courts"):
        raise HTTPException(422, "topic must be all, india, tn or courts")
    items = _items()
    if topic == "all":
        chosen = items
    else:
        chosen = [i for i in items if i["topic"] == topic]
    return {"topic": topic, "items": chosen[: MAX_PER_TOPIC * (3 if topic == "all" else 1)]}
