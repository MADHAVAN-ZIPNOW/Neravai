"""The base of every RAG model: frozen (a stage returns a new copy, never changes one) and strict about unknown fields."""
import uuid

from pydantic import BaseModel, ConfigDict


class Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", arbitrary_types_allowed=True)


def new_trace_id() -> str:
    return uuid.uuid4().hex
