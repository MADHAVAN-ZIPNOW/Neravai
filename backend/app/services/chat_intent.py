"""Decides what one chat message wants, so the user never has to pick a mode:

- "draft": write or work on a petition (a request to draft, or case facts / answers while a petition is in progress);
- "ask":   a question about the user's own cases, answered from the case documents (RAG, with checked quotes);
- "chat":  everything else a person says to an assistant: greetings, thanks, small talk, general or legal-knowledge questions.

Claude decides every message (subscription login, no tools, one word back). The fixed rules below are only the fallback when Claude
is not available. Only the intent and the deciding source are logged: never the message.
"""
import logging
import re
from typing import Callable, Dict, List, Optional, Tuple

log = logging.getLogger("app.chat_intent")
Intent = str  # "draft" | "ask" | "chat"

DRAFT_REQUEST = re.compile(
    r"\b(draft|prepare|create|make|write|generate|file|need|want)\b.{0,60}\b(petition|application|plaint|affidavit|bail|divorce|suit|appeal|"
    r"complaint|notice|vakalat|writ|o\.?p\.?|h\.?m\.?o\.?p\.?)\b|\b(petition|bail application|plaint)\b.{0,40}\b(for|in|before)\b|"
    r"\bhelp me (choose|draft|prepare)\b|"
    r"மனு\s*(வேண்டும்|தயார்|தயாரி|எழுது|உருவாக்)|மனு தாக்கல் செய்ய வேண்டும்|வரைவு|மனுவை (உருவாக்கு|தயார்)", re.I)
SMALL_TALK = re.compile(
    r"^\s*(h+i+|hello+|hey+|hai|good (morning|afternoon|evening|night)|thanks?|thank you|thx|ok(ay)?|cool|great|nice|bye|see you|"
    r"how are you|who are you|what can you do|வணக்கம்|நன்றி|சரி|ஓகே|எப்படி இருக்கீங்க|நீங்கள் யார்)(?=\W|$)[\s!.?,]*\S{0,20}[\s!.?]*$", re.I)
GENERAL_KNOWLEDGE = re.compile(
    r"\b(what is|what are|what's|explain|meaning of|define|difference between|how (do|can|to) (i |we )?(file|apply|get)|procedure (for|to)|"
    r"limitation period|under (the )?(indian|hindu|special|code)|ipc|crpc|cpc|bns|bnss|constitution|article \d+|section \d+ of)\b|"
    r"என்றால் என்ன|விளக்கு|வித்தியாசம்|நடைமுறை", re.I)
CASE_SPECIFIC = re.compile(
    r"\b(the|our|my|this|that) (petitioner|respondent|client|case|matter|notice|order|petition|agreement|deed|ledger|schedule|hearing|"
    r"affidavit|tenant|landlord|husband|wife|complaint|fir)\b|\b(according to|in the (documents?|files?|records?))\b|survey (no|number)|"
    r"door no|w\.?p\.? ?no|\b\d{1,2}[./-]\d{1,2}[./-]\d{2,4}\b|மனுதாரர்|எதிர்மனுதாரர்|அறிவிப்பு|சர்வே|வழக்கில்", re.I)
QUESTION = re.compile(
    r"^\s*(when|what|who|whom|which|where|why|how( much| many| long)?|is|are|was|were|did|does|do|has|have|can you (tell|show|find))\b|"
    r"\?\s*$|எப்போது|என்ன|யார்|எவ்வளவு|எங்கே|எந்த|ஏன்|எத்தனை|உள்ளதா|இருக்கிறதா", re.I)
ANSWERING = re.compile(r"\b(name is|aged|age is|resid\w*|address is|married on|born on|court fee is|counsel is|advocate is)\b|"
                       r"பெயர்|வயது|முகவரி|திருமணம்", re.I)
CLASSIFY_SYSTEM = ("You route messages in a legal assistant for advocates. Reply with exactly one word. DRAFT: the user wants to draft, "
                   "prepare or continue a petition (including giving case facts or details for it). ASK: the user asks about the facts of, or wants a view on, "
                   "their own case or client files, to be answered from the uploaded case documents. CHAT: anything else, such as "
                   "greetings, thanks, small talk, opinions, or general and legal-knowledge questions not about their own files. "
                   "When a recent conversation is shown, a short follow-up that leans on a previous answer about their own files "
                   "(for example \"and the second accused?\") is ASK. Requests to create or change a web page, tool, calculator, code, "
                   "presentation, diagram, chart, document, report or email, and requests to research or compare papers, are CHAT "
                   "(including a short change request after something was generated, such as \"make it blue\").")
CONTEXT_LINE_CHARS = 300
ARTIFACT_TYPE = re.compile(r"```artifact\s+(\w+)")  # a turn that holds a generated artifact is shown to the router by its type, not by its code
MAKE_SOMETHING = re.compile(
    r"\b(create|make|build|generate|design|write|prepare|draft|draw|plot|sketch|compose)\b.{0,60}\b(web ?page|website|landing page|dashboard|calculator|converter|tool|app|prototype|"
    r"code|script|snippet|function|presentation|ppt|slides?|deck|diagram|flow ?chart|chart|graph|architecture|report|summary|email|e-mail|mail|letter|"
    r"document)\b|\b(research|compare|summari[sz]e)\b.{0,40}\b(papers?|publications?|studies)\b", re.I)


def with_context(prompt: str, context: Optional[List[Dict[str, str]]]) -> str:
    """The router prompt, led by the last turns of the conversation when there are any (each cut short; used only to read a follow-up)."""
    if not context:
        return prompt
    lines = []
    for turn in context[-4:]:
        content = str(turn.get("content", ""))
        made = ARTIFACT_TYPE.search(content)
        lines.append(f"{'User' if turn.get('role') == 'user' else 'Assistant'}: " + (f"[generated a {made.group(1)}]" if made else content[:CONTEXT_LINE_CHARS]))
    return "Recent conversation:\n" + "\n".join(lines) + "\n\n" + prompt


def by_rules(message: str, drafting: bool) -> Tuple[Optional[Intent], Intent]:
    """(decided intent or None when unclear, the rules' leaning)."""
    if SMALL_TALK.search(message):
        return "chat", "chat"
    if MAKE_SOMETHING.search(message) and not re.search(r"\bpetition\b|மனு", message, re.I):  # Claude makes these itself; only the fixed fallback needs this rule
        return "chat", "chat"
    if DRAFT_REQUEST.search(message):
        return "draft", "draft"
    question = bool(QUESTION.search(message))
    specific = bool(CASE_SPECIFIC.search(message))
    general = bool(GENERAL_KNOWLEDGE.search(message))
    if drafting and (ANSWERING.search(message) or not question):
        return "draft", "draft"  # facts or answers while a petition is in progress
    if question and specific:
        return "ask", "ask"
    if general and not specific:
        return "chat", "chat"
    if question:
        return None, "ask"  # e.g. "who signed it?": about the files, or general?
    return None, "draft" if len(message.split()) > 25 else "chat"  # a long statement reads like case facts


def classify(message: str, drafting: bool, ask_model: Optional[Callable[[str], str]] = None,
             context: Optional[List[Dict[str, str]]] = None, fast: bool = False) -> Tuple[Intent, str]:
    """(intent, source) where source is "model", "rules" or "default". Claude decides every message when it is available; the
    fixed rules are only the fallback when it is not (or gives no usable word). `context` (the last turns of the conversation) is shown to Claude
    only, so a short follow-up is read in context; the fixed rules never use it.
    fast (voice): a message the rules decide clearly skips the Claude call, which saves a full round trip before the answer starts.
    (The voice route passes no ask_model at all, so an unclear message takes the rules' leaning.)"""
    if fast:
        quick, _ = by_rules(message, drafting)
        if quick is not None:
            log.info("chat_intent intent=%s source=rules drafting=%s fast=1", quick, drafting)
            return quick, "rules"
    if ask_model is not None:
        try:
            word = ask_model(with_context(f"Petition in progress: {'yes' if drafting else 'no'}.\nMessage:\n{message}", context)).strip().upper()
            for intent in ("DRAFT", "ASK", "CHAT"):
                if word.startswith(intent):
                    log.info("chat_intent intent=%s source=model drafting=%s", intent.lower(), drafting)
                    return intent.lower(), "model"
        except Exception as error:  # noqa: BLE001 - routing never fails a message: fall back to the rules' leaning
            log.warning("chat_intent model_failed error=%s", type(error).__name__)
    decided, leaning = by_rules(message, drafting)
    if decided is not None:
        log.info("chat_intent intent=%s source=rules drafting=%s", decided, drafting)
        return decided, "rules"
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
