"""An uploaded petition must not stay on disk once nobody needs it. DB-free checks of the sweep's file rules."""
from pathlib import Path

import pytest

from tests.petition.fakes import uid
from app.petition.builder import source_storage
from app.petition.services import batch_service


@pytest.fixture()
def storage(tmp_path: Path, monkeypatch) -> Path:
    root = tmp_path / "builds"
    root.mkdir()
    monkeypatch.setenv("BUILDER_STORAGE_ROOT", str(root))
    return root


def make_build_folder(root: Path, build_id) -> Path:
    folder = root / str(build_id)
    folder.mkdir()
    (folder / "source.docx").write_bytes(b"x")
    (folder / "extracted.json").write_text("{}")
    return folder


def test_only_folders_of_builds_that_are_still_needed_are_kept(storage):
    kept, gone = make_build_folder(storage, uid(5)), make_build_folder(storage, uid(6))
    assert source_storage.purge_orphans({uid(5)}) == 1
    assert kept.exists() and not gone.exists()


def test_purging_never_touches_anything_that_is_not_a_build_folder(storage):
    (storage / "zips").mkdir()
    (storage / "notes").mkdir()
    (storage / "readme.txt").write_text("keep")
    make_build_folder(storage, uid(9))
    assert source_storage.purge_orphans(set()) == 1
    assert (storage / "zips").exists() and (storage / "notes").exists() and (storage / "readme.txt").exists()


def test_a_stored_zip_is_removed_unless_its_batch_is_still_unpacking(storage):
    (storage / "zips").mkdir()
    for batch_id in (uid(1), uid(2)):
        (storage / "zips" / f"{batch_id}.zip").write_bytes(b"PK")
    (storage / "zips" / "other.txt").write_text("keep")
    assert source_storage.purge_orphan_zips({uid(2)}) == 1
    assert not (storage / "zips" / f"{uid(1)}.zip").exists() and (storage / "zips" / f"{uid(2)}.zip").exists()
    assert (storage / "zips" / "other.txt").exists()


def test_an_empty_or_missing_storage_folder_is_fine(tmp_path, monkeypatch):
    monkeypatch.setenv("BUILDER_STORAGE_ROOT", str(tmp_path / "nothing-here"))
    assert source_storage.purge_orphans(set()) == 0 and source_storage.purge_orphan_zips(set()) == 0


def test_the_retention_period_comes_from_the_environment_with_a_safe_default(monkeypatch):
    monkeypatch.delenv("BUILDER_RETENTION_DAYS", raising=False)
    assert batch_service.retention_days() == 14
    monkeypatch.setenv("BUILDER_RETENTION_DAYS", "3")
    assert batch_service.retention_days() == 3
    for bad in ("soon", "0", "-4", ""):
        monkeypatch.setenv("BUILDER_RETENTION_DAYS", bad)
        assert batch_service.retention_days() >= 1
