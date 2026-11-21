"""Loads and validates golden datasets.

- `load_dataset` reads the versioned JSON format (schema.GoldenDataset). Errors name the question index, field and error type only: pydantic's
  own messages echo the input value, which would put question text into a log.
- `load_lawyer_dataset` is the import for real, lawyer-approved questions. Such a file may describe confidential matters, so it is refused
  when it lies inside the repository (keep it on the data disk), and only approved questions are scored.
- `check_seed_references` confirms that a seed dataset only points at documents and chunks of the invented corpus.
"""
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Union

from pydantic import ValidationError

from app.rag.answer_eval.schema import GoldenDataset, GoldenQuestion

def _repository_root() -> Path:
    """The repository root when it is present (backend/.. holding a backend folder), else the backend folder itself (the container mounts
    only backend/ at /src, whose parent is '/': that must never count as the repository)."""
    backend = Path(__file__).resolve().parents[3]
    parent = backend.parent
    return parent if parent != Path(parent.anchor) and (parent / "backend").is_dir() else backend


REPOSITORY = _repository_root()
SEED_DATASET = Path(__file__).resolve().parent / "datasets" / "seed-golden.v1.json"


class DatasetError(ValueError):
    """A dataset that cannot be used. The message never contains question, fact or quote text."""


def _safe_errors(error: ValidationError, raw: Any) -> str:
    parts = []
    for item in error.errors(include_input=False, include_url=False):
        loc = list(item.get("loc", ()))
        if len(loc) >= 2 and loc[0] == "questions" and isinstance(loc[1], int):
            qid = _question_id(raw, loc[1])
            loc = [f"questions[{loc[1]}]" + (f"({qid})" if qid else "")] + loc[2:]
        parts.append(f"{'.'.join(str(p) for p in loc) or 'dataset'}: {item.get('type')}{_hint(item)}")
    return "; ".join(parts)


def _hint(item: dict) -> str:
    """The validator's own message for model-level checks (these are written in code and carry no input text)."""
    if item.get("type") == "value_error":
        return " (" + str(item.get("msg", "")).replace("Value error, ", "") + ")"
    return ""


def _question_id(raw: Any, index: int) -> str:
    try:
        qid = raw["questions"][index].get("id", "")
        return qid if isinstance(qid, str) and len(qid) <= 41 and qid.replace("-", "").replace("_", "").isalnum() else ""
    except (KeyError, IndexError, TypeError, AttributeError):
        return ""


def parse_dataset(raw: Dict[str, Any]) -> GoldenDataset:
    try:
        return GoldenDataset.model_validate(raw)
    except ValidationError as error:
        raise DatasetError(_safe_errors(error, raw)) from None


def load_dataset(path: Union[str, Path]) -> GoldenDataset:
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise DatasetError(f"cannot read the dataset: {type(error).__name__}") from None
    return parse_dataset(raw)


def inside_repository(path: Union[str, Path], repository: Path = REPOSITORY) -> bool:
    resolved = Path(path).resolve()
    return resolved == repository or repository in resolved.parents


def load_lawyer_dataset(path: Union[str, Path], repository: Path = REPOSITORY) -> GoldenDataset:
    """A lawyer-approved dataset kept OUTSIDE the repository (it may describe real matters)."""
    if inside_repository(path, repository):
        raise DatasetError("a lawyer dataset must be kept outside the repository (it may describe confidential matters)")
    dataset = load_dataset(path)
    if dataset.origin != "lawyer":
        raise DatasetError("this file is not a lawyer dataset (origin must be 'lawyer')")
    return dataset


def usable(dataset: GoldenDataset) -> List[GoldenQuestion]:
    """Questions that may be scored: every seed question (author labels, reported as a smoke test), or only APPROVED lawyer questions."""
    if dataset.origin == "seed":
        return list(dataset.questions)
    return [q for q in dataset.questions if q.review.status == "approved"]


def select(questions: Sequence[GoldenQuestion], ids: Iterable[str] = (), category: Optional[str] = None) -> List[GoldenQuestion]:
    wanted = set(ids)
    unknown = wanted - {q.id for q in questions}
    if unknown:
        raise DatasetError(f"unknown question ids {sorted(unknown)}")
    chosen = [q for q in questions if (not wanted or q.id in wanted) and (category is None or category in q.categories)]
    if not chosen:
        raise DatasetError("the selection matches no question")
    return chosen


def question_hash(question: GoldenQuestion) -> str:
    return hashlib.sha256(question.model_dump_json().encode("utf-8")).hexdigest()[:16]


def dataset_hash(dataset: GoldenDataset) -> str:
    """Changes whenever any question, expectation or version changes; two runs are comparable question by question via question_hash."""
    body = json.dumps([question_hash(q) for q in sorted(dataset.questions, key=lambda q: q.id)] + [dataset.dataset_version])
    return hashlib.sha256(body.encode("utf-8")).hexdigest()[:16]


def check_seed_references(dataset: GoldenDataset, documents: Iterable[str], chunks: Dict[str, str]) -> None:
    """Every reference of a seed dataset must exist in the invented corpus (`chunks`: chunk key -> document key)."""
    known_docs = set(documents)
    problems = []
    for q in dataset.questions:
        for ref in list(q.sources) + list(q.forbidden):
            if ref.document not in known_docs:
                problems.append(f"{q.id}.{ref.ref}: unknown document")
            elif ref.chunk and chunks.get(ref.chunk) != ref.document:
                problems.append(f"{q.id}.{ref.ref}: unknown chunk for this document")
        for group in q.related_documents:
            if set(group) - known_docs:
                problems.append(f"{q.id}: related_documents names an unknown document")
    if problems:
        raise DatasetError("; ".join(problems))
