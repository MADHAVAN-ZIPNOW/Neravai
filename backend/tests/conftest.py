import io
import os
import zipfile

# app/api/auth.py refuses to load without a real dashboard password
os.environ.setdefault("DASHBOARD_PASSWORD", "test-password-not-default")

import pytest  # noqa: E402


@pytest.fixture
def storage_root(tmp_path, monkeypatch):
    """A private storage root. Its name is 'templates', like /var/legal_app/storage/templates."""
    root = tmp_path / "storage" / "templates"
    root.mkdir(parents=True)
    monkeypatch.setenv("TEMPLATE_STORAGE_ROOT", str(root))
    return root


def make_docx(extra: dict | None = None) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("word/document.xml", "<document/>")
        for name, content in (extra or {}).items():
            archive.writestr(name, content)
    return buffer.getvalue()


@pytest.fixture
def docx_bytes() -> bytes:
    return make_docx()


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    """Tests never depend on the settings of the machine they run on (for example the dev container's)."""
    for name in ("APP_ENV", "GENERATED_STORAGE_ROOT", "TEMPLATE_STORAGE_ROOT"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def no_usage_tracking(monkeypatch):
    """Endpoint tests never open a database connection just to count usage."""
    for module in ("app.petition.api.chats", "app.petition.api.cases"):
        monkeypatch.setattr(f"{module}.record_event", lambda *args, **kwargs: None, raising=False)
