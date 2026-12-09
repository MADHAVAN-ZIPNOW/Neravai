"""How full each Claude account's 5-hour and weekly windows are (read-only monitor, same method as Team Pulse's Claude Monitor).

A probe is a real 1-token request whose response headers carry the plan's utilisation. Results are cached for a minute per token, so opening the
page never costs more than one tiny request per account per minute. Tokens never leave the server.
"""
import threading
import time
from typing import Dict, Optional, Tuple

import httpx

TTL_S = 60.0
_lock = threading.Lock()
_cache: Dict[str, Tuple[float, Optional[dict]]] = {}


def _probe(token: str) -> Optional[dict]:
    try:
        res = httpx.post(
            "https://api.anthropic.com/v1/messages", timeout=20,
            headers={"Authorization": f"Bearer {token}", "anthropic-beta": "oauth-2025-04-20", "anthropic-version": "2023-06-01"},
            json={"model": "claude-haiku-4-5", "max_tokens": 1, "system": "You are Claude Code, Anthropic's official CLI for Claude.",
                  "messages": [{"role": "user", "content": "hi"}]})
    except Exception:  # noqa: BLE001 - network trouble just means "no limits shown"
        return None
    h = res.headers

    def window(prefix: str) -> Optional[dict]:
        util, reset = h.get(f"anthropic-ratelimit-unified-{prefix}-utilization"), h.get(f"anthropic-ratelimit-unified-{prefix}-reset")
        if util is None:
            return None
        return {"used_percent": round(float(util) * 100, 1), "resets_at": int(reset) if reset else None}

    five, seven = window("5h"), window("7d")
    if five is None and seven is None:
        return None
    return {"five_hour": five, "seven_day": seven, "checked_at": time.time()}


def limits_for(token: str, force: bool = False) -> Optional[dict]:
    with _lock:
        hit = _cache.get(token)
        if hit and not force and time.time() - hit[0] < TTL_S:
            return hit[1]
    value = _probe(token)
    with _lock:
        _cache[token] = (time.time(), value)
    return value


def health(limits: Optional[dict]) -> Tuple[str, int]:
    """(Healthy / Warning / Critical / Unknown, a 0-100 score) from the fuller of the two windows."""
    if not limits:
        return "Unknown", 0
    used = max((limits.get(k) or {}).get("used_percent", 0) for k in ("five_hour", "seven_day"))
    return ("Critical" if used >= 90 else "Warning" if used >= 70 else "Healthy"), max(5, round(100 - used * 0.9))
