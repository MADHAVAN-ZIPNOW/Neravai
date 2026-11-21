"""retrieval evaluation: golden questions with lawyer review, stable relevance labels, stored runs.

New tables only (`document_chunks` is not touched). Labels point at a stable anchor (document key, page range, evidence quote), never
at a chunk id, because reprocessing a document recreates its chunk ids; labels are resolved to the current chunk ids at evaluation time.
A question can only be approved or rejected with a reviewer and a review time (database constraint).
`workspace_id` is present for future multi-workspace use; the value is always the default workspace today.
`expected_facts` (the facts a correct answer must contain) is a lawyer-reviewed PROXY for answer correctness, used by the generation
evaluation; it is not a full ground truth and every report that uses it says so.
"""
from alembic import op

revision = "0011"
down_revision = "0010"

REVIEW_STATUSES = "'draft', 'approved', 'rejected', 'needs_revision'"


def upgrade() -> None:
    op.execute(f"""
        CREATE TABLE eval_questions (
            question_id TEXT PRIMARY KEY,
            workspace_id BIGINT NOT NULL DEFAULT 1,
            question TEXT NOT NULL,
            language TEXT NOT NULL CHECK (language IN ('english', 'tamil', 'mixed')),
            intent TEXT NOT NULL,
            expected_answer_summary TEXT,
            expected_facts JSONB NOT NULL DEFAULT '[]'::jsonb,
            required_entities JSONB NOT NULL DEFAULT '[]'::jsonb,
            required_filters JSONB NOT NULL DEFAULT '{{}}'::jsonb,
            acceptable_refusal BOOLEAN NOT NULL DEFAULT FALSE,
            difficulty TEXT NOT NULL DEFAULT 'medium' CHECK (difficulty IN ('easy', 'medium', 'hard')),
            tags TEXT[] NOT NULL DEFAULT '{{}}',
            origin TEXT NOT NULL DEFAULT 'drafted' CHECK (origin IN ('drafted', 'lawyer')),
            review_status TEXT NOT NULL DEFAULT 'draft' CHECK (review_status IN ({REVIEW_STATUSES})),
            reviewer TEXT,
            reviewed_at TIMESTAMPTZ,
            review_comment TEXT,
            notes TEXT,
            created_by TEXT NOT NULL DEFAULT 'system',
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT ck_eval_reviewed_has_reviewer CHECK (
                review_status NOT IN ('approved', 'rejected') OR (reviewer IS NOT NULL AND btrim(reviewer) <> '' AND reviewed_at IS NOT NULL))
        )""")
    op.execute("CREATE INDEX ix_eval_questions_status ON eval_questions (review_status, language)")
    op.execute("""
        CREATE TABLE eval_relevance_labels (
            id BIGSERIAL PRIMARY KEY,
            question_id TEXT NOT NULL REFERENCES eval_questions(question_id) ON DELETE CASCADE,
            document_key TEXT NOT NULL,
            page_start INT NOT NULL CHECK (page_start >= 1),
            page_end INT NOT NULL,
            evidence_quote TEXT,
            quote_hash CHAR(64),
            grade SMALLINT NOT NULL DEFAULT 2 CHECK (grade IN (1, 2)),
            chunk_id_cache BIGINT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT ck_eval_label_pages CHECK (page_end >= page_start)
        )""")
    op.execute("CREATE INDEX ix_eval_labels_question ON eval_relevance_labels (question_id)")
    op.execute("""
        CREATE TABLE eval_runs (
            id BIGSERIAL PRIMARY KEY,
            workspace_id BIGINT NOT NULL DEFAULT 1,
            label TEXT,
            git_commit TEXT,
            embedding_tag TEXT,
            dataset_hash TEXT NOT NULL,
            n_questions INT NOT NULL,
            config JSONB NOT NULL DEFAULT '{}'::jsonb,
            report JSONB NOT NULL,
            started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            finished_at TIMESTAMPTZ
        )""")
    op.execute("""
        CREATE TABLE eval_run_results (
            id BIGSERIAL PRIMARY KEY,
            run_id BIGINT NOT NULL REFERENCES eval_runs(id) ON DELETE CASCADE,
            question_id TEXT NOT NULL,
            method TEXT NOT NULL,
            ranked_chunk_ids BIGINT[] NOT NULL DEFAULT '{}',
            metrics JSONB NOT NULL DEFAULT '{}'::jsonb,
            latency_ms REAL,
            error TEXT
        )""")
    op.execute("CREATE INDEX ix_eval_run_results_run ON eval_run_results (run_id, question_id)")


def downgrade() -> None:
    for table in ("eval_run_results", "eval_runs", "eval_relevance_labels", "eval_questions"):
        op.execute(f"DROP TABLE IF EXISTS {table}")
