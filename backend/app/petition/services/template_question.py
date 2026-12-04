"""When the chat cannot yet choose one template, it asks ONE numbered question that lists only the real options (the
templates that exist), and understands a number as the answer. Nothing is guessed. Pure rules: no model.

What is asked, in this order: which petition, which language, which state, which template (variant and version)."""
import re
from dataclasses import dataclass
import uuid
from typing import Any, Optional

from app.petition.db.case_models import Case
from app.petition.db.template_selection_repository import TemplateRecord
from app.petition.services.template_catalog import STATE_TA, state_of
from app.petition.services.template_selection_service import version_key

PENDING_KEY = "pending_question"
NUMBER_ANSWER = re.compile(r"^\s*\(?(\d{1,2})\)?\s*[.)]?\s*$")
LANGUAGES = {"tamil": ("Tamil", "தமிழ்"), "english": ("English", "ஆங்கிலம்")}
TYPE_LABELS = {  # petition type code -> (English, Tamil)
    "divorce_contested_cruelty": ("Contested divorce on the ground of cruelty", "கொடுமை காரணமான தகராறு விவாகரத்து மனு"),
    "divorce_contested_desertion": ("Contested divorce on the ground of desertion", "கைவிடப்பட்டதால் தகராறு விவாகரத்து மனு"),
    "divorce_mutual_consent": ("Divorce by mutual consent", "பரஸ்பர சம்மத விவாகரத்து மனு"),
}
ASK = {
    "petition_type": ("Which petition do you need? Reply with the number:", "எந்த மனு தேவை? எண்ணைப் பதிலளிக்கவும்:"),
    "language": ("In which language should the petition be? Reply with the number:",
                 "மனு எந்த மொழியில் இருக்க வேண்டும்? எண்ணைப் பதிலளிக்கவும்:"),
    "jurisdiction": ("For which state should the petition be? Reply with the number:",
                     "எந்த மாநிலத்திற்கான மனு? எண்ணைப் பதிலளிக்கவும்:"),
    "template": ("More than one template fits. Which one do you want? Reply with the number:",
                 "ஒன்றுக்கு மேற்பட்ட வார்ப்புருக்கள் பொருந்துகின்றன. எது வேண்டும்? எண்ணைப் பதிலளிக்கவும்:"),
}
OLDER = ("older versions can be chosen in the case panel", "பழைய பதிப்புகளை பக்கப் பலகத்தில் தேர்ந்தெடுக்கலாம்")


@dataclass
class Question:
    field: str  # petition_type, language, jurisdiction or template
    options: list[Any]  # the value to set (a template option is [template_id, version])
    labels: list[tuple[str, str]]  # (English, Tamil) text of each option
    change: bool = False  # the question is about switching to another template, after one was already chosen

    def to_data(self) -> dict:
        return {"field": self.field, "options": self.options, "change": self.change}

    def render(self, index: int) -> str:
        lines = [f"{n}. {label[index]}" for n, label in enumerate(self.labels, 1)]
        return (CHANGE_ASK if self.change else ASK[self.field])[index] + "\n" + "\n".join(lines)


def _type_label(code: str) -> tuple[str, str]:
    english = code.replace("_", " ").capitalize()
    return TYPE_LABELS.get(code, (english, english))


def _newest(records: list[TemplateRecord]) -> list[TemplateRecord]:
    best: dict[str, TemplateRecord] = {}
    for record in records:
        if record.template_name not in best or version_key(record.version) > version_key(best[record.template_name].version):
            best[record.template_name] = record
    return sorted(best.values(), key=lambda r: (r.petition_type, r.template_name))


def template_label(record: TemplateRecord, older: int = 0) -> tuple[str, str]:
    name = record.variant_label or record.template_name.replace("_", " ")
    detail = f" - {record.variant_description}" if record.variant_description else ""
    note = {0: f", {OLDER[0]}", 1: f", {OLDER[1]}"} if older else {0: "", 1: ""}
    language = LANGUAGES.get(record.language.lower(), (record.language, record.language))
    return (f"{name} (v{record.version}, {language[0]}){detail}{note[0]}", f"{name} (v{record.version}, {language[1]}){detail}{note[1]}")


def build_question(kind: str, missing: list[str], records: list[TemplateRecord], petition_type: Optional[str],
                   jurisdiction: Optional[str], language: Optional[str], templates: list[Any]) -> Optional[Question]:
    """The next question for an 'incomplete' or 'multiple' selection, from the templates that really exist."""
    if kind != "incomplete" or not records:
        return None
    if "petition_type" in missing:
        types = sorted({r.petition_type for r in records})
        return Question("petition_type", types, [_type_label(t) for t in types]) if types else None
    pool = [r for r in records if r.petition_type == petition_type]
    if "language" in missing:
        languages = sorted({r.language.lower() for r in pool})
        return Question("language", languages, [LANGUAGES.get(x, (x, x)) for x in languages]) if languages else None
    if "jurisdiction" in missing:
        pool = [r for r in pool if not language or r.language.lower() == language.lower()]
        states = sorted({state_of(r.jurisdiction) for r in pool})
        return Question("jurisdiction", states, [(s, STATE_TA.get(s, s)) for s in states]) if states else None
    return None


CHANGE_REQUEST = re.compile(
    r"\b(?:another|other|different|change|switch|next)\s+(?:version|template|format|variant|style|layout)\b|"
    r"\b(?:version|template|format|variant)\s+(?:change|switch)\b|"
    r"வேறு\s*(?:வடிவம்|பதிப்பு|வார்ப்புரு|வகை)|மற்றொரு\s*(?:வடிவம்|பதிப்பு|வார்ப்புரு|வகை)|(?:வார்ப்புருவை|வடிவத்தை|பதிப்பை)\s*மாற்று", re.I)
MAX_CHANGE_REQUEST_CHARS = 90  # a short request, not a long message that happens to contain the words
NONE_TO_CHOOSE = ("There is no other template for this petition yet. Upload one in Template Builder to add a version or variant.",
                  "இந்த மனுவிற்கு வேறு வார்ப்புரு இன்னும் இல்லை. Template Builder-ல் பதிவேற்றி புதிய பதிப்பு அல்லது வகையைச் சேர்க்கலாம்.")
CHANGE_ASK = ("Which template do you want for the same facts? Reply with the number (your details are kept):",
              "அதே விவரங்களுக்கு எந்த வார்ப்புரு வேண்டும்? எண்ணைப் பதிலளிக்கவும் (உங்கள் விவரங்கள் அப்படியே இருக்கும்):")


def wants_other_template(content: str) -> bool:
    """True for a short request such as 'another version', 'different format' or 'வேறு வடிவம்'."""
    return len(content or "") <= MAX_CHANGE_REQUEST_CHARS and bool(CHANGE_REQUEST.search(content or ""))


def other_templates_question(records: list[TemplateRecord], current_id: Optional[int], petition_type: Optional[str]) -> Optional[Question]:
    """The newest version of every variant of the same petition type, except the one in use. With many variants and
    versions the list stays short: one line per variant."""
    same_kind = [r for r in records if not petition_type or r.petition_type == petition_type]
    others = [r for r in _newest(same_kind) if r.template_id != current_id]
    if not others:
        return None
    return Question("template", [[str(r.template_id), r.version] for r in others], [template_label(r) for r in others], change=True)


def apply_answer(case: Case, content: str) -> bool:
    """If a question is waiting and the message is its number, sets the answer on the case. Returns True if used."""
    pending = (case.case_data or {}).get(PENDING_KEY)
    match = NUMBER_ANSWER.match(content or "")
    if not pending or not match:
        return False
    number = int(match.group(1))
    options = pending.get("options") or []
    if not 1 <= number <= len(options):
        return False
    chosen = options[number - 1]
    field = pending["field"]
    if field == "template":
        case.template_id, case.template_version, case.status = uuid.UUID(str(chosen[0])), str(chosen[1]), "collecting"
    elif field == "petition_type":
        case.petition_type = chosen
    elif field == "language":
        case.language = chosen
    elif field == "jurisdiction":
        case.jurisdiction = f"{chosen}, India - Sub Court"  # the selector normalises and matches by state
    data = dict(case.case_data or {})
    data.pop(PENDING_KEY, None)
    data.pop("template_option_ids", None)
    case.case_data = data
    return True
