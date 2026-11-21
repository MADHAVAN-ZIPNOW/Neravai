"""Migrations from 0010 on must never rewrite or index the big table `document_chunks` (a rewrite once locked it for 113 s).

New columns, generated columns, type changes and new indexes on document_chunks are all forbidden. Put new data in a side
table instead (see 0010). Triggers and foreign keys that point at document_chunks are allowed, but they take a brief lock:
take it last in the migration, as 0010 does.
"""
import re
from pathlib import Path

import pytest

VERSIONS = Path(__file__).resolve().parents[1] / "alembic" / "versions"
FIRST_CHECKED = 10
FORBIDDEN = [
    (re.compile(r"ALTER\s+TABLE\s+(ONLY\s+)?document_chunks\b", re.I), "ALTER TABLE document_chunks"),
    (re.compile(r"CREATE\s+(UNIQUE\s+)?INDEX\b[^;\"']*?\bON\s+(ONLY\s+)?document_chunks\b", re.I), "CREATE INDEX ON document_chunks"),
    (re.compile(r"GENERATED\s+ALWAYS", re.I), "a generated column"),
    (re.compile(r"(?:REINDEX|VACUUM\s+FULL|CLUSTER)\s+[^;\"']*document_chunks", re.I), "REINDEX / VACUUM FULL / CLUSTER on document_chunks"),
]


def checked_migrations():
    files = sorted(VERSIONS.glob("[0-9][0-9][0-9][0-9]_*.py"))
    return [f for f in files if int(f.name[:4]) >= FIRST_CHECKED]


def test_there_are_migrations_to_check():
    assert any(f.name.startswith("0010") for f in checked_migrations())


@pytest.mark.parametrize("path", checked_migrations(), ids=lambda p: p.name)
def test_a_migration_does_not_alter_or_index_document_chunks(path):
    text = path.read_text(encoding="utf-8")
    code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
    code = re.sub(r'""".*?"""', "", code, count=1, flags=re.S)  # the module docstring explains the rule and names these words
    for pattern, what in FORBIDDEN:
        assert not pattern.search(code), f"{path.name} contains {what}: use a side table instead"


def test_the_guard_notices_what_it_forbids():
    bad = ['op.execute("ALTER TABLE document_chunks ADD COLUMN x TEXT")',
           'op.execute("CREATE INDEX ix ON document_chunks (x)")',
           'op.execute("CREATE UNIQUE INDEX CONCURRENTLY ix ON document_chunks (x)")',
           'x tsvector GENERATED ALWAYS AS (y) STORED', 'op.execute("REINDEX TABLE document_chunks")']
    for sample in bad:
        assert any(p.search(sample) for p, _ in FORBIDDEN), sample
    fine = ['op.execute("CREATE TRIGGER t AFTER INSERT ON document_chunks FOR EACH ROW EXECUTE FUNCTION f()")',
            'op.execute("CREATE INDEX ix ON document_chunk_search USING gin (content_tsv)")',
            'chunk_id BIGINT REFERENCES document_chunks(id) ON DELETE CASCADE']
    for sample in fine:
        assert not any(p.search(sample) for p, _ in FORBIDDEN), sample


def test_the_lock_taking_statements_of_0010_come_after_the_slow_ones():
    text = (VERSIONS / "0010_search_layer.py").read_text(encoding="utf-8")
    code = text.split("def upgrade", 1)[1].split("def downgrade", 1)[0]
    backfill, gin, lock, trigger = (code.index(marker) for marker in (
        "SELECT id, to_tsvector", "USING gin (content_tsv)", "LOCK TABLE document_chunks", "CREATE TRIGGER trg_chunk_search_insert"))
    assert backfill < gin < lock < trigger
    assert "lock_timeout" in code.split("LOCK TABLE")[0]
    assert "REFERENCES document_chunks" not in code[:lock]  # no foreign key (and so no lock) before the lock section
