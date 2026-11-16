"""The fixed list of variable names the builder uses. Names match the divorce template (v1.2) wherever the meaning is the
same, so the assistant's chat already knows them. A fact with no fixed name gets a numbered generic name for the lawyer
to rename. Pure data, no logic beyond lookups."""
from dataclasses import dataclass


@dataclass(frozen=True)
class VariableSpec:
    key: str
    label: str
    field_type: str  # one of the template FieldType values
    sensitive: bool
    rule: str
    example: str


def _spec(key: str, label: str, field_type: str, sensitive: bool, rule: str, example: str) -> tuple[str, VariableSpec]:
    return key, VariableSpec(key, label, field_type, sensitive, rule, example)


KNOWN: dict[str, VariableSpec] = dict([
    _spec("court_city", "Court city", "text", False, "non-empty", "Example City"),
    _spec("case_number", "Case number", "text", False, "optional; digits only; if blank render '________'", "1234"),
    _spec("case_year", "Case year", "number", False, "optional; 4 digits when given; if blank render '________'", "2024"),
    _spec("petitioner_name", "Petitioner name", "text", True, "non-empty", "Example Petitioner"),
    _spec("respondent_name", "Respondent name", "text", True, "non-empty", "Example Respondent"),
    _spec("petitioner_address", "Petitioner address", "address", True, "non-empty", "1 Example Street, Example City"),
    _spec("respondent_address", "Respondent address", "address", True, "non-empty", "2 Example Street, Example City"),
    _spec("petitioner_age", "Petitioner age", "number", False, "integer 18-100", "35"),
    _spec("respondent_age", "Respondent age", "number", False, "integer 18-100", "38"),
    _spec("petitioner_parentage_long", "Petitioner relation (long form)", "text", True, "non-empty", "Example relation"),
    _spec("respondent_parentage_long", "Respondent relation (long form)", "text", True, "non-empty", "Example relation"),
    _spec("petitioner_parentage_short", "Petitioner relation (short form)", "text", True, "non-empty", "Example relation"),
    _spec("respondent_parentage_short", "Respondent relation (short form)", "text", True, "non-empty", "Example relation"),
    _spec("advocate_name", "Advocate name", "text", False, "non-empty; several names separated by commas", "Example Advocate"),
    _spec("advocate_enrolment_number", "Advocate enrolment number", "text", True,
          "non-empty; format as on the Bar Council record", "Ms/0000/2000"),
    _spec("counsel_firm_name", "Counsel firm name", "text", False, "non-empty", "Example Associates"),
    _spec("counsel_firm_address", "Counsel firm address", "address", False, "non-empty; no phone numbers",
          "3 Example Road, Example City"),
    _spec("respondent_advocate_name", "Respondent's advocate name", "text", False,
          "non-empty; several names separated by commas", "Example Respondent Advocate"),
    _spec("respondent_advocate_enrolment_number", "Respondent's advocate enrolment number", "text", True,
          "non-empty; format as on the Bar Council record", "Ms/0001/2001"),
    _spec("respondent_counsel_firm_name", "Respondent's counsel firm name", "text", False, "non-empty", "Example Respondent Associates"),
    _spec("respondent_advocate_address", "Respondent's advocate address", "address", False, "non-empty; no phone numbers",
          "5 Example Road, Example City"),
    _spec("marriage_date", "Date of marriage", "date", False, "ISO date YYYY-MM-DD; a valid calendar date in the past",
          "2015-01-15"),
    _spec("marriage_place", "Place of marriage", "text", False, "non-empty", "Example Place"),
    _spec("separation_date", "Date of separation", "date", False, "ISO date YYYY-MM-DD; after marriage_date",
          "2020-06-01"),
    _spec("petitioner_residence_locality", "Petitioner's residence locality", "text", True, "non-empty", "Example Locality"),
    _spec("signing_date", "Signing date", "date", False, "ISO date YYYY-MM-DD; today or a future date", "2030-01-01"),
    _spec("signing_place", "Signing place", "text", False, "non-empty", "Example City"),
    _spec("court_fee_amount", "Court fee paid (INR)", "number", False, "number greater than 0", "500"),
    _spec("fir_number", "FIR / crime number", "text", True, "non-empty", "100/2020"),
    _spec("police_station", "Police station", "text", True, "non-empty", "Example"),
    _spec("vehicle_number", "Vehicle number", "text", True, "non-empty", "XX 00 XX 0000"),
])

# Generic names for facts with no fixed name: <prefix>_1, <prefix>_2, ... in the order they appear.
GENERIC: dict[str, tuple[str, str, str, bool, str]] = {
    # kind: (prefix, label, field_type, sensitive, example)
    "person_name": ("person_name", "Person name", "text", True, "Example Person"),
    "date": ("event_date", "Date", "date", False, "2020-01-01"),
    "amount": ("amount", "Amount (INR)", "number", False, "1000"),
    "address": ("address", "Address", "address", True, "4 Example Street, Example City"),
    "number": ("reference_number", "Reference number", "text", True, "000"),
    "place": ("place", "Place", "text", False, "Example Place"),
    "age": ("age", "Age", "number", False, "30"),
}

# Variables the builder adds itself for the facts-and-grounds section (same names as the divorce template).
GROUNDS_INPUT = VariableSpec("grounds_facts_input", "Facts for the grounds (written by the lawyer)", "rich_text", True,
                             "non-empty; every date in ISO format", "Example facts")
GROUNDS_SECTION = VariableSpec("grounds_section", "Grounds text (optional, written by the lawyer)", "ai_generated", True,
                               "generated only from grounds_facts_input; lawyer must approve before use", "")
GROUND_TYPES = VariableSpec("ground_types", "Grounds relied on", "text", False,
                            "optional; the grounds this petition relies on, separated by commas", "")
DOCUMENTS = VariableSpec("documents", "Documents relied on", "json_array", True,
                         "Array, at least one row, of serial_number, document_date, document_name, document_type", "")


def generic_spec(kind: str, number: int) -> VariableSpec:
    prefix, label, field_type, sensitive, example = GENERIC[kind]
    return VariableSpec(f"{prefix}_{number}", f"{label} {number}", field_type, sensitive, "non-empty", example)
