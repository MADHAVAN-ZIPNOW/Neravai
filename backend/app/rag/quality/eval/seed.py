"""Loads the invented corpus into a THROWAWAY database (created from an admin URL, migrated, dropped afterwards). Never the live database:
the harness refuses an admin URL whose database name is not `postgres` and always creates its own `rq_eval_*` database."""
import contextlib
import json
import os
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Dict, Iterator, Sequence, Tuple

import psycopg
from psycopg.rows import dict_row

from app.db.chunks_repo import live_tag
from app.rag.quality.eval.corpus import CORPUS
from app.search.vector_sql import vector_text

BACKEND = Path(__file__).resolve().parents[4]



def with_database(admin_url: str, name: str) -> str:
    return admin_url.rsplit("/", 1)[0] + "/" + name


@contextlib.contextmanager
def throwaway_database(admin_url: str) -> Iterator[str]:
    if admin_url.rsplit("/", 1)[-1].split("?")[0] != "postgres":
        raise ValueError("the evaluation needs an admin URL to the 'postgres' database of a throwaway server")
    name = "rq_eval_" + uuid.uuid4().hex[:10]
    with psycopg.connect(admin_url, autocommit=True) as admin:
        admin.execute(f"CREATE DATABASE {name}")
    url = with_database(admin_url, name)
    try:
        done = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND, capture_output=True, text=True,
                              env={**os.environ, "DATABASE_URL": url, "PYTHONDONTWRITEBYTECODE": "1"})
        if done.returncode != 0:
            raise RuntimeError("migration of the throwaway database failed")
        yield url
    finally:
        with psycopg.connect(admin_url, autocommit=True) as admin:
            admin.execute(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")


def load_corpus(url: str, embedder, docs: Sequence = CORPUS) -> Tuple[Dict[int, str], Dict[str, int]]:
    """(chunk id -> key, key -> chunk id) after inserting every document of the corpus (A7 passes its larger invented corpus)."""
    by_id: Dict[int, str] = {}
    with psycopg.connect(url, row_factory=dict_row) as conn:
        for doc in docs:
            document = conn.execute("INSERT INTO documents (logical_key, file_name, file_type) VALUES (%s, %s, 'pdf') RETURNING id",
                                    (doc.key, doc.key + ".pdf")).fetchone()["id"]
            version = conn.execute(
                "INSERT INTO document_versions (document_id, version_number, file_name, file_hash, version_status, page_count) "
                "VALUES (%s, 1, %s, %s, %s, 10) RETURNING id", (document, doc.key + ".pdf", uuid.uuid4().hex * 2, doc.version_status)).fetchone()["id"]
            if doc.version_status == "ACTIVE":
                conn.execute("UPDATE documents SET active_version_id = %s WHERE id = %s", (version, document))
            for index, chunk in enumerate(doc.chunks):
                meta = {"document_id": document, "version_number": 1, "folder_path": doc.folder, "document_type": doc.document_type,
                        "language": doc.language, "court": doc.court, "case_number": doc.case_number,
                        "case_numbers": [doc.case_number] if doc.case_number else [], "document_date": doc.document_date,
                        "has_table": "|" in chunk.text and "\n" in chunk.text}
                tag = live_tag() + "~staging1" if chunk.staged else live_tag()
                chunk_id = conn.execute(
                    "INSERT INTO document_chunks (document_id, document_version_id, chunk_index, start_page, end_page, section_title, "
                    "paragraph_numbers, content, token_count, content_hash, embedding_model, embedding_model_version, embedding, metadata) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'e5', %s, %s::vector, %s::jsonb) RETURNING id",
                    (document, version, index, chunk.pages[0], chunk.pages[1], chunk.section, [str(index + 1)], chunk.text, len(chunk.text.split()),
                     uuid.uuid4().hex * 2, tag, vector_text(embedder.passage(chunk.text, chunk.section)), json.dumps(meta))).fetchone()["id"]
                by_id[chunk_id] = chunk.key
        conn.commit()
    return by_id, {key: chunk_id for chunk_id, key in by_id.items()}
