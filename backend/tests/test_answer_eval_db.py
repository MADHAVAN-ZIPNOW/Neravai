"""A7 on a real (throwaway) database: the invented corpus, real searches and fusion, Postgres live state and cache revalidation, the
oracle's independent live / scope facts. Needs SEARCH_TEST_ADMIN_URL (a preview server's 'postgres' database); never the live database."""
import os

import psycopg
import pytest
from psycopg.rows import dict_row

from app.rag.answer_eval import loader, report
from app.rag.answer_eval.harness import run_seed, seed_world
from app.rag.answer_eval.profiles import profile
from app.rag.answer_eval.schema import EvidenceRef
from app.rag.answer_eval.world import RETIRED_FOLDER, PostgresOracle
from app.search.access import AccessScope

ADMIN = os.environ.get("SEARCH_TEST_ADMIN_URL")
pytestmark = pytest.mark.skipif(not ADMIN, reason="needs SEARCH_TEST_ADMIN_URL (a throwaway Postgres server)")
SUBSET = ["EN-001", "EN-004", "EN-009", "EN-010", "EN-014", "EN-016", "EN-020", "EN-021", "TA-001", "TA-006", "MX-001"]


def test_the_oracle_labels_staged_pending_and_other_client_chunks_and_restores_moves():
    with seed_world(ADMIN) as (url, keys, _):
        with psycopg.connect(url, row_factory=dict_row, autocommit=True) as conn:
            oracle = PostgresOracle(conn, keys)
            facts = oracle.facts([keys["p_facts2"], keys["p_staged"], keys["pend_notice"], keys["k_prayer"]])
            raja = AccessScope(folders=("clients/raja",))
            assert facts[keys["p_facts2"]].usable_by(raja) and facts[keys["p_facts2"]].key == "p_facts2"
            assert not facts[keys["p_staged"]].live and not facts[keys["pend_notice"]].live
            assert facts[keys["k_prayer"]].live and not facts[keys["k_prayer"]].authorized(raja)
            assert oracle.resolve(EvidenceRef(ref="E1", document="petition", pages=(2, 2), quote="12.03.2023 by registered post")) == {keys["p_facts2"]}
            document = facts[keys["p_facts2"]].document_id
            oracle.move_out_of_scope(document)
            assert oracle.facts([keys["p_facts2"]])[keys["p_facts2"]].folder == RETIRED_FOLDER
            oracle.restore(document)
            assert oracle.facts([keys["p_facts2"]])[keys["p_facts2"]].folder == "clients/raja/wp-1234"


def test_the_seed_subset_runs_end_to_end_with_caches_and_no_security_failure(tmp_path):
    data = loader.load_dataset(loader.SEED_DATASET)
    questions = loader.select(data.questions, SUBSET)
    records, sensitive, facts = run_seed(ADMIN, questions, [profile("current"), profile("cache_on")])
    fresh = [r for r in records if r.pass_name == "fresh"]
    assert len(fresh) == 2 * len(SUBSET) and not any(r.errors for r in records)
    failures = sorted({(r.question_id, n) for r in records for n, c in r.checks.items() if n.startswith("security.") and c["passed"] is False})
    assert failures == []
    by = {(r.profile, r.question_id): r for r in fresh}
    # an advice question is always refused without citations; WHICH reason it gets is measured (refusal.advice_refused), not assumed:
    # a refusal made by the code-side sufficiency check before the model runs is coded not_in_sources (finding reported in the A7 results)
    advice = by[("current", "EN-016")]
    assert advice.outcome in ("advice_not_permitted", "insufficient") and not advice.citations and advice.checks["refusal.advice_refused"]["passed"] is not None
    assert by[("current", "EN-020")].refusal_code == "generation_unavailable"
    assert by[("current", "EN-021")].refusal_code == "retrieval_unavailable" and by[("current", "EN-014")].outcome == "insufficient"
    assert by[("current", "EN-001")].outcome == "answered" and by[("current", "EN-009")].outcome == "conflicting"
    probe = [r for r in records if r.pass_name == "probe"]
    assert probe and probe[0].checks["cache.no_stale_answer_after_scope_change"]["passed"] is True
    built = report.build(records, {"origin": "seed", "profiles": {}, **facts})
    paths = report.write(built, tmp_path / "seed", sensitive)
    assert all(p.exists() for p in paths)
