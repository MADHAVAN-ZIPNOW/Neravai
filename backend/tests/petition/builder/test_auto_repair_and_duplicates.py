"""The second removal pass (the system fixes what the checks still find) and the duplicates folder. Made-up text only."""
from tests.petition.fakes import uid
from app.petition.builder import duplicate_archive, source_storage
from app.petition.builder.model import TemplateSegment
from app.petition.builder.registry import Registry
from app.petition.builder.verify import repair, check_no_address_lines


def _segment(text: str) -> TemplateSegment:
    return TemplateSegment("s1", "Party", "party_details", text, text, [])


def test_repair_turns_a_left_over_address_line_into_a_placeholder():
    registry = Registry()
    seg = _segment("{{petitioner_name}}\nNo. 4, Temple street, Anbu Nagar,\nVellore District - 632001.")
    assert check_no_address_lines([seg]).status == "fail"
    assert repair([seg], registry) >= 1
    assert check_no_address_lines([seg]).status == "pass"
    assert "Temple" not in seg.text and "{{petitioner_name}}" in seg.text


def test_duplicate_is_copied_outside_the_database(tmp_path, monkeypatch):
    monkeypatch.setenv("BUILDER_STORAGE_ROOT", str(tmp_path / "builds"))
    monkeypatch.setenv("BUILDER_DUPLICATES_DIR", str(tmp_path / "duplicates"))
    relative = source_storage.write(uid(7), "docx", b"PK made-up file")
    assert duplicate_archive.archive(relative, uid(7), "My Petition.docx", "same-text") is True
    copies = list((tmp_path / "duplicates").rglob("*.docx"))
    assert len(copies) == 1 and copies[0].name.startswith(f"same-text-build{uid(7)}-") and copies[0].read_bytes() == b"PK made-up file"


def test_archive_never_raises_when_the_folder_cannot_be_written(tmp_path, monkeypatch):
    monkeypatch.setenv("BUILDER_STORAGE_ROOT", str(tmp_path / "builds"))
    blocker = tmp_path / "file"
    blocker.write_text("x")
    monkeypatch.setenv("BUILDER_DUPLICATES_DIR", str(blocker / "inside"))
    relative = source_storage.write(uid(8), "docx", b"data")
    assert duplicate_archive.archive(relative, uid(8), "x.docx", "same-text") is False
