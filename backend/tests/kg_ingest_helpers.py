"""Shared test data for the KG ingestion tests. Synthetic text only (no client data). A scripted extractor stands in for Claude, a small fake
connection stands in for PostgreSQL, and FakeDriver (fake_neo4j.py) stands in for Neo4j."""
from typing import Any, Dict, List, Optional

from app.kg.normalize import ALIASES
from app.search.access import UNRESTRICTED, AccessScope

TA_ACT = next(alias for (label, alias), target in ALIASES.items() if label == "Statute" and target == "hindu marriage act" and alias[0] > "஀")
EN_TEXT = ("The petitioner invokes Section 13(1) of the Hindu Marriage Act, 1955 before the Family Court, Madurai. "
           "The Madras High Court interpreted Section 13(1) of the Hindu Marriage Act, 1955 in Savitri v. Govind Singh. " * 2)
TA_TEXT = (f"மனுதாரர் {TA_ACT} பிரிவு 13(1)-ன் கீழ் மனு தாக்கல் செய்துள்ளார். சென்னை உயர் நீதிமன்றம் இந்த சட்டத்தை விளக்கியுள்ளது. " * 3)
MIXED_TEXT = (f"The petition is filed under Section 13(1) of the Hindu Marriage Act, 1955. {TA_ACT} பிரிவு 13(1) என்பது விவாகரத்து பற்றியது. "
              "Orders were passed by the Madras High Court. " * 3)


def reply_en() -> Dict[str, Any]:
    return {"entities": [
        {"id": "e1", "type": "Statute", "name": "Hindu Marriage Act, 1955", "confidence": 0.95, "uncertain": False},
        {"id": "e2", "type": "Section", "name": "Section 13(1)", "confidence": 0.9, "uncertain": False},
        {"id": "e3", "type": "Court", "name": "Madras High Court", "confidence": 0.9, "uncertain": False},
        {"id": "e4", "type": "Case", "name": "Savitri v. Govind Singh", "confidence": 0.6, "uncertain": False}],
        "relationships": [
            {"type": "HAS_SECTION", "source": "e1", "target": "e2", "quote": "Section 13(1) of the Hindu Marriage Act, 1955", "confidence": 0.9, "uncertain": False},
            {"type": "INTERPRETS", "source": "e4", "target": "e1", "quote": "Hindu Marriage Act, 1955 in Savitri v. Govind Singh", "confidence": 0.8, "uncertain": False},
            {"type": "CITED_BY", "source": "e2", "target": "CHUNK", "quote": "Section 13(1)", "confidence": 0.85, "uncertain": False}]}


def reply_ta() -> Dict[str, Any]:
    return {"entities": [
        {"id": "e1", "type": "Statute", "name": TA_ACT, "confidence": 0.9, "uncertain": False},
        {"id": "e2", "type": "Section", "name": "பிரிவு 13(1)", "confidence": 0.85, "uncertain": False},
        {"id": "e3", "type": "Court", "name": "சென்னை உயர் நீதிமன்றம்", "confidence": 0.8, "uncertain": True}],
        "relationships": [
            {"type": "HAS_SECTION", "source": "e1", "target": "e2", "quote": f"{TA_ACT} பிரிவு 13(1)", "confidence": 0.8, "uncertain": False}]}


def reply_mixed() -> Dict[str, Any]:
    return {"entities": [
        {"id": "e1", "type": "Statute", "name": "Hindu Marriage Act, 1955", "confidence": 0.95, "uncertain": False},
        {"id": "e2", "type": "Section", "name": "Section 13(1)", "confidence": 0.9, "uncertain": False},
        {"id": "e3", "type": "Statute", "name": TA_ACT, "confidence": 0.9, "uncertain": False}],
        "relationships": [
            {"type": "HAS_SECTION", "source": "e1", "target": "e2", "quote": "Section 13(1) of the Hindu Marriage Act, 1955", "confidence": 0.9, "uncertain": False}]}


class ScriptedExtractor:
    """Returns a prepared reply per language of the text it is given; counts calls; can be told to fail."""
    version = "scripted/test"

    def __init__(self, replies: Optional[Dict[str, Any]] = None, fail_for: Optional[set] = None) -> None:
        self.replies = replies or {"en": reply_en(), "ta": reply_ta(), "mixed": reply_mixed()}
        self.fail_for = fail_for or set()
        self.calls: List[str] = []

    def extract(self, masked_text: str, language: str) -> Any:
        from app.kg.claude_extractor import ExtractionFailed
        self.calls.append(masked_text)
        if language in self.fail_for:
            raise ExtractionFailed("timeout")
        reply = self.replies[language]
        return reply(masked_text) if callable(reply) else reply


def chunk(chunk_id: int, document_id: int, text: str, metadata: Optional[dict] = "default", tokens: int = 200, language: str = "english") -> dict:
    if metadata == "default":
        metadata = {"folder_path": "clients/raja", "case_numbers": ["WP 12/2024"], "language": language}
    metadata = dict(metadata) if isinstance(metadata, dict) else metadata
    if isinstance(metadata, dict):
        metadata.setdefault("language", language)
    return {"chunk_id": chunk_id, "document_id": document_id, "document_version_id": document_id * 10, "content": text,
            "content_hash": f"{chunk_id:064x}", "metadata": metadata, "token_count": tokens, "chars": len(text),
            "language": language, "has_cue": True}


class _Cursor:
    def __init__(self, rows):
        self.rows = rows

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchall(self):
        return list(self.rows)


class FakeConn:
    """Answers the three queries the reader makes. The access scope is applied the way the SQL would (AccessScope.allows)."""

    def __init__(self, chunks: List[dict], scope: AccessScope = UNRESTRICTED) -> None:
        self.chunks, self.scope = chunks, scope
        self.statements: List[str] = []

    def _visible(self):
        return [c for c in self.chunks if self.scope.allows(c["document_id"], c["metadata"] if isinstance(c["metadata"], dict) else {})]

    def execute(self, sql: str, params: Optional[dict] = None):
        self.statements.append(sql)
        if "count(*) AS n" in sql:
            return _Cursor([{"n": len(self.chunks)}])
        if "AS has_cue" in sql:
            return _Cursor(self._visible())
        if "c.id = ANY" in sql:
            wanted = set(params["ids"])
            return _Cursor([c for c in self._visible() if c["chunk_id"] in wanted])
        raise AssertionError("unexpected query")


def standard_chunks() -> List[dict]:
    return [chunk(1, 1, EN_TEXT, language="english"), chunk(2, 1, EN_TEXT + " More.", language="english"),
            chunk(3, 2, TA_TEXT, language="tamil", metadata={"folder_path": "clients/kumar", "case_numbers": []}),
            chunk(4, 3, MIXED_TEXT, language="mixed", metadata={"folder_path": "clients/raja"})]
