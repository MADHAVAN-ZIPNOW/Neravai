"""Gives every fact a variable name and keeps one name per distinct value: the same person, date or address written
ten times in the petition becomes the same {{variable}} ten times."""
import re
from datetime import date
from typing import Optional

from app.petition.builder.detect import EN_MONTHS, TA_MONTHS, Found
from app.petition.builder.model import Flag, RemovedFact
from app.petition.builder.textutil import norm
from app.petition.builder.vocabulary import GENERIC, KNOWN, VariableSpec, generic_spec

PARTY_ROLES = ("petitioner", "respondent")
# Whose lawyer, and which variable each of that lawyer's facts becomes. Every advocate of one side shares the same
# variable (the spec says "several names separated by commas"), so a second or third advocate is never numbered.
LAWYER_VARIABLES = {
    "advocate": {"person_name": "advocate_name", "enrolment": "advocate_enrolment_number",
                 "address": "counsel_firm_address", "firm_name": "counsel_firm_name"},
    "respondent_advocate": {"person_name": "respondent_advocate_name", "enrolment": "respondent_advocate_enrolment_number",
                            "address": "respondent_advocate_address", "firm_name": "respondent_counsel_firm_name"},
}
DROPPED = {"phone", "email", "aadhaar", "pan"}  # never printed in a petition: removed, not templated
MARRIAGE = ("marriage", "married", "solemni", "wedding", "திருமண")
SEPARATION = ("separat", "left the", "deserted", "living apart", "பிரிந்து", "தனித்தனி", "விட்டு")
SIGNING = ("signed", "verified at", "date :", "date:", "dated", "தேதி", "கையொப்ப")
COURT_FEE = ("court fee", "court-fee", "நீதிமன்ற கட்டண")
MONTHS_EN = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
MONTHS_TA = TA_MONTHS.split("|")
NUMERIC_DATE = re.compile(r"(\d{1,2})\s*[./-]\s*(\d{1,2})\s*[./-]\s*((?:19|20)?\d{2})")
WORD_DATE = re.compile(r"(\d{1,2})(?:st|nd|rd|th)?\s*(?:day\s+of\s+|of\s+|ஆம்\s*தேதி\s*)?([A-Za-z஀-௿]+)\.?,?\s*((?:19|20)\d{2})")
WORD_DATE_FIRST = re.compile(r"([A-Za-z]+)\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+((?:19|20)\d{2})")


def parse_date(text: str) -> Optional[str]:
    """ISO form of a date written in the usual Indian ways (12.03.2019, 12th March 2019, 12 மார்ச் 2019), or None."""
    def build(day: str, month: int, year: str) -> Optional[str]:
        year_n = int(year) + (2000 if len(year) == 2 else 0)
        try:
            return date(year_n, month, int(day)).isoformat()
        except ValueError:
            return None

    numeric = NUMERIC_DATE.search(text)
    if numeric:
        return build(numeric.group(1), int(numeric.group(2)), numeric.group(3))
    word = WORD_DATE.search(text)
    if word:
        name = word.group(2).lower()
        month = MONTHS_EN.index(name[:3]) + 1 if name[:3] in MONTHS_EN else (MONTHS_TA.index(word.group(2)) + 1 if word.group(2) in MONTHS_TA else 0)
        return build(word.group(1), month, word.group(3)) if month else None
    first = WORD_DATE_FIRST.search(text)
    if first and first.group(1).lower()[:3] in MONTHS_EN:
        return build(first.group(2), MONTHS_EN.index(first.group(1).lower()[:3]) + 1, first.group(3))
    return None


def _has(context: str, words: tuple[str, ...]) -> bool:
    return any(w in context for w in words)


def _nearest(context: str, words: tuple[str, ...]) -> int:
    """Distance from the fact (marked by a NUL in the context) to the closest of the words; large if none."""
    before, _, after = context.partition("\x00")
    best = 10_000
    for w in words:
        if w in after:
            best = min(best, after.index(w))
        if w in before:
            best = min(best, len(before) - before.rindex(w))
    return best


class Registry:
    def __init__(self) -> None:
        self.specs: dict[str, VariableSpec] = {}
        self.facts: list[RemovedFact] = []
        self.flags: list[Flag] = []
        self.values: dict[str, list[str]] = {}  # variable -> every raw spelling seen, for the second pass
        self._bound: dict[tuple[str, str], str] = {}
        self._taken: dict[str, str] = {}  # fixed variable -> normalised value it stands for
        self._counters: dict[str, int] = {}
        self._people: dict[str, str] = {}  # normalised name -> variable, whichever role first found it

    def _generic(self, kind: str) -> str:
        self._counters[kind] = self._counters.get(kind, 0) + 1
        spec = generic_spec(kind, self._counters[kind])
        self.specs[spec.key] = spec
        return spec.key

    def _fixed(self, key: str, value_key: str) -> Optional[str]:
        """A fixed name is used for the first value only; a second, different value falls back to a numbered name."""
        if self._taken.setdefault(key, value_key) != value_key:
            return None
        self.specs.setdefault(key, KNOWN[key])
        return key

    def _choose(self, kind: str, value: str, role: str, seg_kind: str, context: str) -> tuple[str, str]:
        """Returns (variable name, the comparison form of the value). A fixed name may be refused: see _fixed."""
        if kind in ("person_name", "parentage") and role in PARTY_ROLES:
            suffix = "name" if kind == "person_name" else ("parentage_short" if "/" in value else "parentage_long")
            return f"{role}_{suffix}", norm(value)
        if kind == "person_name" and role == "advocate":
            return "advocate_name", norm(value)
        if kind == "address":
            if role in PARTY_ROLES:
                return f"{role}_address", norm(value)
            return ("counsel_firm_address" if role == "advocate" else ""), norm(value)
        if kind == "age" and role in PARTY_ROLES:
            return f"{role}_age", value
        if kind == "date":
            iso = parse_date(value) or norm(value)
            near = {"marriage_date": _nearest(context, MARRIAGE), "signing_date": _nearest(context, SIGNING),
                    "separation_date": _nearest(context, SEPARATION)}
            if seg_kind == "verification":
                near["signing_date"] = 0
            key, distance = min(near.items(), key=lambda kv: kv[1])
            return (key if distance < 10_000 else ""), iso
        if kind == "amount":
            digits = re.sub(r"\D", "", value.split(".")[0]) or value
            return ("court_fee_amount" if _has(context, COURT_FEE) else ""), digits
        if kind == "place":
            return {"court": "court_city", "signing": "signing_place", "marriage": "marriage_place", "locality": "petitioner_residence_locality"}.get(role, ""), norm(value)
        direct = {"case_number": "case_number", "case_year": "case_year", "fir_number": "fir_number",
                  "enrolment": "advocate_enrolment_number", "vehicle": "vehicle_number", "firm_name": "counsel_firm_name",
                  "police_station": "police_station"}
        return direct.get(kind, ""), norm(value)

    def name_for(self, found: Found, value: str, seg_kind: str, context: str) -> Optional[str]:
        """The variable for one fact, or None if the fact is removed without a variable."""
        kind = {"parentage": "parentage", "firm_name": "firm_name"}.get(found.kind, found.kind)
        if kind in DROPPED:
            return None
        lawyer_variable = LAWYER_VARIABLES.get(found.role, {}).get(kind)
        if lawyer_variable:  # a lawyer's name, enrolment number, firm or address: one variable per side, whatever the value
            self.specs.setdefault(lawyer_variable, KNOWN[lawyer_variable])
            return lawyer_variable
        if kind == "age" and not found.role:  # the same age on a repeated cover page is the party's age already named
            reused = next((self._bound[(f"{role}_age", value)] for role in PARTY_ROLES if (f"{role}_age", value) in self._bound), None)
            if reused:
                return reused
        key, value_key = self._choose(kind, value, found.role, seg_kind, context.lower())
        group = key or kind
        if kind == "person_name" and value_key in self._people:
            return self._people[value_key]
        if (group, value_key) in self._bound:
            return self._bound[(group, value_key)]
        if key and key in KNOWN and (self._fixed(key, value_key)):
            name = key
        else:
            name = self._generic(self._generic_kind(kind))
        self._bound[(group, value_key)] = name
        self._bound[(name, value_key)] = name
        if kind == "person_name":
            self._people[value_key] = name
        return name

    @staticmethod
    def _generic_kind(kind: str) -> str:
        if kind in GENERIC:
            return kind
        return {"parentage": "person_name", "firm_name": "person_name", "case_number": "number", "case_year": "number",
                "fir_number": "number", "enrolment": "number", "vehicle": "number", "case": "number",
                "police_station": "place"}.get(kind, "number")

    def record(self, found: Found, value: str, variable: Optional[str], page: int, section_id: str) -> None:
        dropped = variable is None
        self.facts.append(RemovedFact(value, found.kind, variable or "", page, found.confidence, section_id,
                                      needs_confirmation=found.confidence < 0.8 or (variable or "").split("_")[-1].isdigit(),
                                      dropped=dropped))
        if variable:
            self.values.setdefault(variable, [])
            if value not in self.values[variable]:
                self.values[variable].append(value)
