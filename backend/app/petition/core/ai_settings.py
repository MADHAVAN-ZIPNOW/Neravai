"""Settings for the petition assistant. Read from the environment each time so tests can change them."""
import os
from pathlib import Path

LLM_TIMEOUT_SECONDS = 300
DEFAULT_GENERATED_ROOT = "/var/legal_app/storage/generated"
DRAFT_ALLOWED_ENVIRONMENTS = ("development", "test")


def app_env() -> str:
    """APP_ENV: production (default, the safe one), development or test."""
    return (os.environ.get("APP_ENV") or "production").strip().lower()


def draft_templates_allowed() -> bool:
    """Draft and in-review templates may be used only while developing or testing."""
    return app_env() in DRAFT_ALLOWED_ENVIRONMENTS


def usable_template_statuses() -> tuple[str, ...]:
    return ("approved", "draft", "ready_for_legal_review") if draft_templates_allowed() else ("approved",)


def generated_storage_root() -> Path:
    """GENERATED_STORAGE_ROOT: a private folder outside any served web folder."""
    return Path(os.environ.get("GENERATED_STORAGE_ROOT") or DEFAULT_GENERATED_ROOT)
