"""Evaluation against a real (throwaway) Postgres with the real migrations: constraints, store, stable labels, drafts, review, runner."""
from datetime import datetime, timezone

import psycopg
import pytest
from openpyxl import load_workbook
from psycopg.errors import CheckViolation
from psycopg.rows import dict_row

from app.rag.eval import draft, labels, review, store
from app.rag.eval.backend import PostgresBackend
from app.rag.eval.golden import GoldenQuestion, RelevanceLabel, dataset_hash
from app.rag.eval.report import build_report, result_rows
from app.rag.eval.runner import EvalRunner
from app.rag.eval.settings import EvalSettings
from tests.search_seed import add_chunk, add_document, needs_database, search_db, topic_vector  # noqa: F401  (fixture)

pytestmark = needs_database
WHEN = datetime(2026, 5, 5, tzinfo=timezone.utc)


@pytest.fixture
def conn(search_db):
    with psycopg.connect(search_db["url"], row_factory=dict_row, autocommit=True) as connection:
        yield connection
        connection.execute("DELETE FROM eval_run_results")
        connection.execute("DELETE FROM eval_runs")
        connection.execute("DELETE FROM eval_questions")
        connection.execute("DELETE FROM documents WHERE logical_key LIKE 'draft-doc-%' OR logical_key IN "
                           "('land-record-doc', 'table-only-doc', 'reprocessed-doc')")  # documents these tests add; the seeded ones stay


def make(question_id="E1", status="approved", **changes):
    base = {"question_id": question_id, "question": "what was the court fee refund?", "language": "english", "intent": "factual",
            "review_status": status, "labels": [RelevanceLabel(document_key="raja", page_start=1, page_end=1, evidence_quote="court fee refund")]}
    if status in ("approved", "rejected"):
        base.update(reviewer="Adv. Mala", reviewed_at=WHEN)
    return GoldenQuestion(**{**base, **changes})


# ---- constraints and the store ----

def test_the_database_itself_refuses_an_approval_without_reviewer_and_time(conn):
    with pytest.raises(CheckViolation):
        conn.execute("INSERT INTO eval_questions (question_id, question, language, intent, review_status) "
                     "VALUES ('X', 'q?', 'english', 'factual', 'approved')")
    with pytest.raises(CheckViolation):
        conn.execute("INSERT INTO eval_questions (question_id, question, language, intent, review_status, reviewer, reviewed_at) "
                     "VALUES ('X', 'q?', 'english', 'factual', 'approved', '  ', now())")
    with pytest.raises(CheckViolation):
        conn.execute("INSERT INTO eval_relevance_labels (question_id, document_key, page_start, page_end) VALUES ('X', 'd', 5, 2)")


def test_a_question_and_its_labels_round_trip_and_labels_are_replaced_on_update(conn):
    original = make(tags=["case_number"], required_entities=["Rajan"], required_filters={"court": "Madras"}, review_comment="ok",
                    expected_facts=["the refund was allowed", "interest at 6 percent"])
    store.save_question(conn, original)
    loaded = store.load_questions(conn)[0]
    assert loaded.model_dump(exclude={"reviewed_at"}) == original.model_dump(exclude={"reviewed_at"}) and loaded.reviewed_at == WHEN
    store.save_question(conn, original.model_copy(update={"labels": [RelevanceLabel(document_key="kumar", page_start=2, page_end=3)]}))
    assert [(l.document_key, l.page_start) for l in store.load_questions(conn)[0].labels] == [("kumar", 2)]
    assert conn.execute("SELECT count(*) AS n FROM eval_relevance_labels").fetchone()["n"] == 1
    assert conn.execute("SELECT quote_hash FROM eval_relevance_labels").fetchone()["quote_hash"] is None  # no quote, no hash


def test_questions_are_listed_by_status_and_review_is_recorded(conn):
    store.save_question(conn, make("A", "approved"))
    store.save_question(conn, make("B", "draft"))
    store.save_question(conn, make("C", "rejected"))
    assert [q.question_id for q in store.load_questions(conn, statuses=["approved"])] == ["A"]
    assert [q.question_id for q in store.load_questions(conn, ids=["B", "C"])] == ["B", "C"]
    store.set_review(conn, "B", "approved", "Adv. Ravi", WHEN, "fine")
    reviewed = store.load_questions(conn, ids=["B"])[0]
    assert (reviewed.review_status, reviewed.reviewer, reviewed.review_comment, reviewed.reviewed_at) == ("approved", "Adv. Ravi", "fine", WHEN)


# ---- stable labels ----

def test_a_label_resolves_to_the_live_chunk_on_its_pages_and_quote(conn, search_db):
    ids = search_db["ids"]
    resolution = labels.resolve(conn, make())
    assert resolution.relevance == {ids["fee"]: 2} and resolution.stale == [] and resolution.required_pages == {("raja", 1)}
    wide = make(labels=[RelevanceLabel(document_key="raja", page_start=1, page_end=2, grade=1)])
    assert set(labels.resolve(conn, wide).relevance) == {ids["fee"], ids["facts1"], ids["facts2"]}


def test_a_label_matches_exactly_the_chunks_that_overlap_its_pages(conn, search_db):
    """Chunks in the seeded document: fee on page 1, facts1 on pages 1-2, facts2 on page 2, table on page 3."""
    ids = search_db["ids"]

    def found(first, last):
        label = RelevanceLabel(document_key="raja", page_start=first, page_end=last)
        return set(labels.resolve(conn, make(labels=[label])).relevance)
    assert found(2, 2) == {ids["facts1"], ids["facts2"]}  # not the chunk that ends on page 1
    assert found(1, 1) == {ids["fee"], ids["facts1"]}  # not the chunks that start on page 2 or later
    assert found(3, 3) == {ids["table"]} and found(2, 3) == {ids["facts1"], ids["facts2"], ids["table"]}


def test_a_quote_that_differs_a_little_still_matches_but_a_wrong_one_makes_the_label_stale(conn, search_db):
    close = RelevanceLabel(document_key="raja", page_start=1, page_end=2, evidence_quote="the respondent  ENCROACHED the property at survey number 78 near cuddalore")
    assert set(labels.resolve(conn, make(labels=[close])).relevance) == {search_db["ids"]["facts1"]}
    wrong = labels.resolve(conn, make(labels=[RelevanceLabel(document_key="raja", page_start=1, page_end=1, evidence_quote="nothing like this anywhere")]))
    assert wrong.relevance == {} and wrong.stale == [{"label": "1", "reason": "evidence quote not found on these pages"}]
    assert not wrong.evaluable


@pytest.mark.parametrize("key, pages, reason", [("raja", (30, 31), "no live chunk on these pages"),
                                                ("pending", (1, 1), "document is not active"),
                                                ("no-such-document", (1, 1), "document is not active")])
def test_labels_that_cannot_resolve_say_why(conn, key, pages, reason):
    resolution = labels.resolve(conn, make(labels=[RelevanceLabel(document_key=key, page_start=pages[0], page_end=pages[1])]))
    assert resolution.stale[0]["reason"] == reason and resolution.relevance == {}


def test_labels_survive_a_document_being_reprocessed(conn):
    doc = add_document(conn, "reprocessed-doc")
    quote = "The petitioner seeks a declaration regarding the boundary wall"
    old_id = add_chunk(conn, doc, 0, quote + " and costs.", 5, "FACTS", (1, 1))
    label = RelevanceLabel(document_key="reprocessed-doc", page_start=1, page_end=1, evidence_quote=quote)
    question = make(labels=[label])
    assert set(labels.resolve(conn, question).relevance) == {old_id}
    conn.execute("DELETE FROM document_chunks WHERE id = %s", (old_id,))  # what a reprocess does: the chunk is recreated with a new id
    new_id = add_chunk(conn, doc, 0, quote + " and costs.", 5, "FACTS", (1, 1))
    assert new_id != old_id and set(labels.resolve(conn, question).relevance) == {new_id}
    conn.execute("DELETE FROM documents WHERE logical_key = 'reprocessed-doc'")


# ---- the runner on real tables ----

def fake_embed(_question):
    return topic_vector(0)


def test_the_runner_scores_every_method_and_fusion_against_the_live_data(conn, search_db):
    ids = search_db["ids"]
    q = make(required_filters={"court": "madras"}, tags=["filtered"], required_entities=["court fee"])
    results = EvalRunner(conn, PostgresBackend(conn, embed=fake_embed), EvalSettings()).run([q])
    assert len(results) == 1 and results[0].status == "evaluated"
    methods = results[0].methods
    assert set(methods) == {"dense", "bm25", "metadata_dense", "metadata_bm25", "rrf"} and not any(m.error for m in methods.values())
    assert ids["fee"] in methods["dense"].ranked[:2] and ids["fee"] in methods["bm25"].ranked[:2]
    assert methods["rrf"].metrics["recall@10"] == 1.0 and methods["dense"].metrics["recall@10"] == 1.0
    assert methods["dense"].metrics["page_coverage@10"] == 1.0 and methods["bm25"].metrics["entity_coverage@10"] == 1.0
    assert all(h["document_key"] for h in methods["dense"].hits)
    assert set(results[0].contribution) == {"dense", "bm25", "metadata_dense", "metadata_bm25"}
    assert ids["tamil"] not in methods["metadata_dense"].ranked  # the court filter really narrowed the filtered methods
    assert ids["staging"] not in methods["dense"].ranked and ids["pending"] not in methods["dense"].ranked


def test_a_question_without_filters_runs_only_the_two_unfiltered_methods(conn):
    results = EvalRunner(conn, PostgresBackend(conn, embed=fake_embed), EvalSettings()).run([make()])
    assert set(results[0].methods) == {"dense", "bm25", "rrf"}


def test_a_stale_question_is_excluded_and_a_run_is_stored_and_reloaded(conn):
    good, stale = make("G1"), make("G2", labels=[RelevanceLabel(document_key="raja", page_start=40, page_end=41)])
    questions = [good, stale]
    for q in questions:
        store.save_question(conn, q)
    settings = EvalSettings()
    results = EvalRunner(conn, PostgresBackend(conn, embed=fake_embed), settings).run(store.load_questions(conn, statuses=["approved"]))
    meta = {"label": "t1", "dataset_hash": dataset_hash(questions), "embedding_tag": "e5-base-v1", "git_commit": "abc"}
    report = build_report(results, meta, settings)
    assert report["run"]["n_questions"] == 1 and report["excluded"] == [{"question_id": "G2", "reason": "all labels are stale"}]
    run_id = store.save_run(conn, report, result_rows(results))
    again = store.load_run(conn, str(run_id))
    assert again["run"]["id"] == run_id and again["overall"]["n"] == 1 and store.load_run(conn, "t1")["run"]["id"] == run_id
    assert store.load_run(conn, "latest")["run"]["id"] == run_id and store.previous_run(conn, run_id) is None
    stored = conn.execute("SELECT count(*) AS n FROM eval_run_results WHERE run_id = %s", (run_id,)).fetchone()["n"]
    assert stored == len(result_rows(results)) and stored >= 3
    assert store.load_run(conn, "no-such-label") is None


# ---- drafting and review ----

def long_chunk(conn, doc, index, text, language, **meta):
    cid = add_chunk(conn, doc, index, text, 6, "FACTS", (2, 2), language=language, **meta)
    conn.execute("UPDATE document_chunks SET token_count = 150 WHERE id = %s", (cid,))
    return cid


def seed_drafting(conn):
    docs = []
    for n in range(4):
        doc = add_document(conn, f"draft-doc-{n}")
        docs.append(doc)
        long_chunk(conn, doc, 0, f"The tenant failed to pay arrears of rent for the shop premises after the notice was served {n}. "
                   "Eviction proceedings were therefore instituted under the rent control statute.", "english",
                   case_number=f"HRC {n + 10}/2023", court="Rent Control Court Chennai", document_date="2023-04-0" + str(n + 1),
                   petitioner="Selvam Traders", respondent="Muthu Properties")
        long_chunk(conn, doc, 1, f"மனுதாரர் வாடகை பாக்கி செலுத்தவில்லை என்பதால் வெளியேற்ற நடவடிக்கை தொடங்கப்பட்டது {n}. "
                   "எதிர்மனுதாரர் நோட்டீசுக்கு பதில் அளிக்கவில்லை.", "tamil", case_number=f"HMOP {n + 20}/2022",
                   court="Family Court Chennai", document_date="2022-03-1" + str(n))
    return docs


def test_drafts_are_only_drafts_built_from_the_data_and_repeatable(conn):
    seed_drafting(conn)
    first = draft.draft_candidates(conn, {"english": 3, "tamil": 3}, seed=5)
    second = draft.draft_candidates(conn, {"english": 3, "tamil": 3}, seed=5)
    assert len(first) == 6 and [q.question for q in first] == [q.question for q in second]
    assert {q.language for q in first} == {"english", "tamil"} and len({q.question_id for q in first}) == 6
    for q in first:
        assert q.review_status == "draft" and q.reviewer is None and q.origin == "drafted" and not q.usable
        assert len(q.labels) == 1 and q.labels[0].document_key.startswith("draft-doc-") and q.labels[0].evidence_quote
        assert "lawyer must verify" in q.notes
    assert len({q.labels[0].document_key for q in first if q.language == "english"}) == 3  # spread over different documents
    assert draft.draft_candidates(conn, {"english": 3}, seed=6)[0].question_id.startswith("D-EN")


def test_land_records_and_table_chunks_are_never_drafted_from(conn):
    seed_drafting(conn)
    land = add_document(conn, "land-record-doc")
    for index in range(3):  # a Tamil land record with every fact a draft could use: it must still be skipped
        long_chunk(conn, land, index, f"நிலம் புலம் எண் சர்வே விவரங்கள் வரிசை {index} " * 12, "tamil", document_type="land_record",
                   case_number="LR 1/2020", court="Taluk Office", document_date="2020-01-01", petitioner="A Owner", respondent="B Owner")
    table = add_document(conn, "table-only-doc")
    long_chunk(conn, table, 0, "Survey number extent owner remarks listed in the schedule below for every plot " * 6, "english", has_table=True)
    drafts = draft.draft_candidates(conn, {"english": 8, "tamil": 8}, seed=3)
    keys = {label.document_key for q in drafts for label in q.labels}
    assert drafts and "land-record-doc" not in keys and "table-only-doc" not in keys


def test_a_drafted_question_for_each_strategy_names_what_it_asks_about(conn):
    row = {"id": 1, "content": "The tenant failed to pay arrears of rent for the shop premises under the lease agreement.",
           "start_page": 2, "end_page": 3, "logical_key": "k", "metadata": {"case_number": "WP 5/2024", "petitioner": "A Kumar", "respondent": "B Rajan",
                                                                         "court": "High Court", "document_date": "2024-01-02"}}
    case = draft.build_question("case_number", row, "english", 1)
    assert "WP 5/2024" in case.question and case.required_entities == ["WP 5/2024"] and case.tags == ["case_number"]
    party = draft.build_question("party", row, "english", 2)
    assert "A Kumar" in party.question and "B Rajan" in party.question and party.tags == ["party_judge"]
    dated = draft.build_question("court_date", row, "english", 3)
    assert dated.required_filters == {"court": "High Court", "date": "2024-01-02"} and set(dated.tags) == {"date", "filtered"}
    assert "வழக்கில்" in draft.build_question("case_number", row, "tamil", 4).question
    assert draft.build_question("party", {**row, "metadata": {"case_number": "x"}}, "english", 5) is None  # missing fact: no question


def test_the_whole_review_round_trip_stores_reviewer_status_time_and_comment(conn, tmp_path):
    store.save_question(conn, make("R1", "draft", question="first draft question"))
    store.save_question(conn, make("R2", "draft", question="second draft question"))
    path = str(tmp_path / "review.xlsx")
    review.export_review(store.load_questions(conn, statuses=["draft"]), path)
    book = load_workbook(path)
    sheet = book["Questions"]
    columns = {c.value: c.column for c in sheet[1]}
    for row, (decision, reviewer, comment) in {2: ("approved", "Adv. Mala", "verified"), 3: ("rejected", "Adv. Mala", "not a real issue")}.items():
        sheet.cell(row=row, column=columns["decision"], value=decision)
        sheet.cell(row=row, column=columns["reviewer"], value=reviewer)
        sheet.cell(row=row, column=columns["comment"], value=comment)
    sheet.append(["R3", "a question the lawyer added herself", "tamil", "factual", "", '["the petition was allowed"]', "[]", "{}", "", "easy",
                  "FALSE", "approved", "Adv. Mala", ""])
    book["Evidence"].append(["R3", "raja", 1, 1, "court fee refund", 2])
    book.save(path)
    parsed = review.parse_review(path, reviewed_at=WHEN)
    assert parsed.errors == [] and review.apply_review(conn, parsed) == {"approved": 2, "rejected": 1, "needs_revision": 0}
    stored = {q.question_id: q for q in store.load_questions(conn)}
    assert [(q.review_status, q.reviewer, q.reviewed_at, q.review_comment) for q in (stored["R1"], stored["R2"])] == [
        ("approved", "Adv. Mala", WHEN, "verified"), ("rejected", "Adv. Mala", WHEN, "not a real issue")]
    assert stored["R1"].origin == "drafted" and stored["R3"].origin == "lawyer" and stored["R3"].usable
    assert [q.question_id for q in store.load_questions(conn, statuses=["approved"])] == ["R1", "R3"]  # rejected never becomes golden data
    assert stored["R3"].expected_facts == ["the petition was allowed"]
