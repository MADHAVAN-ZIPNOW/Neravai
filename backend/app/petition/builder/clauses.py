"""Decides, for each numbered clause, what is standard legal wording (kept as fixed text) and what is the story of this
particular dispute (replaced by one grounds placeholder). A clause that mixes both is split sentence by sentence.
Rules decide the clear cases. The local model is asked only about doubtful sentences, and only after the facts are
already masked. When in doubt a sentence is treated as story: wrongly removing standard wording costs the lawyer a
look, wrongly keeping facts leaks a client's details."""
import re
from dataclasses import dataclass, field
from typing import Callable, Literal, Optional

from pydantic import BaseModel

from app.petition.builder.textutil import strip_placeholders, words

# (pattern, weight): a clear legal marker counts 2, a general one 1.
BOILERPLATE = [(re.compile(p, re.I), w) for p, w in (
    (r"solemni[sz]ed|திருமணம்\s*நடைபெற்ற", 2), (r"cause\s+of\s+action|வழக்கு\s*மூலம்", 2), (r"jurisdiction|அதிகார\s*வரம்பு", 2),
    (r"court[\s-]*fee|நீதிமன்ற\s*கட்டண", 2), (r"no\s+other\s+petition|not\s+filed\s+any|has\s+not\s+filed|no\s+similar|"
     r"இதற்கு\s*முன்பு", 2), (r"no\s+(?:possibility|prospect)|living\s+separately|சேர்ந்து\s*வாழ்வதற்கு|தனித்தனியே", 2),
    (r"hindu\s+marriage\s+act|இந்து\s*(?:சாஸ்|திருமண)", 1), (r"limitation|territorial|எல்லைக்குட்பட்ட", 1),
    (r"humbly\s+pray|it\s+is\s+therefore\s+prayed|prayer|பிரார்த்த", 1), (r"hon'?ble\s+court|கனம்\s*நீதிமன்ற", 1),
    (r"தாக்கல்\s*செய்யப்படுகிறது", 1))]
STORY = [re.compile(p, re.I) for p in (
    r"\bbeat\b|\bbeaten\b|\babus|\bharass|\bthreat|\bdemand|\bdrove\b|\bdrive\b|\brefus|\bcruel|\btortur|\bquarrel|\bshout|"
    r"\binsult|\bleft\s+the\b|\bthrew\b|\bforced\b|\bborn\b|\bnamed\b|\bchild\b|\bchildren\b",
    r"அடித்து|துன்புறுத்த|மிரட்ட|வெளியேற்ற|கொடுமை|சித்திரவதை|தகராறு|திட்டி|அவமானப்படுத்த|குழந்தை|பிறந்த")]
MAX_BOILERPLATE_WORDS = 130
MAX_VARIABLES_PER_100_WORDS = 14.0  # a sentence that is mostly variables is a fact list, whatever words it uses
ABBREVIATIONS = {"rs", "no", "dr", "mr", "mrs", "ms", "sri", "smt", "hon", "sec", "art", "vs", "ltd", "m/s", "s/o", "d/o", "w/o"}
SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9({஀-௿])")
LEAD_NUMBER = re.compile(r"^\s*\(?\d{1,3}[.)]\s*")


@dataclass(frozen=True)
class Verdict:
    label: Literal["boilerplate", "narrative"]
    confidence: float
    reason: str


class ClauseLabel(BaseModel):
    label: Literal["boilerplate", "narrative"]


@dataclass
class ClauseDecision:
    """What to keep of one clause. kept is '' when the whole clause is story."""
    kept: str
    removed_sentences: int = 0
    kept_sentences: int = 0
    confidence: float = 0.85
    reasons: list[str] = field(default_factory=list)

    @property
    def is_story(self) -> bool:
        return not self.kept.strip()


PROMPT = ("You read one sentence of an Indian court petition. Facts such as names, dates and amounts have already "
          "been replaced by {{placeholders}}.\nAnswer with JSON only: {\"label\": \"boilerplate\"} if the sentence is standard "
          "legal wording that would be the same in every petition of this kind (jurisdiction, court fee, no earlier petition, "
          "prayer, the legal basis), or {\"label\": \"narrative\"} if it describes what happened in this particular dispute.\n\n"
          "SENTENCE:\n")


def rule_verdict(masked_text: str) -> Optional[Verdict]:
    """A verdict from the rules alone, or None if the text is doubtful or mixed."""
    plain = strip_placeholders(masked_text)
    count = max(len(words(plain)) + masked_text.count("{{"), 1)
    density = masked_text.count("{{") * 100 / count
    legal = sum(w for p, w in BOILERPLATE if p.search(plain))
    story = sum(1 for p in STORY if p.search(plain))
    if story >= 1 and legal == 0:
        return Verdict("narrative", 0.85, "describes events")
    if legal >= 1 and story == 0 and count <= MAX_BOILERPLATE_WORDS and density < MAX_VARIABLES_PER_100_WORDS:
        return Verdict("boilerplate", 0.85, "standard legal wording")
    if legal == 0 and count >= 30:
        return Verdict("narrative", 0.75, "long, no standard legal wording")
    return None


def _sentences(text: str) -> list[str]:
    out, current = [], ""
    for part in SENTENCE.split(text):
        current = f"{current} {part}".strip() if current else part
        last = re.findall(r"([A-Za-z/]+)\.$", current)
        if last and last[-1].lower() in ABBREVIATIONS:
            continue
        out.append(current)
        current = ""
    return out + ([current] if current else [])


def _sentence_label(sentence: str, ask: Optional[Callable[[str], Optional[str]]]) -> tuple[str, float, str]:
    verdict = rule_verdict(sentence)
    if verdict:
        return verdict.label, verdict.confidence, verdict.reason
    answer = ask(PROMPT + sentence[:900]) if ask else None
    if answer in ("boilerplate", "narrative"):
        return answer, 0.65, "doubtful; the local model decided"
    return "narrative", 0.5, "doubtful; treated as case story to be safe"


def split_clause(masked_text: str, ask: Optional[Callable[[str], Optional[str]]] = None) -> ClauseDecision:
    """Keeps the standard sentences of a clause and drops the story sentences. The leading number is not touched."""
    whole = rule_verdict(masked_text)
    if whole and whole.label == "boilerplate":
        return ClauseDecision(masked_text, 0, 1, whole.confidence, [])
    if whole and whole.label == "narrative":
        return ClauseDecision("", 1, 0, whole.confidence, [whole.reason])
    lead = LEAD_NUMBER.match(masked_text)
    body = masked_text[lead.end():] if lead else masked_text
    kept: list[str] = []
    decision = ClauseDecision("", 0, 0, 1.0, [])
    for sentence in _sentences(body):
        label, confidence, reason = _sentence_label(sentence, ask)
        decision.confidence = min(decision.confidence, confidence)
        if label == "boilerplate":
            kept.append(sentence)
            decision.kept_sentences += 1
        else:
            decision.removed_sentences += 1
            decision.reasons.append(reason)
    decision.kept = (masked_text[:lead.end()] if lead and kept else "") + " ".join(kept)
    return decision
