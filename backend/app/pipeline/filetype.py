import os
import zipfile
from typing import Optional, Tuple

SUPPORTED_TYPES = {
    "pdf", "docx", "doc", "odt", "pptx", "ppt", "rtf", "xlsx", "xls", "csv", "image", "html", "txt", "zip", "lnk",
}
# Extensions whose content must really be that family, otherwise the file is suspicious.
EXTENSION_FAMILY = {
    ".pdf": {"pdf"}, ".docx": {"docx"}, ".xlsx": {"xlsx"}, ".pptx": {"pptx"},
    ".doc": {"doc", "docx"}, ".xls": {"xls", "xlsx"}, ".jpg": {"image"}, ".jpeg": {"image"},
    ".png": {"image"}, ".tif": {"image"}, ".tiff": {"image"}, ".lnk": {"lnk"},
}
TEXT_EXTENSIONS = {".txt", ".text", ".md"}
OLE_BY_EXTENSION = {".doc": "doc", ".xls": "xls", ".ppt": "ppt"}


def _sniff_zip(path: str) -> str:
    if not zipfile.is_zipfile(path):
        return "corrupt"
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        if "[Content_Types].xml" in names:
            if any(n.startswith("word/") for n in names):
                return "docx"
            if any(n.startswith("xl/") for n in names):
                return "xlsx"
            if any(n.startswith("ppt/") for n in names):
                return "pptx"
            return "zip"
        if "mimetype" in names:
            mime = archive.read("mimetype").decode("ascii", "ignore")
            if mime.endswith("opendocument.text"):
                return "odt"
        return "zip"


def _looks_like_text(head: bytes) -> bool:
    if b"\x00" in head:
        return False
    try:
        head.decode("utf-8")
        return True
    except UnicodeDecodeError:
        return False


def detect_type(path: str) -> Tuple[str, Optional[str]]:
    """Detect a file's real type from its bytes. Returns (type, problem_or_None)."""
    extension = os.path.splitext(path)[1].lower()
    with open(path, "rb") as handle:
        head = handle.read(4096)
    if b"%PDF" in head[:1024]:
        detected = "pdf"
    elif head[:4] == b"PK\x03\x04":
        detected = _sniff_zip(path)
    elif head[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        detected = OLE_BY_EXTENSION.get(extension, "ole")
    elif head[:3] == b"\xff\xd8\xff" or head[:8] == b"\x89PNG\r\n\x1a\n" or head[:4] in (b"II*\x00", b"MM\x00*"):
        detected = "image"
    elif head[:2] == b"BM" or head[:4] == b"GIF8" or (head[:4] == b"RIFF" and head[8:12] == b"WEBP"):
        detected = "image"
    elif head[:2] == b"MZ":
        detected = "exe"
    elif head[:4] == b"\x4c\x00\x00\x00":
        detected = "lnk"
    elif head[:4] == b"8BPS":
        detected = "psd"
    elif head[:5] == b"{\\rtf":
        detected = "rtf"
    elif _looks_like_text(head):
        lowered = head.lower().lstrip()
        if lowered.startswith((b"<!doctype html", b"<html")) or extension in (".html", ".htm"):
            detected = "html"
        elif extension == ".csv":
            detected = "csv"
        elif extension in TEXT_EXTENSIONS:
            detected = "txt"
        else:
            detected = "unknown"
    else:
        detected = "unknown"

    expected = EXTENSION_FAMILY.get(extension)
    if expected and detected not in expected:
        return detected, f"extension {extension} does not match content ({detected}); encrypted or corrupt"
    if detected not in SUPPORTED_TYPES:
        return detected, f"unsupported or unsafe file type: {detected}"
    return detected, None
