"""Works out what kind of petition this is, in which state and court, and in which language, from its title and heading.
Rules only. Anything not recognised is returned as a guess with a low confidence for the lawyer to confirm."""
import re
from dataclasses import dataclass, field
from typing import Optional

from app.petition.builder.textutil import language_of
from app.petition.services.template_catalog import INDIAN_STATES
from app.petition.services.template_intake_classifier import _detect_type, detect_jurisdiction

OTHER_TYPES: list[tuple[str, str]] = [
    (r"anticipatory\s+bail|முன்\s*ஜாமீன்", "anticipatory_bail"),
    (r"\bbail\b|ஜாமீன்", "bail"),
    (r"quash|section\s*(?:482|528)\b", "quash_proceedings"),
    (r"maintenance|section\s*(?:125|144)\b|ஜீவனாம்சம்", "maintenance"),
    (r"restitution\s+of\s+conjugal|section\s*9\b.*hindu\s+marriage|இல்லற\s*உரிமை", "restitution_conjugal_rights"),
    (r"judicial\s+separation|section\s*10\b.*hindu\s+marriage", "judicial_separation"),
    (r"custody|guardian", "child_custody"),
    (r"\bwrit\b|article\s*226", "writ"),
    (r"eviction|rent\s+control|வாடகை", "rent_eviction"),
    (r"dishonou?r\s+of\s+cheque|section\s*138\b", "cheque_dishonour"),
    (r"probate|succession\s+certificate|letters\s+of\s+administration", "probate"),
    (r"recovery\s+of\s+(?:money|amount)|money\s+suit", "recovery_suit"),
]
COURTS = [(r"family\s+court|குடும்ப\s*நல", "Family Court"), (r"high\s+court|உயர்\s*நீதிமன்ற", "High Court"),
          (r"district\s+court|principal\s+district|மாவட்ட\s*(?:நீதிமன்ற|முதன்மை)", "District Court"),
          (r"sub[\s-]*court|சார்பு\s*நீதிமன்ற", "Sub Court"), (r"magistrate|குற்றவியல்\s*நீதித்துறை", "Magistrate Court"),
          (r"sessions\s+court|அமர்வு\s*நீதிமன்ற", "Sessions Court")]
STATE_CODES = {"Tamil Nadu": "tn", "Puducherry": "py", "Kerala": "kl", "Karnataka": "ka", "Andhra Pradesh": "ap", "Telangana": "ts",
               "Maharashtra": "mh", "Delhi": "dl", "Gujarat": "gj", "West Bengal": "wb"}


@dataclass
class Identity:
    petition_type: str
    petition_type_confidence: float
    state: Optional[str]
    court: str
    language: str
    notes: list[str] = field(default_factory=list)

    @property
    def jurisdiction(self) -> str:
        return f"{self.state or 'Tamil Nadu'}, India - {self.court}"

    @property
    def state_code(self) -> str:
        return STATE_CODES.get(self.state or "Tamil Nadu") or (self.state or "in").lower()[:2]


def _petition_type(title: str, notes: list[str]) -> tuple[str, float]:
    text = " ".join(title.lower().split())
    if re.search(r"\b13\s*\(\s*1\s*\)|\b13\s*-?\s*b\b", text) and ("marriage" in text or "திருமண" in text):
        text += " divorce"  # a Hindu Marriage Act section 13 petition is a divorce petition even if the word is absent
    divorce, ground, _rules, _problem = _detect_type(text)
    if divorce and divorce.startswith("divorce"):
        specific = divorce not in ("divorce", "divorce_contested")
        if specific:
            return divorce, 0.9
        notes.append("The divorce ground is not stated in the title; set the petition type to the ground used.")
        return divorce, 0.6
    for pattern, code in OTHER_TYPES:
        if re.search(pattern, text, re.I | re.S):
            return code, 0.75
    notes.append("The petition type was not recognised; choose or type one before saving.")
    return "other_petition", 0.2


def _court(heading: str) -> str:
    for pattern, name in COURTS:
        if re.search(pattern, heading, re.I):
            return name
    return "Sub Court"


def identify(title: str, heading: str, body: str, prayer: str = "") -> Identity:
    """title and heading are the petition's own title and court-heading lines; body is the rest, for language."""
    notes: list[str] = []
    petition_type, confidence = _petition_type(f"{title} {heading} {prayer}", notes)
    language = language_of(title + " " + heading + " " + body[:3000])
    state, _ = detect_jurisdiction((heading + " " + title).lower())
    if state is None:
        notes.append("The state is not written in the petition; Tamil Nadu is assumed. Confirm it.")
    if language == "mixed":
        notes.append("The petition mixes Tamil and English; the language was set by the larger part.")
        language = "tamil" if sum("஀" <= c <= "௿" for c in body[:3000]) > len(body[:3000]) / 6 else "english"
    if state is not None and state not in INDIAN_STATES:
        state = None
    return Identity(petition_type, confidence, state, _court(heading + " " + title), language, notes)
