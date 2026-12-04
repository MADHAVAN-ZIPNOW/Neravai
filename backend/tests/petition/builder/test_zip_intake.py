"""A ZIP of many petitions: everything unsafe is refused before anything is stored. ZIPs are built in memory with made-up
names; no real file is read."""
import io
import zipfile

from tests.petition.fakes import uid
import pytest

from app.petition.services import zip_service
from app.petition.services.build_service import BuildError


def make_zip(files: dict[str, bytes]) -> io.BytesIO:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(zipfile.ZipInfo(name), data, compress_type=zipfile.ZIP_DEFLATED)
    buffer.seek(0)
    return buffer


def refusal(buffer: io.BytesIO) -> str:
    with pytest.raises(BuildError) as caught:
        zip_service.inspect(buffer)
    assert caught.value.status == 422
    return caught.value.message


def test_real_files_are_listed_and_operating_system_leftovers_are_skipped():
    buffer = make_zip({"cases/a.docx": b"x", "cases/b.pdf": b"y", "__MACOSX/cases/._a.docx": b"z", "Thumbs.db": b"t",
                       "~$a.docx": b"lock", "cases/": b""})
    assert sorted(i.filename for i in zip_service.inspect(buffer)) == ["cases/a.docx", "cases/b.pdf"]


def test_something_that_is_not_a_zip_is_refused():
    assert "not a valid ZIP" in refusal(io.BytesIO(b"this is not a zip file at all"))


def test_a_zip_with_nothing_in_it_is_refused():
    assert "no files" in refusal(make_zip({"empty-folder/": b""}))


def test_too_many_members_are_refused(monkeypatch):
    monkeypatch.setattr(zip_service, "MAX_ZIP_MEMBERS", 2)
    assert "3 files" in refusal(make_zip({"a.docx": b"1", "b.docx": b"2", "c.docx": b"3"}))


def test_a_password_protected_zip_is_refused():
    raw = bytearray(make_zip({"a.docx": b"secret"}).getvalue())
    raw[raw.rfind(b"PK\x01\x02") + 8] |= 0x1  # the 'encrypted' bit in the member's table-of-contents entry
    assert "password" in refusal(io.BytesIO(bytes(raw)))


def test_a_zip_bomb_is_refused(monkeypatch):
    monkeypatch.setattr(zip_service, "RATIO_CHECK_FROM", 1024 * 1024)
    assert "ZIP bomb" in refusal(make_zip({"a.docx": b"\0" * (4 * 1024 * 1024)}))


def test_too_much_unpacked_data_is_refused(monkeypatch):
    monkeypatch.setattr(zip_service, "MAX_UNPACKED_BYTES", 10)
    assert "unpacked" in refusal(make_zip({"a.docx": b"0123456789ABCDEF"}))


def test_a_member_larger_than_the_file_limit_is_rejected_without_being_read(monkeypatch):
    monkeypatch.setattr(zip_service, "MAX_BYTES", 8)
    archive = zipfile.ZipFile(make_zip({"big.docx": b"0123456789"}))
    data, why = zip_service._read_member(archive, archive.infolist()[0], "big.docx")
    assert data is None and "Larger than" in why


def test_a_zip_inside_a_zip_is_rejected():
    inner = make_zip({"a.docx": b"x"}).getvalue()
    archive = zipfile.ZipFile(make_zip({"nested.zip": inner}))
    data, why = zip_service._read_member(archive, archive.infolist()[0], "nested.zip")
    assert data is None and "inside a ZIP" in why


def test_a_normal_member_is_read():
    archive = zipfile.ZipFile(make_zip({"a.docx": b"hello"}))
    assert zip_service._read_member(archive, archive.infolist()[0], "a.docx") == (b"hello", "")


def test_the_stored_zip_path_comes_only_from_the_batch_number():
    assert zip_service.zip_file(uid(7)).name == f"{uid(7)}.zip"
    for bad in (0, 7, True, "../x"):
        with pytest.raises(ValueError):
            zip_service.zip_file(bad)
