"""Splits the paragraphs of a petition into sections: court heading, parties, title, party details, numbered clauses,
prayer, verification, documents list, addresses, counsel page, and separate filings bundled in the same file.
Rules only (English and Tamil headings). A paragraph that fits nothing stays in the section before it."""
import re

from app.petition.builder.model import Para, Segment
from app.petition.builder.textutil import norm

COURT = re.compile(r"\bcourt\b|நீதிமன்ற|நீதி மன்ற|\bjudge\b|\btribunal\b", re.I)
ROLE = re.compile(r"\bpetitioners?\b|\brespondents?\b|மனுதாரர்|எதிர்\s*மனுதாரர்|\bappellants?\b|\baccused\b", re.I)
VERSUS = re.compile(r"^\W*(?:vs\.?|versus|v/s|-/எதிர்/-|எதிர்)\W*$", re.I)
TITLE = re.compile(r"\b(?:petition|application|memorandum|appeal|complaint)\b.{0,80}\b(?:under|section|sec\.?|act)\b|"
                   r"(?:சட்டம்|பிரிவு).{0,60}(?:மனு|விண்ணப்பம்)|மனு$", re.I | re.S)
ROMAN = re.compile(r"^\s*(?P<num>[IVX]{1,5})[.)]\s*(?P<rest>.*)$")
NUMBERED = re.compile(r"^\s*\(?(\d{1,3})[.)]\s+\S")
PRAYER = re.compile(r"\bprayer\b|\bprayed\b|பிரார்த்த|வேண்டுகிறேன்|வேண்டுகிறோம்|பணிவுடன்", re.I)
VERIFICATION = re.compile(r"\bverification\b|\bverified\b|சரிபார்ப்பு|உறுதிக?\s*கூறி|உறுதிமொழி", re.I)
DOCUMENTS = re.compile(r"list\s+of\s+documents|documents?\s+relied|schedule\s+of\s+documents|ஆவணங்கள்|சான்று\s*ஆவண", re.I)
ADDRESSES = re.compile(r"address\s+for\s+service|list\s+of\s+addresses|addresses\s+of|முகவரி|விலாசம்", re.I)
COUNSEL = re.compile(r"counsel\s+for|advocates?\s+for|வழக்கறிஞர்கள்|தரப்பு\s+வழக்கறிஞர்", re.I)
SEPARATE = re.compile(r"^\W*(?:affidavit|vakalat(?:nama)?|memo\s+of\s+appearance|batta\s+memo|notice|interim\s+application|"
                      r"proof\s+affidavit|பிரமாண\s*பத்திரம்|வக்காலத்து|பேட்டா|நோட்டீஸ்|இடைக்கால\s*மனு)", re.I)
DETAIL_HEADING = re.compile(r"^\W*(?:petitioners?|respondents?|மனுதாரர்|எதிர்\s*மனுதாரர்)\s*[:\-]+", re.I)
VERIFY_SENTENCE = re.compile(r"(?:verify|verified|declare)\b.{0,80}\b(?:true|correct)|உண்மை\s*என்றும்.{0,80}உறுதி", re.I | re.S)


def _is_role_only(text: str) -> bool:
    return bool(ROLE.search(text)) and len(text.split()) <= 4


def _detail_role(text: str) -> str:
    lowered = text.lower()
    if re.search(r"respondent|எதிர்\s*மனுதாரர்", lowered):
        return "respondent"
    return "petitioner" if re.search(r"petitioner|மனுதாரர்", lowered) else ""


def _find_title(paras: list[Para]) -> int:
    limit = max(8, len(paras) // 4)
    for i, para in enumerate(paras[:limit]):
        if i > 1 and TITLE.search(para.text) and not ROLE.fullmatch(para.text.strip()) and len(para.text) < 260:
            return i
    return -1


def _first_party_line(paras: list[Para], end: int) -> int:
    for i in range(min(end, len(paras))):
        text = paras[i].text
        if ROLE.search(text) or VERSUS.match(text):
            return i - 1 if i > 0 and not COURT.search(paras[i - 1].text) and _looks_like_name(paras[i - 1].text) else i
    return end


def _looks_like_name(text: str) -> bool:
    return len(text.split()) <= 8 and not re.search(r"\d{3,}", text)


def _head_segments(paras: list[Para], title_at: int) -> tuple[list[Segment], int]:
    """Court heading, party block and title, up to and including the title."""
    end = title_at if title_at >= 0 else min(len(paras), 8)
    party_at = _first_party_line(paras, end)
    segments: list[Segment] = []
    if party_at > 0:
        segments.append(Segment("court_heading", "court_heading", paras[:party_at], heading="Court heading and case number"))
    if end > party_at:
        segments.append(Segment("party_block", "party_block", paras[party_at:end], heading="Parties"))
    if title_at >= 0:
        segments.append(Segment("petition_title", "title", [paras[title_at]], heading="Petition title"))
        return segments, title_at + 1
    return segments, end


def _split_body(paras: list[Para], heading_key: str = "") -> list[Segment]:
    """Everything after the title, cut at roman headings, numbered clauses, prayer, verification and later parts."""
    segments: list[Segment] = []
    current: Segment | None = None
    counters: dict[str, int] = {}

    def start(kind: str, base: str, para: Para, role: str = "", heading: str = "") -> Segment:
        counters[base] = counters.get(base, 0) + 1
        name = base if counters[base] == 1 and base in _UNIQUE else f"{base}_{counters[base]}"
        seg = Segment(name, kind, [para], role, heading or base.replace("_", " "))
        segments.append(seg)
        return seg

    for para in paras:
        text = para.text.strip()
        roman = ROMAN.match(text)
        if SEPARATE.match(text) and (current is None or current.kind in ("verification", "documents", "addresses", "counsel", "separate")):
            current = start("separate", "separate_document", para, heading="Separate filing")
        elif current is not None and current.kind == "separate":
            current.paras.append(para)
        elif roman and DETAIL_HEADING.match(roman.group("rest")):
            role = _detail_role(roman.group("rest"))
            current = start("details", f"{role or 'party'}_details", para, role, "Party details")
        elif _is_verification(text) and (current is None or current.kind != "verification"):
            current = start("verification", "verification", para, heading="Verification")
        elif current is not None and current.kind in ("verification", "documents", "addresses", "counsel"):
            current = _later_part(segments, current, para, start, heading_key)
        elif PRAYER.search(text) and (not NUMBERED.match(text) or len(text) < 100 or roman) and (
                current is None or current.kind != "prayer"):
            current = start("prayer", "prayer", para, heading="Prayer")
        elif NUMBERED.match(text) or (roman and current is not None and current.kind != "details"):
            current = start("clause", "clause", para, heading="Clause")
        elif current is None:
            current = start("clause", "clause", para, heading="Clause")
        else:
            current.paras.append(para)
    return segments


def _is_verification(text: str) -> bool:
    """A 'VERIFICATION' heading, or the verifying sentence itself (Tamil petitions often have only the sentence)."""
    if VERIFICATION.search(text) and len(text) < 120:
        return True
    return len(text) < 900 and not NUMBERED.match(text) and bool(VERIFY_SENTENCE.search(text))


_UNIQUE = {"verification", "prayer", "documents_list", "address_list", "counsel_backing_page", "petitioner_details",
           "respondent_details", "party_details"}


def _later_part(segments: list[Segment], current: Segment, para: Para, start, heading_key: str = "") -> Segment:
    """After the verification: the documents list, the address list and the counsel's cover page."""
    if current.kind == "counsel":  # the cover page runs to the end of the main petition
        current.paras.append(para)
        return current
    text = para.text.strip()
    new_page = para.page > current.paras[-1].page
    repeats_heading = bool(heading_key) and norm(text)[:25] == heading_key[:25]
    if (COUNSEL.search(text) and len(text) < 160) or (COURT.search(text) and len(text) < 140 and (new_page or repeats_heading)):
        return start("counsel", "counsel_backing_page", para, heading="Counsel's cover page")
    if DOCUMENTS.search(text) and len(text) < 200 and current.kind != "documents":
        return start("documents", "documents_list", para, heading="Documents relied on")
    if ADDRESSES.search(text) and len(text) < 200 and current.kind != "addresses":
        return start("addresses", "address_list", para, heading="Addresses for service")
    current.paras.append(para)
    return current


def split_sections(paras: list[Para]) -> list[Segment]:
    """The whole petition as ordered segments."""
    paras = [p for p in paras if p.text.strip()]
    if not paras:
        return []
    title_at = _find_title(paras)
    head, rest_from = _head_segments(paras, title_at)
    return head + _split_body(paras[rest_from:], norm(paras[0].text))
