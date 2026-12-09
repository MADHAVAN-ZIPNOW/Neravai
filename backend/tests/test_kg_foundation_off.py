"""Phase A must not change RAG at all: with the KG foundation in place and every KG flag off, nothing in RAG or search knows the KG exists."""
import pathlib

from app.kg import settings
from app.rag import settings as rag_settings
from app.rag.retrieval.retrievers import default_retrievers

APP = pathlib.Path(__file__).resolve().parents[1] / "app"


def test_kg_is_a_known_and_registered_method_but_never_in_the_default_plan():
    assert "kg" in rag_settings.KNOWN_METHODS and "kg" in default_retrievers()
    assert "kg" not in rag_settings.DEFAULT_PLAN
    assert set(default_retrievers()) == {"dense", "bm25", "metadata_dense", "metadata_bm25", "kg"}


def test_the_default_rag_search_plan_is_unchanged():
    assert tuple(rag_settings.RagSettings().search_plan) == tuple(rag_settings.DEFAULT_PLAN)


def test_only_the_known_hooks_import_the_kg_and_only_lazily():
    allowed = {"rag/retrieval/retrievers.py", "rag/retrieval/planner.py", "rag/retrieval/fusion_stage.py", "rag/cache/answer_cache.py", "rag/cache/kg_state.py", "api/kg.py", "api/rag_answers.py", "api/main.py"}
    offenders = []
    for folder in ("rag", "search", "api", "services", "pipeline", "workers"):
        for path in (APP / folder).rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            if "app.kg" in text or "from app import kg" in text:
                offenders.append(str(path.relative_to(APP)).replace("\\", "/"))
                top_level = [line for line in text.splitlines() if line.startswith(("import app.kg", "from app.kg"))]
                assert top_level == [] or path.name == "kg.py", f"{path.name} imports the KG at module level"   # api/kg.py IS the KG's own endpoint
    assert set(offenders) <= allowed and offenders       # exactly the hooks, each importing inside a function


def test_every_kg_flag_is_off_by_default():
    config = settings.load({})
    assert config.enabled is False and config.graph_enabled is False


def test_the_kg_package_holds_ingestion_and_search_but_no_fusion_or_retriever_code():
    names = {path.name for path in (APP / "kg").rglob("*.py")}
    assert {"ingest.py", "reader.py", "validate.py", "resolve.py", "payload.py", "writer.py"} <= names
    assert "search.py" in names and not {n for n in names if "fusion" in n or "retriev" in n}
