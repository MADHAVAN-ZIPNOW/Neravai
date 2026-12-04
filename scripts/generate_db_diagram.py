"""Prints the Mermaid ER diagram of the petition tables, read from the SQLAlchemy models (so it cannot drift from the code).
Run from the backend folder:  python ../scripts/generate_db_diagram.py  and paste the output into docs/database-diagram.md."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "backend"))
from app.petition.db import template_models, build_models, case_models  # noqa: F401
from app.petition.db.template_models import TemplateBase

ORDER = ["template_build_batches", "template_builds", "template_build_events", "templates", "template_sections",
         "template_fields", "template_conditions", "ai_section_rules", "template_audit_logs", "cases", "chat_sessions",
         "chat_messages", "generated_documents"]
tables = TemplateBase.metadata.tables
assert set(ORDER) == set(tables), set(tables) ^ set(ORDER)


def mtype(col):
    t = str(col.type).split("(")[0].upper()
    return {"UUID": "uuid", "TEXT": "text", "INTEGER": "int", "BOOLEAN": "bool", "JSONB": "jsonb", "ARRAY": "text[]",
            "DATETIME": "timestamptz", "TIMESTAMP": "timestamptz"}.get(t, t.lower())


lines = ["erDiagram"]
for name in ORDER:
    t = tables[name]
    lines.append(f"    {name} {{")
    fks = {c.name for c in t.columns if c.foreign_keys}
    for c in t.columns:
        keys = ",".join(k for k, on in (("PK", c.primary_key), ("FK", c.name in fks)) if on)
        lines.append(f"        {mtype(c)} {c.name}" + (f" {keys}" if keys else ""))
    lines.append("    }")
for name in ORDER:
    for con in sorted(tables[name].foreign_key_constraints, key=lambda c: (c.referred_table.name, [x.name for x in c.columns])):
        parent = con.referred_table.name
        cols = [c.name for c in con.columns]
        nullable = any(tables[name].columns[c].nullable for c in cols if c != "template_id") if len(cols) > 1 else tables[name].columns[cols[0]].nullable
        card = "|o--o{" if nullable else "||--o{"
        label = " + ".join(cols) if len(cols) > 1 else cols[0]
        lines.append(f'    {parent} {card} {name} : "{label}"')
print(chr(10).join(lines))
