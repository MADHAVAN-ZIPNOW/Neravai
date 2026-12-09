"""Warm Claude sessions for the mobile app's live voice mode.

Starting a Claude process for every spoken question costs 3-4 seconds before the first word. A session keeps one process alive per user (and per
Claude token), so the second and later questions start answering in about a second, and the answer is streamed word by word. Each session lives in
its own long-running task (the SDK's client must be opened and closed in the task that uses it) and handles one question at a time. Sessions are
closed after VOICE_SESSION_IDLE_S without use, and at most VOICE_SESSION_MAX exist at once (the least recently used is closed first).
Nothing said or answered is logged.
"""
import asyncio
import hashlib
import logging
import os
import time
from typing import AsyncIterator, Dict, Optional, Tuple

from app.core.accounts import effective_claude_token
from app.core.claude_subscription import subscription_options

log = logging.getLogger("voice.session")
MODEL = "claude-haiku-5-5"
IDLE_S = float(os.environ.get("VOICE_SESSION_IDLE_S", "600"))
MAX_SESSIONS = int(os.environ.get("VOICE_SESSION_MAX", "4"))
ANSWER_TIMEOUT_S = 60.0
SYSTEM = (
    "You are Neravai, a friendly voice assistant for advocates in Tamil Nadu, India, having a relaxed spoken conversation. Your words are read aloud, so "
    "talk like a warm, quick-witted friend: natural contractions, short sentences, two to four sentences in total (under 60 words), no lists, headings, "
    "markdown, links or citations; say numbers and section names the way a person says them. Start with the answer itself, with no filler or preamble. "
    "Reply in the language the user spoke: if they spoke Tamil, answer fully in Tamil, written in Tamil script, in simple spoken Tamil (use English only for "
    "terms with no common Tamil word); otherwise answer in English. "
    "You CAN search the web. Search (one quick search) only when the answer depends on recent or changing facts: news, sport, today, prices, current office "
    "holders, recent judgments, or a fact you are unsure of. For general knowledge, laws you know well, greetings, thanks and wording help, answer straight away "
    "without searching. Never say you cannot look things up. After a search, just give the answer, without saying you searched and without web addresses. "
    "If a question needs their own case files or a drafted petition, say in one sentence to ask it in the chat screen."
)


def _text_delta(message) -> Optional[str]:
    """The new words in a streamed message, or None."""
    if type(message).__name__ != "StreamEvent":
        return None
    event = getattr(message, "event", None) or {}
    delta = event.get("delta") or {}
    if event.get("type") == "content_block_delta" and delta.get("type") == "text_delta":
        return str(delta.get("text", ""))
    return None


class VoiceSession:
    def __init__(self, key: str) -> None:
        self.key = key
        self.requests: "asyncio.Queue[Optional[Tuple[str, asyncio.Queue]]]" = asyncio.Queue()
        self.last_used = time.monotonic()
        self.task = asyncio.create_task(self._run())

    async def _run(self) -> None:
        from claude_agent_sdk import ClaudeSDKClient
        options = subscription_options(MODEL, SYSTEM, "low", tools=("WebSearch", "WebFetch"), max_turns=4)
        options.include_partial_messages = True
        client = ClaudeSDKClient(options=options)
        try:
            await client.connect()
            while True:
                job = await self.requests.get()
                if job is None:
                    break
                text, out = job
                try:
                    await asyncio.wait_for(self._answer(client, text, out), ANSWER_TIMEOUT_S)
                except Exception as error:  # noqa: BLE001 - only the type is kept; the reason goes to the caller as a marker
                    await out.put(error)
                finally:
                    await out.put(None)   # end of this answer
        except Exception as error:  # noqa: BLE001
            log.warning("voice session failed: %s", type(error).__name__)
            while not self.requests.empty():
                job = self.requests.get_nowait()
                if job:
                    await job[1].put(error)
                    await job[1].put(None)
        finally:
            try:
                await client.disconnect()
            except Exception:  # noqa: BLE001
                pass

    @staticmethod
    async def _answer(client, text: str, out: asyncio.Queue) -> None:
        await client.query(text)
        async for message in client.receive_response():
            delta = _text_delta(message)
            if delta:
                await out.put(delta)
            if type(message).__name__ == "ResultMessage":
                break

    async def ask(self, text: str) -> AsyncIterator[str]:
        """The words of the answer as they arrive. Raises the underlying error if the session failed."""
        self.last_used = time.monotonic()
        out: asyncio.Queue = asyncio.Queue()
        await self.requests.put((text, out))
        while True:
            item = await out.get()
            if item is None:
                return
            if isinstance(item, Exception):
                raise item
            yield item

    def close(self) -> None:
        self.requests.put_nowait(None)


_sessions: Dict[str, VoiceSession] = {}


def _key(username: str) -> str:
    return f"{username}:{hashlib.sha256(effective_claude_token().encode()).hexdigest()[:8]}"


def _prune() -> None:
    now = time.monotonic()
    for key, session in list(_sessions.items()):
        if now - session.last_used > IDLE_S or session.task.done():
            session.close()
            _sessions.pop(key, None)
    while len(_sessions) > MAX_SESSIONS:
        oldest = min(_sessions.items(), key=lambda kv: kv[1].last_used)[0]
        _sessions.pop(oldest).close()


def get_session(username: str, reset: bool = False) -> VoiceSession:
    """The user's warm session (created on first use; `reset` starts a fresh conversation)."""
    _prune()
    key = _key(username)
    if reset and key in _sessions:
        _sessions.pop(key).close()
    if key not in _sessions:
        _sessions[key] = VoiceSession(key)
    return _sessions[key]


# ---------------------------------------------------------------------------------------------------------------------------
# The fast path: the Messages API called directly with the user's Claude login. The first words arrive in well under a second (the Claude
# program takes about 3 s even to say hello), and the model may search the web once when the answer needs it. If anything goes wrong
# before the first word, the slower Claude-program session above answers instead, so the user always gets an answer.
# ---------------------------------------------------------------------------------------------------------------------------
import json  # noqa: E402

API_URL = "https://api.anthropic.com/v1/messages"
DIRECT_MODEL = os.environ.get("VOICE_DIRECT_MODEL", "claude-haiku-4-5")
MAX_TURNS_KEPT = 8
_history: Dict[str, list] = {}


async def _direct(username: str, text: str, reset: bool) -> AsyncIterator[str]:
    import httpx
    token = effective_claude_token()
    if not token:
        raise RuntimeError("no token")
    key = _key(username)
    if reset:
        _history.pop(key, None)
    turns = _history.setdefault(key, [])
    messages = [*turns[-2 * MAX_TURNS_KEPT:], {"role": "user", "content": text}]
    body = {"model": DIRECT_MODEL, "max_tokens": 400, "stream": True, "messages": messages,
            "system": [{"type": "text", "text": "You are Claude Code, Anthropic's official CLI for Claude."}, {"type": "text", "text": SYSTEM}],
            "tools": [{"type": "web_search_20250305", "name": "web_search", "max_uses": 1}]}
    headers = {"Authorization": f"Bearer {token}", "anthropic-beta": "oauth-2025-04-20", "anthropic-version": "2023-06-01", "content-type": "application/json"}
    said = ""
    async with httpx.AsyncClient(timeout=httpx.Timeout(45.0, connect=10.0)) as client:
        async with client.stream("POST", API_URL, headers=headers, json=body) as res:
            if res.status_code != 200:
                raise RuntimeError(f"api {res.status_code}")
            async for line in res.aiter_lines():
                if not line.startswith("data:"):
                    continue
                try:
                    event = json.loads(line[5:])
                except ValueError:
                    continue
                delta = event.get("delta") or {}
                if event.get("type") == "content_block_delta" and delta.get("type") == "text_delta":
                    piece = str(delta.get("text", ""))
                    said += piece
                    yield piece
    if not said.strip():
        raise RuntimeError("empty")
    turns.extend([{"role": "user", "content": text}, {"role": "assistant", "content": said}])
    del turns[:-2 * MAX_TURNS_KEPT]
    while len(_history) > 50:
        _history.pop(next(iter(_history)))


async def ask_voice(username: str, text: str, reset: bool = False) -> AsyncIterator[str]:
    """The spoken-style answer, streamed: the fast direct call first, the warm Claude-program session if that fails before any word."""
    started = False
    try:
        async for piece in _direct(username, text, reset):
            started = True
            yield piece
        return
    except Exception as error:  # noqa: BLE001 - only the type is kept
        if started:
            return   # part of the answer was already spoken: end it there
        log.warning("direct voice failed (%s); using the Claude session", type(error).__name__)
    async for piece in get_session(username, reset=reset).ask(text):
        yield piece
