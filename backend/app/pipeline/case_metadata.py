"""Case-level facts stored on every chunk, so a search can filter and show results by case, petition, court and date.

Document-level facts come from the first pages (heading, court line, case number, parties, date) and from the folder
and file name. Everything is best effort and may be None: a wrong guess is worse than an empty field. Chunk-level facts
(language, table, ID numbers) come from the chunk text alone. No database access here, so it is easy to test.
"""
import re
from datetime import date
from typing import Dict, List, Optional

from app.pipeline.text_quality import is_tamil

HEAD_CHARS = 1500  # the heading, court line and parties are at the very top of the first page
SCAN_CHARS = 4000  # case numbers and dates are searched a little further down
MIN_YEAR, MAX_YEAR = 1950, 2035
MONTHS = {m: i + 1 for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}

# First match wins, so the specific kinds come before the general ones.
DOCUMENT_TYPES = [
    ("vakalat", r"vakalat|வக்காலத்து"),
    ("counter_affidavit", r"counter[\s-]*affidavit|எதிர்\s*பிரமாண"),
    ("affidavit", r"affidavit|பிரமாண\s*பத்திரம்"),
    ("written_statement", r"written statement"),
    ("plaint", r"\bplaint\b"),
    ("reply_notice", r"reply (legal )?notice"),
    ("legal_notice", r"legal notice|lawyer'?s? notice|நோட்டீஸ்"),
    ("petition", r"petition|மனு"),  # no \b: Tamil vowel signs are not word characters to Python's regex
    ("application", r"\bapplication\b|விண்ணப்பம்"),
    ("sale_deed", r"sale deed|கிரைய\s*(சாசனம்|பத்திரம்)|விற்பனை\s*பத்திரம்"),
    ("settlement_deed", r"settlement|செட்டில்மெண்ட்|செட்டில்மென்ட்"),
    ("gift_deed", r"gift deed|தான\s*பத்திரம்"),
    ("will", r"last will|will deed|உயில்"),
    ("power_of_attorney", r"power of attorney|பவர்\s*ஆப்\s*அட்டர்னி"),
    ("land_record", r"patta|chitta|adangal|பட்டா|சிட்டா|அடங்கல்|புல எண்"),
    ("complaint", r"first information report|\bfir\b|complaint|புகார்"),
    ("judgment_order", r"judgment|judgement|\border\b|தீர்ப்பு|உத்தரவு"),
    ("memo", r"\bmemo\b"),
    ("bar_letter", r"bar (association|council)|letter pad|front page"),
    ("summons", r"summons|சம்மன்"),
    ("counter_statement", r"\bcounter\b|எதிர்\s*மனு"),
    ("agreement", r"agreement|ஒப்பந்தம்"),
    ("legal_notice_other", r"\bnotice\b"),
    ("letter", r"^\s*(to|from)\b|dear sir|\bsir[,.]|\bletter\b|ஐயா"),
]
TITLE_WORDS = re.compile(r"\b(petition|application|affidavit|vakalat|memo|notice|plaint|statement|appeal|suit|writ|"
                         r"complaint|reply|counter|deed|will|agreement|judgment|order)\b|மனு|பத்திரம்|நோட்டீஸ்", re.I)

PREFIX = (r"(?:C\.?\s?M\.?\s?P|C\.?\s?M\.?\s?A|C\.?\s?R\.?\s?P|W\.?\s?P|W\.?\s?M\.?\s?P|Crl\.?\s?(?:O\.?\s?P|R\.?\s?C|A|M\.?\s?P)|"
          r"Cr\.?\s?M\.?\s?P|O\.?\s?S|A\.?\s?S|S\.?\s?A|C\.?\s?S|S\.?\s?C|C\.?\s?C|E\.?\s?P|I\.?\s?A|M\.?\s?P|"
          r"H\.?\s?M\.?\s?O\.?\s?P|O\.?\s?P|L\.?\s?P\.?\s?A|Crime)")
CASE_NUMBER = re.compile(rf"\b({PREFIX})\.?\s*(?:\([A-Z]{{2,3}}\)\s*)?Nos?\.?\s*(\d{{1,6}})\s*(?:of|/|-)\s*(\d{{4}}|\d{{2}})\b")
COURT = re.compile(
    r"((?:IN THE )?(?:COURT OF (?:THE )?[A-Z][A-Za-z .,'-]{3,60}|HIGH COURT OF JUDICATURE AT MADRAS(?: \(MADURAI BENCH\))?|"
    r"(?:PRINCIPAL |ADDITIONAL |CHIEF )?(?:DISTRICT|SUB)[ -](?:COURT|JUDGE)[A-Za-z ,.'-]{0,50}|"
    r"(?:DISTRICT )?MUNSIF[ -](?:COURT|CUM)[A-Za-z ,.'-]{0,50}|JUDICIAL MAGISTRATE[A-Za-z .,'-]{0,50}|"
    r"FAMILY COURT[A-Za-z ,.'-]{0,40}|SESSIONS (?:COURT|JUDGE)[A-Za-z ,.'-]{0,50}))", re.I)
VERSUS = re.compile(r"\s(?:V/?s\.?|VS\.?|Versus|VERSUS|-vs-)\s", re.I)
ROLE = re.compile(r"\b(petitioners?|plaintiffs?|appe\w{3,8}|complainants?|respondents?|defendants?|accused|"
                  r"opposite part(?:y|ies))\b.*", re.I | re.S)  # appe\w{3,8}: Appellant and the common typo Appeallants
DATE_NUMERIC = re.compile(r"\b(\d{1,2})[./-](\d{1,2})[./-](\d{4})\b")
DATE_DAY_MONTH = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:day\s+of\s+)?([A-Za-z]{3,9})[ ,.]*(\d{4})\b")
DATE_MONTH_DAY = re.compile(r"\b([A-Za-z]{3,9})\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b")
AADHAAR = re.compile(r"\b[2-9]\d{3}\s\d{4}\s\d{4}\b")
PAN = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")


def squash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip(" .,:;-_/‌")


def classify_document(head: str, file_name: str) -> str:
    """What kind of document this is, from its heading first and its file name second."""
    for source in (head[:HEAD_CHARS].lower(), file_name.lower()):
        for kind, pattern in DOCUMENT_TYPES:
            if re.search(pattern, source):
                return kind
    return "other"


def petition_title(head: str, file_name: str) -> tuple:
    """(title, where it came from): the heading line of the first page, else the file name."""
    lines = [squash(line) for line in head[:HEAD_CHARS].splitlines() if squash(line)]
    for line in lines[:25]:
        if 4 <= len(line) <= 150 and TITLE_WORDS.search(line) and not COURT.search(line):
            return line, "heading"
    stem = squash(re.sub(r"[_]+", " ", file_name.rsplit(".", 1)[0]))
    return (stem, "file_name") if stem else (None, None)


def case_numbers(text: str) -> List[str]:
    found: List[str] = []
    for prefix, number, year in CASE_NUMBER.findall(text[:SCAN_CHARS]):
        year = year if len(year) == 4 else ("19" if int(year) >= 50 else "20") + year
        short = re.sub(r"[\s.]", "", prefix).upper()
        label = f"{short} {number}/{year}"
        if label not in found:
            found.append(label)
    return found[:3]


def court_name(text: str) -> Optional[str]:
    match = COURT.search(text[:HEAD_CHARS])
    return squash(match.group(1))[:100] if match else None


def clean_party(text: str) -> Optional[str]:
    name = squash(ROLE.sub("", text).replace("\n", " "))
    name = re.sub(r"^[\W\d_]+", "", name)
    return name[:100] if len(name) >= 4 and sum(c.isalpha() for c in name) >= 4 else None


NAME_END = re.compile(r",|\s(?:S/o|D/o|W/o|C/o|aged|residing|son of|daughter of|wife of)\b|\.{2,}|…", re.I)
TITLES = re.compile(r"^(?:\d+[.)]\s*)?(?:Thiru\.?|Tmt\.?|Mr\.?|Mrs\.?|Ms\.?|Dr\.?|Selvi\.?)\s+", re.I)
ADDRESS_WORDS = re.compile(r"\b(dist|district|pin|road|street|nagar|taluk|village|post|no\.)\b|\d{3,}", re.I)
STOP_LINE = re.compile(r"^(?:in the |before the )", re.I)


def party_name(block: str) -> Optional[str]:
    """The name at the start of a party block ('S. Manikandan, S/o. Subramani, residing at ...'), or None when
    what is there looks like an address instead (an empty field is better than a wrong one)."""
    name = NAME_END.split(squash(ROLE.sub("", block)), maxsplit=1)[0]
    name = squash(TITLES.sub("", re.sub(r"^\d+[.)]\s*", "", squash(name))))
    if len(name) < 4 or len(name) > 80 or sum(c.isalpha() for c in name) < 4 or ADDRESS_WORDS.search(name):
        return None
    return name


def party_block(lines: List[str], before: bool) -> List[str]:
    """The lines of one party's paragraph next to 'Vs': going up (or down) until the court line, a case number, the
    heading, a blank line, or six lines."""
    block: List[str] = []
    for line in (reversed(lines) if before else lines):
        if not squash(line) or CASE_NUMBER.search(line) or COURT.search(line) or STOP_LINE.match(squash(line)):
            if block:
                break
            continue
        block.append(line)
        if len(block) >= 6 or (not before and ROLE.search(line) and re.search(r"respondent|defendant|accused", line, re.I)):
            break
    return block[::-1] if before else block


def party_from_lines(lines: List[str], last: bool) -> Optional[str]:
    return party_name(" ".join(party_block(lines, before=last)))


def parties(head: str, file_name: str) -> Dict[str, Optional[str]]:
    """Petitioner and respondent from 'A ... Petitioner Vs B ... Respondent', or from a 'A vs B' file name."""
    text = head[:HEAD_CHARS]
    split = VERSUS.search(text)
    if split:
        petitioner = party_from_lines(text[max(0, split.start() - 300):split.start()].splitlines(), last=True)
        respondent = party_from_lines(text[split.end():split.end() + 300].splitlines(), last=False)
        if petitioner and respondent:
            return {"petitioner": petitioner, "respondent": respondent}
    match = re.search(r"(.+?)\s+(?:vs|v/s|versus)\.?\s+(.+?)(?:[_.]|$)", file_name.rsplit(".", 1)[0], re.I)
    if match:
        petitioner, respondent = clean_party(match.group(1).split("_")[-1]), clean_party(match.group(2))
        if petitioner and respondent:
            return {"petitioner": petitioner, "respondent": respondent}
    return {"petitioner": None, "respondent": None}


def valid_date(year: int, month: int, day: int) -> Optional[str]:
    try:
        return date(year, month, day).isoformat() if MIN_YEAR <= year <= MAX_YEAR else None
    except ValueError:
        return None


def document_date(text: str) -> Optional[str]:
    """The first plausible date (dd.mm.yyyy, '23rd day of January 2024', 'January 23, 2024') near the top."""
    text = text[:SCAN_CHARS]
    candidates = []
    for pattern, order in ((DATE_NUMERIC, "dmy"), (DATE_DAY_MONTH, "dMy"), (DATE_MONTH_DAY, "Mdy")):
        for match in pattern.finditer(text):
            a, b, c = match.groups()
            if order == "dmy":
                value = valid_date(int(c), int(b), int(a))
            elif order == "dMy":
                value = valid_date(int(c), MONTHS.get(b[:3].lower(), 0), int(a))
            else:
                value = valid_date(int(c), MONTHS.get(a[:3].lower(), 0), int(b))
            if value:
                candidates.append((match.start(), value))
    return min(candidates)[1] if candidates else None


def folder_facts(folder_path: str) -> Dict[str, object]:
    parts = [p for p in re.split(r"[\\/]+", folder_path or "") if p]
    return {"folder_parts": parts, "client_folder": parts[2] if len(parts) > 2 else None,
            "case_folder": parts[-1] if parts else None}


def extract_document_facts(pages: List[str], file_name: str, folder_path: str) -> Dict[str, object]:
    """Facts about the whole document, from its first pages, file name and folder."""
    text = "\n".join(pages[:2])
    numbers = case_numbers(text)
    title, title_source = petition_title(pages[0] if pages else "", file_name)
    # The heading names the document ("PETITION FILED UNDER ..."); a later mention of "affidavit" must not win.
    kind = classify_document(title, "") if title_source == "heading" else "other"
    if kind == "other":
        kind = classify_document(pages[0] if pages else "", file_name)
    facts: Dict[str, object] = {
        "document_type": kind,
        "petition_title": title,
        "petition_title_source": title_source,
        "case_numbers": numbers,
        "case_number": numbers[0] if numbers else None,
        "case_year": int(numbers[0].rsplit("/", 1)[1]) if numbers else None,
        "court": court_name(text),
        "document_date": document_date(text) or document_date(folder_path or ""),
        **parties(text, file_name),
        **folder_facts(folder_path),
    }
    return facts


def chunk_facts(content: str) -> Dict[str, object]:
    """Facts about one chunk from its own text: language, table, and personal ID numbers (so they can be redacted)."""
    letters = [c for c in content if c.isalpha()]
    tamil = sum(1 for c in letters if is_tamil(c)) / len(letters) if letters else 0.0
    language = "tamil" if tamil >= 0.6 else "english" if tamil <= 0.05 else "mixed"
    table_lines = sum(1 for line in content.splitlines() if line.count(" | ") >= 2)
    flags = [name for name, pattern in (("aadhaar_number", AADHAAR), ("pan_number", PAN)) if pattern.search(content)]
    return {"language": language, "has_table": table_lines >= 2, "id_number_flags": flags}
