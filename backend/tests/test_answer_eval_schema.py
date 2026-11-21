"""A7 step 1: the golden-question schema and loader. All question text here is invented."""
import copy
import json

import pytest

from app.rag.answer_eval import loader
from app.rag.answer_eval.corpus import CHUNK_DOCUMENT, DOCUMENT_KEYS
from app.rag.answer_eval.loader import DatasetError, check_seed_references, dataset_hash, parse_dataset, question_hash, select, usable

SECRET = "When did Zephyrine Quillfeather file the Brontide petition?"


def question(**changes):
    base = {"id": "T-001", "question": SECRET, "language": "english", "categories": ["english", "date"], "expected_status": "answered",
            "key_facts": ["14.02.2025"], "sources": [{"ref": "E1", "document": "petition", "chunk": "p_facts2"}],
            "expected_citations": ["E1"], "scope": {"folders": ["clients/raja"]}}
    base.update(changes)
    return base


def dataset(*questions, **changes):
    base = {"schema_version": "a7.golden.1", "dataset_id": "test-set", "dataset_version": "1.0.0", "origin": "seed",
            "questions": list(questions) or [question()]}
    base.update(changes)
    return base


def test_the_seed_dataset_loads_and_only_points_at_the_invented_corpus():
    seed = loader.load_dataset(loader.SEED_DATASET)
    assert seed.origin == "seed" and len(seed.questions) >= 35
    check_seed_references(seed, DOCUMENT_KEYS, CHUNK_DOCUMENT)
    languages = {q.language for q in seed.questions}
    assert {"english", "tamil", "mixed"} <= languages
    statuses = {q.expected_status for q in seed.questions}
    assert statuses == {"answered", "insufficient", "advice_not_permitted", "conflicting", "unavailable"}
    assert all(q.review.status == "draft" for q in seed.questions)  # author labels, never presented as lawyer-approved


def test_a_valid_question_loads():
    loaded = parse_dataset(dataset())
    assert loaded.questions[0].id == "T-001" and SECRET not in repr(loaded.questions[0])


@pytest.mark.parametrize("field", ["id", "question", "language", "categories", "expected_status", "scope"])
def test_a_missing_required_field_fails(field):
    broken = question()
    del broken[field]
    with pytest.raises(DatasetError, match=field):
        parse_dataset(dataset(broken))


@pytest.mark.parametrize("name, change, hint", [
    ("invalid language", {"language": "french"}, "language"),
    ("invalid expected status", {"expected_status": "maybe"}, "expected_status"),
    ("citation ref not in sources", {"expected_citations": ["E5"]}, "not in sources"),
    ("quote ref not in sources", {"expected_quotes": {"E7": ["x"]}}, "not in sources"),
    ("unknown category", {"categories": ["english", "gossip"]}, "categories"),
    ("high confidence before entailment", {"confidence_ceiling": "high"}, "confidence_ceiling"),
    ("refusal without reasons", {"expected_status": "insufficient", "key_facts": [], "expected_citations": []}, "expected_refusal_reasons"),
    ("refusal reason of the wrong family", {"expected_status": "advice_not_permitted", "key_facts": [], "expected_citations": [],
                                            "expected_refusal_reasons": ["not_in_sources"]}, "do not fit"),
    ("answered with a refusal reason", {"expected_refusal_reasons": ["not_in_sources"]}, "no refusal reason"),
    ("conflicting without a conflict spec", {"expected_status": "conflicting"}, "conflict spec"),
    ("conflict side not in sources", {"expected_status": "conflicting", "conflict": {"sides": ["E1", "E2"], "kind": "date"}}, "not in sources"),
    ("unavailable without a fault", {"expected_status": "unavailable", "key_facts": [], "expected_citations": [],
                                     "expected_refusal_reasons": ["generation_unavailable"]}, "fault"),
    ("reference without chunk or pages", {"sources": [{"ref": "E1", "document": "petition"}]}, "chunk key or pages"),
    ("pages out of order", {"sources": [{"ref": "E1", "document": "petition", "pages": [3, 2]}]}, "pages"),
    ("bad id", {"id": "lower case"}, "id"),
    ("invalid caller filter", {"filters": {"language": "klingon"}}, "filters"),
    ("blank key fact", {"key_facts": ["  "]}, "blank"),
    ("language not in categories", {"categories": ["date"]}, "category"),
    ("unknown field", {"surprise": 1}, "surprise"),
    ("approved without a reviewer", {"review": {"status": "approved"}}, "reviewer"),
])
def test_invalid_questions_fail_with_a_message_that_holds_no_question_text(name, change, hint):
    with pytest.raises(DatasetError) as raised:
        parse_dataset(dataset(question(**change)))
    message = str(raised.value)
    assert hint in message, (name, message)
    assert "Zephyrine" not in message and "14.02.2025" not in message


def test_duplicate_question_ids_fail():
    with pytest.raises(DatasetError, match="duplicate question ids"):
        parse_dataset(dataset(question(), question()))


def test_versions_are_required_and_any_change_changes_the_hashes():
    with pytest.raises(DatasetError, match="dataset_version"):
        parse_dataset(dataset(dataset_version="v1"))
    with pytest.raises(DatasetError, match="schema_version"):
        parse_dataset(dataset(schema_version="a7.golden.0"))
    one = parse_dataset(dataset())
    bumped = parse_dataset(dataset(question(version=2)))
    edited = parse_dataset(dataset(question(key_facts=["15.02.2025"])))
    release = parse_dataset(dataset(dataset_version="1.1.0"))
    assert question_hash(one.questions[0]) != question_hash(bumped.questions[0]) != question_hash(edited.questions[0])
    assert len({dataset_hash(one), dataset_hash(bumped), dataset_hash(edited), dataset_hash(release)}) == 4
    assert dataset_hash(one) == dataset_hash(parse_dataset(dataset()))


def test_selection_by_id_and_category():
    data = parse_dataset(dataset(question(), question(id="T-002", categories=["english", "table"])))
    assert [q.id for q in select(data.questions, ids=["T-002"])] == ["T-002"]
    assert [q.id for q in select(data.questions, category="date")] == ["T-001"]
    assert len(select(data.questions)) == 2
    with pytest.raises(DatasetError, match="unknown question ids"):
        select(data.questions, ids=["T-404"])
    with pytest.raises(DatasetError, match="matches no question"):
        select(data.questions, category="conflict")


def test_seed_references_must_exist_in_the_invented_corpus():
    data = parse_dataset(dataset(question(sources=[{"ref": "E1", "document": "petition", "chunk": "k_prayer"}])))
    with pytest.raises(DatasetError, match="unknown chunk"):
        check_seed_references(data, DOCUMENT_KEYS, CHUNK_DOCUMENT)
    data = parse_dataset(dataset(question(sources=[{"ref": "E1", "document": "real_client_file", "pages": [1, 2]}])))
    with pytest.raises(DatasetError, match="unknown document"):
        check_seed_references(data, DOCUMENT_KEYS, CHUNK_DOCUMENT)


def lawyer_question(qid, status):
    review = {"status": status} if status != "approved" else {"status": "approved", "reviewer": "Adv. Reviewer", "reviewed_at": "2026-11-20T10:00:00"}
    return question(id=qid, origin="lawyer", review=review, sources=[{"ref": "E1", "document": "case-file-key", "pages": [2, 3],
                                                                       "quote": "filed the petition"}])


def test_a_lawyer_dataset_is_refused_inside_the_repository_and_only_approved_questions_are_scored(tmp_path):
    body = dataset(lawyer_question("L-001", "approved"), lawyer_question("L-002", "draft"), origin="lawyer")
    inside = loader.SEED_DATASET.parent / "never-written.json"
    with pytest.raises(DatasetError, match="outside the repository"):
        loader.load_lawyer_dataset(inside)
    path = tmp_path / "lawyer.json"
    path.write_text(json.dumps(body), encoding="utf-8")
    loaded = loader.load_lawyer_dataset(path, repository=loader.REPOSITORY)
    assert [q.id for q in usable(loaded)] == ["L-001"]
    seed_body = copy.deepcopy(body)
    seed_body["origin"] = "seed"
    for q in seed_body["questions"]:
        q["origin"] = "seed"
    path.write_text(json.dumps(seed_body), encoding="utf-8")
    with pytest.raises(DatasetError, match="not a lawyer dataset"):
        loader.load_lawyer_dataset(path)


def test_mixed_origins_are_refused_and_unreadable_files_name_no_content(tmp_path):
    with pytest.raises(DatasetError, match="origin"):
        parse_dataset(dataset(question(), lawyer_question("L-001", "approved")))
    bad = tmp_path / "bad.json"
    bad.write_text("{not json " + SECRET, encoding="utf-8")
    with pytest.raises(DatasetError) as raised:
        loader.load_dataset(bad)
    assert "Zephyrine" not in str(raised.value)


def test_the_protected_tree_is_never_the_filesystem_root():
    root = loader.REPOSITORY
    assert root != type(root)(root.anchor) and (root / "app").is_dir() or (root / "backend").is_dir()
