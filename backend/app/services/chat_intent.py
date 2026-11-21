"""Decides what one chat message wants, so the user never has to pick a mode:

- "draft": write or work on a petition (a request to draft, or case facts / answers while a petition is in progress);
- "ask":   a question answered from the case documents (the RAG answers).

Fixed rules decide the clear cases instantly. Only an unclear message goes to Claude (subscription login, no tools, one word back); if
Claude is not available the rules' leaning is used. Only the intent and the deciding source are logged: never the message.
"""
import logging
import re
from typing import Callable, Optional, Tuple

log = logging.getLogger("app.chat_intent")
Intent = str  # "draft" | "ask"

DRAFT_REQUEST = re.compile(
    r"\b(draft|prepare|create|make|write|generate|file|need|want)\b.{0,60}\b(petition|application|plaint|affidavit|bail|divorce|suit|appeal|"
    r"complaint|notice|vakalat|writ|o\.?p\.?|h\.?m\.?o\.?p\.?)\b|\b(petition|bail application|plaint)\b.{0,40}\b(for|in|before)\b|"
    r"\bhelp me (choose|draft|prepare)\b|"
    r"மனு\s*(வேண்டும்|தயார்|தயாரி|எழுது|உருவாக்)|மனு தாக்கல் செய்ய வேண்டும்|வரைவு|மனுவை (உருவாக்கு|தயார்)", re.I)
QUESTION = re.compile(
    r"^\s*(when|what|who|whom|which|where|why|how( much| many| long)?|is|are|was|were|did|does|do|has|have|can you (tell|show|find))\b|"
    r"\?\s*$|எப்போது|என்ன|யார்|எவ்வளவு|எங்கே|எந்த|ஏன்|எத்தனை|உள்ளதா|இருக்கிறதா|according to|in the (documents?|file|records?|petition|order)|"
    r"\bwhat does\b|\bdoes the\b.{0,40}\bsay\b", re.I)
ANSWERING = re.compile(r"\b(name is|aged|age is|resid\w*|address is|married on|born on|court fee is|counsel is|advocate is)\b|"
                       r"பெயர்|வயது|முகவரி|திருமணம்", re.I)
CLASSIFY_SYSTEM = ("You route messages in a legal assistant for advocates. Reply with exactly one word: DRAFT if the user wants to draft, "
                   "prepare or continue a petition (including giving case facts or details for it), or ASK if the user asks a question to be "
                   "answered from the case documents already uploaded.")


def by_rules(message: str, drafting: bool) -> Tuple[Optional[Intent], Intent]:
    """(decided intent or None when unclear, the rules' leaning)."""
    if DRAFT_REQUEST.search(message):
        return "draft", "draft"
    question = bool(QUESTION.search(message))
    if drafting and not question:
        return "draft", "draft"  # facts or answers while a petition is in progress
    if drafting and ANSWERING.search(message):
        return "draft", "draft"
    if question and not drafting:
        return "ask", "ask"
    if question and drafting:
        return None, "ask"  # e.g. "what is the respondent's address?": the case details or the documents?
    return None, "draft" if len(message.split()) > 25 else "ask"  # a long statement reads like case facts


def classify(message: str, drafting: bool, ask_model: Optional[Callable[[str], str]] = None) -> Tuple[Intent, str]:
    """(intent, source) where source is "rules", "model" or "default"."""
    decided, leaning = by_rules(message, drafting)
    if decided is not None:
        log.info("chat_intent intent=%s source=rules drafting=%s", decided, drafting)
        return decided, "rules"
    if ask_model is not None:
        try:
            word = ask_model(f"Petition in progress: {'yes' if drafting else 'no'}.\nMessage:\n{message}").strip().upper()
            if word.startswith(("DRAFT", "ASK")):
                intent = "draft" if word.startswith("DRAFT") else "ask"
                log.info("chat_intent intent=%s source=model drafting=%s", intent, drafting)
                return intent, "model"
        except Exception as error:  # noqa: BLE001 - routing never fails a message: fall back to the rules' leaning
            log.warning("chat_intent model_failed error=%s", type(error).__name__)
    log.info("chat_intent intent=%s source=default drafting=%s", leaning, drafting)
    return leaning, "default"


def claude_router() -> Optional[Callable[[str], str]]:
    """A one-word Claude call for unclear messages, when the petition features use Claude; None otherwise."""
    from app.petition.services.claude_petition_client import ClaudePetitionClient, petition_provider

    if petition_provider() != "claude":
        return None
    client = ClaudePetitionClient()
    if not client.status().get("model_ready"):
        return None
    return lambda prompt: client._chat([{"role": "system", "content": CLASSIFY_SYSTEM}, {"role": "user", "content": prompt}], json_mode=False)
