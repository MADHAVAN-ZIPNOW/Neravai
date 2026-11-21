"""A5 step 2 (unit): near-duplicate removal, section/page diversity, conflict protection, and neighbour expansion logic."""
from app.rag.models import RagContext, RagRequest
from app.rag.quality.diversity import diversify
from app.rag.quality.expansion import expand
from app.rag.quality.settings import QualitySettings
from app.rag.quality.stages import EvidenceDiversityStage, ExpansionStage
from app.rag.query.models import SufficiencyResult
from app.search.access import AccessScope
from tests.rag_answer_helpers import FakeLlm, ask, candidate, model_json, service, scope, settings

NOTICE = "The petitioner sent an encroachment notice to the respondent on 12.03.2023 by registered post and the respondent did not reply."
COPY = "The petitioner sent an encroachment notice to the respondent on 12.03.2023 by registered post, and the respondent did not reply ."
OTHER = "The revenue officials inspected the land on 02.05.2023 and confirmed an encroachment of 0.40 acres."
PRAYER = "The petitioner prays for a writ of mandamus and a refund of the court fee of Rs. 4,500."


def q(**changes):
    return settings(quality=QualitySettings(**changes))


def ids(candidates):
    return [c.chunk_id for c in candidates]


def test_a_near_duplicate_is_dropped_and_the_better_ranked_original_kept_unchanged():
    original, copy = candidate(1, NOTICE, document_id=1), candidate(2, COPY, document_id=2)
    kept, dropped = diversify([original, copy, candidate(3, OTHER, document_id=1, section="REPORT")], q())
    assert ids(kept) == [1, 3] and kept[0] is original and [(d.chunk_id, d.reason) for d in dropped] == [(2, "near_duplicate")]


def test_distinct_relevant_sources_are_all_preserved():
    chunks = [candidate(1, NOTICE, document_id=1, version_id=10), candidate(2, OTHER, document_id=2, version_id=20), candidate(3, PRAYER, document_id=3, version_id=30)]
    kept, dropped = diversify(chunks, q())
    assert ids(kept) == [1, 2, 3] and dropped == ()


def test_conflicting_chunks_are_never_dropped_even_if_similar_and_stay_in_front():
    a = candidate(1, "The review application was heard on 10.01.2024 before the First Bench.", document_id=1)
    b = candidate(2, "The review application was heard on 15.01.2024 before the First Bench.", document_id=2)
    filler = candidate(3, OTHER, document_id=3)
    kept, dropped = diversify([filler, a, b], q(near_duplicate_threshold=0.5), protected=(1, 2))
    assert ids(kept) == [1, 2, 3] and dropped == ()
    kept, _ = diversify([filler, a, b], q(near_duplicate_threshold=0.5))
    assert 2 not in ids(kept)  # without protection the similar one would go: protection is what keeps the conflict visible


def test_relevance_order_is_kept_and_an_over_represented_section_is_capped():
    same = [candidate(i, f"Paragraph {i} about the encroachment facts number {i * 7}.", document_id=1, version_id=10, section="FACTS") for i in (1, 2, 3)]
    other = candidate(4, PRAYER, document_id=1, version_id=10, section="PRAYER")
    kept, dropped = diversify(same + [other], q(max_chunks_per_section=2))
    assert ids(kept) == [1, 2, 4] and [(d.chunk_id, d.reason) for d in dropped] == [(3, "section_cap")]  # never reordered above relevance


def test_chunks_without_a_section_are_grouped_by_page():
    chunks = [candidate(i, f"Line {i} of an unnumbered annexure page {i * 11}.", document_id=1, section=None, pages=(5, 5)) for i in (1, 2, 3)]
    kept, dropped = diversify(chunks, q(max_chunks_per_section=1))
    assert ids(kept) == [1] and len(dropped) == 2


def test_the_stage_is_on_by_default_traces_counts_only_and_can_be_switched_off():
    ctx = RagContext(request=RagRequest(question="x"), scope=scope(), candidates=(candidate(1, NOTICE), candidate(2, COPY, document_id=2)))
    stage = EvidenceDiversityStage(settings())
    out = stage.run(ctx)
    assert ids(out.candidates) == [1] and stage.describe(out) == "near_duplicates=1 section_capped=0" and "encroachment" not in stage.describe(out)
    assert QualitySettings().diversity_enabled and not EvidenceDiversityStage(q(diversity_enabled=False)).enabled(q(diversity_enabled=False))


def test_the_stage_protects_the_conflict_the_sufficiency_check_found():
    a, b = candidate(1, NOTICE, document_id=1), candidate(2, COPY, document_id=2)
    ctx = RagContext(request=RagRequest(question="x"), scope=scope(), candidates=(a, b),
                     sufficiency=SufficiencyResult(decision="conflicting", reason="material_fact_conflict", conflicting_chunk_ids=(1, 2)))
    assert ids(EvidenceDiversityStage(settings()).run(ctx).candidates) == [1, 2]


# ---- expansion ----

def row(chunk_id, anchor, offset, text, section="FACTS"):
    return {"chunk_id": chunk_id, "document_id": 1, "document_version_id": 10, "content": text, "metadata": {"version_number": 1},
            "start_page": 3, "end_page": 3, "section_title": section, "anchor_id": anchor, "offset": offset}


QUESTION = "What did the revenue officials find after the encroachment notice?"


def test_a_neighbour_sharing_question_words_is_added_next_to_its_anchor_in_document_order():
    anchor = candidate(1, NOTICE)
    rows = [row(7, 1, 1, OTHER), row(6, 1, -1, "The encroachment notice was drafted by the petitioner."), row(8, 1, 2, "Unrelated stamp paper details.")]
    expanded = expand([anchor, candidate(2, PRAYER, document_id=2)], rows, QUESTION, anchors=1)
    assert ids(expanded) == [6, 1, 7, 2]  # the unrelated chunk is not added: expansion never pads the budget
    added = expanded[2]
    assert (added.chunk_id, added.document_id, added.document_version_id, added.page_start, added.section_title, added.methods) == (7, 1, 10, 3, "FACTS", ("neighbor",))
    assert added.content == OTHER  # the real chunk, unchanged: no merged or synthetic source


def test_only_the_best_anchors_are_expanded_and_nothing_is_added_twice():
    rows = [row(7, 2, 1, OTHER), row(2, 1, 1, PRAYER + " encroachment")]
    expanded = expand([candidate(1, NOTICE), candidate(2, PRAYER, document_id=2)], rows, QUESTION, anchors=1)
    assert ids(expanded) == [1, 2]


class RecordingSource:
    def __init__(self, rows=()):
        self.rows, self.calls = list(rows), []

    def fetch(self, anchor_ids, filters, window, section_max, neighbors, section):
        self.calls.append((list(anchor_ids), filters, window, neighbors, section))
        return self.rows


def test_expansion_is_off_by_default_and_never_queries_then():
    source = RecordingSource()
    assert not ExpansionStage(settings(), source).enabled(settings())
    ask(service((candidate(1, NOTICE),), FakeLlm(model_json())), QUESTION)
    assert source.calls == []


def test_expansion_asks_with_the_callers_filters_and_scope_not_the_extracted_ones():
    source = RecordingSource()
    scope_raja = AccessScope(folders=("clients/raja",))
    ctx = RagContext(request=RagRequest(question="Show me Tamil petitions about the notice", filters={"court": "Madras"}), scope=scope(access=scope_raja),
                     candidates=(candidate(1, NOTICE),))
    ExpansionStage(q(neighbor_expansion_enabled=True), source).run(ctx)
    (anchors, filters, window, neighbors, section), = source.calls
    assert anchors == [1] and filters.access == scope_raja and filters.court == "Madras" and filters.language is None and neighbors and not section


def test_expanded_evidence_still_respects_the_token_budget():
    long = "encroachment notice " * 400
    source = RecordingSource([row(100 + i, 1, i + 1, long) for i in range(5)])
    config = q(neighbor_expansion_enabled=True, neighbor_anchors=1)
    svc = service((candidate(1, NOTICE),), FakeLlm(model_json()), config=config)
    next(s for s in svc.runner.stages if s.name == "expansion").source = source
    ctx = svc.runner.run(RagContext(request=RagRequest(question=QUESTION), scope=scope()))
    assert ctx.evidence.evidence_tokens <= ctx.evidence.budget_tokens and ctx.evidence.dropped_for_budget >= 1


def test_a_neighbour_sharing_only_one_question_word_is_not_added():
    anchor = candidate(1, NOTICE)
    one_word = row(6, 1, -1, "The petitioner owns survey 78 near the encroachment.")  # 1 of 5 content words: padding, not completion
    assert [c.chunk_id for c in expand([anchor], [one_word], QUESTION, anchors=1)] == [1]
    assert [c.chunk_id for c in expand([anchor], [one_word], QUESTION, anchors=1, min_coverage=0.1)] == [6, 1]
