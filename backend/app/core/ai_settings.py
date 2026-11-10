"""Settings for the local AI assistant. Read from the environment each time so tests can change them."""
import os
from pathlib import Path

DEFAULT_OLLAMA_BASE_URL = "http://localhost:11434"
DEFAULT_OLLAMA_MODEL = "qwen2.5:7b"
OLLAMA_TIMEOUT_SECONDS = 300
DEFAULT_GENERATED_ROOT = "/var/legal_app/storage/generated"
DRAFT_ALLOWED_ENVIRONMENTS = ("development", "test")


def ollama_base_url() -> str:
    return (os.environ.get("OLLAMA_BASE_URL") or DEFAULT_OLLAMA_BASE_URL).rstrip("/")


def ollama_model() -> str:
    return os.environ.get("OLLAMA_MODEL") or DEFAULT_OLLAMA_MODEL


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

# Speed on a CPU-only PC: keep the model in memory between messages (a cold load takes ~40 s), use a small
# context, and cap the answer so the model never writes more JSON than the schema needs.
OLLAMA_KEEP_ALIVE = "30m"
OLLAMA_NUM_CTX = 3072
OLLAMA_NUM_PREDICT = 450
