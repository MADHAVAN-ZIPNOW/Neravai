"""Shared pieces for the assistant endpoints: the model client, and one place that turns service errors into
safe HTTP answers (no case data, no stack traces, no database details)."""
import logging
from contextlib import contextmanager
from typing import Iterator

from fastapi import HTTPException
from sqlalchemy.exc import SQLAlchemyError

from app.petition.services.case_service import CaseNotFound, InvalidChange, NoTemplateSelected, TemplateNotUsable
from app.petition.services.chat_service import ChatNotFound
from app.petition.services.local_template_storage import InvalidTemplatePath, StorageError, TemplateFileMissing
from app.petition.services.claude_petition_client import petition_llm
from app.petition.services.ollama_client import OllamaBadResponse, OllamaClient, OllamaError, OllamaUnavailable
from app.petition.services.template_renderer import InvalidCaseData, MissingRequiredFields, UnresolvedPlaceholders
from app.petition.services.template_selection_service import TemplateSelectionUnavailable

log = logging.getLogger("app.assistant_api")


def get_ollama() -> OllamaClient:
    """Overridable in tests. Claude when PETITION_LLM_PROVIDER=claude, else the local Ollama server."""
    return petition_llm()


def _fail(status: int, message: str, details: list[str] | None = None) -> HTTPException:
    return HTTPException(status_code=status, detail=message + (": " + ", ".join(details) if details else ""))


@contextmanager
def assistant_errors() -> Iterator[None]:
    try:
        yield
    except (ChatNotFound, CaseNotFound) as exc:
        raise _fail(404, "Not found") from exc
    except InvalidChange as exc:
        raise _fail(422, "Some changes are not valid", exc.problems) from exc
    except MissingRequiredFields as exc:
        raise _fail(422, "Required details are missing", exc.details) from exc
    except (InvalidCaseData, UnresolvedPlaceholders) as exc:
        raise _fail(422, str(exc), exc.details) from exc
    except TemplateNotUsable as exc:
        raise _fail(422, "This template cannot be used here") from exc
    except NoTemplateSelected as exc:
        raise _fail(409, "Choose a template first") from exc
    except TemplateFileMissing as exc:
        raise _fail(409, "The template's DOCX file is missing; upload it again") from exc
    except OllamaUnavailable as exc:
        raise _fail(503, str(exc)) from exc
    except OllamaBadResponse as exc:
        raise _fail(502, str(exc)) from exc
    except OllamaError as exc:
        raise _fail(502, "The local model could not answer: " + str(exc)) from exc
    except (InvalidTemplatePath, StorageError) as exc:
        log.error("storage problem: %s", type(exc).__name__)
        raise _fail(500, "Document storage problem") from exc
    except (SQLAlchemyError, TemplateSelectionUnavailable) as exc:
        log.error("database error: %s", type(exc).__name__)
        raise _fail(503, "The database is temporarily unavailable") from exc
