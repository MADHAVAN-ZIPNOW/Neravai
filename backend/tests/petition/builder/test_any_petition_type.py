"""The builder must work for any kind of petition, not only divorce: criminal, civil, writ, tenancy, cheque, probate...
Each kind gets its own title, its own party labels (Petitioner / Plaintiff / Complainant ...), addresses written one piece
per line, a lawyer block and a story. Every one must be recognised, leak nothing and not be blocked. Made-up text only."""
import pytest

from app.petition.builder.model import ExtractedDocument, Para
from app.petition.builder.pipeline import build_template

PETITIONER_SIDE, CIVIL, COMPLAINT = ("Petitioner", "Respondent"), ("Plaintiff", "Defendant"), ("Complainant", "Accused")
KINDS = [
    ("habeas_corpus", "PETITION FOR A WRIT OF HABEAS CORPUS", PETITIONER_SIDE),
    ("contempt", "PETITION FOR CONTEMPT OF COURT", PETITIONER_SIDE),
    ("arbitration", "PETITION UNDER SECTION 9 OF THE ARBITRATION AND CONCILIATION ACT", PETITIONER_SIDE),
    ("revision", "CRIMINAL REVISION PETITION UNDER SECTION 397 Cr.P.C", PETITIONER_SIDE),
    ("appeal", "FIRST APPEAL UNDER SECTION 96 OF THE CODE OF CIVIL PROCEDURE", CIVIL),
    ("execution_petition", "EXECUTION PETITION TO EXECUTE THE DECREE", CIVIL),
    ("written_statement", "WRITTEN STATEMENT FILED BY THE DEFENDANT", CIVIL),
    ("interim_application", "INTERLOCUTORY APPLICATION FOR STAY", PETITIONER_SIDE),
    ("anticipatory_bail", "PETITION FOR ANTICIPATORY BAIL UNDER SECTION 438 Cr.P.C", PETITIONER_SIDE),
    ("bail", "BAIL PETITION FILED U/S 437 Cr.P.C", PETITIONER_SIDE),
    ("quash_proceedings", "PETITION UNDER SECTION 482 Cr.P.C TO QUASH THE PROCEEDINGS", PETITIONER_SIDE),
    ("maintenance", "PETITION FOR MAINTENANCE UNDER SECTION 125 Cr.P.C", PETITIONER_SIDE),
    ("writ", "WRIT PETITION UNDER ARTICLE 226 OF THE CONSTITUTION OF INDIA", PETITIONER_SIDE),
    ("rent_eviction", "PETITION FOR EVICTION UNDER THE TAMIL NADU BUILDINGS (LEASE AND RENT CONTROL) ACT", PETITIONER_SIDE),
    ("cheque_dishonour", "COMPLAINT UNDER SECTION 138 OF THE NEGOTIABLE INSTRUMENTS ACT", COMPLAINT),
    ("probate", "PETITION FOR PROBATE OF THE WILL", PETITIONER_SIDE),
    ("child_custody", "PETITION FOR CUSTODY OF MINOR CHILD UNDER THE GUARDIANS AND WARDS ACT", PETITIONER_SIDE),
    ("recovery_suit", "PLAINT FOR RECOVERY OF MONEY", CIVIL),
    ("injunction", "PLAINT FOR PERMANENT INJUNCTION", CIVIL),
    ("partition", "PLAINT FOR PARTITION AND SEPARATE POSSESSION", CIVIL),
    ("specific_performance", "PLAINT FOR SPECIFIC PERFORMANCE OF AN AGREEMENT OF SALE", CIVIL),
]
LEAKS = ["Anand", "Pillai", "Rangan", "Temple street", "Vellore", "Arcot", "Bharathi", "Chandran", "Market road", "Katpadi",
         "Kannan", "321/2008", "9988776655", "Court road", "tractor", "godown", "4/18", "9/3"]
STANDARD = "This Hon'ble Court has jurisdiction to entertain this petition as the cause of action arose within its limits."
STORY = "On 14.03.2024 the opposite party took away the tractor and locked the godown, and refused to return the keys."


def petition(title: str, roles: tuple[str, str]) -> ExtractedDocument:
    first, second = roles
    lines = [
        Para("IN THE COURT OF THE PRINCIPAL SUB JUDGE, VELLORE", 1, True), Para("O.P.No. / 2025", 1, True),
        Para("Anand Pillai (age 52),"), Para("S/o.Rangan,"), Para("No. 4/18, Temple street, Anbu Nagar,"), Para("Arcot Post, Arcot Taluk,"),
        Para(f"Vellore District ---- {first}"), Para("-Vs-"),
        Para("Bharathi Devi (age 47),"), Para("W/o.Chandran,"), Para("No. 9/3, Market road, Katpadi,"),
        Para("Katpadi Post, Vellore Taluk,"), Para(f"Vellore District ---- {second}"),
        Para(title, 1, True),
        Para(f"1. {STANDARD}"), Para(f"2. {STORY}"),
        Para("It is therefore prayed that this Hon'ble Court may be pleased to grant the relief sought in the interest of justice."),
        Para("Date: 20.03.2025."), Para("Place: Vellore. Advocate"),
        Para(f"Counsel for the {first}", 2), Para("M/s.", 2), Para("R.Kannan,B.A.,LL.B.,(M/S.321/2008).,", 2),
        Para("Advocates, 12, Court road, Vellore,", 2), Para("Cell No: 9988776655", 2),
    ]
    return ExtractedDocument(lines, 2, "docx")


def build(title: str, roles: tuple[str, str]):
    return build_template(petition(title, roles), "t", None, lambda kind, language: [], set(), lambda *args: None)


@pytest.mark.parametrize("expected_type,title,roles", KINDS, ids=[k[0] for k in KINDS])
def test_every_kind_of_petition_is_recognised_and_leaks_nothing(expected_type, title, roles):
    outcome = build(title, roles)
    everything = "\n".join(s["cleaned_template_text"] for s in outcome.document["document_structure"])
    assert outcome.report["identity"]["petition_type"] == expected_type
    assert [w for w in LEAKS if w in everything] == []
    assert [c["name"] for c in outcome.report["checks"] if c["status"] == "fail"] == []
    assert outcome.report["recommendation"] == "ready_for_review"
    assert "jurisdiction" in everything and "{{grounds_section}}" in everything  # standard wording kept, story removed


@pytest.mark.parametrize("expected_type,title,roles", KINDS, ids=[k[0] for k in KINDS])
def test_the_two_parties_get_their_own_variables_for_every_kind(expected_type, title, roles):
    fields = {f["field_key"] for f in build(title, roles).document["template_fields"]}
    assert {"petitioner_name", "petitioner_address", "respondent_name", "respondent_address", "advocate_name"} <= fields
