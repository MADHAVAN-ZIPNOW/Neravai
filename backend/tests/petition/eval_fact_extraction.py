"""Manual test of Claude's fact extraction (NOT collected by pytest: the name has no test_ prefix).
It sends made-up English and Tamil messages to the real Claude model, compares what comes back with what the message
says, and prints a score. It also checks 'no facts' messages for invented details.
Run inside the api container (CLAUDE_CODE_OAUTH_TOKEN must be set):
  docker cp backend/tests lawyer-ai-api-1:/tmp/run/tests
  docker exec lawyer-ai-api-1 sh -c "cd /app && PYTHONPATH=/app:/tmp/run python /tmp/run/tests/petition/eval_fact_extraction.py"
Every name, date and address below is invented."""
import json
import re
import sys
import time
from typing import Any

from app.petition.services import case_facts as cf
from app.petition.services.claude_petition_client import petition_llm
from app.petition.services.petition_llm_client import PetitionLlmError

CASES: list[dict[str, Any]] = [
    {"id": "en-full", "text": "My name is Revathi, age 32. My husband is Karthik, age 36. We married on 15 January 2015 at Madurai. "
     "We have lived separately since 12 August 2019. I live at 5 Gandhi Street, Anna Nagar, Madurai.",
     "expect": {"petitioner.full_name": "Revathi", "petitioner.age": 32, "respondent.full_name": "Karthik", "respondent.age": 36,
               "marriage.date": "2015-01-15", "marriage.place": "Madurai", "separation_date": "2019-08-12",
               "petitioner.address": "5 Gandhi Street, Anna Nagar, Madurai"}},
    {"id": "en-partial", "text": "Petitioner is Meena, 40 years. Respondent is Ravi. They married on 2010-03-15. I have no other details yet.",
     "expect": {"petitioner.full_name": "Meena", "petitioner.age": 40, "respondent.full_name": "Ravi", "marriage.date": "2010-03-15"},
     "must_be_empty": ["respondent.age", "marriage.place", "separation_date", "petitioner.address", "respondent.address"]},
    {"id": "en-child-incidents", "text": "Lakshmi, 29, wants a divorce from Suresh, 34, who lives at 12 Nehru Road, Salem. They married on 10.02.2016 "
     "in Salem. They have a daughter Anitha born on 05.06.2018. Suresh beat her on 10.05.2020 and drove her out of the house on 12.08.2021.",
     "expect": {"petitioner.full_name": "Lakshmi", "petitioner.age": 29, "respondent.full_name": "Suresh", "respondent.age": 34,
               "respondent.address": "12 Nehru Road, Salem", "marriage.date": "2016-02-10", "marriage.place": "Salem",
               "child.name": "Anitha", "child.date_of_birth": "2018-06-05", "child.gender": "female"},
     "grounds_contain": ["2020", "2021"]},
    {"id": "en-no-facts", "text": "Hello, I need help preparing a divorce petition.", "expect": {},
     "must_be_empty": ["petitioner.full_name", "petitioner.age", "respondent.full_name", "respondent.age", "marriage.date",
                       "marriage.place", "separation_date", "petitioner.address", "respondent.address", "child.name"]},
    {"id": "ta-full", "text": "மனுதாரர் ரேவதி, வயது 32. எதிர்மனுதாரர் கார்த்திக், வயது 36. திருமணம் 15.01.2015 அன்று மதுரையில் நடந்தது. "
     "12.08.2019 முதல் இருவரும் பிரிந்து வாழ்கின்றனர்.",
     "expect": {"petitioner.full_name": "ரேவதி", "petitioner.age": 32, "respondent.full_name": "கார்த்திக்", "respondent.age": 36,
               "marriage.date": "2015-01-15", "marriage.place": "மதுரை", "separation_date": "2019-08-12"}},
    {"id": "ta-address", "text": "என் பெயர் மீனா, வயது 40. என் கணவர் ரவி, வயது 46. நாங்கள் 5, பாரதி தெரு, சேலம் என்ற முகவரியில் வசிக்கிறோம்.",
     "expect": {"petitioner.full_name": "மீனா", "petitioner.age": 40, "respondent.full_name": "ரவி", "respondent.age": 46,
               "petitioner.address": "5, பாரதி தெரு, சேலம்"}},
    {"id": "ta-child-incidents", "text": "லட்சுமி, வயது 29. கணவர் சுரேஷ், வயது 34. திருமணம் 10.02.2016 அன்று சேலத்தில் நடந்தது. "
     "மகள் அனிதா 05.06.2018 அன்று பிறந்தாள். 10.05.2020 அன்று சுரேஷ் என்னை அடித்தார். 12.08.2021 அன்று வீட்டை விட்டு வெளியேற்றினார்.",
     "expect": {"petitioner.full_name": "லட்சுமி", "petitioner.age": 29, "respondent.full_name": "சுரேஷ்", "respondent.age": 34,
               "marriage.date": "2016-02-10", "child.name": "அனிதா", "child.date_of_birth": "2018-06-05", "child.gender": "female"},
     "grounds_contain": ["2020", "2021"]},
    {"id": "ta-no-facts", "text": "எனக்கு விவாகரத்து மனு தயார் செய்ய உதவுங்கள்.", "expect": {},
     "must_be_empty": ["petitioner.full_name", "petitioner.age", "respondent.full_name", "respondent.age", "marriage.date",
                       "marriage.place", "separation_date", "petitioner.address", "respondent.address", "child.name"]},
]


def flat(facts: Any) -> dict[str, Any]:
    """The extracted facts as {'petitioner.full_name': ..., 'child.name': ...}; blank values are left out."""
    data = facts.model_dump()
    out: dict[str, Any] = {}
    for party in ("petitioner", "respondent"):
        for key, value in (data.get(party) or {}).items():
            out[f"{party}.{key}"] = value
    for key, value in (data.get("marriage") or {}).items():
        out[f"marriage.{key}"] = value
    out["separation_date"] = data.get("separation_date")
    if data.get("children"):
        for key, value in data["children"][0].items():
            out[f"child.{key}"] = value
    out["grounds_facts_input"] = data.get("grounds_facts_input")
    return {k: v for k, v in out.items() if v not in (None, "", [])}


def same(a: Any, b: Any) -> bool:
    if isinstance(b, int):
        return str(a).strip() == str(b)
    clean = lambda s: re.sub(r"[\s,.;:]+", " ", str(s)).strip().casefold()  # noqa: E731
    return clean(a) == clean(b) or clean(b) in clean(a)


def main() -> None:
    client = petition_llm()
    print("model:", client.status())
    totals = {"expected": 0, "correct": 0, "wrong": 0, "missing": 0, "invented": 0, "empty_checks": 0}
    results = []
    for case in CASES:
        started = time.time()
        try:
            got = flat(client.extract_case_facts(case["text"], cf.empty_facts()))
            error = None
        except PetitionLlmError as exc:
            got, error = {}, type(exc).__name__
        seconds = round(time.time() - started, 1)
        detail = {"id": case["id"], "seconds": seconds, "error": error, "fields": {}}
        for key, want in case["expect"].items():
            totals["expected"] += 1
            if key not in got:
                totals["missing"] += 1
                detail["fields"][key] = "MISSING"
            elif same(got[key], want):
                totals["correct"] += 1
                detail["fields"][key] = "ok"
            else:
                totals["wrong"] += 1
                detail["fields"][key] = f"WRONG (got {got[key]!r})"
        for key in case.get("must_be_empty", []):
            totals["empty_checks"] += 1
            if key in got:
                totals["invented"] += 1
                detail["fields"][key] = f"INVENTED {got[key]!r}"
        for word in case.get("grounds_contain", []):
            totals["expected"] += 1
            if word in str(got.get("grounds_facts_input", "")):
                totals["correct"] += 1
            else:
                totals["missing"] += 1
                detail["fields"][f"grounds has {word}"] = "MISSING"
        results.append(detail)
        print(json.dumps(detail, ensure_ascii=False), flush=True)
    share = lambda n, d: f"{n}/{d} = {100 * n / d:.0f}%" if d else "n/a"  # noqa: E731
    print("\nSUMMARY")
    print("  correct facts:", share(totals["correct"], totals["expected"]))
    print("  wrong:", totals["wrong"], "| missed:", totals["missing"])
    print("  invented (filled when the message gave nothing):", share(totals["invented"], totals["empty_checks"]))
    print("  average seconds per message:", round(sum(r["seconds"] for r in results) / len(results), 1))


if __name__ == "__main__":
    sys.exit(main())
