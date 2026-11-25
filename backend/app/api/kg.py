"""GET /api/kg/health (admin): the KG's configuration and usage counters. `?probe=true` also tests the connection to a running Neo4j. Answers with flags, names,
counts and short codes only: never the password, the URI, a question, a name or a quote. Works (and shows everything OFF) when the KG is not in use."""
from fastapi import APIRouter, Depends

from app.api.auth import require_admin
from app.kg import metrics
from app.kg.health import kg_health

router = APIRouter(prefix="/api/kg", tags=["kg"], dependencies=[Depends(require_admin)])


@router.get("/health")
def health(probe: bool = False) -> dict:
    return {"health": kg_health(probe=probe), "metrics": metrics.snapshot()}
