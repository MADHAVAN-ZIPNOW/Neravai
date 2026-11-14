"""Local template storage settings. Read from the environment each time so tests can change them."""
import os
from pathlib import Path

DEFAULT_TEMPLATE_STORAGE_ROOT = "/var/legal_app/storage/templates"


def template_storage_root() -> Path:
    """TEMPLATE_STORAGE_ROOT: a private directory outside any served web folder."""
    return Path(os.environ.get("TEMPLATE_STORAGE_ROOT") or DEFAULT_TEMPLATE_STORAGE_ROOT)
