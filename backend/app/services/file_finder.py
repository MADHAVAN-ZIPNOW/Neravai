"""Finds the file a lawyer means among the file NAMES of a folder on their own PC (desktop app).

Only names, folders and dates are ever sent here: never file contents. Claude picks the best matches when it is available; otherwise
(or when it gives no usable answer) a plain keyword score decides. Only counts are logged: never names or the query.
"""
import json
import logging
import re
from typing import Callable, Dict, List, Optional

log = logging.getLogger("app.file_finder")

MAX_RESULTS = 8
STOPWORDS = {"the", "a", "an", "of", "for", "to", "in", "on", "my", "me", "please", "find", "open", "get", "show", "file", "files",
             "petition", "document", "pdf", "docx", "from", "and", "that", "this", "with", "bring", "fetch", "search", "folder", "folders", "device", "computer", "laptop", "system", "name", "named", "called", "is", "are", "was", "it", "one", "pc"}
RANK_SYSTEM = ("You help an advocate find a file on their computer. You get a request and a numbered list of files "
               "(name, folder, last modified). Reply with ONLY a JSON array of the numbers of the best matching files, best first, "
               "at most 8. If nothing fits, reply []. Judge by names, folders and dates only. No other text.")


def keywords(text: str) -> List[str]:
    return [w for w in re.findall(r"[\w]+", text.lower()) if w not in STOPWORDS and len(w) > 1]


def keyword_rank(query: str, files: List[Dict[str, str]]) -> List[int]:
    """Indexes of files whose name or folder holds the request's words, best first (name hits count triple)."""
    words = keywords(query)
    scored = []
    for index, item in enumerate(files):
        name, folder = item["name"].lower(), item.get("folder", "").lower()
        score = sum(3 for w in words if w in name) + sum(1 for w in words if w in folder)
        if score:
            scored.append((-score, index))
    return [index for _, index in sorted(scored)][:MAX_RESULTS]


def prompt_for(query: str, files: List[Dict[str, str]]) -> str:
    lines = [f"{i}. {f['name']} | {f.get('folder', '')} | {f.get('modified', '')}" for i, f in enumerate(files)]
    return f"Request: {query}\n\nFiles:\n" + "\n".join(lines)


def parse_order(answer: str, count: int) -> Optional[List[int]]:
    match = re.search(r"\[[^\]]*\]", answer or "")
    if not match:
        return None
    try:
        values = json.loads(match.group(0))
    except ValueError:
        return None
    order: List[int] = []
    for value in values:
        if isinstance(value, int) and 0 <= value < count and value not in order:
            order.append(value)
    return order[:MAX_RESULTS]


def rank(query: str, files: List[Dict[str, str]], ask_model: Optional[Callable[[str], str]] = None) -> Dict[str, object]:
    """{"order": [file indexes, best first], "source": "model" | "keywords"}."""
    if not files:
        return {"order": [], "source": "keywords"}
    if ask_model is not None:
        try:
            order = parse_order(ask_model(prompt_for(query, files)), len(files))
            if order is not None:
                log.info("file_finder source=model files=%d hits=%d", len(files), len(order))
                return {"order": order, "source": "model"}
        except Exception as error:  # noqa: BLE001 - finding a file never fails: fall back to the keywords
            log.warning("file_finder model_failed error=%s", type(error).__name__)
    order = keyword_rank(query, files)
    log.info("file_finder source=keywords files=%d hits=%d", len(files), len(order))
    return {"order": order, "source": "keywords"}


def claude_ranker() -> Optional[Callable[[str], str]]:
    """A Claude call that ranks the file names, when the petition features use Claude; None otherwise."""
    from app.petition.services.claude_petition_client import ClaudePetitionClient, petition_provider

    if petition_provider() != "claude":
        return None
    client = ClaudePetitionClient()
    if not client.status().get("model_ready"):
        return None
    return lambda prompt: client._chat([{"role": "system", "content": RANK_SYSTEM}, {"role": "user", "content": prompt}], json_mode=False)
