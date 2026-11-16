"""Splits the paragraphs of a petition into sections: court heading, parties, title, party details, numbered clauses,
prayer, verification, documents list, addresses, counsel page, and separate filings bundled in the same file.
Rules only (English and Tamil headings). A paragraph that fits nothing stays in the section before it."""
import re

from app.petition.builder.model import Para, Segment
from app.petition.builder.textutil import norm

COURT = re.compile(r"\bcourt\b|நீதிமன்ற|நீதி மன்ற|\bjudge\b|\btribunal\b", re.I)
ROLE = re.compile(r"\bpetitioners?\b|\brespondents?\b|மனுதாரர்|எதிர்\s*மனுதாரர்|\bappellants?\b|\baccused\b|"
                  r"\bplaintiffs?\b|\bdefendants?\b|\bcomplainants?\b|வாதி|பிரதிவாதி", re.I)
VERSUS = re.compile(r"^\W*(?:vs\.?|versus|v/s|-/எதிர்/-|எதிர்)\W*$", re.I)
TITLE = re.compile(r"\b(?:petition|application|memorandum|appeal|complaint)\b.{0,80}\b(?:under|section|sec\.?|act|u/s)\b|"
                   r"(?:சட்டம்|பிரிவு).{0,60}(?:மனு|விண்ணப்பம்)|மனு$", re.I | re.S)
ROMAN = re.compile(r"^\s*(?P<num>[IVX]{1,5})[.)]\s*(?P<rest>.*)$")
NUMBERED = re.compile(r"^\s*\(?(\d{1,3})[.)]\s+\S")
PRAYER = re.compile(r"\bprayer\b|\bpray(?:s|ed|ing)?\b|\bwherefore\b|பிரார்த்த|வேண்டுகிறேன்|வேண்டுகிறோம்|கோருகிறேன்|கோருகிறோம்|பணிவுடன்", re.I)
VERIFICATION = re.compile(r"\bverification\b|\bverified\b|சரிபார்ப்பு|உறுதிக?\s*கூறி|உறுதிமொழி", re.I)
DOCUMENTS = re.compile(r"list\s+of\s+documents|documents?\s+relied|schedule\s+of\s+documents|ஆவணங்கள்|சான்று\s*ஆவண", re.I)
ADDRESSES = re.compile(r"address\s+for\s+service|list\s+of\s+addresses|addresses\s+of|முகவரி|விலாசம்", re.I)
COUNSEL = re.compile(r"counsel\s+for|advocates?\s+for|வழக்கறிஞர்கள்|தரப்பு\s+வழக்கறிஞர்", re.I)
SEPARATE = re.compile(r"^\W*(?:[A-Za-z]{1,2}\d{1,3}\s*[-–.:]\s*)?"  # an exhibit label such as 'H4 - ' may come first
                      r"(?:affidavit|vakalat(?:nama)?|memo\s+of\s+appearance|batta\s+memo|notice|interim\s+application|"
                      r"proof\s+affidavit|பிரமாண\s*பத்திரம்|வக்காலத்து|பேட்டா|நோட்டீஸ்|இடைக்கால\s*மனு)", re.I)
DETAIL_HEADING = re.compile(r"^\W*(?:petitioners?|respondents?|மனுதாரர்|எதிர்\s*மனுதாரர்)\s*[:\-]+", re.I)
VERIFY_SENTENCE = re.compile(r"(?:verify|verified|declare)\b.{0,80}\b(?:true|correct)|உண்மை\s*என்றும்.{0,80}உறுதி", re.I | re.S)


def _is_role_only(text: str) -> bool:
    return bool(ROLE.search(text)) and len(text.split()) <= 4


def _detail_role(text: str) -> str:
    """Which side a label belongs to: the first party (petitioner, plaintiff, appellant, complainant) or the second
    (respondent, defendant). 'Accused' alone is the second side, but 'Petitioner / Accused' is the first."""
    lowered = text.lower()
    if re.search(r"respondent|defendant|எதிர்\s*மனுதாரர்|பிரதிவாதி", lowered):
        return "respondent"
    if re.search(r"petitioner|plaintiff|appellant|complainant|மனுதாரர்|வாதி", lowered):
        return "petitioner"
    return "respondent" if "accused" in lowered else ""


TITLE_WORD = re.compile(r"\b(?:petition|application|plaint|appeal|memorandum|complaint|written\s+statement)\b", re.I)
# A case-number line starts with the case type ('Crl.M.P.No. / 2024', 'H.M.O.P. No. 12/2026'); 'No. 1/130, South street' is a door number
CASE_NUMBER_LINE = re.compile(r"^\W*(?:Crl\.?|[A-Z]{1,4}\.?){1,6}\s*No\b|"  # 'STC.NO. / 2024', 'Crl.M.P.No.', 'H.M.O.P. No. 12/2026'
                              r"^\W*(?:Crl\.?\s*)?(?:HMOP|H\.M\.O\.P|O\.?P|M\.?P|C\.?M\.?P|W\.?P|S\.?C|O\.?S|C\.?C|M\.?C|A\.?S)\b", re.I)
MAX_TITLE_WORDS = 16
MIN_TITLE_SEARCH_LINES = 14  # heading, case number and both parties' lines can take a dozen lines before the title
MAX_LINES_BEFORE_ROLE = 8


def _court_before_title(text: str) -> bool:
    """A court line names the court first ('IN THE COURT OF ...'); a title may end with it ('PETITION FOR CONTEMPT OF COURT')."""
    court, title = COURT.search(text), TITLE_WORD.search(text)
    return bool(court) and not (title and title.start() < court.start())


def _is_centred_title(para: Para) -> bool:
    """A centred line in capitals that names a kind of petition ('BAIL PETITION FILED U/S 437 Cr.P.C'), whatever follows it."""
    text = para.text.strip()
    letters = [c for c in text if c.isalpha() and c.isascii()]
    # In capitals or in Title Case, as long as it is centred, short, names a kind of petition and is not a court line.
    return (para.centered and bool(TITLE_WORD.search(text)) and len(letters) >= 8 and len(text.split()) <= MAX_TITLE_WORDS
            and not _court_before_title(text) and not ROLE.fullmatch(text))


def _find_title(paras: list[Para]) -> int:
    limit = max(MIN_TITLE_SEARCH_LINES, len(paras) // 4)
    for i, para in enumerate(paras[:limit]):
        if i > 1 and ((TITLE.search(para.text) and not ROLE.fullmatch(para.text.strip()) and len(para.text) < 260)
                      or _is_centred_title(para)):
            return i
    return -1


def _is_heading_line(para: Para) -> bool:
    """A line of the court heading: centred, naming the court, or carrying the case number."""
    return para.centered or bool(COURT.search(para.text)) or bool(CASE_NUMBER_LINE.search(para.text))


def _first_party_line(paras: list[Para], end: int) -> int:
    """Where the party block starts: the first line after the court heading that leads up to the first 'Petitioner' or
    'Versus' line. Party lines need no title or relation word ('Name (age 33),' then the address, then '---- Petitioner')."""
    for i in range(min(end, len(paras))):
        text = paras[i].text
        if ROLE.search(text) or VERSUS.match(text):
            start = i
            while start > 0 and i - start < MAX_LINES_BEFORE_ROLE and not _is_heading_line(paras[start - 1]):
                start -= 1
            before = i - 1 if i > 0 and not COURT.search(paras[i - 1].text) and _looks_like_name(paras[i - 1].text) else i
            return min(start, before)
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
        elif current is not None and current.kind == "prayer" and _repeats_heading(text, heading_key):
            # a criminal petition repeats its cover page after the prayer: that is the counsel's page, not the prayer
            current = start("counsel", "counsel_backing_page", para, heading="Counsel's cover page")
        elif current is not None and current.kind in ("verification", "documents", "addresses", "counsel"):
            current = _later_part(segments, current, para, start, heading_key)
        elif _starts_prayer(text, bool(roman)) and (current is None or current.kind != "prayer"):
            current = start("prayer", "prayer", para, heading="Prayer")
        elif NUMBERED.match(text) or (roman and current is not None and current.kind != "details"):
            current = start("clause", "clause", para, heading="Clause")
        elif current is None:
            current = start("clause", "clause", para, heading="Clause")
        else:
            current.paras.append(para)
    return segments


NUMBER_PREFIX = re.compile(r"^\s*\(?\d{1,3}[.)]\s*")


def _starts_prayer(text: str, is_roman: bool) -> bool:
    """A prayer heading or paragraph. A numbered clause that merely says 'as prayed for' is still a clause: a
    numbered line starts the prayer only when the prayer word comes right after the number."""
    if not PRAYER.search(text):
        return False
    if is_roman or not NUMBERED.match(text):
        return True
    return bool(PRAYER.match(NUMBER_PREFIX.sub("", text)))


def _repeats_heading(text: str, heading_key: str) -> bool:
    """True for a court-heading line that repeats the petition's own first line (a cover page starting again)."""
    return bool(heading_key) and bool(COURT.search(text)) and len(text) < 140 and norm(text)[:25] == heading_key[:25]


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
