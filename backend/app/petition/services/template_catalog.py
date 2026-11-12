"""Normalises template-selection input. Pure functions: no database, no network."""
import re
from typing import Optional

LANGUAGES = {"tamil": "Tamil", "english": "English"}
INDIAN_STATES = (
    "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chhattisgarh", "Goa", "Gujarat", "Haryana",
    "Himachal Pradesh", "Jharkhand", "Karnataka", "Kerala", "Madhya Pradesh", "Maharashtra", "Manipur", "Meghalaya",
    "Mizoram", "Nagaland", "Odisha", "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana", "Tripura",
    "Uttar Pradesh", "Uttarakhand", "West Bengal", "Andaman and Nicobar Islands", "Chandigarh",
    "Dadra and Nagar Haveli and Daman and Diu", "Delhi", "Jammu and Kashmir", "Ladakh", "Lakshadweep", "Puducherry")
STATE_BY_KEY = {s.lower(): s for s in INDIAN_STATES} | {"tamilnadu": "Tamil Nadu"}
# State names written in Tamil. Stems, so inflected forms (தமிழ்நாட்டில், கேரளாவில்) are found too.
TAMIL_STATE_STEMS = {"தமிழ்நாடு": "Tamil Nadu", "தமிழ்நாட்": "Tamil Nadu", "தமிழகம்": "Tamil Nadu", "தமிழகத்": "Tamil Nadu", "புதுச்சேரி": "Puducherry",
                     "புதுவை": "Puducherry", "கேரள": "Kerala", "கர்நாடக": "Karnataka", "ஆந்திர": "Andhra Pradesh",
                     "தெலுங்கானா": "Telangana", "மகாராஷ்டிர": "Maharashtra", "டெல்லி": "Delhi", "குஜராத்": "Gujarat",
                     "மேற்கு வங்க": "West Bengal"}
STATE_TA = {"Tamil Nadu": "தமிழ்நாடு", "Puducherry": "புதுச்சேரி", "Kerala": "கேரளா", "Karnataka": "கர்நாடகா",
            "Andhra Pradesh": "ஆந்திரா", "Telangana": "தெலுங்கானா", "Maharashtra": "மகாராஷ்டிரா", "Delhi": "டெல்லி"}
DEFAULT_COURT = "Sub Court"
# Stored petition_type is a short code. A descriptive title in an uploaded template maps to its code here.
PETITION_TYPE_ALIASES = {
    "divorce petition on ground of cruelty - hindu marriage act s.13(1)(ia)": "divorce_contested_cruelty",
}
PETITION_TYPE_PATTERN = re.compile(r"^[a-z][a-z0-9_]{2,79}$")
FULL_JURISDICTION = re.compile(r"^(?P<state>[^,]{2,60}),\s*India\s*-\s*(?P<court>[^,]{2,60})$", re.IGNORECASE)


class InvalidLanguage(ValueError):
    pass


class InvalidJurisdiction(ValueError):
    pass


class InvalidPetitionType(ValueError):
    pass


def _clean(value: Optional[str]) -> str:
    return " ".join((value or "").split())


def normalize_language(value: Optional[str]) -> str:
    language = LANGUAGES.get(_clean(value).lower())
    if language is None:
        raise InvalidLanguage("language must be 'tamil' or 'english'")
    return language


def tamil_state_in(text: str) -> Optional[str]:
    """The state named in Tamil letters in the text, or None."""
    return next((state for stem, state in TAMIL_STATE_STEMS.items() if stem in text), None)


def normalize_jurisdiction(value: Optional[str]) -> str:
    """'Tamil Nadu' -> 'Tamil Nadu, India - Sub Court'; 'Tamil Nadu, India - District Court' stays as given."""
    text = _clean(value)
    state = STATE_BY_KEY.get(text.lower()) or tamil_state_in(text)
    if state:
        return f"{state}, India - {DEFAULT_COURT}"
    match = FULL_JURISDICTION.match(text)
    state = STATE_BY_KEY.get(match.group("state").strip().lower()) if match else None
    if match and state:
        return f"{state}, India - {_clean(match.group('court'))}"
    raise InvalidJurisdiction("jurisdiction must be an Indian state, or 'State, India - Court'")


def state_of(jurisdiction: str) -> str:
    """The state is the text before the first comma of a stored or normalised jurisdiction."""
    return jurisdiction.split(",")[0].strip()


def normalize_petition_type(value: Optional[str]) -> str:
    text = _clean(value).lower()
    code = PETITION_TYPE_ALIASES.get(text) or text.replace(" ", "_")
    if not PETITION_TYPE_PATTERN.match(code):
        raise InvalidPetitionType("petition_type must be a code such as 'divorce_contested_cruelty'")
    return code
