"""Pictures inside PDF and Word files.

- A page that is only a photo (a person, an ID card) holds no text worth storing: the picture is cut out and sent to
  the dashboard's Images tab, where a person says OK or Not OK. OCR never reads a face.
- A photo beside real text keeps the text; when such a page has to be OCR'd, the photo area is blanked first so
  it cannot add junk words.
- A picture that covers most of the page is a scan of text, not a photo: it is OCR'd as before.
"""
import os
import re
from typing import List, Optional

from app.core.fsutil import data_dir

MIN_PHOTO_SHARE = 0.01  # smaller than this is a logo, line or stamp
MAX_PHOTO_SHARE = 0.40  # larger than this is a scanned page, not a photo
MIN_LETTERS_FOR_TEXT = 25
CROP_PADDING_POINTS = 6
CROP_DPI = 150
PHOTO_REASON = "PHOTO_PAGE: this page is only a picture; it was sent to the Images tab as"


def area_share(bbox: List[float], width: float, height: float) -> float:
    if not width or not height:
        return 0.0
    return max(bbox[2] - bbox[0], 0) * max(bbox[3] - bbox[1], 0) / (width * height)


def page_pictures(pdf_page) -> List[List[float]]:
    """Where every picture sits on a PDF page, as [left, top, right, bottom] in points."""
    return [list(info["bbox"]) for info in pdf_page.get_image_info()]


def photo_boxes(pictures: List[List[float]], width: float, height: float) -> List[List[float]]:
    """The pictures that look like photos: big enough to matter, too small to be a scanned page."""
    return [box for box in pictures if MIN_PHOTO_SHARE <= area_share(box, width, height) < MAX_PHOTO_SHARE]


def is_photo_page(text: str, pictures: List[List[float]], width: float, height: float) -> bool:
    """No real text, at least one photo, and no page-sized scan: nothing here can be searched."""
    if sum(c.isalpha() for c in text) >= MIN_LETTERS_FOR_TEXT:
        return False
    if any(area_share(box, width, height) >= MAX_PHOTO_SHARE for box in pictures):
        return False
    return bool(photo_boxes(pictures, width, height))


def union_box(boxes: List[List[float]]) -> List[float]:
    return [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]


def photo_file_name(rel_path: str, page_number: int) -> str:
    """Where the cut-out goes inside the images folder: next to the source file's own folder, one file per page."""
    folder, name = os.path.split(rel_path.replace("\\", "/"))
    stem = re.sub(r"[^\w.\- ]+", "_", os.path.splitext(name)[0]).strip() or "file"
    return f"{folder}/{stem}__page{page_number}.png" if folder else f"{stem}__page{page_number}.png"


def save_photo_crop(pdf_page, boxes: List[List[float]], rel_path: str, page_number: int) -> str:
    """Cut the photo(s) out of the page into data/images; returns the relative name shown in the Images tab."""
    import fitz

    left, top, right, bottom = union_box(boxes)
    pad = CROP_PADDING_POINTS
    clip = fitz.Rect(left - pad, top - pad, right + pad, bottom + pad) & pdf_page.rect
    name = photo_file_name(rel_path, page_number)
    target = os.path.join(data_dir("images"), name)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    pdf_page.get_pixmap(dpi=CROP_DPI, clip=clip).save(target)
    return name


def mask_boxes_for(raw_blocks: Optional[dict]) -> List[List[float]]:
    """The photo areas of a stored page, in PDF points, so OCR can blank them out."""
    raw = raw_blocks or {}
    return photo_boxes(raw.get("pictures", []), raw.get("width") or 0, raw.get("height") or 0)
