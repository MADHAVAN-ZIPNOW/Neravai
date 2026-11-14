from app.services import pipeline_control as pc


def test_set_aside_folders_are_stripped_so_the_file_counts_as_loaded():
    base = "COURT FILES/CASE FILES/Aridas/MLA .pdf"
    for folder in ("_duplicates", "_shortcuts", "_photo_only", "_excluded"):
        assert pc.original_path(f"{folder}/{base}") == base
    assert pc.original_path(base) == base  # an ordinary path is untouched


def test_only_a_leading_set_aside_folder_is_removed():
    assert pc.original_path("COURT FILES/_duplicates/x.pdf") == "COURT FILES/_duplicates/x.pdf"
    assert pc.original_path("_duplicates_old/x.pdf") == "_duplicates_old/x.pdf"


def test_a_duplicate_is_not_offered_for_loading_again(tmp_path, monkeypatch):
    processed = tmp_path / "processed" / "_duplicates" / "case"
    processed.mkdir(parents=True)
    (processed / "a.pdf").write_bytes(b"x")
    monkeypatch.setattr(pc, "data_dir", lambda name: str(tmp_path / name))
    monkeypatch.setattr(pc, "DATA_FOLDERS", ("processed",))
    monkeypatch.setattr(pc, "held_paths_ever", lambda: set())
    monkeypatch.setattr(pc, "source_files", lambda: ["case/a.pdf", "case/b.pdf"])
    assert pc.not_yet_loaded() == ["case/b.pdf"]
