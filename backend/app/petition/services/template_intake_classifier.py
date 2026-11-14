"""Rule-based intake classifier: reads the lawyer's request and reports the petition type, jurisdiction, language,
legal ground and what is still missing. It follows the intake-classification prompt's schema and rules.

It never chooses a template or a template ID, it uses no AI model (nothing leaves this server), and it never
copies the request text into its output, because the request may contain client details. The case facts are not
used: only what the request itself states or directly implies is reported."""
import re
from typing import Optional

from app.petition.schemas.template_select_schema import ClassifyResult
from app.petition.services.template_catalog import INDIAN_STATES, TAMIL_STATE_STEMS, TAMIL_STATE_STEMS

CONFIDENCE_FLOOR = 0.80
SPECIFIC_BASE, BONUS, MAX_CONFIDENCE, LANGUAGE_MISMATCH_PENALTY = 0.90, 0.02, 0.98, 0.25
FAMILIES = {
    "divorce": r"\bdivorce\b|dissolution of (?:the )?marriage|விவாகரத்து",
    "maintenance": r"\bmaintenance\b|\balimony\b|ஜீவனாம்சம்",
    "bail": r"\bbail\b",
    "writ": r"\bwrit\b",
}
GROUNDS = {
    "cruelty": (r"\bcruelty\b|\b13\s*\(\s*1\s*\)\s*\(\s*ia\s*\)|கொடுமை", "divorce_contested_cruelty"),
    "desertion": (r"\bdesertion\b|\b13\s*\(\s*1\s*\)\s*\(\s*ib\s*\)", "divorce_contested_desertion"),
    "adultery": (r"\badultery\b", "divorce_contested_adultery"),
}
MUTUAL = r"\bmutual\b|\b13\s*\(?\s*b\s*\)?(?!\w)|பரஸ்பர"
CONTESTED = r"\bcontested\b"
QUESTIONS = {
    "contested_or_mutual_consent": "Is this a contested divorce or mutual-consent divorce?",
    "jurisdiction": "Which state and court jurisdiction should be used?",
    "language": "Should the petition be drafted in Tamil or English?",
    "legal_ground": "What is the legal ground for divorce?",
    "petition_type": "What type of petition do you need?",
}
MISSING_ORDER = ("petition_type", "jurisdiction", "language", "legal_ground", "contested_or_mutual_consent")
QUESTION_ORDER = ("petition_type", "contested_or_mutual_consent", "jurisdiction", "language", "legal_ground")


def _has(pattern: str, text: str) -> bool:
    return re.search(pattern, text) is not None


def detect_language(text: str) -> Optional[str]:
    """'Tamil Nadu' is a place, not a language, so it is removed first."""
    cleaned = re.sub(r"tamil\s*nadu|tamilnadu", " ", text)
    tamil, english = _has(r"\btamil\b|தமிழ்", cleaned), _has(r"\benglish\b|ஆங்கிலம்", cleaned)
    return "mixed" if tamil and english else "tamil" if tamil else "english" if english else None


def detect_jurisdiction(text: str) -> tuple[Optional[str], bool]:
    """Returns (state, ambiguous). More than one state named means the jurisdiction is not clear."""
    found = {s for s in INDIAN_STATES if _has(r"\b" + re.escape(s.lower()) + r"\b", text)}
    if _has(r"\btamilnadu\b", text):
        found.add("Tamil Nadu")
    found |= {state for stem, state in TAMIL_STATE_STEMS.items() if stem in text}
    return (next(iter(found)), False) if len(found) == 1 else (None, len(found) > 1)


def _detect_type(text: str) -> tuple[Optional[str], Optional[str], list[str], str]:
    """Returns (petition_type, legal_ground, matched_rules, problem). problem is '', 'many' or 'conflict'."""
    families = [name for name, pattern in FAMILIES.items() if _has(pattern, text)]
    if not families:
        return None, None, [], ""
    if len(families) > 1:
        return None, None, ["petition_type:several"], "many"
    family = families[0]
    if family != "divorce":
        return family, None, [f"petition_type:{family}"], ""
    mutual, contested = _has(MUTUAL, text), _has(CONTESTED, text)
    grounds = [g for g, (pattern, _) in GROUNDS.items() if _has(pattern, text)]
    rules = ["petition_type:divorce"]
    if mutual and grounds:
        return "divorce", None, rules + ["petition_type:mutual_and_ground_conflict"], "conflict"
    if mutual:
        return "divorce_mutual_consent", "mutual_consent", rules + ["ground:mutual_consent"], ""
    if len(grounds) == 1:
        return GROUNDS[grounds[0]][1], grounds[0], rules + [f"ground:{grounds[0]}"], ""
    if len(grounds) > 1:
        return "divorce_contested", None, rules + ["ground:several"], ""
    return ("divorce_contested" if contested else "divorce"), None, rules + (["contested:explicit"] if contested else []), ""


def _pick_category(categories: list[str], petition_type: str, language: Optional[str]):
    """Returns (category, how_many_fit, language_differs)."""
    fits = [c for c in categories if c == petition_type or c.startswith(petition_type + "_")]
    if language in ("tamil", "english"):
        same = [c for c in fits if c.endswith("_" + language) or f"_{language}_" in c]
        if same:
            fits = same
        elif any(re.search(r"_(tamil|english)(_|$)", c) for c in fits):
            return (fits[0] if len(fits) == 1 else None), len(fits), True
    return (fits[0] if len(fits) == 1 else None), len(fits), False


def classify(lawyer_request: str, categories: Optional[list[str]]) -> ClassifyResult:
    text = " ".join(lawyer_request.lower().split())
    petition_type, ground, rules, problem = _detect_type(text)
    language = detect_language(text)
    state, state_ambiguous = detect_jurisdiction(text)
    rules = rules + (["language:explicit"] if language else []) + (["jurisdiction:explicit"] if state else [])
    if state_ambiguous:
        rules.append("jurisdiction:ambiguous")
    is_divorce = petition_type is not None and petition_type.startswith("divorce")
    specific = petition_type is not None and not problem and petition_type not in ("divorce", "divorce_contested")
    missing = [k for k, absent in (("petition_type", petition_type is None), ("jurisdiction", state is None),
                                   ("language", language is None),
                                   ("legal_ground", is_divorce and ground is None),
                                   ("contested_or_mutual_consent", petition_type == "divorce" or problem == "conflict"))
               if absent]
    kind_stated = _has(CONTESTED, text) or _has(MUTUAL, text)
    confidence, status, selected, reason = _score(specific, petition_type, problem, state, language, ground, rules,
                                                  categories or [], kind_stated)
    return ClassifyResult(
        status=status, selected_category=selected if status == "template_match" else None,
        confidence=round(min(confidence, MAX_CONFIDENCE), 2), petition_type=petition_type, jurisdiction=state,
        language=language, legal_ground=ground, relief_sought=_relief(petition_type), matched_rules=rules,
        missing_information=[k for k in MISSING_ORDER if k in missing],
        clarification_questions=[QUESTIONS[k] for k in QUESTION_ORDER if k in missing], reason=reason)


def _relief(petition_type: Optional[str]) -> Optional[str]:
    return None if petition_type is None else petition_type.split("_")[0]


def _score(specific, petition_type, problem, state, language, ground, rules, categories, kind_stated):
    """Returns (confidence, status, category, reason); category is set only for a template_match."""
    if petition_type is None:
        why = "The request names more than one petition type." if problem == "many" else \
            "The request does not state a petition type."
        return (0.40 if problem == "many" else 0.10), "needs_clarification", None, why
    if problem == "conflict":
        return 0.40, "needs_clarification", None, "The request mixes mutual consent with a contested ground."
    if not specific:
        generic = 0.55 if petition_type == "divorce_contested" else 0.45
        return generic, "needs_clarification", None, "The divorce type or legal ground is not stated."
    bonus = BONUS * sum(1 for known in (state, language, ground, kind_stated) if known)
    confidence = SPECIFIC_BASE + bonus
    category, fits, differs = _pick_category(categories, petition_type, language)
    if fits == 0:
        return confidence, "no_matching_template", None, "No available template category fits the petition type."
    if differs:
        confidence -= LANGUAGE_MISMATCH_PENALTY
        rules.append("category:language_differs")
    if fits > 1 and category is None:
        return min(confidence, 0.79), "needs_clarification", None, "More than one template category fits."
    rules.append("category:matched")
    if confidence < CONFIDENCE_FLOOR:
        return confidence, "needs_clarification", None, "The only matching category is in a different language."
    return confidence, "template_match", category, "The petition type is stated and one template category fits."
