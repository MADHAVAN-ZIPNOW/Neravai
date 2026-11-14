import numpy as np

from app.pipeline.ocr_engine import blank_boxes
from app.pipeline.photo_pages import (
    area_share, is_photo_page, mask_boxes_for, photo_boxes, photo_file_name, union_box,
)

W, H = 600.0, 800.0
PASSPORT = [50, 50, 150, 180]  # about 2.7% of the page
FULL_SCAN = [0, 0, 600, 800]
TINY_LOGO = [10, 10, 30, 30]
BIG_PICTURE = [0, 0, 500, 400]  # about 42%
LONG_TEXT = "This petition is filed under section nine of the Act by the petitioner."


def test_area_share_is_a_fraction_of_the_page():
    assert round(area_share([0, 0, 300, 400], W, H), 2) == 0.25
    assert area_share([0, 0, 10, 10], 0, 0) == 0.0


def test_page_with_only_a_passport_photo_is_a_photo_page():
    assert is_photo_page("", [PASSPORT], W, H)


def test_short_caption_beside_a_photo_is_still_a_photo_page():
    assert is_photo_page("Rani", [PASSPORT], W, H)


def test_photo_beside_real_text_is_kept_as_text():
    assert not is_photo_page(LONG_TEXT, [PASSPORT], W, H)


def test_page_sized_scan_is_not_a_photo_page():
    assert not is_photo_page("", [FULL_SCAN], W, H)


def test_scan_with_a_photo_inside_is_still_a_scan():
    assert not is_photo_page("", [FULL_SCAN, PASSPORT], W, H)


def test_big_picture_counts_as_a_scan():
    assert not is_photo_page("", [BIG_PICTURE], W, H)


def test_tiny_logo_is_not_a_photo():
    assert not is_photo_page("", [TINY_LOGO], W, H)
    assert photo_boxes([TINY_LOGO], W, H) == []


def test_page_without_pictures_is_not_a_photo_page():
    assert not is_photo_page("", [], W, H)


def test_tamil_text_counts_as_real_text():
    assert not is_photo_page("இந்த மனு சட்டத்தின் கீழ் மனுதாரரால் தாக்கல் செய்யப்படுகிறது", [PASSPORT], W, H)


def test_union_box_covers_every_photo():
    assert union_box([[10, 20, 30, 40], [5, 25, 50, 35]]) == [5, 20, 50, 40]


def test_cut_out_name_keeps_folder_and_page_number():
    assert photo_file_name("Case 7/Aruna Petition.docx", 3) == "Case 7/Aruna Petition__page3.png"
    assert photo_file_name("scan.pdf", 1) == "scan__page1.png"
    assert photo_file_name("a\\b\\x?.pdf", 2) == "a/b/x___page2.png"


def test_blank_boxes_whites_out_only_the_photo():
    gray = np.zeros((200, 200), dtype=np.uint8)
    blank_boxes(gray, [[10, 10, 20, 20]], 72)
    assert gray[15, 15] == 255
    assert gray[100, 100] == 0


def test_mask_boxes_read_from_a_stored_page():
    stored = {"width": W, "height": H, "pictures": [PASSPORT, FULL_SCAN, TINY_LOGO]}
    assert mask_boxes_for(stored) == [PASSPORT]
    assert mask_boxes_for(None) == []
