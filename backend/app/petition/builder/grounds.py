"""Which kinds of ground a petition relies on, read from its own words (English and Tamil). A template keeps only the LABELS
(cruelty, desertion, false implication ...) and counts, never the client's words: the labels tell the drafting step which
grounds this template is approved for and what details each ground needs from the lawyer for a new case."""
import re

# ground label -> words that show the petition relies on it. Several kinds of petition share the list: divorce, criminal, civil.
GROUND_PATTERNS: dict[str, str] = {
    "cruelty": r"cruel|tortur|harass|abus(?:e|ed|ive)|mental\s+agony|ill-?treat|assault|domestic\s+violence|கொடுமை|துன்புறுத்த|சித்திரவதை|மனவேதனை|மன\s*உளைச்சல்",
    "desertion": r"desert|abandon|left\s+the\s+matrimonial\s+home|living\s+separately|விட்டு\s*(?:சென்ற|பிரிந்த)|கைவிட்ட|தனித்தனியே",
    "adultery": r"adulter|extra[- ]?marital|illicit\s+(?:relationship|relation|affair)|தகாத\s*உறவு|கள்ள\s*உறவு",
    "dowry_demand": r"dowry|stri\s?dhan|streedhan|வரதட்சணை|சீர்வரிசை",
    "irretrievable_breakdown": r"irretrievabl|broken\s+down|no\s+possibility\s+of\s+(?:reconciliation|living)|சேர்ந்து\s*வாழ்வதற்கு",
    "mutual_consent": r"mutual\s+consent|section\s*13\s*-?\s*b|பரஸ்பர\s*சம்மதம்",
    "false_implication": r"falsely\s+implicated|false\s+(?:case|complaint)|innocent|no\s+role\s+in|பொய்யாக|குற்றமற்ற",
    "no_antecedents": r"no\s+(?:previous|prior)\s+(?:criminal\s+)?(?:record|antecedents|case)|clean\s+antecedents|law[- ]abiding",
    "will_cooperate": r"co-?operate\s+with\s+(?:the\s+)?investigation|will\s+not\s+abscond|will\s+not\s+tamper|undertake\w*\s+to\s+appear",
    "period_in_custody": r"in\s+(?:judicial\s+)?custody\s+since|remanded|remand",
    "breach_of_agreement": r"breach\s+of|failed\s+to\s+(?:pay|perform|repay|return)|defaulted|default\s+in\s+(?:payment|repayment)",
    "non_payment_of_rent": r"arrears\s+of\s+rent|rent\s+(?:is\s+)?(?:not\s+paid|unpaid|in\s+arrears)|வாடகை\s*(?:பாக்கி|செலுத்த)",
    "bona_fide_need": r"bona\s*fide|own\s+use\s+and\s+occupation|சொந்த\s*பயன்பாடு",
    "illegal_possession": r"trespass|encroach|illegal\s+possession|unauthori[sz]ed\s+occupation|ஆக்கிரமி",
    "cheque_dishonour": r"cheque[^.]{0,80}(?:returned|dishonou?red)|dishonou?r\s+of\s+(?:the\s+)?cheque|காசோலை[^.]{0,40}திரும்ப",
    "arbitrary_action": r"arbitrar|violat\w*\s+(?:of\s+)?(?:article|natural\s+justice)|without\s+(?:any\s+)?(?:notice|hearing|authority\s+of\s+law)",
    "cause_of_action": r"cause\s+of\s+action|வழக்கு\s*மூலம்",
}

# What a lawyer must supply for each ground when using the template for a new case (generic prompts, not text from any petition).
GROUND_DETAILS: dict[str, str] = {
    "cruelty": "for each incident: the date, what was done, by whom, who saw it, any medical or police record",
    "desertion": "the date the respondent left, where the parties lived, attempts to bring them back, the period apart",
    "adultery": "the nature of the relationship and how it came to the petitioner's knowledge, with the evidence",
    "dowry_demand": "what was demanded or given, when, by whom, and any receipt, complaint or witness",
    "irretrievable_breakdown": "the date of separation and the efforts at reconciliation that failed",
    "mutual_consent": "the date of separation, the settlement terms agreed, and that consent continues",
    "false_implication": "why the petitioner says the case is false, the petitioner's role and the circumstances",
    "no_antecedents": "that there is no earlier criminal record, with any case numbers cleared",
    "will_cooperate": "the undertakings offered: to appear, not to abscond, not to tamper with evidence",
    "period_in_custody": "the date of arrest or remand and the time already spent in custody",
    "breach_of_agreement": "the agreement, its date and terms, what the other side failed to do and when",
    "non_payment_of_rent": "the rent, the period of default, the amount due and any notice sent",
    "bona_fide_need": "the petitioner's own need for the premises and why it is genuine",
    "illegal_possession": "the property, who entered or holds it, from when, and any notice given",
    "cheque_dishonour": "the cheque date, amount and bank, the return memo, the notice and the reply",
    "arbitrary_action": "the order or action challenged, its date, the authority and why it is arbitrary",
    "cause_of_action": "the date the cause of action arose and the place, to show jurisdiction and limitation",
}
MIN_MENTIONS = 1
_COMPILED = {label: re.compile(pattern, re.I) for label, pattern in GROUND_PATTERNS.items()}


def detect_grounds(text: str) -> list[dict]:
    """The grounds the text relies on, most mentioned first: [{'ground': 'cruelty', 'mentions': 4}, ...]. Labels and counts only."""
    found = [{"ground": label, "mentions": len(pattern.findall(text))} for label, pattern in _COMPILED.items()]
    return sorted((g for g in found if g["mentions"] >= MIN_MENTIONS), key=lambda g: (-g["mentions"], g["ground"]))


def drafting_hint(grounds: list[str]) -> str:
    """Instruction for the drafting step: the approved grounds and what each needs, as generic text."""
    if not grounds:
        return ""
    lines = "; ".join(f"{g.replace('_', ' ')}: {GROUND_DETAILS[g]}" for g in grounds if g in GROUND_DETAILS)
    return (" Group the paragraphs by ground. The grounds this template is approved for, and the details to give for each, "
            f"only from grounds_facts_input: {lines}.")
