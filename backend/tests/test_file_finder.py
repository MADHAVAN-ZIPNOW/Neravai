"""Picking a file by its name for the desktop app, with a FAKE Claude. Invented file names only."""
from app.services.file_finder import keyword_rank, parse_order, rank

FILES = [
    {"name": "Bail_Petition_Ravi_2026.pdf", "folder": "Criminal/Ravi", "modified": "2026-11-10"},
    {"name": "Divorce_Meenakshi.docx", "folder": "Family/Meenakshi", "modified": "2026-10-02"},
    {"name": "notes.txt", "folder": "Criminal/Ravi", "modified": "2026-09-01"},
]


def test_keywords_prefer_the_name_over_the_folder():
    assert keyword_rank("find ravi bail", FILES) == [0, 2]
    assert keyword_rank("meenakshi divorce", FILES) == [1]
    assert keyword_rank("zzz", FILES) == []


def test_the_model_answer_is_used_when_it_is_valid():
    assert rank("the ravi bail one", FILES, lambda prompt: "[0, 2]") == {"order": [0, 2], "source": "model"}
    assert rank("x", FILES, lambda prompt: "Best: [1]")["order"] == [1]


def test_a_bad_or_failing_model_falls_back_to_keywords():
    assert rank("ravi bail", FILES, lambda prompt: "no idea")["source"] == "keywords"

    def boom(prompt):
        raise RuntimeError("down")

    assert rank("ravi bail", FILES, boom) == {"order": [0, 2], "source": "keywords"}
    assert rank("ravi bail", FILES, None)["source"] == "keywords"


def test_out_of_range_and_repeated_numbers_are_dropped():
    assert parse_order("[2, 2, 9, -1, 0, \"a\"]", 3) == [2, 0]
    assert parse_order("[]", 3) == []
    assert parse_order("", 3) is None


def test_no_files_means_no_results():
    assert rank("anything", [], lambda prompt: "[0]") == {"order": [], "source": "keywords"}
