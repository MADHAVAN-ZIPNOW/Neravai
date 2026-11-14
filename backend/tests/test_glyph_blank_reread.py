from collections import Counter

from app.pipeline import glyph_learning as g


class FakePdf:
    def __getitem__(self, number):
        return number


def fake_setup(monkeypatch, stacked, single, log):
    monkeypatch.setattr(g, "render_box", lambda page, box, margin=2.0: box)
    monkeypatch.setattr(g, "ocr_stack", lambda images: [stacked.get(image, "") for image in images])

    def read_single(image):
        log.append(image)
        return single.get(image, "")

    monkeypatch.setattr(g, "read_single", read_single)


def test_blank_stacked_readings_are_read_again_one_by_one(monkeypatch):
    uses = Counter({("F", "a"): 50, ("F", "b"): 9, ("F", "c"): 3})
    where = {key: (0, key[1]) for key in uses}  # the "box" is the word itself, so the fakes can look it up
    log = []
    fake_setup(monkeypatch, stacked={"b": "ப", "c": "ச"}, single={"a": "மற்றும்"}, log=log)
    readings = g.read_sample(FakePdf(), uses, where)
    assert readings[("F", "a")] == "மற்றும்"  # recovered by the single read
    assert readings[("F", "b")] == "ப" and readings[("F", "c")] == "ச"  # good stacked readings untouched
    assert log == ["a"]  # only the blank word was read again


def test_retries_are_capped_and_most_frequent_first(monkeypatch):
    words = {("F", f"w{i}"): 1000 - i for i in range(g.MAX_BLANK_RETRIES + 20)}
    uses = Counter(words)
    where = {key: (0, key[1]) for key in uses}
    log = []
    fake_setup(monkeypatch, stacked={}, single={}, log=log)
    g.read_sample(FakePdf(), uses, where)
    assert len(log) == g.MAX_BLANK_RETRIES
    assert log[0] == "w0" and log[-1] == f"w{g.MAX_BLANK_RETRIES - 1}"


def test_a_word_still_blank_after_the_second_read_stays_blank(monkeypatch):
    uses = Counter({("F", "a"): 10})
    log = []
    fake_setup(monkeypatch, stacked={}, single={}, log=log)
    assert g.read_sample(FakePdf(), uses, {("F", "a"): (0, "a")}) == {("F", "a"): ""}
