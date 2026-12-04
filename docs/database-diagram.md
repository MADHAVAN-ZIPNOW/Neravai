# Database relationship diagram: template builder, cases and generated petitions

Tables created by Alembic migrations 0005 to 0009, and moved to **UUID primary keys by migration 0015**. The diagram is made from
the SQLAlchemy models (`backend/app/petition/db/*_models.py`), so it matches the code. Other tables (documents, chunks, search,
users, Claude tokens) are not part of this diagram.

## How to read it

- `PK` primary key, `FK` foreign key. Every `id` and every foreign key below is a `uuid`.
- `||--o{` one parent, zero or more children (the child column is NOT NULL).
- `|o--o{` the child column may be empty (for example a case that has no template yet).
- A relationship labelled `template_id + section_id` is a composite foreign key: the pair must exist in `template_sections`.

## Diagram

```mermaid
erDiagram
    template_build_batches {
        uuid id PK
        text created_by
        bool closed
        text refine_status
        jsonb refine_report
        text zip_path
        text unpack_status
        text unpack_error
        jsonb unpack_report
        timestamptz created_at
        timestamptz refined_at
    }
    template_builds {
        uuid id PK
        text created_by
        text source_name
        text source_sha256
        int source_bytes
        text source_path
        text status
        text stage
        int progress
        text error_code
        text error_message
        jsonb draft_json
        jsonb report
        jsonb decisions
        uuid template_id FK
        uuid batch_id FK
        text source_text_sha256
        jsonb fingerprints
        timestamptz created_at
        timestamptz updated_at
        timestamptz finished_at
    }
    template_build_events {
        uuid id PK
        uuid build_id FK
        text stage
        text status
        text detail
        int duration_ms
        timestamptz created_at
    }
    templates {
        uuid id PK
        text template_name
        text petition_type
        text jurisdiction
        text language
        text version
        text status
        text file_path
        text source_document_id
        text template_summary
        jsonb raw_template_json
        text created_by
        text approved_by
        text variant_label
        text variant_description
        text content_fingerprint
        uuid build_id FK
        timestamptz created_at
        timestamptz updated_at
    }
    template_sections {
        uuid id PK
        uuid template_id FK
        text section_id
        text section_name
        int section_order
        text section_type
        text original_text
        text cleaned_template_text
        jsonb placeholders
        bool is_required
        jsonb condition
        text notes
        timestamptz created_at
        timestamptz updated_at
    }
    template_fields {
        uuid id PK
        uuid template_id FK
        text field_key
        text field_label
        text field_type
        bool is_required
        text validation_rule
        text example_value
        text source
        bool sensitive
        jsonb depends_on
        jsonb item_schema
        timestamptz created_at
        timestamptz updated_at
    }
    template_conditions {
        uuid id PK
        uuid template_id FK
        text condition_key
        text condition_operator
        jsonb condition_value
        text include_section_id FK
        text exclude_section_id FK
        text description
        timestamptz created_at
        timestamptz updated_at
    }
    ai_section_rules {
        uuid id PK
        uuid template_id FK
        text section_id FK
        text section_name
        text placeholder
        jsonb required_inputs
        text[] approved_clause_types
        text drafting_instructions
        text[] must_not_include
        text[] validation_rules
        bool requires_lawyer_approval
        timestamptz created_at
        timestamptz updated_at
    }
    template_audit_logs {
        uuid id PK
        uuid template_id FK
        text action
        text actor_id
        jsonb old_value
        jsonb new_value
        timestamptz created_at
    }
    cases {
        uuid id PK
        text user_id
        uuid template_id FK
        text template_version
        text petition_type
        text jurisdiction
        text language
        text status
        jsonb case_data
        timestamptz created_at
        timestamptz updated_at
    }
    chat_sessions {
        uuid id PK
        text user_id
        uuid case_id FK
        text title
        timestamptz created_at
        timestamptz updated_at
    }
    chat_messages {
        uuid id PK
        uuid chat_session_id FK
        text role
        text content
        timestamptz created_at
    }
    generated_documents {
        uuid id PK
        uuid case_id FK
        uuid template_id FK
        text template_version
        text status
        text file_path
        text created_by
        timestamptz created_at
    }
    template_build_batches |o--o{ template_builds : "batch_id"
    templates |o--o{ template_builds : "template_id"
    template_builds ||--o{ template_build_events : "build_id"
    template_builds |o--o{ templates : "build_id"
    templates ||--o{ template_sections : "template_id"
    templates ||--o{ template_fields : "template_id"
    template_sections |o--o{ template_conditions : "template_id + exclude_section_id"
    template_sections ||--o{ template_conditions : "template_id + include_section_id"
    templates ||--o{ template_conditions : "template_id"
    template_sections ||--o{ ai_section_rules : "template_id + section_id"
    templates ||--o{ ai_section_rules : "template_id"
    templates ||--o{ template_audit_logs : "template_id"
    templates |o--o{ cases : "template_id"
    cases ||--o{ chat_sessions : "case_id"
    chat_sessions ||--o{ chat_messages : "chat_session_id"
    cases ||--o{ generated_documents : "case_id"
    templates ||--o{ generated_documents : "template_id"
```

## The tables in one line each

| Group | Table | Holds |
|---|---|---|
| Template builder | `template_build_batches` | Petitions uploaded together (one upload or one ZIP); drives the comparison that finds shared wording. |
| | `template_builds` | One uploaded petition turned into a draft template: status, progress, masked draft JSON, report, the lawyer's decisions. |
| | `template_build_events` | Step-by-step log of a build (stage, status, duration). Deleted with its build. |
| Templates | `templates` | A stored template: name, version, petition type, jurisdiction, language, status (draft, ready for legal review, approved), file path, full JSON. |
| | `template_sections` | The ordered sections of a template and their text with `{{placeholders}}`. |
| | `template_fields` | The details a template asks for (key, label, type, required, sensitive). |
| | `template_conditions` | "If this answer, include or exclude that section" rules. |
| | `ai_section_rules` | Rules for the sections Claude drafts (inputs, must-not-include, approval needed). |
| | `template_audit_logs` | Who created or changed a template, with the old and new values. Rows cannot be changed or deleted (database trigger). |
| Cases and chat | `cases` | One lawyer's petition in progress: facts, chosen template, status. |
| | `chat_sessions` | A chat that belongs to a case. |
| | `chat_messages` | The messages of a chat, in order. |
| | `generated_documents` | A petition file made from a case and a template version; only a relative file path is stored. |

## Delete rules

- Almost every link is `ON DELETE RESTRICT`: a template that has sections, cases, builds or documents cannot be deleted by accident.
- `template_build_events` follow their build (`CASCADE`).
- `templates.build_id` and `template_builds.batch_id` become empty if the build or batch is removed (`SET NULL`).

## Primary keys (task 2133)

- Type: `uuid`. The application makes **UUID version 7** (`backend/app/petition/db/ids.py`): the first 48 bits are the creation time,
  so newer ids sort after older ones (lists "newest first" and chat messages "in order" keep working, and the index stays compact).
- The database also has `DEFAULT gen_random_uuid()`, so a row inserted by hand or by another program still gets an id.
- An id does not reveal how many rows exist and cannot be guessed from the previous one.
- The API sends and accepts ids as strings, for example `/api/template-builds/0197c1a2-7f3e-7b10-8c4d-5e6f7a8b9c0d`.
  A value that is not a UUID is answered with `422`.
- Files already stored under a number (`generated/5/9.docx`) keep working: the stored path is not changed.

## Regenerate

```
cd backend
python ../scripts/generate_db_diagram.py
```

Paste the output between the `mermaid` fences above. The page renders in GitHub, Azure DevOps wikis and VS Code (Mermaid preview).
