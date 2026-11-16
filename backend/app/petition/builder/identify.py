"""Works out what kind of petition this is, in which state and court, and in which language, from its title and heading.
Rules only. Anything not recognised is returned as a guess with a low confidence for the lawyer to confirm."""
import re
from dataclasses import dataclass, field
from typing import Optional

from app.petition.builder.textutil import language_of
from app.petition.services.template_catalog import INDIAN_STATES
from app.petition.services.template_intake_classifier import _detect_type, detect_jurisdiction

OTHER_TYPES: list[tuple[str, str]] = [
    (r"habeas\s+corpus|ஆட்கொணர்வு", "habeas_corpus"),
    (r"contempt|நீதிமன்ற\s*அவமதிப்பு", "contempt"),
    (r"arbitration|நடுவர்\s*தீர்ப்பாய", "arbitration"),
    (r"\brevision\b|section\s*397\b|சீராய்வு", "revision"),
    (r"\bappeal\b|மேல்\s*முறையீடு", "appeal"),
    (r"execution\s+petition|execution\s+of\s+(?:the\s+)?decree|\bE\.?P\.?\s*No|நிறைவேற்று", "execution_petition"),
    (r"written\s+statement|எழுத்துப்?\s*பூர்வ\s*பதில்", "written_statement"),
    (r"interlocutory|interim\s+application|stay\s+application|இடைக்கால\s*மனு", "interim_application"),
    (r"anticipatory\s+bail|முன்\s*ஜாமீன்", "anticipatory_bail"),
    (r"\bbail\b|ஜாமீன்", "bail"),
    (r"quash|section\s*(?:482|528)\b", "quash_proceedings"),
    (r"maintenance|section\s*(?:125|144)\b|ஜீவனாம்சம்", "maintenance"),
    (r"restitution\s+of\s+conjugal|section\s*9\b.*hindu\s+marriage|இல்லற\s*உரிமை", "restitution_conjugal_rights"),
    (r"judicial\s+separation|section\s*10\b.*hindu\s+marriage", "judicial_separation"),
    (r"custody|guardian", "child_custody"),
    (r"\bwrit\b|article\s*226|ரிட்|226\s*ன்", "writ"),
    (r"eviction|rent\s+control|வாடகை|வெளியேற்ற|காலி\s*செய்", "rent_eviction"),
    (r"dishonou?r\s+of\s+(?:the\s+)?cheque|cheque[^.]{0,80}dishonou?r|section\s*138\b|negotiable\s+instruments|காசோலை|138\s*ன்", "cheque_dishonour"),
    (r"probate|succession\s+certificate|letters\s+of\s+administration|உயில்|வாரிசு\s*சான்று", "probate"),
    (r"recovery\s+of\s+(?:money|amount)|money\s+suit|பணம்\s*வசூல்|தொகை\s*வசூல்", "recovery_suit"),
    (r"injunction|தடை\s*உத்தரவு|நிரந்தர\s*தடை", "injunction"),
    (r"\bpartition\b|பாகப்?\s*பிரிவினை|பாகம்\s*பிரித்து", "partition"),
    (r"specific\s+performance|கிரைய\s*ஒப்பந்தம்", "specific_performance"),
    (r"declaration\s+of\s+title|declaratory|உரிமை\s*அறிவிப்பு", "declaration_of_title"),
    (r"consumer\s+(?:complaint|protection|dispute)", "consumer_complaint"),
    (r"industrial\s+dispute|labou?r\s+court", "labour_dispute"),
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


BODY_TYPE_MIN_HITS = 2  # the petition's text must name the kind at least this often when the title does not...
# ...except for kinds named by a specific legal phrase (section 138, Article 226 ...), which are rarely mentioned by accident
ONE_MENTION_IS_ENOUGH = {"cheque_dishonour", "writ", "anticipatory_bail", "quash_proceedings", "partition", "specific_performance",
                         "probate", "consumer_complaint", "labour_dispute", "declaration_of_title"}
BODY_TYPE_CHARS = 6000
DIVORCE_WORDS = re.compile(r"divorce|dissolution\s+of\s+(?:the\s+)?marriage|விவாகரத்து|திருமணத்தை\s*ரத்து|திருமணத்தினை\s*ரத்து")
MARRIAGE_ACT = re.compile(r"hindu\s+marriage\s+act|இந்து\s*திருமண")


def _type_from_body(body: str) -> Optional[str]:
    """When the title does not say what the petition is, the kind that its own text names most often (at least twice)."""
    text = " ".join(body[:BODY_TYPE_CHARS].lower().split())
    if MARRIAGE_ACT.search(text) and DIVORCE_WORDS.search(text):
        code = _detect_type(text)[0]
        if code and code.startswith("divorce"):
            return code
    best, hits = None, 0
    for pattern, code in OTHER_TYPES:
        count = len(re.findall(pattern, text, re.I | re.S))
        if count > hits:
            best, hits = code, count
    return best if best and (hits >= BODY_TYPE_MIN_HITS or best in ONE_MENTION_IS_ENOUGH) else None


def _petition_type(title: str, notes: list[str], body: str = "") -> tuple[str, float]:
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
    guess = _type_from_body(body)
    if guess:
        notes.append("The title does not say what kind of petition this is; the kind was read from its text. Confirm it.")
        return guess, 0.5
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
    petition_type, confidence = _petition_type(f"{title} {heading} {prayer}", notes, body)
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
