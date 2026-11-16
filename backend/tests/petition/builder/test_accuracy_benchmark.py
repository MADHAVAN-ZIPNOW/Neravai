"""Accuracy benchmark with injected ground truth. Many made-up petitions (13 kinds, English and Tamil, shuffled names, places,
numbers and layouts) are built; every value injected into a petition is KNOWN, so we can count exactly how many survive in the
template. This measures recall of fact removal, not just 'no crash'. Thresholds are the promise the builder makes."""
import random
import re

import pytest

from app.petition.builder.model import ExtractedDocument, Para
from app.petition.builder.pipeline import build_template
from tests.petition.builder.test_any_petition_type import COMPLAINT, CIVIL, KINDS, PETITIONER_SIDE  # noqa: F401

EN_FIRST = ["Mahesh", "Suresh", "Karthik", "Ravi", "Dinesh", "Manoj", "Lakshmi", "Priya", "Deepa", "Revathi", "Gowtham", "Harish"]
EN_LAST = ["Nambiar", "Chettiar", "Reddy", "Iyer", "Naidu", "Gounder", "Mudaliar", "Krishnan", "Murugan", "Selvam"]
EN_PLACE = ["Kallur", "Mannargudi", "Thenpet", "Sirkazhi", "Odanthurai", "Pennagaram", "Valparai", "Kuzhithurai", "Marthandam"]
EN_STREET = ["Lotus lane", "Mill road", "Kamarajar salai", "Anna nagar 2nd cross", "Fort street", "Gandhi road"]
TA_FIRST = ["முருகேசன்", "சிவகுமார்", "ராஜேந்திரன்", "கலைவாணி", "மீனாட்சி", "வேலுச்சாமி", "பழனிச்சாமி", "அமுதா"]
TA_FATHER = ["கந்தசாமி", "அண்ணாமலை", "தங்கராசு", "பொன்னுசாமி", "ராமசாமி", "சுப்பிரமணி"]
TA_PLACE = ["கள்ளக்குறிச்சி", "மன்னார்குடி", "சீர்காழி", "பெண்ணாகரம்", "வால்பாறை", "குழித்துறை", "மார்த்தாண்டம்"]
TA_STREET = ["பாரதி தெரு", "காந்தி சாலை", "அண்ணா நகர்", "நேரு வீதி", "கோட்டை தெரு"]
LEGAL_EN = "This Hon'ble Court has jurisdiction to entertain this petition as the cause of action arose within its limits."
LEGAL_TA = "இந்த மாண்புமிகு நீதிமன்றத்திற்கு இந்த மனுவை விசாரிக்க அதிகார வரம்பு உள்ளது."
RECALL_TARGET = 0.97  # share of injected values that must be gone
BLOCKED_LIMIT = 0.10  # share of builds a failing check may block


def _digits(rnd: random.Random, n: int) -> str:
    return "".join(rnd.choice("0123456789") for _ in range(n))


def english(title: str, roles: tuple[str, str], rnd: random.Random) -> tuple[ExtractedDocument, list[str]]:
    a, b = f"{rnd.choice(EN_FIRST)} {rnd.choice(EN_LAST)}", f"{rnd.choice(EN_FIRST)} {rnd.choice(EN_LAST)}"
    fa, fb = rnd.choice(EN_FIRST), rnd.choice(EN_FIRST)
    town, other, street = rnd.choice(EN_PLACE), rnd.choice(EN_PLACE), rnd.choice(EN_STREET)
    door, phone, enrol = f"{rnd.randint(2, 99)}/{rnd.randint(2, 9)}", "9" + _digits(rnd, 9), f"{rnd.randint(100, 999)}/{rnd.randint(1990, 2015)}"
    adv = f"{rnd.choice(EN_FIRST)} {rnd.choice(EN_LAST)}"
    amount, event = f"Rs.{rnd.randint(11, 99)},{_digits(rnd, 3)}/-", f"{rnd.randint(10, 28)}.0{rnd.randint(1, 9)}.2024"
    first, second = roles
    lines = [
        Para(f"IN THE COURT OF THE PRINCIPAL SUB JUDGE, {town.upper()}", 1, True), Para("O.P.No. / 2025", 1, True),
        Para(f"{a} (age {rnd.randint(25, 70)}),"), Para(f"S/o.{fa},"), Para(f"No. {door}, {street}, {town},"),
        Para(f"{town} Post, {other} Taluk,"), Para(f"{other} District ---- {first}"), Para("-Vs-"),
        Para(f"{b} (age {rnd.randint(25, 70)}),"), Para(f"W/o.{fb},"), Para(f"No. {door}, {street}, {other},"),
        Para(f"{other} Post, {town} Taluk,"), Para(f"{town} District ---- {second}"),
        Para(title, 1, True), Para(f"1. {LEGAL_EN}"),
        Para(f"2. On {event} the opposite party took {amount} from the petitioner and refused to return it, saying nothing."),
        Para("It is therefore prayed that this Hon'ble Court may be pleased to grant the relief sought in the interest of justice."),
        Para(f"Date: {event}."), Para(f"Place: {town}. Advocate"),
        Para(f"Counsel for the {first}", 2), Para("M/s.", 2), Para(f"{adv},B.A.,LL.B.,(M/S.{enrol}).,", 2),
        Para(f"Advocates, {door}, {street}, {town},", 2), Para(f"Cell No: {phone}", 2)]
    injected = [a.split()[0], a.split()[1], b.split()[0], b.split()[1], fa, fb, town, other, street, door, phone, enrol,
                adv.split()[0], adv.split()[1], amount.split(".")[1].strip("/-"), event]
    return ExtractedDocument(lines, 2, "docx"), injected


def tamil(title: str, roles: tuple[str, str], rnd: random.Random) -> tuple[ExtractedDocument, list[str]]:
    a, b, fa, fb = rnd.choice(TA_FIRST), rnd.choice(TA_FIRST), rnd.choice(TA_FATHER), rnd.choice(TA_FATHER)
    town, other, street = rnd.choice(TA_PLACE), rnd.choice(TA_PLACE), rnd.choice(TA_STREET)
    door, phone = f"{rnd.randint(2, 99)}/{rnd.randint(2, 9)}", "9" + _digits(rnd, 9)
    event = f"{rnd.randint(10, 28)}.0{rnd.randint(1, 9)}.2024"
    lines = [
        Para(f"{town} சார்பு நீதிமன்றத்தில்", 1, True), Para("மனு எண். / 2025", 1, True),
        Para(f"திரு. {a} (வயது {rnd.randint(25, 70)}),"), Para(f"த/பெ. {fa},"), Para(f"எண். {door}, {street},"),
        Para(f"{town} அஞ்சல், {other} வட்டம்,"), Para(f"{other} மாவட்டம் ---- மனுதாரர்"), Para("-எதிர்-"),
        Para(f"திரு. {b} (வயது {rnd.randint(25, 70)}),"), Para(f"த/பெ. {fb},"), Para(f"எண். {door}, {street},"),
        Para(f"{other} அஞ்சல், {town} வட்டம்,"), Para(f"{town} மாவட்டம் ---- எதிர்மனுதாரர்"),
        Para("மனு", 1, True), Para(f"1. {LEGAL_TA}"),
        Para(f"2. {event} அன்று எதிர்மனுதாரர் மனுதாரரின் பொருளை எடுத்துச் சென்று திருப்பி தர மறுத்தார்."),
        Para("எனவே இந்த மாண்புமிகு நீதிமன்றம் நிவாரணம் வழங்க வேண்டுமென்று பணிவுடன் கோருகிறேன்."),
        Para(f"நாள்: {event}."), Para(f"இடம்: {town}.")]
    return ExtractedDocument(lines, 2, "docx"), [a, b, fa, fb, town, other, street, door, event]


def run(make, seeds: int):
    """For every kind and seed: (kind, language, values left in the template, blocked?)."""
    out = []
    for kind, title, roles in KINDS:
        for seed in range(seeds):
            doc, injected = make(title, roles, random.Random(f"{kind}-{seed}"))
            result = build_template(doc, "bench", None, lambda k, l: [], set(), lambda *args: None)
            text = " ".join(s["cleaned_template_text"] for s in result.document["document_structure"])
            left = [v for v in injected if re.search(r"(?<![\w])" + re.escape(v), text)]
            out.append((kind, left, len(injected), result.report["recommendation"] == "blocked"))
    return out


@pytest.mark.parametrize("language,make", [("english", english), ("tamil", tamil)])
def test_recall_of_removed_facts(language, make):
    rows = run(make, seeds=6)
    total, left = sum(r[2] for r in rows), sum(len(r[1]) for r in rows)
    recall = 1 - left / total
    worst = sorted(((len(r[1]), r[0]) for r in rows if r[1]), reverse=True)[:3]
    assert recall >= RECALL_TARGET, f"{language}: recall {recall:.3f}, worst kinds {worst}"
    assert sum(r[3] for r in rows) / len(rows) <= BLOCKED_LIMIT, f"{language}: too many blocked builds"
