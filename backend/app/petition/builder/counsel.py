"""Lawyers and postal addresses in a petition. Lawyers differ in every petition, so the petitioner's counsel and the
respondent's counsel are never template wording: their names, Bar Council numbers and firm addresses become placeholders.
Addresses written one piece per line (door number, street, village, post, taluk, district, pincode) become one placeholder.
Split out of names.py, which finds people, relations and places."""
import re
from dataclasses import dataclass

from app.petition.builder.detect import Found


COUNSEL_LINE = re.compile(r"M/s\.?\s*(?P<name>[^()\n]+?)\s*\((?P<enrol>[^)\n]+)\)\s*,\s*(?P<firm>[^,\n]+?)\s*,\s*(?P<address>[^\n]+)")


def counsel_facts(text: str, role: str = "advocate") -> list[Found]:
    """'M/s. Name (Ms/123/2010), Firm, Address' as four facts: advocate, enrolment, firm and firm address."""
    out: list[Found] = []
    for match in COUNSEL_LINE.finditer(text):
        for group, kind in (("name", "person_name"), ("enrol", "enrolment"), ("firm", "firm_name"), ("address", "address")):
            out.append(Found(match.start(group), match.end(group), kind, role, 0.85))
    return out


# Lawyers differ in every petition, so they are never template wording. 'advocate' is the petitioner's counsel (the
# filing lawyer, the names the v1.2 template already uses); 'respondent_advocate' is the other side's counsel.
ADVOCATE_HEADER = re.compile(r"(?:counsel|advocates?|vakils?)s?\s+(?:for|of)\s+(?:the\s+)?(?P<en>petitioners?|respondents?)|"
                             r"(?P<ta>எதிர்\s*மனுதாரர்|மனுதாரர்)\s*(?:தரப்பு|சார்பில்|சார்பாக)\s*(?:வழக்கறிஞர்|வக்கீல்)", re.I)
ENROL_IN_BRACKETS = re.compile(r"\(\s*(?P<enrol>(?:M\s*[./]?\s*S|M\.?D|TN)\s*[./]\s*\d{1,6}\s*/\s*(?:19|20)\d{2})\s*\)", re.I)
FIRM_ADDRESS_LINE = re.compile(r"^\s*(?:Advocates?|Counsel|வழக்கறிஞர்கள்|வழக்கறிஞர்)\s*[,:\-]\s*(?P<address>\S[^\n]*?)[\s,.]*$", re.I)
M_S_PREFIX_ANYWHERE = re.compile(r"\bM/s\.?\s*", re.I)
MAX_ADVOCATE_NAME_CHARS = 90  # a name with its degrees, such as "A.KUMARAN,M.B.A.,LL.B."
MAX_DEGREE_LINE_CHARS = 110
# Academic and law degrees written after an advocate's name (B.A., M.B.A., LL.B(HONS)., B.Sc., M.S.W. ...).
DEGREE = re.compile(r"(?<![A-Za-z])(?:B\.?\s?A|M\.?\s?A|B\.?\s?L|M\.?\s?L|LL\.?\s?B|LL\.?\s?M|B\.?\s?E|B\.?\s?Tech|"
                    r"M\.?\s?B\.?\s?A|M\.?\s?S\.?\s?W|B\.?\s?Sc|M\.?\s?Sc|B\.?\s?Com|M\.?\s?Com|M\.?\s?Phil|Ph\.?\s?D)"
                    r"(?![A-Za-z])\.?(?:\s*\(\s*HONS\s*\)\.?)?")


# Postal addresses written one piece per line ('Door No. 5, North Street,' / 'Anbu Nagar, Melur,' / 'Salem District - 636001.').
POSTAL_CUE = re.compile(r"அஞ்சல்|வட்டம்|மாவட்டம்|கதவு\s*எண்|தெரு|வீதி|சந்து|குறுக்கு|பேட்டை|சாலை|நகர்|காலனி|கிராமம்|"
                        r"\b(?:Taluk|Taluka|District|Street|Road|Nagar|Colony|Village|Door\s*No|Cross|Lane)\b|"
                        # 'Post' is an address word only as 'Oakpet Post,' (a name, then Post, then a comma): never 'post the marriage'
                        r"(?-i:\b[A-Z][A-Za-z]+\s+(?:Post|POST)\s*[,.](?!\w))|(?<!\d)[1-9]\d{2}\s?\d{3}(?!\d)", re.I)
NOT_POSTAL = re.compile(r"district\s+(?:court|judge|munsif|magistrate)|principal\s+district|மாவட்ட\s*(?:நீதிமன்ற|முதன்மை|நீதிபதி)|"
                        r"\bcourt\b|நீதிமன்ற|\bhon'?ble\b|கனம்|\bsection\b|\bact\b|சட்டம்|\bpetition|"
                        r"வயது|\baged?\b|\bS/o|\bW/o|\bD/o|க/பெ|த/பெ|வசித்து|\bresiding\b|விலாசத்தில்|முகவரியில்", re.I)  # a person's line
# '--- மனுதாரர்', '---- Petitioner / Accused', or a label cut at a line end ('---- Respondent /')
ADDRESS_OWNER_LABEL = re.compile(r"\s*[-–—]{1,6}\s*(?P<role>எதிர்\s*மனுதாரர்|மனுதாரர்|பிரதிவாதி|வாதி|Petitioner|Respondent|Plaintiff|"
                                 r"Defendant|Appellant|Complainant|Accused)"
                                 r"(?:\s*/\s*(?:[A-Za-z ]{2,30})?)?\s*\.?\s*$", re.I)
INITIALS_LINE = re.compile(r"^\s*(?:[A-Z]\.){1,2}[A-Z]\.?\s*$")  # 'R.A' under 'Counsel for the Petitioner': a lawyer's initials
POSTAL_MAX_CHARS, POSTAL_MAX_WORDS = 140, 22
GAP_LINE_MAX_CHARS, GAP_LINE_MAX_WORDS = 60, 6  # a village line with no cue between two address lines


@dataclass(frozen=True)
class PostalLine:
    found: Found
    group: str  # the run's first line: every line of one address gets the same variable, so the lines collapse into one


def _is_postal(text: str) -> bool:
    line = ADDRESS_OWNER_LABEL.sub("", text.strip())  # the '--- Petitioner' label at the end is not part of the address
    return 3 <= len(line) <= POSTAL_MAX_CHARS and len(line.split()) <= POSTAL_MAX_WORDS and bool(POSTAL_CUE.search(line)) \
        and not NOT_POSTAL.search(line)


is_postal_line = _is_postal  # public name: the leak check and the party lines use it too

# An address written inside a sentence: 'at No. 515, Main Road, Anbu Nagar, Chennai - 600 001'. It starts at the door number
# and runs over up to five comma-separated capitalised pieces (a lowercase word such as 'and' ends it).
INLINE_ADDRESS = re.compile(r"\b(?:No|Door\s*No|Plot\s*No|Flat\s*No)\.?\s*\d[\w/-]*\s*,\s*"
                            r"(?:[A-Z][A-Za-z.']*(?:\s+[A-Z][A-Za-z.']*){0,3}\s*,?\s*){1,5}(?:[-–]\s*\d{3}\s?\d{3})?")


# 'Full address : 4/5, Gandhi street, Oakpet Post,' as a table row or a form field: the whole value is the address.
ADDRESS_FIELD = re.compile(r"(?:\bfull\s+|\bpostal\s+|\bpermanent\s+|\bpresent\s+)?\baddress(?:\s+of\s+[A-Za-z ]{1,30}?)?(?:\s*(?:\||:|-|–))+\s*"
                           r"(?P<value>[^\n|]{6,200})|முகவரி(?:\s*(?:\||:|-|–))+\s*(?P<ta>[^\n|]{6,200})", re.I)
# A place named before 'District' or 'Taluk' ('Greenfield District', 'பசுமை மாவட்டம்'): the name is a place fact.
DISTRICT_OR_TALUK = re.compile(r"(?-i:\b(?P<en>[A-Z][A-Za-z]{2,}(?:\s+[A-Z][A-Za-z]{2,})?)\s+(?:District|Taluk|Taluka)\b)|"
                               r"(?P<ta>[஀-௿]{3,})\s+(?:மாவட்டம்|வட்டம்)")
NOT_A_PLACE_NAME = {"principal", "district", "sessions", "family", "sub", "additional", "chief", "civil", "criminal", "revenue", "state",
                    "hon", "honble", "the", "this", "that", "said", "same", "above", "such", "any", "our", "your", "his", "her", "their",
                    "இந்த", "மேற்படி", "அதே", "மேற்கண்ட", "அந்த", "எந்த", "அதன்", "இதன்"}


def labelled_address_facts(text: str) -> list[Found]:
    """The value of an 'Address : ...' field (English or Tamil), whole."""
    found = []
    for match in ADDRESS_FIELD.finditer(text):
        group = "value" if match.group("value") else "ta"
        start, end = match.start(group), match.end(group)
        while end > start and text[end - 1] in " ,.;":
            end -= 1
        if end - start >= 6:
            found.append(Found(start, end, "address", "", 0.75))
    return found


def district_taluk_facts(text: str) -> list[Found]:
    """The place name in front of 'District' or 'Taluk' (not 'Principal District', 'Family' ...)."""
    found = []
    for match in DISTRICT_OR_TALUK.finditer(text):
        group = "en" if match.group("en") else "ta"
        name = match.group(group)
        if name.lower().split()[0] not in NOT_A_PLACE_NAME and name.lower() not in NOT_A_PLACE_NAME:
            found.append(Found(match.start(group), match.end(group), "place", "", 0.7))
    return found


def inline_address_facts(text: str) -> list[Found]:
    """Addresses that sit inside a sentence rather than on their own lines."""
    found = []
    for match in INLINE_ADDRESS.finditer(text):
        end = match.end()
        while end > match.start() and text[end - 1] in " ,":
            end -= 1
        if end - match.start() >= 12:
            found.append(Found(match.start(), end, "address", "", 0.7))
    return found


def postal_line_facts(texts: list[str], counsel_roles: list[str]) -> dict[int, PostalLine]:
    """Address lines of one section: index -> the line as one address fact. A run of lines ending '--- மனுதாரர்' is the
    petitioner's address ('--- எதிர்மனுதாரர்' the respondent's); a run right after 'Advocates, ...' is the firm's address."""
    firm = [bool(FIRM_ADDRESS_LINE.match(t)) for t in texts]
    postal = [_is_postal(t) and not firm[i] for i, t in enumerate(texts)]
    for i in range(1, len(texts) - 1):
        line = texts[i].strip()
        if not postal[i] and not firm[i] and postal[i - 1] and postal[i + 1] and line.endswith(",") \
                and len(line) <= GAP_LINE_MAX_CHARS and len(line.split()) <= GAP_LINE_MAX_WORDS:
            postal[i] = True
    out: dict[int, PostalLine] = {}
    i = 0
    while i < len(texts):
        if not postal[i]:
            i += 1
            continue
        end = i
        while end + 1 < len(texts) and postal[end + 1]:
            end += 1
        label = ADDRESS_OWNER_LABEL.search(texts[end])
        if label:
            # the second party (respondent, defendant, accused) or the first (petitioner, plaintiff, appellant, complainant)
            role = "respondent" if label.group("role").lower().startswith(("respondent", "defendant", "accused", "எதிர்", "பிரதி")) \
                else "petitioner"
        else:
            role = counsel_roles[i] if i > 0 and firm[i - 1] else ""
        group = ""
        for j in range(i, end + 1):
            line = texts[j]
            start = len(line) - len(line.lstrip())
            owner = ADDRESS_OWNER_LABEL.search(line) if j == end else None
            stop = owner.start() if owner else len(line)
            stop = len(line[:stop].rstrip(" ,.;"))
            if stop - start >= 3:
                group = group or line[start:stop]
                out[j] = PostalLine(Found(start, stop, "address", role, 0.8), group)
        i = end + 1
    return out


def advocate_header_role(text: str) -> str:
    """'Counsel for the Respondent' or 'மனுதாரர் தரப்பு வழக்கறிஞர்கள்' tells whose lawyers the lines below are; '' if not a header."""
    match = ADVOCATE_HEADER.search(text)
    if not match:
        return ""
    side = (match.group("en") or match.group("ta")).lower()
    return "respondent_advocate" if side.startswith(("respondent", "எதிர்")) else "advocate"


def advocate_line_facts(text: str, role: str, in_block: bool = False) -> list[Found]:
    """One line of a counsel block. 'NAME, degrees, (M/S.905/1999),' gives the name and the enrolment number;
    'Advocates, <address>' gives the firm address; a lawyer's bare initials ('R.A') give a name once a 'Counsel for ...'
    heading has been seen. Anything else gives nothing."""
    if COUNSEL_LINE.search(text):  # 'M/s. Name (enrolment), Firm, Address' on one line: counsel_facts reads it
        return []
    if in_block and INITIALS_LINE.match(text):
        start = len(text) - len(text.lstrip())
        return [Found(start, len(text.rstrip()), "person_name", role, 0.75)]
    enrol = ENROL_IN_BRACKETS.search(text)
    if enrol:
        prefix = M_S_PREFIX_ANYWHERE.search(text[:enrol.start()])
        start = prefix.end() if prefix else 0
        name = text[start:enrol.start()].rstrip(" ,.")
        found = [Found(enrol.start("enrol"), enrol.end("enrol"), "enrolment", role, 0.9)]
        # a name is a short run in front of the number; a whole sentence in front of it is not a name
        if 3 <= len(name) <= MAX_ADVOCATE_NAME_CHARS and re.search(r"[A-Za-z஀-௿]{2}", name):
            found.append(Found(start, start + len(name), "person_name", role, 0.9))
        return found
    degrees = list(DEGREE.finditer(text))
    if degrees and len(text) <= MAX_DEGREE_LINE_CHARS:  # cover-page copies list 'NAME, degrees,' with no enrolment number
        prefix = M_S_PREFIX_ANYWHERE.search(text[:degrees[0].start()])
        start = prefix.end() if prefix else 0
        lead = text[start:degrees[0].start()].strip(" ,.")
        if 3 <= len(lead) <= 60 and re.match(r"[A-Z஀-௿]", lead):
            return [Found(start, degrees[-1].end(), "person_name", role, 0.85)]
    firm = FIRM_ADDRESS_LINE.match(text)
    if firm and len(firm.group("address")) > 4:
        return [Found(firm.start("address"), firm.end("address"), "address", role, 0.85)]
    return []
