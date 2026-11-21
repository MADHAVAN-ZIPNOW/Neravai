"""Fixed lists for deterministic rewriting: obvious abbreviations and obvious misspellings of legal words. Nothing outside these lists is
ever added to a query by the rules, and the safety check accepts an entity only if the question or one of these expansions names it."""
import re

ABBREVIATIONS = {"hc": "High Court", "dt": "dated", "dtd": "dated", "u/s": "under section", "w.r.t": "with respect to", "govt": "government",
                 "dept": "department", "addl": "additional", "wp": "writ petition", "jdgmt": "judgment", "advt": "advocate"}
CASE_PREFIXES = {"wp"}  # "WP 1234/2024", "W.P. No. 5": there the abbreviation is part of a case number and stays as written
NUMBER_FOLLOWS = re.compile(r"\.?\s*(?:no\.?\s*)?\d", re.I)
ABBREVIATION = re.compile(r"(?<![\w/.])(" + "|".join(re.escape(a) for a in sorted(ABBREVIATIONS, key=len, reverse=True)) + r")\.?(?![\w/])", re.I)
SPELLING = {"judgement": "judgment", "judgements": "judgments", "petiton": "petition", "petion": "petition", "respondant": "respondent",
            "encrochment": "encroachment", "encroachement": "encroachment", "afidavit": "affidavit", "affidavid": "affidavit",
            "plaintif": "plaintiff", "defendent": "defendant", "adjurned": "adjourned", "recieved": "received", "seperate": "separate",
            "commision": "commission", "mandamas": "mandamus", "injuction": "injunction"}
MISSPELLED = re.compile(r"\b(" + "|".join(SPELLING) + r")\b", re.I)


def _expand_one(match: re.Match) -> str:
    word = match.group(1).lower()
    if word in CASE_PREFIXES and NUMBER_FOLLOWS.match(match.string, match.end(1)):
        return match.group(0)
    return ABBREVIATIONS[word]


def expand(text: str) -> str:
    """Abbreviations expanded and misspellings corrected; nothing else changes."""
    text = ABBREVIATION.sub(_expand_one, text)
    return MISSPELLED.sub(lambda m: SPELLING[m.group(1).lower()], text)
