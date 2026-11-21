"""Query understanding: what kind of question this is and what it names. Deterministic rules for English, Tamil and mixed questions.

Flags are information for later stages, never a reason to widen access or to skip a check. An uncertain question is "unclear" and is
never treated as confident. The original question is not changed here or anywhere else.
"""
import re
from typing import List, Tuple

from app.rag.query.entities import extract_entities
from app.rag.query.language import detect_query_language
from app.rag.query.models import QueryAnalysis, QuestionType
from app.rag.observability.tracing import span
from app.rag.query.terms import content_terms

TYPE_RULES: List[Tuple[QuestionType, str]] = [  # first match wins
    ("document_lookup", r"^\s*(show|list|find|fetch|get|give)\b|\b(which|what|all)\s+(documents|petitions|affidavits|orders|files|notices)\b"
                        r"|காட்டு|பட்டியல்"),
    ("comparative", r"\b(compare|comparison|contrast|difference between|differ|versus)\b|\bvs\.?\s|ஒப்பிடு|ஒப்பீடு|வேறுபாடு"),
    ("timeline", r"\b(when|what date|which date|on what day|how long|timeline|chronolog\w*|sequence of events)\b|எப்போது|தேதி|எந்த நாள்"),
    ("procedural", r"\b(how (do|does|can|to|should)|procedure|process|steps)\b|எப்படி|நடைமுறை"),
    ("definitional", r"\b(define|definition|meaning of|what is meant by|what does .{1,40} mean)\b|என்றால் என்ன|பொருள் என்ன"),
    ("entity_lookup", r"\b(who|whose|whom|which (court|judge|person|party|advocate|lawyer))\b|\bname of\b|யார்|யாருடைய"),
    ("factual", r"\b(what|why|did|does|do|was|were|is|are|has|have|how much|how many|whether)\b|என்ன|ஏன்|எவ்வளவு|உள்ளதா|ஆ\?"),
]
ADVICE = re.compile(r"\bshould (i|we|he|she|they|my|our|the (petitioner|respondent|client|plaintiff|defendant))\b|\bwhat should\b|"
                    r"\bshould\b.{0,40}\b(appeal|file|settle|withdraw|sue|accept|sign|pay|approach|contest|proceed|go to court)\b|"
                    r"\b(advise|advice|recommend\w*|suggest\w*)\b|\b(can|will|would) (i|we|my client|the petitioner|the respondent) win\b|"
                    r"\bchances? of (winning|success)\b|\bis it (better|wise|advisable)\b|\bwhat are (my|our) options\b|"
                    r"ஆலோசனை|என்ன செய்ய வேண்டும்|வெற்றி பெற முடியுமா|பரிந்துரை|"
                    r"வேண்டுமா|செய்யலாமா|போகலாமா|நல்லதா|வெல்ல முடியுமா|வாய்ப்பு (உள்ளதா|இருக்கிறதா)", re.I)  # Tamil: should?, may we?, is it better?, can we win?
REPORTED_ADVICE = re.compile(r"\b(did|has|have|was|were)\b.{0,40}\b(advise|advice|recommend|suggest)\w*|"
                             r"\b(advice|recommendations?|suggestions?)\b.{0,30}\b(did|was|were|has|had)\b.{0,40}\b(give|gave|given|make|made|offer\w*)\b|"
                             r"\b(advice|recommendation)s? (given|made|of|by|from)\b", re.I)  # asking what a document says is not asking for advice
GENERAL_LAW = re.compile(r"\b(under indian law|in india|what is the law|the law (on|of|about)|limitation period|legal provision|"
                         r"what does (the )?(law|ipc|crpc|cpc|act) say|punishment for)\b|சட்டப்படி|சட்டம் என்ன", re.I)
ANCHOR = re.compile(r"\b(this|the|my|our|his|her|their) (petition|case|document|order|notice|affidavit|judgment|file|suit|deed|matter)\b|"
                    r"\b(petitioner|respondent|plaintiff|defendant|accused|appellant)\b|மனுதாரர்|எதிர்மனுதாரர்|இந்த மனு|இந்த வழக்கு", re.I)
VAGUE = re.compile(r"^\s*(and|what about|how about|tell me more|more|why|and then|what else)\b[\s\w]{0,12}\??\s*$|^\s*(it|this|that)\??\s*$", re.I)
COMPOUND_LIST = re.compile(r"^\s*(?:compare|contrast)\s+(.+?)\s+(?:on|about|regarding|in respect of|with respect to|over)\s+(.+?)\s*\??\s*$", re.I)


def question_type(text: str) -> QuestionType:
    for kind, pattern in TYPE_RULES:
        if re.search(pattern, text, re.I):
            return kind
    return "factual" if len(content_terms(text)) >= 3 else "unclear"


def requests_legal_advice(text: str) -> bool:
    return bool(ADVICE.search(text)) and not REPORTED_ADVICE.search(text)


def compound_parts(text: str) -> List[str]:
    """The separate questions a compound question asks, or [] when it is one question. Never invents words: every part is built from the
    question's own words ("compare A, B and C on X" gives "A about X", "B about X", "C about X"; "Q1? Q2?" gives Q1, Q2)."""
    match = COMPOUND_LIST.match(text)
    if match:
        items = [i.strip(" ,") for i in re.split(r",|\band\b", match.group(1)) if i.strip(" ,")]
        if len(items) >= 2:
            return [f"{item} about {match.group(2).strip()}" for item in items]
    questions = [q.strip() + "?" for q in text.split("?") if len(content_terms(q)) >= 2]
    return questions if len(questions) >= 2 else []


def understand(question: str) -> QueryAnalysis:
    with span("rag.understand.language") as traced:
        language = detect_query_language(question)
        traced.set(rag__language=language)
    with span("rag.understand.entities") as traced:
        entities = tuple(extract_entities(question))
        traced.set(rag__count__entities=len(entities))  # how many, never which
    terms = content_terms(question)
    kind = question_type(question)
    ambiguous = len(terms) < 2 or bool(VAGUE.match(question)) or kind == "unclear"
    general = bool(GENERAL_LAW.search(question)) and not ANCHOR.search(question) and not any(e.kind in ("case_number", "party") for e in entities)
    return QueryAnalysis(language=language, question_type=kind, entities=entities, answerable_from_documents=not general,
                         requests_legal_advice=requests_legal_advice(question), ambiguous=ambiguous,
                         needs_decomposition=len(compound_parts(question)) >= 2)
