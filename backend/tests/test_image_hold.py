"""Image hold area and identity-card detection."""
import os

from app.pipeline.identity_documents import looks_like_identity_card
from app.services import image_hold

PAN_CARD = ("INCOME TAX DEPARTMENT GOVT. OF INDIA Permanent Account Number Card AEZPR4539Q Name "
            "RAJARAJAN VADIVEL PANCHANATHAN Father's Name PANCHANATHAN VADIVEL Date of Birth 03/11/1973 Signature")
PETITION = ("The petitioner, whose Aadhaar number is 1234 5678 9012, states that the respondent failed to pay "
            + "the amount due under the agreement and the petitioner seeks the relief prayed for. " * 12)


def hold_folders(tmp_path, monkeypatch):
    monkeypatch.setattr(image_hold, "data_dir", lambda name: str(tmp_path / name))
    for name in (image_hold.HOLD_FOLDER, image_hold.REJECT_FOLDER, "incoming"):
        (tmp_path / name).mkdir()
    return tmp_path


def test_identity_card_scan_is_detected():
    assert looks_like_identity_card(PAN_CARD)


def test_long_petition_quoting_an_aadhaar_number_is_not_an_identity_card():
    assert not looks_like_identity_card(PETITION)


def test_ordinary_short_text_is_not_an_identity_card():
    assert not looks_like_identity_card("Government of Tamil Nadu e-Court Fee District Cuddalore")
    assert not looks_like_identity_card("")


def test_only_files_inside_the_hold_folder_can_be_read(tmp_path, monkeypatch):
    root = hold_folders(tmp_path, monkeypatch)
    (root / "images" / "case").mkdir()
    (root / "images" / "case" / "photo.jpg").write_bytes(b"x")
    (root / "secret.txt").write_text("not an image")
    assert image_hold.safe_image_path("case/photo.jpg") is not None
    assert image_hold.safe_image_path("../secret.txt") is None
    assert image_hold.safe_image_path(str(root / "secret.txt")) is None
    assert image_hold.safe_image_path("case/missing.jpg") is None


def test_not_ok_sets_aside_and_put_back_restores_without_deleting(tmp_path, monkeypatch):
    root = hold_folders(tmp_path, monkeypatch)
    (root / "images" / "a").mkdir()
    (root / "images" / "a" / "p.jpg").write_bytes(b"photo")
    sent, missing = image_hold.move_images(["a/p.jpg", "a/gone.jpg"], "waiting", image_hold.REJECT_FOLDER)
    assert sent == ["a/p.jpg"] and missing == ["a/gone.jpg"]
    assert (root / "images_rejected" / "a" / "p.jpg").read_bytes() == b"photo"
    assert not (root / "images" / "a" / "p.jpg").exists()
    image_hold.move_images(["a/p.jpg"], "rejected", image_hold.HOLD_FOLDER)
    assert (root / "images" / "a" / "p.jpg").read_bytes() == b"photo"


def test_list_images_counts_both_folders_and_filters(tmp_path, monkeypatch):
    root = hold_folders(tmp_path, monkeypatch)
    (root / "images" / "x.jpg").write_bytes(b"1")
    (root / "images" / "y.png").write_bytes(b"22")
    (root / "images_rejected" / "z.jpg").write_bytes(b"3")
    listing = image_hold.list_images("waiting", "", 10, 0)
    assert [item["path"] for item in listing["items"]] == ["x.jpg", "y.png"]
    assert listing["waiting"] == 2 and listing["rejected"] == 1
    assert image_hold.list_images("waiting", "png", 10, 0)["total"] == 1
