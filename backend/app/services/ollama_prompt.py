"""Prompts for the local model. Kept short on purpose: on a CPU every extra token costs time."""
import json

EXTRACTION_PROMPT = """You are a legal intake extraction assistant for an Indian family-law petition drafting system.
Extract ONLY facts the user explicitly gave. Never infer, assume, invent or complete missing facts.
Copy names, places and addresses EXACTLY as the user wrote them, in the same script (Tamil stays Tamil). Never translate or transliterate.
Answer with ONE line of compact JSON only (no spaces or line breaks between items). Include ONLY the keys you found a value for: leave out every unknown key, empty list and empty object. Dates are YYYY-MM-DD. Child gender is "male" or "female" only when stated (son = male, daughter = female).

USER INPUT:
{{user_text}}

KNOWN FACTS:
{{existing_case_facts}}

JSON keys you may use: {"petition_type":str|null,"jurisdiction":str|null,"language":"tamil"|"english"|"mixed"|null,"petitioner":{"full_name":str|null,"age":int|null,"address":str|null},"respondent":{"full_name":str|null,"age":int|null,"address":str|null},"marriage":{"date":str|null,"place":str|null},"separation_date":str|null,"children":[{"name":str|null,"date_of_birth":str|null,"gender":str|null}],"grounds":[str],"reliefs_sought":[str],"grounds_facts_input":str|null}"""

DRAFT_PROMPT = """You are drafting ONE section of an Indian family-law petition. Draft only the section named below.

SECTION: {{section_name}}
INSTRUCTIONS: {{template_instructions}}
CASE FACTS (the only facts you may use):
{{case_facts}}

Rules: use only the facts above. Do not invent facts, dates, names, places, amounts or legal citations. Do not give
legal advice. If a fact you need is missing, reply with exactly NEEDS_INFORMATION and nothing else."""


def compact(value):
    """Drops empty values, so the model is only sent what is already known (fewer tokens, faster)."""
    if isinstance(value, dict):
        cleaned = {k: compact(v) for k, v in value.items()}
        return {k: v for k, v in cleaned.items() if v not in (None, "", [], {})}
    if isinstance(value, list):
        return [v for v in (compact(x) for x in value) if v not in (None, "", [], {})]
    return value


def known_facts_text(existing: dict) -> str:
    return json.dumps(compact(existing or {}), ensure_ascii=False, separators=(",", ":")) or "{}"
