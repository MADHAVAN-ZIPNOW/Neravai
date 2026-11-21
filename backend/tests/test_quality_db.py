"""A5 against a throwaway Postgres with the invented corpus: expansion (and later stages) never leave the user's scope, the caller's filters
or the live versions."""
import dataclasses
import json
import uuid

import psycopg
import pytest
from psycopg.rows import dict_row

from app.core.config import settings as app_settings
from app.db import connection
from app.rag.quality.eval.embedders import HashEmbedder
from app.rag.quality.eval.seed import load_corpus, throwaway_database
from app.rag.quality.neighbors import PostgresNeighborSource
from app.search.access import UNRESTRICTED, AccessScope
from app.search.filters import SearchFilters
from tests.search_seed import ADMIN_URL, needs_database

pytestmark = needs_database
RAJA = AccessScope(folders=("clients/raja",))


@pytest.fixture(scope="module")
def corpus():
    with throwaway_database(ADMIN_URL) as url:
        keys, ids = load_corpus(url, HashEmbedder())
        with psycopg.connect(url, row_factory=dict_row, autocommit=True) as conn:
            anchor = conn.execute("SELECT document_id, document_version_id FROM document_chunks WHERE id = %s", (ids["p_verify"],)).fetchone()
            ids["secret_neighbor"] = insert(conn, anchor, 7, "Encroachment notice details kept for another client.", "clients/secret/x")
            ids["raja_anchor"] = insert(conn, anchor, 8, "The encroachment notice file was closed in 2024.", "clients/raja/wp-1234")
            ids["raja_after"] = insert(conn, anchor, 9, "The notice register for the encroachment matter is kept by the clerk.", "clients/raja/wp-1234",
                                       language="tamil")
        original = connection.settings
        connection.settings = dataclasses.replace(app_settings, database_url=url)
        try:
            yield {"url": url, "ids": ids, "keys": keys}
        finally:
            connection.settings = original


def insert(conn, anchor, index, text, folder, language="english"):
    from app.db.chunks_repo import live_tag
    from app.search.vector_sql import vector_text
    meta = {"folder_path": folder, "language": language, "document_type": "petition", "version_number": 1}
    return conn.execute(
        "INSERT INTO document_chunks (document_id, document_version_id, chunk_index, start_page, end_page, section_title, paragraph_numbers, content, "
        "token_count, content_hash, embedding_model, embedding_model_version, embedding, metadata) VALUES (%s, %s, %s, 9, 9, 'ANNEX', %s, %s, 10, %s, "
        "'e5', %s, %s::vector, %s::jsonb) RETURNING id",
        (anchor["document_id"], anchor["document_version_id"], index, [str(index)], text, uuid.uuid4().hex * 2, live_tag(),
         vector_text(HashEmbedder().passage(text, "ANNEX")), json.dumps(meta))).fetchone()["id"]


def fetch(ids, anchors, filters, window=1, section_max=3, neighbors=True, section=False):
    rows = PostgresNeighborSource().fetch([ids[a] for a in anchors], filters, window, section_max, neighbors, section)
    by_id = {v: k for k, v in ids.items()}
    return [by_id.get(r["chunk_id"], r["chunk_id"]) for r in rows]


def test_neighbours_are_the_adjacent_chunks_of_the_same_version(corpus):
    found = fetch(corpus["ids"], ["p_facts2"], SearchFilters(access=RAJA))
    assert found == ["p_facts1", "p_facts3"]


def test_a_neighbour_outside_the_users_scope_is_never_returned(corpus):
    assert "secret_neighbor" not in fetch(corpus["ids"], ["raja_anchor"], SearchFilters(access=RAJA))
    assert "secret_neighbor" in fetch(corpus["ids"], ["raja_anchor"], SearchFilters(access=UNRESTRICTED))  # the query does reach it otherwise


def test_staged_copies_and_other_versions_are_never_neighbours(corpus):
    found = fetch(corpus["ids"], ["p_verify"], SearchFilters(access=UNRESTRICTED), window=2)
    assert "p_staged" not in found and "pend_notice" not in found and all(k not in found for k in ("copy_facts2", "t_notice"))


def test_the_callers_filters_apply_to_neighbours(corpus):
    assert "raja_after" in fetch(corpus["ids"], ["raja_anchor"], SearchFilters(access=RAJA))
    assert fetch(corpus["ids"], ["raja_anchor"], SearchFilters(access=RAJA, language="english")) == []  # the Tamil-tagged one is filtered out


def test_without_a_scope_or_with_a_deny_all_scope_nothing_is_returned(corpus):
    assert fetch(corpus["ids"], ["p_facts2"], SearchFilters(access=None)) == []
    assert fetch(corpus["ids"], ["p_facts2"], SearchFilters(access=AccessScope())) == []


def test_parent_section_expansion_stays_in_the_anchors_section(corpus):
    found = fetch(corpus["ids"], ["p_facts1"], SearchFilters(access=RAJA), neighbors=False, section=True)
    assert set(found) == {"p_facts2", "p_facts3"}  # the other FACTS chunks; not the title, prayer or the staged copy


def test_the_pipeline_with_expansion_completes_the_answer_and_stays_in_scope(corpus):
    from app.rag.quality.eval.runner import WhitespaceCounter, build_settings, run_one
    from app.rag.quality.eval.scenarios import SCENARIOS
    from app.rag.metrics import RagMetrics
    from app.rag.quality.eval.simulated import SimulatedLlm
    from app.rag.retrieval.orchestrator import ConcurrentOrchestrator
    from app.rag.service import RagService
    config = build_settings({"quality": {"neighbor_expansion_enabled": True}})
    service = RagService(config, counter=WhitespaceCounter(),
                         llm=SimulatedLlm(), orchestrator=ConcurrentOrchestrator(config, embed=HashEmbedder().query), metrics=RagMetrics())
    for scenario in SCENARIOS:
        result = run_one(service, scenario, corpus["keys"])
        assert result.forbidden == 0 and "secret_neighbor" not in result.evidence, scenario.key
