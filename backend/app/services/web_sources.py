"""Sources for a general-chat answer, like Perplexity's numbered citations.

Claude's web search results come back in the message stream as text ("Links: [{title, url}, ...]"). This module reads them, then turns the
links Claude put in its answer into numbered markers ([1], [2]) that point into one ordered source list: first the pages the answer actually
cites, then the other pages Claude looked at. The app shows the markers as small pills and the list as the Sources tab. Nothing here is
logged; only public web addresses and page titles are handled.
"""
import json
import re
from typing import Dict, List, Tuple
from urllib.parse import urlparse

MARKDOWN_LINK = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")
BARE_URL = re.compile(r"https?://[^\s)\]>\"']+")
LINKS_BLOCK = re.compile(r"Links:\s*(\[.*?\])\s*(?:\n|$)", re.S)
MAX_SOURCES = 10
SNIPPET_CHARS = 200
TITLE_CHARS = 140


def domain_of(url: str) -> str:
    host = urlparse(url).netloc.lower()
    return host[4:] if host.startswith("www.") else host


def consulted_pages(messages) -> Dict[str, str]:
    """url -> title of every page the web search returned (in order of appearance)."""
    pages: Dict[str, str] = {}
    for message in messages:
        content = getattr(message, "content", None)
        if not isinstance(content, list):
            continue
        for block in content:
            if type(block).__name__ != "ToolResultBlock":
                continue
            raw = getattr(block, "content", None)
            text = raw if isinstance(raw, str) else json.dumps(raw) if raw is not None else ""
            found = LINKS_BLOCK.search(text)
            if not found:
                continue
            try:
                for entry in json.loads(found.group(1)):
                    url, title = str(entry.get("url", "")), str(entry.get("title", "")).strip()
                    if url.startswith("http") and url not in pages:
                        pages[url] = title or domain_of(url)
            except ValueError:
                continue
    return pages


def _sentence_around(text: str, start: int, end: int) -> str:
    left = max(text.rfind("\n", 0, start), text.rfind(". ", 0, start) + 1, 0)
    candidates = [i for i in (text.find("\n", end), text.find(". ", end)) if i >= 0]
    right = min(candidates) + 1 if candidates else len(text)
    sentence = MARKDOWN_LINK.sub(lambda m: m.group(1), text[left:right])
    sentence = BARE_URL.sub("", sentence)
    return re.sub(r"[\s]+", " ", re.sub(r"^[\s\-*•\d.]+", "", sentence)).strip()[:SNIPPET_CHARS]


def number_citations(answer: str, pages: Dict[str, str]) -> Tuple[str, List[dict]]:
    """(answer with [n] markers instead of links, ordered sources). Cited pages come first, then the other pages Claude consulted."""
    order: List[str] = []
    meta: Dict[str, dict] = {}

    def marker(url: str, title: str, snippet: str) -> str:
        if url not in meta:
            order.append(url)
            meta[url] = {"title": (pages.get(url) or title or domain_of(url))[:TITLE_CHARS], "snippet": snippet}
        return f"[{order.index(url) + 1}]"

    # a link directly after a marker for the same page is dropped (no "[1][1]")
    def replace_markdown(match: re.Match) -> str:
        return marker(match.group(2), match.group(1).strip(), _sentence_around(answer, match.start(), match.end()))

    text = MARKDOWN_LINK.sub(replace_markdown, answer)

    def replace_bare(match: re.Match) -> str:
        url = match.group(0).rstrip(".,;:")
        return marker(url, domain_of(url), _sentence_around(answer, match.start(), match.end())) + match.group(0)[len(url):]

    text = BARE_URL.sub(replace_bare, text)
    text = re.sub(r"(\[\d+\])(?:\s*\1)+", r"\1", text)          # [1] [1] -> [1]
    text = re.sub(r"\(\s*(\[\d+\](?:\s*,?\s*\[\d+\])*)\s*\)", r"\1", text)  # ([1]) -> [1]
    sources = [{"title": meta[u]["title"], "url": u, "domain": domain_of(u), "snippet": meta[u]["snippet"], "cited": True} for u in order]
    for url, title in pages.items():
        if len(sources) >= MAX_SOURCES:
            break
        if url not in meta:
            sources.append({"title": title[:TITLE_CHARS], "url": url, "domain": domain_of(url), "snippet": "", "cited": False})
    return text, sources[:MAX_SOURCES]
