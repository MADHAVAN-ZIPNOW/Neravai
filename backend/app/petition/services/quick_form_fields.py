"""Labelled lines for the details that are otherwise filled in 'Edit case details', so they can be typed in the chat
too (for example 'நீதிமன்ற நகரம்: சென்னை'). Pure rules: no model, nothing logged."""
import re
from datetime import date
from typing import Any, Optional

from app.petition.services.case_facts import normalize_gender

# normalised label -> (kind, template field key)
FORM_LABELS: dict[str, tuple[str, str]] = {}


def _add(kind: str, key: str, *labels: str) -> None:
    for label in labels:
        FORM_LABELS[label] = (kind, key)


_add("text", "court_city", "நீதிமன்ற நகரம்", "court city")
_add("text", "case_number", "வழக்கு எண்", "case number")
_add("number", "case_year", "வழக்கு ஆண்டு", "case year")
_add("text", "petitioner_parentage_long", "மனுதாரர் உறவு", "petitioner relation")
_add("text", "respondent_parentage_long", "எதிர்மனுதாரர் உறவு", "respondent relation")
_add("text", "petitioner_parentage_short", "மனுதாரர் உறவு சுருக்கம்", "petitioner relation short")
_add("text", "respondent_parentage_short", "எதிர்மனுதாரர் உறவு சுருக்கம்", "respondent relation short")
_add("text", "advocate_name", "வழக்கறிஞர் பெயர்", "advocate name")
_add("text", "advocate_enrolment_number", "வழக்கறிஞர் பதிவு எண்", "advocate enrolment number")
_add("text", "counsel_firm_name", "வழக்கறிஞர் நிறுவனம்", "counsel firm name", "firm name")
_add("text", "counsel_firm_address", "வழக்கறிஞர் நிறுவன முகவரி", "counsel firm address", "firm address")
_add("yesno", "has_dowry_details", "சீர்வரிசை குறிப்பிட வேண்டுமா", "mention dowry")
_add("text", "dowry_details", "சீர்வரிசை விவரம்", "dowry details")
_add("yesno", "has_children", "குழந்தைகள் உள்ளனரா", "has children")
_add("child", "children", "குழந்தை", "child")
_add("yesno", "sensitive_allegations_approved", "கடுமையான குற்றச்சாட்டுகளுக்கு ஒப்புதல்", "serious allegations approved")
_add("text", "sensitive_allegations_input", "கடுமையான குற்றச்சாட்டுகள்", "serious allegations")
_add("wholeft", "who_left_matrimonial_home", "வீட்டை விட்டு சென்றவர்", "who left home")
_add("text", "cause_of_action_summary", "வழக்கு மூலம் சுருக்கம்", "jurisdiction summary")
_add("text", "petitioner_residence_locality", "மனுதாரர் வசிக்கும் இடம்", "petitioner locality")
_add("number", "court_fee_amount", "நீதிமன்ற கட்டணம்", "court fee")
_add("date", "signing_date", "கையொப்பமிடும் தேதி", "signing date")
_add("text", "signing_place", "கையொப்பமிடும் இடம்", "signing place")
_add("document", "documents", "ஆவணம்", "document")
_add("text", "grounds_section", "காரணங்கள் உரை", "grounds text")

YES = {"ஆம்", "yes", "true", "y"}
NO = {"இல்லை", "no", "false", "n"}
WHO_LEFT = {"எதிர்மனுதாரர்": "respondent_left", "respondent": "respondent_left", "மனுதாரர்": "petitioner_left",
            "petitioner": "petitioner_left", "இருவரும்": "both_left", "both": "both_left"}
DOCUMENT_TYPES = {"அசல்": "original", "original": "original", "நகல்": "photocopy", "copy": "photocopy",
                  "photocopy": "photocopy", "certified copy": "certified_copy"}
DAY_FIRST = re.compile(r"^(\d{1,2})[./-](\d{1,2})[./-](\d{4})$")
ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")


def read_date(value: str) -> Optional[str]:
    """dd.mm.yyyy, dd/mm/yyyy or yyyy-mm-dd as an ISO date; None when it is not a real date."""
    match = DAY_FIRST.match(value)
    if match:
        day, month, year = match.group(1), match.group(2), match.group(3)
    else:
        match = ISO.match(value)
        if not match:
            return None
        year, month, day = match.group(1), match.group(2), match.group(3)
    try:
        return date(int(year), int(month), int(day)).isoformat()
    except ValueError:
        return None


class FormLines:
    """Collects what the labelled lines say. 'problems' holds the labels of lines that could not be read."""

    def __init__(self) -> None:
        self.fields: dict[str, Any] = {}
        self.problems: list[str] = []

    def add(self, label: str, value: str) -> bool:
        """Returns False when the label is not one of these (the caller then looks elsewhere)."""
        known = FORM_LABELS.get(label)
        if known is None:
            return False
        kind, key = known
        if not value.strip():
            return True  # a line left blank means "not given": ignored, not an error
        parsed = self._parse(kind, value.strip())
        if parsed is None:
            self.problems.append(label)
        elif kind == "child":
            self.fields.setdefault("children", []).append(parsed)
            self.fields["has_children"] = True
        elif kind == "document":
            rows = self.fields.setdefault("documents", [])
            rows.append({**parsed, "serial_number": len(rows) + 1})
        else:
            self.fields[key] = parsed
        return True

    @staticmethod
    def _parse(kind: str, value: str) -> Any:
        if not value:
            return None
        lowered = value.lower()
        if kind == "yesno":
            return True if lowered in YES else False if lowered in NO else None
        if kind == "wholeft":
            return WHO_LEFT.get(lowered)
        if kind == "date":
            return read_date(value)
        if kind == "number":
            return int(value) if value.isdigit() else None
        if kind == "child":
            parts = [p.strip() for p in value.split(",")]
            born, gender = (read_date(parts[1]) if len(parts) == 3 else None), normalize_gender(parts[-1])
            return {"name": parts[0], "date_of_birth": born, "gender": gender} if len(parts) == 3 and parts[0] and born and gender else None
        if kind == "document":
            parts = [p.strip() for p in value.split(",")]
            kind_of = DOCUMENT_TYPES.get(parts[-1].lower())
            when = read_date(parts[1]) if len(parts) == 3 and parts[1] else None
            if not parts[0] or kind_of is None or len(parts) not in (2, 3) or (len(parts) == 3 and parts[1] and when is None):
                return None
            return {"document_name": parts[0], "document_date": when, "document_type": kind_of}
        return value
