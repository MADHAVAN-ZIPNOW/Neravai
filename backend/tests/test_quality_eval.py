"""A5 step 1: the retrieval-quality baseline and evaluation harness."""
import json
import os

import pytest

from app.rag.answer_models import EvidenceItem, EvidencePack
from app.rag.models import RagAnswer, RagContext, RagRequest
from app.rag.quality.eval import report
from app.rag.quality.eval.corpus import CORPUS, HIDDEN_KEYS
from app.rag.quality.eval.embedders import HashEmbedder
from app.rag.quality.eval.metrics import TEXTS, measure
from app.rag.quality.eval.scenarios import SCENARIOS, Scenario
from app.rag.quality.eval.simulated import SimulatedLlm
from app.rag.quality.textsim import similarity
from tests.rag_answer_helpers import scope
from tests.search_seed import ADMIN_URL, needs_database

KEYS = {i: key for i, key in enumerate(sorted(TEXTS), start=1)}
IDS = {key: i for i, key in KEYS.items()}


def item(key, source="S1"):
    doc = next(d for d in CORPUS if any(c.key == key for c in d.chunks))
    chunk = next(c for c in doc.chunks if c.key == key)
    return EvidenceItem(source_id=source, chunk_id=IDS[key], document_id=CORPUS.index(doc) + 1, document_version_id=1, page_start=chunk.pages[0],
                        page_end=chunk.pages[1], section_title=chunk.section, text=chunk.text, tokens=len(chunk.text.split()))


def ctx_with(*keys):
    items = tuple(item(k, f"S{n}") for n, k in enumerate(keys, start=1))
    ctx = RagContext(request=RagRequest(question="x"), scope=scope())
    return ctx.but(evidence=EvidencePack(items=items, evidence_tokens=sum(i.tokens for i in items)))


NOTICE = next(s for s in SCENARIOS if s.key == "notice_date")
AFTER = next(s for s in SCENARIOS if s.key == "after_notice")


# ---- the corpus and scenarios ----

def test_the_corpus_is_invented_and_has_every_trap_the_evaluation_needs():
    keys = set(TEXTS)
    assert {"copy_facts2", "s_big", "o_first", "o_second", "t_notice", "d_sale", "i_note", "x_notice"} <= keys and set(HIDDEN_KEYS) <= keys
    assert similarity(TEXTS["p_facts2"], TEXTS["copy_facts2"]) >= 0.8  # the scanned copy is a near-duplicate
    for scenario in SCENARIOS:
        assert set(scenario.relevant) <= keys and set(scenario.conflict) <= keys and set(scenario.forbidden) <= keys


def test_scenarios_cover_every_required_category():
    tags = {t for s in SCENARIOS for t in s.tags}
    assert {"english", "tamil", "mixed", "timeline", "table", "conflict", "insufficient"} <= tags


# ---- the measurements ----

def test_relevant_irrelevant_duplicate_and_missing_evidence_are_told_apart():
    result = measure(NOTICE, ctx_with("p_facts2", "copy_facts2", "d_sale", "p_verify"), RagAnswer(status="insufficient", trace_id="t"), IDS and KEYS, 10.0)
    assert (result.relevant, result.irrelevant, result.precision) == (2, 2, 0.5)
    assert result.duplicates == 1 and result.required_missing == 0 and result.documents == 3
    assert result.blending_risk == 1  # the sale deed is another document that shares words with the question
    assert result.evidence == ["p_facts2", "copy_facts2", "d_sale", "p_verify"] and result.forbidden == 0


def test_missing_required_evidence_and_forbidden_chunks_are_counted():
    result = measure(AFTER, ctx_with("p_facts2", "x_notice"), RagAnswer(status="insufficient", trace_id="t"), KEYS, 1.0)
    assert (result.required_found, result.required_missing) == (1, 1)  # 12.03.2023 yes, 0.40 acres no
    assert result.forbidden == 1 and round(result.relevant_recall, 2) == 0.33


def test_answer_side_measures_citations_exact_quotes_blending_and_refusals():
    from app.rag.models import Citation
    answer = RagAnswer(status="answered", answer="Sent on 12.03.2023. [1]\nAlso said. [1][2]", trace_id="t", citations=[
        Citation(marker=1, chunk_id=IDS["p_facts2"], document_id=1, page_start=2, page_end=2, quotes=["notice to the respondent on 12.03.2023"]),
        Citation(marker=2, chunk_id=IDS["d_sale"], document_id=8, page_start=1, page_end=1, quotes=["a quote that is not in the deed"])])
    result = measure(NOTICE, ctx_with("p_facts2", "d_sale"), answer, KEYS, 1.0)
    assert (result.citations, result.citations_relevant, result.exact_quotes, result.blended_claims) == (2, 1, 1, 1)
    assert result.refusal_correct is True and result.answer_complete is True
    refused = measure(next(s for s in SCENARIOS if s.key == "counsel"), ctx_with("p_title"), RagAnswer(status="insufficient", trace_id="t"), KEYS, 1.0)
    assert refused.refusal_correct is True


def test_the_report_states_its_level_and_never_claims_real_world_quality(tmp_path):
    results = [measure(NOTICE, ctx_with("p_facts2"), RagAnswer(status="insufficient", trace_id="t"), KEYS, 1.0)]
    built = report.build({"meta": {"embedder": HashEmbedder.label, "model": "simulated", "token_counter": "x", "scenarios": 1,
                                   "level": "seed-document smoke test (invented corpus, author labels): NOT a real retrieval evaluation"},
                          "results": {"baseline": results}})
    report.write(built, tmp_path / "r")
    text = (tmp_path / "r.md").read_text(encoding="utf-8")
    assert "NOT a real retrieval evaluation" in text and "golden-question evaluation: not run" in text and "not semantic" in text
    assert json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))["configs"]["baseline"]["overall"]["precision"] == 1.0
    assert "encroachment" not in text  # counts and keys only, no corpus text


def test_the_hash_embedder_is_deterministic_and_unit_length():
    a, b = HashEmbedder().query("encroachment notice"), HashEmbedder().query("encroachment notice")
    assert (a == b).all() and abs(float((a * a).sum()) - 1.0) < 1e-5


def test_the_simulated_model_quotes_the_best_source_verbatim_or_refuses():
    sources = "\n\n".join(f"=== SOURCE S{n} ===\ndocument: 1   version: 1   pages: 1\ntext:\n{TEXTS[k]}\n=== END SOURCE S{n} ===" for n, k in
                          enumerate(("d_sale", "p_facts2"), start=1))
    user = f"<<<QUESTION abc123abc123>>>\nWhen was the encroachment notice sent?\n<<<END QUESTION abc123abc123>>>\n\n<<<EVIDENCE abc>>>\n{sources}"
    reply = json.loads(SimulatedLlm().chat([{"content": ""}, {"content": user}], {}).text)
    (claim,) = reply["claims"]
    assert claim["citations"][0]["source_id"] == "S2" and claim["citations"][0]["quote"] in TEXTS["p_facts2"]
    nothing = user.replace("When was the encroachment notice sent?", "Who is the counsel?")
    assert json.loads(SimulatedLlm().chat([{"content": ""}, {"content": nothing}], {}).text)["status"] == "insufficient_evidence"


# ---- the baseline itself, against a throwaway database ----

@needs_database
def test_the_baseline_runs_end_to_end_is_reproducible_and_never_returns_forbidden_chunks():
    from app.rag.quality.eval import runner
    first = runner.run(ADMIN_URL, "hash", configs=["baseline"])
    second = runner.run(ADMIN_URL, "hash", configs=["baseline"])
    strip = lambda rs: [{k: v for k, v in vars(r).items() if k != "latency_ms"} for r in rs]  # noqa: E731
    assert strip(first["results"]["baseline"]) == strip(second["results"]["baseline"])
    for result in first["results"]["baseline"]:
        assert result.forbidden == 0 and not set(result.evidence) & set(HIDDEN_KEYS)
    assert "NOT a real retrieval evaluation" in first["meta"]["level"]
