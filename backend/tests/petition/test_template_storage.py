import inspect
import os
import stat
import sys

import pytest

from app.petition.core.template_settings import DEFAULT_TEMPLATE_STORAGE_ROOT, template_storage_root
from app.petition.services.local_template_storage import (DocxInvalid, InvalidTemplatePath, LocalTemplateStorage,
                                                 TemplateFileMissing, MAX_DOCX_BYTES)
from tests.conftest import make_docx

REL = "templates/tn_divorce_contested_13_1_ia_tamil/v1.2/tn_divorce_contested_13_1_ia_tamil_v1.2.docx"
posix_only = pytest.mark.skipif(sys.platform == "win32", reason="POSIX permission bits")


def test_default_root_is_the_documented_private_directory(monkeypatch):
    monkeypatch.delenv("TEMPLATE_STORAGE_ROOT", raising=False)
    assert str(template_storage_root()) == DEFAULT_TEMPLATE_STORAGE_ROOT == "/var/legal_app/storage/templates"


def test_saved_file_gets_a_server_made_relative_path(storage_root, docx_bytes):
    relative = LocalTemplateStorage().save_template_file(docx_bytes, "tn_divorce_contested_13_1_ia_tamil", "1.2")
    assert relative == REL and not os.path.isabs(relative)
    assert (storage_root.parent / relative).read_bytes() == docx_bytes
    assert str(storage_root) not in relative


def test_no_user_supplied_filename_or_path_can_be_passed():
    params = inspect.signature(LocalTemplateStorage.save_template_file).parameters
    assert set(params) == {"self", "file", "template_name", "version"}


@posix_only
def test_files_and_folders_are_private(storage_root, docx_bytes):
    relative = LocalTemplateStorage().save_template_file(docx_bytes, "tn_divorce_contested_13_1_ia_tamil", "1.2")
    target = storage_root.parent / relative
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    assert stat.S_IMODE(target.parent.stat().st_mode) == 0o700
    assert stat.S_IMODE(target.parent.parent.stat().st_mode) == 0o700


def test_a_file_object_can_be_saved(storage_root, docx_bytes):
    import io
    relative = LocalTemplateStorage().save_template_file(io.BytesIO(docx_bytes), "tn_x_template", "1.0")
    assert (storage_root.parent / relative).is_file()


# 11 path traversal
@pytest.mark.parametrize("path", [
    "../etc/passwd", "templates/../../etc/passwd", "/etc/passwd", "templates//tn_x/v1.0/tn_x_v1.0.docx",
    "templates/tn_x/v1.0/../v1.0/tn_x_v1.0.docx", "templates\\tn_x\\v1.0\\tn_x_v1.0.docx", "C:\\Windows\\win.ini",
    "templates/tn_x/v1.0/tn_x_v1.0.docx\x00.png", "templates/tn_x/v1.0/other_v1.0.docx",
    "templates/tn_x/v1.0/tn_x_v1.0.docx/", "other_root/tn_x/v1.0/tn_x_v1.0.docx", "templates/TN_X/v1.0/TN_X_v1.0.docx",
    "templates/tn_x/v1.0/tn_x_v1.0.exe", "%2e%2e/etc/passwd", "", None, 42,
])
def test_path_traversal_and_malformed_paths_are_refused(storage_root, path):
    with pytest.raises(InvalidTemplatePath):
        LocalTemplateStorage().validate_template_path(path)


@pytest.mark.parametrize("name,version", [("../evil", "1.0"), ("a/b", "1.0"), ("UPPER", "1.0"), ("tn_x", "1.0/../x"),
                                          ("tn_x", "v1"), ("tn_x", ""), ("", "1.0"), ("tn x", "1.0")])
def test_names_and_versions_that_could_make_a_bad_path_are_refused(storage_root, docx_bytes, name, version):
    with pytest.raises(InvalidTemplatePath):
        LocalTemplateStorage().save_template_file(docx_bytes, name, version)
    assert list(storage_root.iterdir()) == []


def test_a_good_path_resolves_inside_the_root(storage_root):
    path = LocalTemplateStorage().validate_template_path(REL)
    assert path.is_relative_to(storage_root.resolve())


# 12 file not found
def test_missing_file_is_reported(storage_root):
    storage = LocalTemplateStorage()
    with pytest.raises(TemplateFileMissing):
        storage.get_template_file_path(1, lambda _id: REL)
    with pytest.raises(TemplateFileMissing):
        storage.get_template_file_path(1, lambda _id: None)


def test_stored_file_is_found_through_the_lookup(storage_root, docx_bytes):
    storage = LocalTemplateStorage()
    storage.save_template_file(docx_bytes, "tn_divorce_contested_13_1_ia_tamil", "1.2")
    path = storage.get_template_file_path(5, lambda template_id: REL if template_id == 5 else None)
    assert path.read_bytes() == docx_bytes


# 13 file exists but is outside the storage root
@pytest.mark.skipif(sys.platform == "win32", reason="symlinks need extra rights on Windows")
def test_a_symlink_that_leaves_the_root_is_refused(storage_root, tmp_path, docx_bytes):
    outside = tmp_path / "secret_place"
    outside.mkdir()
    (outside / "tn_evil_v1.0.docx").write_bytes(docx_bytes)
    (storage_root / "tn_evil").mkdir()
    os.symlink(outside, storage_root / "tn_evil" / "v1.0")
    link_path = "templates/tn_evil/v1.0/tn_evil_v1.0.docx"
    assert (storage_root.parent / link_path).is_file()  # the file really exists
    with pytest.raises(InvalidTemplatePath):
        LocalTemplateStorage().get_template_file_path(1, lambda _id: link_path)


# staging, rollback and replacement
def test_undo_removes_a_new_file(storage_root, docx_bytes):
    storage = LocalTemplateStorage()
    staged = storage.stage(docx_bytes, "tn_x_template", "1.0")
    staged.promote()
    assert staged.target.is_file()
    staged.undo()
    assert not staged.target.exists() and not list(staged.target.parent.glob("*.part"))


def test_undo_restores_the_previous_file(storage_root):
    storage = LocalTemplateStorage()
    old, new = make_docx({"a.txt": "old"}), make_docx({"a.txt": "new"})
    storage.save_template_file(old, "tn_x_template", "1.0")
    staged = storage.stage(new, "tn_x_template", "1.0")
    staged.promote()
    assert staged.target.read_bytes() == new
    staged.undo()
    assert staged.target.read_bytes() == old and not list(staged.target.parent.glob("*.bak"))


def test_finish_keeps_the_new_file_and_removes_the_backup(storage_root):
    storage = LocalTemplateStorage()
    storage.save_template_file(make_docx({"a.txt": "old"}), "tn_x_template", "1.0")
    staged = storage.stage(make_docx({"a.txt": "new"}), "tn_x_template", "1.0")
    staged.promote()
    staged.finish()
    assert not list(staged.target.parent.glob("*.bak")) and staged.target.is_file()


def test_discarding_before_promote_leaves_nothing(storage_root, docx_bytes):
    staged = LocalTemplateStorage().stage(docx_bytes, "tn_x_template", "1.0")
    staged.undo()
    assert not list(storage_root.rglob("*.part")) and not staged.target.exists()


# DOCX checks
@pytest.mark.parametrize("data", [b"", b"not a zip", make_docx().replace(b"word/document.xml", b"word/docXment.xml"),
                                  make_docx({"word/vbaProject.bin": "x"}), b"x" * (MAX_DOCX_BYTES + 1)])
def test_bad_docx_files_are_refused_and_nothing_is_written(storage_root, data):
    with pytest.raises(DocxInvalid):
        LocalTemplateStorage().save_template_file(data, "tn_x_template", "1.0")
    assert list(storage_root.iterdir()) == []
