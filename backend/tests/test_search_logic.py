"""Search layer, pure logic (no database, no model): filters, query building, fusion, MaxSim helpers, validation."""
import json
from datetime import date

import numpy as np
import pytest
from pydantic import ValidationError

from app.search.colbert import colbert_sql, maxsim
from app.search.colbert_encoder import orthogonal_projection, select_token_rows, unit_rows
from app.search.filters import SearchFilters, build_filter_sql, like_contains, normalise_case_number
from app.search.fusion import reciprocal_rank_fusion
from app.search.hybrid import candidate_count
from app.search.multivector import multivector_sql
from app.search.multivector_index import table_rows_of
from app.search.schemas import FiltersIn, HybridRequest, SearchRequest
from app.search.sparse import query_terms, tsquery_sql
from app.search.vector_sql import array_text, vector_text


# ---- filters ----

def test_no_filters_add_nothing():
    assert build_filter_sql(None) == ("", {})
    assert build_filter_sql(SearchFilters()) == ("", {})


@pytest.mark.parametrize("text, expected", [
    ("W.P. No. 1234 of 2024", "WP 1234/2024"),
    ("wp 1234/2024", "WP 1234/2024"),
    ("Crl.O.P. No.567 of 24", "CRLOP 567/2024"),
    ("C.M.P 88-1999", "CMP 88/1999"),
    ("not a case number", "not a case number"),
])
def test_case_numbers_are_written_the_way_ingestion_stores_them(text, expected):
    assert normalise_case_number(text) == expected


def test_every_filter_becomes_a_condition_with_its_own_parameter():
    filters = SearchFilters(court="Madras", case_number="W.P. 12 of 2020", document_type="Petition", language="tamil",
                            folder="Raja\\Case 1", date_from=date(2020, 1, 1), date_to=date(2021, 1, 1),
                            document_ids=(4, 9), version=2)
    sql, params = build_filter_sql(filters)
    assert sql.count(" AND ") == 6
    assert params["f_court"] == "%Madras%"
    assert json.loads(params["f_contains"]) == {"case_numbers": ["WP 12/2020"], "document_type": "petition",
                                                "language": "tamil", "version_number": 2}
    assert params["f_folder"] == "%Raja/Case 1%"
    assert (params["f_date_from"], params["f_date_to"]) == ("2020-01-01", "2021-01-01")
    assert params["f_document_ids"] == [4, 9]
    assert "c.metadata @> %(f_contains)s::jsonb" in sql and "c.document_id = ANY" in sql


def test_an_exact_date_is_a_range_of_one_day():
    _sql, params = build_filter_sql(SearchFilters(date=date(2022, 5, 5)))
    assert params["f_date_from"] == params["f_date_to"] == "2022-05-05"


def test_the_alias_is_used_for_every_column_and_like_characters_are_escaped():
    sql, _ = build_filter_sql(SearchFilters(court="x", document_ids=(1,)), alias="c2")
    assert "c2.metadata" in sql and "c2.document_id" in sql and " c." not in sql
    assert like_contains("50%_off\\") == "%50\\%\\_off\\\\%"


# ---- sparse query building ----

def test_stop_words_are_dropped_but_a_query_of_only_stop_words_is_kept():
    assert query_terms("the petitioner of Chennai and 1234/2024") == ["petitioner", "Chennai", "1234/2024"]
    assert query_terms("to be or not") == ["not"]
    assert query_terms("the of and") == ["the", "of", "and"]  # nothing useful left: keep what was asked


def test_terms_are_capped_and_repeats_removed():
    assert query_terms("a1 a1 b2") == ["a1", "b2"]
    assert len(query_terms(" ".join(f"w{i}" for i in range(100)))) == 32


def test_any_mode_ors_the_terms_and_passes_them_only_as_parameters():
    expression, params = tsquery_sql("any", "murugesan; DROP TABLE x 1234/2024")
    assert expression.count("plainto_tsquery('simple'") == len(params) == 5 and " || " in expression
    assert "DROP" not in expression and "murugesan;" in params.values()


@pytest.mark.parametrize("mode, function", [("all", "plainto_tsquery"), ("phrase", "phraseto_tsquery"),
                                            ("websearch", "websearch_to_tsquery")])
def test_the_other_modes_use_one_parsed_query(mode, function):
    expression, params = tsquery_sql(mode, " high court ")
    assert expression == f"{function}('simple', %(text)s)" and params == {"text": "high court"}


# ---- fusion ----

def hit(chunk_id, score):
    return {"chunk_id": chunk_id, "score": score, "content": f"c{chunk_id}", "metadata": {}}


def test_rrf_adds_one_over_sixty_plus_rank_and_merges_by_chunk_id():
    dense = [hit(1, 0.9), hit(2, 0.8), hit(3, 0.7)]
    sparse = [hit(3, 12.0), hit(1, 5.0), hit(4, 1.0)]
    merged = reciprocal_rank_fusion(dense, sparse, top_k=10)
    by_id = {m["chunk_id"]: m for m in merged}
    assert len(merged) == 4
    assert by_id[1]["rrf_score"] == pytest.approx(1 / 61 + 1 / 62)
    assert by_id[3]["rrf_score"] == pytest.approx(1 / 63 + 1 / 61)
    assert by_id[2]["bm25_rank"] is None and by_id[2]["dense_rank"] == 2
    assert by_id[4]["dense_rank"] is None and by_id[4]["bm25_score"] == 1.0
    assert [m["chunk_id"] for m in merged] == [1, 3, 2, 4]  # 1/61+1/62 > 1/63+1/61 > 1/62 > 1/63


def test_rrf_ties_go_to_the_better_ranked_chunk_and_top_k_cuts():
    merged = reciprocal_rank_fusion([hit(1, 0.9)], [hit(2, 3.0)], top_k=1)
    assert [m["chunk_id"] for m in merged] == [1] and merged[0]["rrf_score"] == pytest.approx(1 / 61)


def test_rrf_with_one_empty_list_keeps_the_other_in_order():
    merged = reciprocal_rank_fusion([], [hit(7, 2.0), hit(5, 1.0)], top_k=5)
    assert [m["chunk_id"] for m in merged] == [7, 5]
    assert "score" not in merged[0]


def test_hybrid_asks_each_search_for_enough_hits():
    assert candidate_count(10, None) == 50 and candidate_count(80, None) == 80
    assert candidate_count(10, 30) == 30 and candidate_count(10, 5000) == 200


# ---- ColBERT helpers ----

def test_maxsim_takes_each_question_tokens_best_match_and_adds_them_up():
    query = unit_rows(np.array([[1.0, 0.0], [0.0, 1.0]]))
    chunk = unit_rows(np.array([[1.0, 0.0], [0.6, 0.8], [0.0, -1.0]]))
    assert maxsim(query, chunk) == pytest.approx(1.0 + 0.8)


def test_the_projection_keeps_dot_products_of_unit_vectors_roughly():
    projection = orthogonal_projection(768, 128, seed=13)
    assert projection.shape == (768, 128)
    assert np.allclose(projection.T @ projection, np.eye(128), atol=1e-4)
    assert np.array_equal(projection, orthogonal_projection(768, 128, seed=13))
    assert orthogonal_projection(64, 128, seed=13) is None


def test_only_real_tokens_are_kept_after_the_prefix():
    hidden = np.arange(12, dtype=np.float32).reshape(6, 2)
    attention = np.array([1, 1, 1, 1, 1, 0])
    special = np.array([1, 0, 0, 0, 1, 0])
    kept = select_token_rows(hidden, attention, special, skip_first=1)
    assert kept.tolist() == hidden[[2, 3]].tolist()


def test_vectors_are_written_as_pgvector_text():
    assert vector_text([0.5, 1, -2.25]) == "[0.5,1,-2.25]"
    assert array_text([[1, 2], [3, 4]]) == '{"[1,2]","[3,4]"}'


def test_the_colbert_and_multivector_queries_apply_the_filters_inside_the_sql():
    filter_sql = " AND c.metadata @> %(f_contains)s::jsonb"
    assert filter_sql in colbert_sql(filter_sql)
    sql = multivector_sql(filter_sql, filter_sql.replace("c.", "c2."))
    assert filter_sql in sql and "c2.metadata @>" in sql and "ACTIVE" in sql


def test_table_vectors_embed_only_the_table_rows():
    # ingestion writes rows as "a | b | c" (no outer pipes) and calls a chunk a table from 3 columns up
    content = "Schedule of land\nSurvey | Extent | Owner\n78 | 4.50 | Rajan\n79 | 3.25 | Kumar\nThis is the end."
    assert table_rows_of(content) == "Survey | Extent | Owner\n78 | 4.50 | Rajan\n79 | 3.25 | Kumar"
    assert table_rows_of("plain text only") == ""


# ---- request validation ----

def test_a_blank_question_or_bad_top_k_is_refused():
    for bad in ({"query": "   "}, {"query": "x", "top_k": 0}, {"query": "x", "top_k": 101}, {"query": "x" * 1001}):
        with pytest.raises(ValidationError):
            SearchRequest(**bad)
    assert SearchRequest(query="  court fee  ").query == "court fee"


def test_filters_are_checked_and_converted():
    with pytest.raises(ValidationError):
        FiltersIn(date_from=date(2024, 5, 1), date_to=date(2024, 1, 1))
    with pytest.raises(ValidationError):
        FiltersIn(language="french")
    converted = FiltersIn(court="Madras", document_ids=[3, 4], version=2).to_filters()
    assert converted.document_ids == (3, 4) and converted.court == "Madras" and converted.version == 2


def test_hybrid_request_defaults():
    request = HybridRequest(query="partition suit")
    assert request.mode == "any" and request.top_k == 10 and request.candidates is None
    with pytest.raises(ValidationError):
        HybridRequest(query="x", mode="fuzzy")
