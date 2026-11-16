"""Finds people's names, relations and addresses, in English and Tamil. Names are the hardest facts to spot, so
three sources are used: a title in front (Thiru, Mr., திரு), a relation marker (S/o, W/o, க/பெ), and the firm's
own sentence shapes in party blocks. Names found once are then removed everywhere else in registry.py."""
import re
from dataclasses import dataclass

from app.petition.builder.detect import Found
from app.petition.builder.textutil import TAMIL_LETTER

TOKEN = re.compile(rf"[A-Z][A-Za-z]*\.?|[{TAMIL_LETTER}]+\.?")
STOP_EN = {"s/o", "d/o", "w/o", "c/o", "h/o", "aged", "age", "residing", "resident", "hindu", "christian", "muslim",
           "and", "vs", "versus", "petitioner", "respondent", "the", "a", "an", "by", "of", "at", "in", "on", "from",
           "who", "that", "this", "hereinafter", "called", "referred", "married", "wife", "husband", "son", "daughter",
           "i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x"}  # the last row: roman-numeral headings are not names
STOP_TA = {"என்ற", "என்பவர்", "என்பவரின்", "என்பவருடன்", "வயது", "வயதுடைய", "சுமார்", "அவர்கள்", "அவர்களின்", "அவர்களுக்கு",
           "மற்றும்", "மனுதாரர்", "எதிர்மனுதாரர்", "வசித்து", "வரும்", "குமாரர்", "குமாரத்தி", "மனைவி", "கணவர்", "மகன்",
           "மகள்", "இந்து", "கிறிஸ்தவ", "இஸ்லாமிய", "ஆகிய", "இவர்", "அவர்", "இடம்", "எதிர்", "என்னும்"}
# A Tamil title must be a whole word: 'திரு' alone, never the start of 'திருமணம்' (marriage).
# A title may be written with or without a space after it ('Mr. Ramesh', 'Mr.Ramesh'); take_name needs a capital letter next.
TITLE = re.compile(r"\b(?:Thirumathi|Thiru|Tmt|Selvi|Mrs|Mr|Ms|Miss|Dr|Sri|Shri|Smt)\.?\s*|"
                   r"(?<![஀-௿])(?:திருமதி|திரு|செல்வி|செல்வன்)(?:\.\s*|\s+)")
RELATION = re.compile(r"\b(?:S/o|D/o|W/o|C/o|H/o|son\s+of|daughter\s+of|wife\s+of|husband\s+of)\.?\s*|(?:க/பெ|த/பெ|மு/பெ|ம/பெ)\.?\s*", re.I)
ROLE_WORDS = re.compile(r"\b(?:Petitioners?|Respondents?|Plaintiffs?|Defendants?|Complainants?|Appellants?)\b|எதிர்மனுதாரர்|மனுதாரர்|பிரதிவாதி|வாதி", re.I)
ADDRESS_CUE = re.compile(r"(?:residing\s+at|resident\s+of|R/o\.?|permanently\s+residing\s+at|having\s+address\s+at)\s*:?\s*", re.I)
SENTENCE_END = re.compile(r"(?<=[a-z0-9\)])\.\s+(?=[A-Z])|\.{3,}|…|\n|;|(?i:\bhereinafter\b|\baged\b|\bage\b)")
NOT_ADDRESS = re.compile(r"^(?:the\s+address|above|as\s+above|the\s+same|his|her|their|the\s+place|within|its)\b", re.I)
LOCALITY_TA = re.compile(r"(?:இருப்பிடமான|எல்லைக்குட்பட்ட)\s+(?P<place>.+?)\s+வசித்து")
VERIFIED_AT = re.compile(rf"(?:verified|signed|executed|affirmed)\s+at\s+(?P<value>[A-Z][A-Za-z .]{{2,40}}?|[{TAMIL_LETTER}]+)(?=\s+(?:on|this|dated)\b|[,.]|$)", re.I)
# The firm's Tamil sentence shapes (see the divorce template): "<address> என்ற விலாசத்தில் வசித்து வரும் <relation> சுமார் N வயதுடைய <name>"
TA_ADDRESS = re.compile(r"(?:^|\n|\.\s)([^\n.]*?\d[^\n]*?|[^\n]{8,}?)\s+(?:என்ற|என்னும்)\s+(?:விலாசத்தில்|முகவரியில்)")
ROMAN_HEADING = re.compile(rf"\s*[IVX]{{1,5}}[.)]\s*[A-Za-z{TAMIL_LETTER}]+\s*[:\-]+\s*")
MARRIAGE_PLACE_TA = re.compile(r"(?<=\d)\s*அன்று\s+(?P<place>.+?)\s+(?=இரு\s*வீட்டு|இந்து\s*சாஸ்|முன்னிலையில்|சீரும்)")
MARRIAGE_PLACE_EN = re.compile(r"(?:solemni[sz]ed|performed|held|celebrated)\b(?:[^.;]|(?<=\d)\.(?=\d)){0,60}?\b(?:at|in)\s+(?P<place>[A-Z][^.;]{3,90}?)"
                               r"(?=\s+(?:according|as\s+per|in\s+the\s+presence|on\b|and\b|by\b|with\b)|[.;]|$)")
TA_RELATION = re.compile(r"வசித்து\s+வரும்\s+(.+?)\s+(?:சுமார்|வயதுடைய)")
TA_NAME_AFTER_AGE = re.compile(r"வயதுடைய\s+")


def take_name(text: str, pos: int, max_tokens: int = 4) -> tuple[int, int] | None:
    """The run of name words that starts at pos, as (start, end), or None if there is no name there."""
    spans: list[tuple[int, int]] = []
    i = pos
    while len(spans) < max_tokens:
        match = TOKEN.match(text, i)
        if not match:
            break
        word = match.group().rstrip(".")
        is_initial = len(word) == 1 and match.group().endswith(".")  # 'A.' is an initial, not the word 'a'
        if (word.lower() in STOP_EN and not is_initial) or word in STOP_TA:
            break
        if text[match.start() + len(word):match.start() + len(word) + 1] == "/":  # 'S/o', 'W/o': a relation marker, not a name
            break
        end = match.start() + len(word) + (1 if len(word) == 1 and match.group().endswith(".") else 0)
        spans.append((match.start(), end))
        initial = len(word) == 1 and match.group().endswith(".")
        if text[end:end + 1] == ".":
            end += 1
        if initial and text[end:end + 1].isupper():  # initials joined to the name: 'A.Ramesh', 'K.S.Kumar'
            i = end
            continue
        if text[end:end + 1] != " ":
            break
        i = end + 1
    if not spans or max(e - s for s, e in spans) < 2:
        return None
    return spans[0][0], spans[-1][1]


def find_people(text: str, role: str = "") -> list[Found]:
    """Names that follow a title (Thiru, Mr., திரு) or a relation marker (S/o, W/o, க/பெ)."""
    found: list[Found] = []
    for pattern in (TITLE, RELATION):
        for match in pattern.finditer(text):
            span = take_name(text, match.end())
            if span:
                found.append(Found(span[0], span[1], "person_name", role, 0.85))
    return found


def _relation_fragments(text: str, role: str) -> list[Found]:
    """'W/o. Karthik' or 'க/பெ. கார்த்திக்' as one fact, so the relation and the name are kept together."""
    out = []
    for match in RELATION.finditer(text):
        span = take_name(text, match.end())
        if span:
            out.append(Found(match.start(), span[1], "parentage", role, 0.85))
    return out


def find_addresses(text: str, role: str = "") -> list[Found]:
    """An address that follows a cue ('residing at ...') or precedes the Tamil 'என்ற விலாசத்தில்'."""
    found: list[Found] = []
    for cue in ADDRESS_CUE.finditer(text):
        end_match = SENTENCE_END.search(text, cue.end())
        end = min(end_match.start() if end_match else len(text), cue.end() + 240)
        stripped = text[cue.end():end].rstrip(" ,.")
        if len(stripped) > 5 and not NOT_ADDRESS.match(stripped):
            found.append(Found(cue.end(), cue.end() + len(stripped), "address", role, 0.85))
    for match in TA_ADDRESS.finditer(text):
        start, end = match.span(1)
        heading = ROMAN_HEADING.match(text[start:end])  # 'II. எதிர்மனுதாரர்:- ' in front of the address is not part of it
        start += heading.end() if heading else 0
        if end - start > 5:
            found.append(Found(start, end, "address", role, 0.8))
    return found


def party_facts(text: str, role: str) -> list[Found]:
    """Facts in a paragraph that describes one party (name, relation, age, address, in the firm's sentence shapes)."""
    found = _relation_fragments(text, role) + find_addresses(text, role)
    relation = TA_RELATION.search(text)
    if relation and not any(f.start < relation.end(1) and relation.start(1) < f.end for f in found):
        found.append(Found(relation.start(1), relation.end(1), "parentage", role, 0.8))
    after_age = TA_NAME_AFTER_AGE.search(text)
    if after_age:
        span = take_name(text, after_age.end())
        if span:
            found.append(Found(span[0], span[1], "person_name", role, 0.85))
    if not found or not any(f.kind == "person_name" for f in found):
        lead = take_name(text, _lead_start(text))
        if lead and lead[1] - lead[0] >= 3 and not NOT_A_NAME_LEAD.match(text[lead[0]:]) and ROLE_WORDS.search(text):
            # a party line such as "P. Revathi, W/o. Karthik ... Petitioner" (but not 'Cr.No.91 / 2024 ---- Respondent')
            found.append(Found(lead[0], lead[1], "person_name", role, 0.75))
    for person in find_people(text, role):
        if not any(f.start <= person.start < f.end for f in found):
            found.append(person)
    return sorted(found, key=lambda f: f.start)


LABELLED_PLACE = re.compile(rf"(?:^|\n)\s*(?:Place|இடம்)\s*[:\-]\s*(?P<value>[A-Za-z{TAMIL_LETTER}][A-Za-z{TAMIL_LETTER} .]{{1,60}})", re.I)
# The court's name can hold digits and hyphens ('JUDICIAL MAGISTRATE NO-1 AT SALEM'), so anything may sit between 'court' and the separator.
COURT_CITY = re.compile(rf"(?:court|நீதிமன்றம்)[^\n]{{0,90}}?\s*(?:,|\bat\b|-|:)\s*(?P<city>[A-Za-z{TAMIL_LETTER}][A-Za-z{TAMIL_LETTER} .]{{2,40}}?)\s*$", re.I | re.M)


def labelled_places(text: str) -> list[Found]:
    """'Place : Chennai' or 'இடம் : சென்னை' in a verification or signature block."""
    found = [Found(m.start("value"), m.end("value"), "place", "signing", 0.85) for m in LABELLED_PLACE.finditer(text)]
    return found + [Found(m.start("value"), m.end("value"), "place", "signing", 0.8) for m in VERIFIED_AT.finditer(text)]


def marriage_place(text: str) -> list[Found]:
    """'solemnized at <hall, town> according to ...' or 'அன்று <hall, town> இரு வீட்டு ...' in a clause about the marriage."""
    if not re.search(r"marriage|solemni|wedding|திருமண", text, re.I):
        return []
    return [Found(m.start("place"), m.end("place"), "place", "marriage", 0.8)
            for pattern in (MARRIAGE_PLACE_EN, MARRIAGE_PLACE_TA) for m in pattern.finditer(text)]


def residence_locality(text: str) -> list[Found]:
    """'... இருப்பிடமான <locality> வசித்து ...': where the petitioner lives, used to show the court's territorial limits."""
    return [Found(m.start("place"), m.end("place"), "place", "locality", 0.75) for m in LOCALITY_TA.finditer(text)]


POLICE_STATION = re.compile(r"(?P<name>[A-Z][A-Za-z.]*(?:\s+[A-Z][A-Za-z.]*){0,2}?(?:\s+(?:Township|Town|Taluk|All\s+Women))?)\s+"
                            r"(?:P\.?\s?S\.?|Police\s+Station)\b")
NAME_BEFORE_AGE = re.compile(r"(?P<name>[A-Z][A-Za-z.]+(?:\s+[A-Z][A-Za-z.]+){0,3})\s*\(\s*(?:age|aged)\s*:?\s*\d{1,3}\s*\)")
NOT_A_NAME_LEAD = re.compile(r"(?:Cr|Crl|No|Nos|Vs|S\.?H\.?O)\b", re.I)  # abbreviations that can start a party line
POLICE_STATION_TA = re.compile(rf"(?P<name>[{TAMIL_LETTER}]+)\s+காவல்\s*நிலைய")


def named_with_age(text: str) -> list[Found]:
    """'Arjun Velan (age 33)': a name written with its age in brackets needs no title or relation word."""
    return [Found(m.start("name"), m.end("name"), "person_name", "", 0.8) for m in NAME_BEFORE_AGE.finditer(text)]


def police_station_facts(text: str) -> list[Found]:
    """The town in 'Hillpur Township PS' or a Tamil 'காவல் நிலையம்': the police station is a case fact (police_station)."""
    return [Found(m.start("name"), m.end("name"), "police_station", "", 0.8)
            for pattern in (POLICE_STATION, POLICE_STATION_TA) for m in pattern.finditer(text)]


def court_city(text: str) -> list[Found]:
    """The place at the end of a court-heading line, such as 'IN THE COURT OF THE SUB JUDGE, CHENNAI'."""
    return [Found(m.start("city"), m.end("city"), "place", "court", 0.8) for m in COURT_CITY.finditer(text)]


def _lead_start(text: str) -> int:
    """Skips a serial number such as '1.' or '(1)' at the start of a party line."""
    match = re.match(r"\s*(?:\(?\d{1,2}[.)]\s*)?", text)
    return match.end() if match else 0
