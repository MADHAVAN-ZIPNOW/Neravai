"""Start fresh: the safety rules (nothing here touches a real database)."""
import os

import pytest

from app.services import fresh_start
from app.services.job_actions import ActionError


def test_wrong_phrase_is_refused():
    for wrong in ("", "start", "START  FRESH?", "yes"):
        with pytest.raises(ActionError):
            fresh_start.require_phrase(wrong)
    fresh_start.require_phrase("START FRESH")
    fresh_start.require_phrase("  START FRESH \n")


def test_refused_while_jobs_are_running_or_files_are_waiting():
    assert "3 job(s)" in fresh_start.blocked_reason(3, 0)
    assert "2 file(s)" in fresh_start.blocked_reason(0, 2)
    assert fresh_start.blocked_reason(0, 0) is None


def test_every_pipeline_table_is_emptied_and_users_and_audit_are_not():
    assert "documents" in fresh_start.TABLES and "document_chunks" in fresh_start.TABLES
    assert "users" not in fresh_start.TABLES and "audit_log" not in fresh_start.TABLES


def test_files_are_moved_into_a_dated_archive_not_deleted(tmp_path, monkeypatch):
    monkeypatch.setattr(fresh_start, "data_dir", lambda name: str(tmp_path / name))
    monkeypatch.setattr(fresh_start, "ensure_data_dirs", lambda: None)
    (tmp_path / "processed" / "case").mkdir(parents=True)
    (tmp_path / "processed" / "case" / "a.pdf").write_bytes(b"deed")
    (tmp_path / "images").mkdir()
    (tmp_path / "images" / "p.jpg").write_bytes(b"photo")
    moved = fresh_start.archive_files("20261105-120000")
    archive = tmp_path / "_archive" / "20261105-120000"
    assert moved["processed"] == 1 and moved["images"] == 1
    assert (archive / "processed" / "case" / "a.pdf").read_bytes() == b"deed"
    assert (archive / "images" / "p.jpg").read_bytes() == b"photo"
    assert not os.path.exists(tmp_path / "processed")  # moved away, so the pipeline starts with empty folders


def test_work_folder_is_renamed_inside_processing_not_copied_to_the_archive(tmp_path, monkeypatch):
    monkeypatch.setattr(fresh_start, "data_dir", lambda name: str(tmp_path / name))
    monkeypatch.setattr(fresh_start, "ensure_data_dirs", lambda: None)
    work = tmp_path / "processing" / ".work" / "abc"
    work.mkdir(parents=True)
    (work / "normalized.pdf").write_bytes(b"converted")
    moved = fresh_start.archive_files("20261108-100000")
    kept = tmp_path / "processing" / ".work_archive_20261108-100000" / "abc" / "normalized.pdf"
    assert moved["processing/.work".replace("/", os.sep)] == 1 and kept.read_bytes() == b"converted"
    assert (tmp_path / "processing" / ".work").is_dir()  # a fresh, empty .work is ready for the next run


def test_hidden_and_half_copied_files_do_not_block_a_fresh_start(tmp_path, monkeypatch):
    monkeypatch.setattr(fresh_start, "data_dir", lambda name: str(tmp_path / name))
    folder = tmp_path / "incoming" / "deep" / "_rels"
    folder.mkdir(parents=True)
    (folder / ".rels").write_bytes(b"x")
    (tmp_path / "incoming" / "big.pdf.part").write_bytes(b"x")
    assert fresh_start.count_waiting("incoming") == 0
    (tmp_path / "incoming" / "real.pdf").write_bytes(b"x")
    assert fresh_start.count_waiting("incoming") == 1
