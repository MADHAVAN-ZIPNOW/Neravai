"""A throwaway Postgres database with the real schema (all migrations) and a few made-up documents, for search tests.

Set SEARCH_TEST_ADMIN_URL to a server where a database can be created, for example
postgresql://user@localhost:5432/postgres . Without it the database tests are skipped. Nothing here touches a real database.
"""
import dataclasses
import os
import subprocess
import sys
import uuid
from pathlib import Path

import numpy as np
import psycopg
import pytest
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.search.vector_sql import vector_text

BACKEND = Path(__file__).resolve().parents[1]
ADMIN_URL = os.environ.get("SEARCH_TEST_ADMIN_URL", "")
TAG = "e5-base-v1"
DIM = 768
needs_database = pytest.mark.skipif(not ADMIN_URL, reason="set SEARCH_TEST_ADMIN_URL to run the database tests")


def topic_vector(topic: int, wobble: float = 0.0, dim: int = DIM) -> np.ndarray:
    """A unit vector pointing at one 'topic' (an axis), slightly turned by `wobble` towards the next axis."""
    vector = np.zeros(dim, dtype=np.float32)
    vector[topic] = 1.0
    vector[topic + 1] = wobble
    return vector / np.linalg.norm(vector)


def with_database(name: str) -> str:
    return ADMIN_URL.rsplit("/", 1)[0] + "/" + name


def migrate(url: str) -> None:
    env = {**os.environ, "DATABASE_URL": url, "PYTHONDONTWRITEBYTECODE": "1"}
    done = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND, env=env,
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stderr[-2000:]


def add_document(conn, key: str, version_status: str = "ACTIVE", pages: int = 4) -> tuple:
    document = conn.execute("INSERT INTO documents (logical_key, file_name, file_type) VALUES (%s, %s, 'pdf') RETURNING id",
                            (key, key + ".pdf")).fetchone()["id"]
    version = conn.execute(
        "INSERT INTO document_versions (document_id, version_number, file_name, file_hash, version_status, page_count) "
        "VALUES (%s, 1, %s, %s, %s, %s) RETURNING id", (document, key + ".pdf", uuid.uuid4().hex * 2, version_status, pages)
    ).fetchone()["id"]
    if version_status == "ACTIVE":
        conn.execute("UPDATE documents SET active_version_id = %s WHERE id = %s", (version, document))
    return document, version


def add_chunk(conn, doc: tuple, index: int, text: str, topic: int, section: str, pages=(1, 1), tag: str = TAG,
              wobble: float = 0.0, **metadata) -> int:
    document, version = doc
    meta = {"document_id": document, "version_number": 1, "folder_path": "", **metadata}
    return conn.execute(
        "INSERT INTO document_chunks (document_id, document_version_id, chunk_index, start_page, end_page, section_title, "
        "paragraph_numbers, content, token_count, content_hash, embedding_model, embedding_model_version, embedding, metadata) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 50, %s, 'e5', %s, %s::vector, %s) RETURNING id",
        (document, version, index, pages[0], pages[1], section, ["1"], text, uuid.uuid4().hex * 2, tag,
         vector_text(topic_vector(topic, wobble)), Jsonb(meta))).fetchone()["id"]


def seed(conn) -> dict:
    """Ids by name. Topics: 0 court fee, 1 encroachment, 2 divorce."""
    ids = {}
    raja = add_document(conn, "raja")
    common = {"court": "High Court of Judicature at Madras", "case_numbers": ["WP 1234/2024"], "case_number": "WP 1234/2024",
              "document_type": "petition", "language": "english", "document_date": "2024-03-10",
              "folder_path": "clients/raja/case1"}
    ids["fee"] = add_chunk(conn, raja, 0, "Writ petition for mandamus about the court fee refund", 0, "PRAYER", **common)
    ids["facts1"] = add_chunk(conn, raja, 1, "The respondent encroached the property at survey number 78 near Cuddalore", 1,
                              "FACTS", (1, 2), wobble=0.1, **common)
    ids["facts2"] = add_chunk(conn, raja, 2, "The encroachment continued despite the notice sent on 12.03.2023", 1, "FACTS",
                              (2, 2), wobble=0.3, **common)
    ids["table"] = add_chunk(conn, raja, 3, "Survey | Extent | Owner\n78 | 4.50 | Rajan\n79 | 3.25 | Kumar", 4, "SCHEDULE",
                             (3, 3), has_table=True, **common)
    kumar = add_document(conn, "kumar")
    tamil = {"court": "Family Court Chennai", "case_numbers": ["HMOP 55/2023"], "case_number": "HMOP 55/2023",
             "document_type": "petition", "language": "tamil", "document_date": "2023-06-01",
             "folder_path": "clients/kumar/divorce"}
    ids["tamil"] = add_chunk(conn, kumar, 0, "மனுதாரர் கணவர் மீது விவாகரத்து கோரி இந்த மனுவை தாக்கல் செய்கிறார்", 2, "FACTS", **tamil)
    ids["mixed"] = add_chunk(conn, kumar, 1, "The petitioner seeks விவாகரத்து under section 13 of the Hindu Marriage Act", 2,
                             "PRAYER", **{**tamil, "language": "mixed"})
    other = add_document(conn, "judgment")
    ids["judgment"] = add_chunk(conn, other, 0, "Order passed on the court fee refund application", 0, "ORDER",
                                **{**common, "case_numbers": ["CMP 9/2022"], "document_type": "judgment_order",
                                   "document_date": "2022-01-01", "folder_path": "clients/other"})
    pending = add_document(conn, "pending", version_status="PROCESSING")
    ids["pending"] = add_chunk(conn, pending, 0, "Court fee refund text of a version that has not passed acceptance", 0, "PRAYER")
    ids["staging"] = add_chunk(conn, raja, 9, "Court fee refund staged copy of a re-run", 0, "PRAYER", tag=TAG + "~staging7")
    ids["_docs"] = {"raja": raja, "kumar": kumar, "judgment": other}
    return ids


@pytest.fixture(scope="module")
def search_db(request):
    """URL of a fresh database with the schema and seed data; dropped afterwards."""
    from app.core.config import settings
    from app.db import connection

    name = "search_test_" + uuid.uuid4().hex[:10]
    with psycopg.connect(ADMIN_URL, autocommit=True) as admin:
        admin.execute(f"CREATE DATABASE {name}")
    url = with_database(name)
    patch = pytest.MonkeyPatch()
    try:
        migrate(url)
        with psycopg.connect(url, row_factory=dict_row) as conn:
            ids = seed(conn)
        patch.setattr(connection, "settings", dataclasses.replace(settings, database_url=url))
        yield {"url": url, "ids": ids}
    finally:
        patch.undo()
        with psycopg.connect(ADMIN_URL, autocommit=True) as admin:
            admin.execute(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")
