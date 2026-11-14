from fastapi import APIRouter, Depends

from app.api.actions import guarded
from app.api.auth import current_user, require_admin
from app.services import quality_audit, quality_scorecard, retrieval_check

router = APIRouter(prefix="/api/quality", dependencies=[Depends(current_user)])


@router.get("/retrieval-check", dependencies=[Depends(require_admin)])
def get_retrieval_check():
    """Builds test questions from stored text and tables and measures whether the right chunk comes back. Reads only;
    takes some seconds (the embedding model is loaded on first use)."""
    return guarded(retrieval_check.run_check)


@router.get("/scorecard")
def get_scorecard():
    """A grade for what is stored (readable, searchable, complete, checked) and what the grade does not cover."""
    return quality_scorecard.scorecard()


@router.get("/audit")
def get_audit():
    """Chunks in the vector DB by text-quality verdict (ok / suspect / garbled), and the worst documents."""
    return quality_audit.audit()
