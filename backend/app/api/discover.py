"""GET /api/discover?topic=all|india|tn: news cards on Indian and Tamil Nadu politics, for the mobile app's Discover tab.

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

# (topic, source name, url, keep only political stories?)  Google News is already a politics search, so it is kept whole.
FEEDS = [
    ("india", "The Hindu", "https://www.thehindu.com/news/national/feeder/default.rss", True),
    ("india", "Times of India", "https://timesofindia.indiatimes.com/rssfeeds/-2128936835.cms", True),
    ("india", "Google News", GOOGLE.format(q="India+politics+when:2d"), False),
    ("tn", "The Hindu", "https://www.thehindu.com/news/national/tamil-nadu/feeder/default.rss", True),
    ("tn", "Google News", GOOGLE.format(q="Tamil+Nadu+politics+when:3d"), False),
    ("tn", "Google News", GOOGLE.format(q="DMK+OR+AIADMK+OR+TVK+OR+Stalin+when:3d"), False),
]
POLITICS = re.compile(
    r"politic|minister|chief minister|\bcm\b|party|parties|\bbjp\b|congress|dmk|aiadmk|tvk|\bpmk\b|\bvck\b|\bndtv\b$|election|poll|vote|voter|mla|\bmp\b|assembly|"
    r"parliament|lok sabha|rajya sabha|governor|opposition|alliance|cabinet|stalin|vijay|modi|rahul|kharge|annamalai|palaniswami|udhayanidhi|"
    r"seat|rally|campaign|manifesto|bypoll|speaker|bill|court|verdict|government|govt|centre|union", re.I)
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


def _read_feed(topic: str, source: str, url: str, only_politics: bool) -> List[dict]:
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
        if only_politics and not POLITICS.search(title):
            continue
        publisher = source
        if source == "Google News":  # Google titles end with " - Publisher"
            title, _, tail = title.rpartition(" - ")
            title, publisher = (title, tail) if title else (tail, source)
        items.append({"title": title, "source": publisher, "url": link, "image": _image(node), "published": _when(node.findtext("pubDate") or ""), "topic": topic})
    return items


def _refresh() -> List[dict]:
    with ThreadPoolExecutor(max_workers=len(FEEDS)) as pool:
        results = list(pool.map(lambda feed: _read_feed(*feed), FEEDS))
    seen, merged = set(), []
    for item in sorted((i for batch in results for i in batch), key=lambda i: i["published"], reverse=True):
        key = re.sub(r"\W+", " ", item["title"].lower())[:80]
        if key in seen:
            continue
        seen.add(key)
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


@router.get("/discover")
def discover(topic: str = "all", _user: dict = Depends(current_user)) -> dict:
    if topic not in ("all", "india", "tn"):
        raise HTTPException(422, "topic must be all, india or tn")
    items = _items()
    chosen = items if topic == "all" else [i for i in items if i["topic"] == topic]
    return {"topic": topic, "items": chosen[: MAX_PER_TOPIC * (2 if topic == "all" else 1)]}
