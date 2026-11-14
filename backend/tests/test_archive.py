"""Archive: listing what Start fresh set aside, and adding files back into the pipeline."""
import pytest

from app.services import archive
from app.services.job_actions import ActionError

BATCH = "20261105-120000"


def make_archive(tmp_path, monkeypatch, source=()):
    monkeypatch.setattr(archive, "data_dir", lambda name: str(tmp_path / name))
    monkeypatch.setattr(archive, "source_file_set", lambda: set(source))
    root = tmp_path / "_archive" / BATCH
    for rel in ("processed/case/a.pdf", "processed/b.docx", "images/p.jpg", "quarantine/bad.exe", "processing_.work/w.pdf"):
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x" * 10)
    (tmp_path / "incoming").mkdir()
    return tmp_path


def test_listing_skips_converted_work_files_and_flags_files_a_run_would_not_bring_back(tmp_path, monkeypatch):
    make_archive(tmp_path, monkeypatch, source={"case/a.pdf"})
    listing = archive.list_files(BATCH, "", False, "", 100)
    paths = {item["path"]: item["in_source"] for item in listing["items"]}
    assert "processing_.work/w.pdf" not in paths
    assert paths["processed/case/a.pdf"] is True and paths["processed/b.docx"] is False
    only_missing = archive.list_files(BATCH, "", True, "", 100)
    assert {item["path"] for item in only_missing["items"]} == {"processed/b.docx", "images/p.jpg", "quarantine/bad.exe"}


def test_batches_are_listed_newest_first_with_counts(tmp_path, monkeypatch):
    make_archive(tmp_path, monkeypatch)
    (tmp_path / "_archive" / "20260101-000000").mkdir()
    batches = archive.list_batches()
    assert [b["name"] for b in batches] == [BATCH, "20260101-000000"]
    assert batches[0]["files"] == 4 and batches[0]["by_folder"]["processed"] == 2


def test_restore_moves_files_into_incoming_without_overwriting(tmp_path, monkeypatch):
    make_archive(tmp_path, monkeypatch)
    monkeypatch.setattr(archive, "db", lambda: _FakeDb())
    monkeypatch.setattr(archive, "audit", lambda *args, **kwargs: None)
    (tmp_path / "incoming" / "b.docx").write_bytes(b"already here")
    result = archive.restore(BATCH, ["processed/b.docx", "processed/case/a.pdf", "processed/nope.pdf"], "admin")
    assert result == {"restored": 2, "missing": 1}
    assert (tmp_path / "incoming" / "b.docx").read_bytes() == b"already here"  # the existing file is untouched
    assert (tmp_path / "incoming" / "case" / "a.pdf").exists()
    assert len(list((tmp_path / "incoming").glob("b__*.docx"))) == 1
    assert not (tmp_path / "_archive" / BATCH / "processed" / "case" / "a.pdf").exists()  # moved, not copied


def test_only_real_archived_files_can_be_restored(tmp_path, monkeypatch):
    make_archive(tmp_path, monkeypatch)
    monkeypatch.setattr(archive, "db", lambda: _FakeDb())
    monkeypatch.setattr(archive, "audit", lambda *args, **kwargs: None)
    (tmp_path / "secret.txt").write_text("not archived")
    result = archive.restore(BATCH, ["../../secret.txt", "processing_.work/w.pdf"], "admin")
    assert result == {"restored": 0, "missing": 2}
    assert (tmp_path / "secret.txt").exists()


def test_bad_batch_names_are_refused(tmp_path, monkeypatch):
    make_archive(tmp_path, monkeypatch)
    for bad in ("../x", "2026", "20261105-120000/../.."):
        with pytest.raises(ActionError):
            archive.batch_root(bad)


class _FakeDb:
    def __enter__(self):
        return None

    def __exit__(self, *args):
        return False
