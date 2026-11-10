"""Instant, rule-based reading of simple messages, so the slow local model is not needed for them.

A message is 'simple' when every line is either 'label: value' with a known label (Tamil or English), or one short
line that asks for a petition (for example 'விவாகரத்து மனு தயார் செய்ய வேண்டும்'). Anything else, such as free text
with dates, goes to the model. Nothing here logs the text."""
import re
from dataclasses import dataclass, field
from typing import Any, Optional

from app.schemas.case_facts_schema import ExtractedFacts
from app.services.quick_form_fields import FormLines, read_date
from app.services.template_intake_classifier import classify

MAX_INTENT_CHARS = 70
PERSONAL_MARKERS = ("my ", "name", " i am", "i am ", "i'm", "என்", "நான்", "எனக்கு", "பெயர்")  # a sentence about a person is for the model
LABELS: dict[str, tuple[str, str]] = {
    "மனுதாரர் பெயர்": ("petitioner", "full_name"), "petitioner name": ("petitioner", "full_name"),
    "எதிர்மனுதாரர் பெயர்": ("respondent", "full_name"), "respondent name": ("respondent", "full_name"),
    "மனுதாரர் வயது": ("petitioner", "age"), "petitioner age": ("petitioner", "age"),
    "எதிர்மனுதாரர் வயது": ("respondent", "age"), "respondent age": ("respondent", "age"),
    "மனுதாரர் முகவரி": ("petitioner", "address"), "petitioner address": ("petitioner", "address"),
    "எதிர்மனுதாரர் முகவரி": ("respondent", "address"), "respondent address": ("respondent", "address"),
    "திருமண நாள்": ("marriage", "date"), "திருமண தேதி": ("marriage", "date"), "marriage date": ("marriage", "date"),
    "date of marriage": ("marriage", "date"),
    "திருமணம் நடந்த இடம்": ("marriage", "place"), "marriage place": ("marriage", "place"),
    "place of marriage": ("marriage", "place"),
    "பிரிந்து வாழத் தொடங்கிய நாள்": ("", "separation_date"), "separation date": ("", "separation_date"),
    "date of separation": ("", "separation_date"),
    "கொடுமை தொடர்பான நிகழ்வுகள்": ("", "grounds_facts_input"), "incidents of cruelty": ("", "grounds_facts_input"),
    "அதிகார வரம்பு": ("", "jurisdiction"), "jurisdiction": ("", "jurisdiction"),
    "மொழி": ("", "language"), "language": ("", "language"),
}
LANGUAGE_WORDS = {"தமிழ்": "tamil", "tamil": "tamil", "ஆங்கிலம்": "english", "english": "english", "mixed": "mixed"}


@dataclass
class QuickResult:
    facts: ExtractedFacts
    form: FormLines = field(default_factory=FormLines)


def _label(text: str) -> str:
    return " ".join(text.lower().split()).rstrip(".")


def _put(data: dict, part: str, key: str, value: str) -> bool:
    """Stores one labelled value; returns False when it cannot be read exactly (then the model is used)."""
    if key in ("date", "separation_date"):
        value = read_date(value)
    elif key == "age":
        value = int(value) if value.isdigit() and 0 < int(value) < 121 else None
    elif key == "language":
        value = LANGUAGE_WORDS.get(value.strip().lower())
    if value is None:
        return False
    if part:
        data.setdefault(part, {})[key] = value
    else:
        data[key] = value
    return True


def quick_parse(text: str) -> Optional[QuickResult]:
    """Everything the rules can read (facts, and the form details given as labelled lines), or None when the message
    needs the model. A form line that cannot be read is not sent to the model: it is reported back in 'problems'."""
    data: dict[str, Any] = {}
    form = FormLines()
    seen = False
    for line in (ln.strip() for ln in text.replace("：", ":").splitlines() if ln.strip()):
        label, colon, value = line.partition(":")
        key = _label(label)
        known = LABELS.get(key) if colon else None
        if known:
            if value.strip() and not _put(data, known[0], known[1], value.strip()):
                return None
            seen = True
        elif colon and form.add(key, value):
            seen = True
        elif (len(line) <= MAX_INTENT_CHARS and not re.search(r"\d", line) and classify(line, None).petition_type
              and not any(marker in line.lower() for marker in PERSONAL_MARKERS)):
            seen = True  # a short request such as 'I need a divorce petition'; a sentence about a person goes to the model
        else:
            return None
    return QuickResult(ExtractedFacts.model_validate(data), form) if seen else None


def quick_extract(text: str) -> Optional[ExtractedFacts]:
    """The facts part of quick_parse."""
    result = quick_parse(text)
    return result.facts if result else None
