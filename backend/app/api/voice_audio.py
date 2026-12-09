"""Voice for the talking screen: speech to text and text to speech, one clear voice per language.

POST /api/voice/transcribe  the words in a short recording (Groq's Whisper: Tamil and English, the language is found from the sound itself).
POST /api/voice/speak       a sentence as MP3 (neural voices of the Edge read-aloud service: one voice for English, one for Tamil).
Nothing is stored or logged: the recording is deleted at once and only the text of a sentence is sent to the voice service.
"""
import asyncio
import logging
import os
import re
from collections import OrderedDict
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app.api.auth import current_user

log = logging.getLogger("voice.audio")
router = APIRouter(prefix="/api/voice", tags=["voice"])

GROQ_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
# One warm, conversational voice per language (female in both). English is an American voice by default; set VOICE_EN to a British one,
# e.g. en-GB-SoniaNeural, if you prefer. Tamil uses the Tamil neural voice, so Claude's Tamil answers are spoken in Tamil.
VOICES = {"ta": os.environ.get("VOICE_TA", "ta-IN-PallaviNeural"), "en": os.environ.get("VOICE_EN", "en-US-AvaMultilingualNeural")}
FALLBACK = {"en": "en-US-AriaNeural", "ta": "ta-IN-PallaviNeural"}
ACCENTS = {"us": [os.environ.get("VOICE_EN", "en-US-AvaMultilingualNeural"), "en-US-AriaNeural"], "uk": ["en-GB-SoniaNeural", "en-GB-LibbyNeural"]}
MAX_AUDIO_BYTES = 6 * 1024 * 1024
HINT = "Neravai, Lawyer AI, petition, High Court, Madras, bail, section, advocate."
_cache: "OrderedDict[tuple[str, str], bytes]" = OrderedDict()


def _groq_key() -> str:
    for name in ("GROQ_API_KEY", "GROK_API_KEY"):
        value = os.environ.get(name, "").strip().strip("\"'")
        if value.startswith("gsk_"):
            return value
    return ""


def _clean(text: str) -> str:
    """Whisper sometimes repeats one invented sentence over noise: a sentence heard three or more times means nothing was said."""
    sentences = [x.strip() for x in re.split(r"(?<=[.!?\u0964])\s+|\n+", text) if x.strip()]
    if sentences and max(sentences.count(x) for x in set(sentences)) >= 3:
        return ""
    out: list = []
    for x in sentences:
        if not out or out[-1].lower() != x.lower():
            out.append(x)
    return " ".join(out)


def _transcribe(data: bytes) -> dict:
    import httpx
    key = _groq_key()
    if not key:
        raise RuntimeError("no Groq key")
    model = os.environ.get("VOICE_GROQ_MODEL", "whisper-large-v3").strip() or "whisper-large-v3"
    res = httpx.post(GROQ_URL, headers={"Authorization": f"Bearer {key}"},
                     data={"model": model, "response_format": "verbose_json", "temperature": "0", "prompt": HINT},
                     files={"file": ("speech.webm", data, "audio/webm")}, timeout=30)
    if res.status_code != 200:
        raise RuntimeError(f"Groq said {res.status_code}")
    body = res.json()
    segments = [s for s in (body.get("segments") or []) if float(s.get("no_speech_prob", 0)) < 0.7 and float(s.get("compression_ratio", 0)) < 2.4]
    text = _clean(" ".join(str(s.get("text", "")).strip() for s in segments).strip() if segments else str(body.get("text", "")).strip())
    if text.lower().strip(" .!") in ("thank you", "thanks for watching", "you", "bye"):  # what Whisper invents from silence
        text = ""
    language = str(body.get("language", "")).lower()
    return {"text": text, "language": "ta" if (language in ("ta", "tamil") or re.search(r"[஀-௿]", text)) else "en"}


@router.post("/transcribe", summary="Speech to text",
        description="The words in a short recording (the raw audio as the request body, webm or similar), and the language heard (ta or en). An empty text means nobody spoke. Any signed-in user.",
        responses={"401": {"description": "Sign-in missing or invalid"}, "413": {"description": "Recording too long"}, "502": {"description": "The speech service failed"}, "503": {"description": "Speech to text is not set up on this server"}})
async def transcribe(request: Request, _user: dict = Depends(current_user)) -> dict:
    if not _groq_key():
        raise HTTPException(503, "Speech to text is not set up on this server (GROQ_API_KEY).")
    data = await request.body()
    if len(data) > MAX_AUDIO_BYTES:
        raise HTTPException(413, "That recording is too long.")
    if len(data) < 1500:
        return {"text": "", "language": "en"}
    try:
        return await asyncio.to_thread(_transcribe, data)
    except Exception as error:  # noqa: BLE001 - only the kind of failure is kept
        log.warning("transcribe failed error=%s", type(error).__name__)
        raise HTTPException(502, "Could not read that recording.") from None


class SpeakRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=600)
    lang: str = Field("en", max_length=4, description="ta or en")
    accent: str = Field("us", max_length=2, description="English accent: us (American) or uk (British)")


@router.post("/speak", summary="Text to speech",
        description="One sentence or a few as MP3 audio in a single clear voice, Tamil (ta) or English (en). Any signed-in user.",
        responses={"401": {"description": "Sign-in missing or invalid"}, "502": {"description": "The voice service failed"}, "503": {"description": "Text to speech is not installed on this server"}})
async def speak(body: SpeakRequest, _user: dict = Depends(current_user)) -> Response:
    try:
        import edge_tts
    except ImportError:
        raise HTTPException(503, "Text to speech is not installed on this server.") from None
    text = " ".join(body.text.split())
    lang = "ta" if body.lang == "ta" else "en"
    accent = "uk" if body.accent == "uk" else "us"
    key = (lang if lang == "ta" else f"en-{accent}", text)
    audio: Any = _cache.get(key)
    if audio is None:
        async def run(voice: str) -> bytes:
            data = b""
            async for chunk in edge_tts.Communicate(text, voice, rate="+4%").stream():
                if chunk["type"] == "audio":
                    data += chunk["data"]
            return data
        chunks = b""
        for voice in dict.fromkeys([VOICES["ta"], FALLBACK["ta"]] if lang == "ta" else ACCENTS[accent]):
            try:
                chunks = await asyncio.wait_for(run(voice), timeout=15)
            except Exception as error:  # noqa: BLE001
                log.warning("speak failed voice=%s error=%s", voice, type(error).__name__)
                continue
            if chunks:
                break
        if not chunks:
            raise HTTPException(502, "Could not make the voice just now.")
        audio = chunks
        _cache[key] = audio
        while len(_cache) > 60:
            _cache.popitem(last=False)
    return Response(content=audio, media_type="audio/mpeg", headers={"Cache-Control": "no-store"})
