"""Windows shortcuts (.lnk): read where they point instead of rejecting them."""
import struct

from app.pipeline.filetype import detect_type
from app.pipeline.shortcuts import shortcut_target


def build_lnk(base_path: str = "", relative: str = "", name: str = "") -> bytes:
    """A minimal valid shortcut file (MS-SHLLINK): header, optional LinkInfo with a local path, optional strings."""
    flags = 0x80  # IsUnicode
    if base_path:
        flags |= 0x2
    if name:
        flags |= 0x4
    if relative:
        flags |= 0x8
    header = struct.pack("<I16sIIQQQIIIHHII", 0x4C, b"\x01\x14\x02\x00\x00\x00\x00\x00\xc0\x00\x00\x00\x00\x00\x00\x46",
                         flags, 0x20, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0)
    body = b""
    if base_path:
        base = base_path.encode("cp1252") + b"\x00"
        volume = struct.pack("<IIII", 16, 3, 0, 16)
        head_size = 28
        volume_offset, base_offset = head_size, head_size + len(volume)
        suffix_offset = base_offset + len(base)
        info = struct.pack("<IIIIIII", 0, head_size, 1, volume_offset, base_offset, 0, suffix_offset) + volume + base + b"\x00"
        body += struct.pack("<I", len(info)) + info[4:]
    for text in (name, relative):
        if text:
            body += struct.pack("<H", len(text)) + text.encode("utf-16le")
    return header + body


def test_the_real_target_is_read_from_a_shortcut(tmp_path):
    path = tmp_path / "Aruna Divorce Petition - Shortcut.lnk"
    path.write_bytes(build_lnk(base_path=r"C:\Cases\Aruna Divorce Petition.docx"))
    assert shortcut_target(str(path)) == r"C:\Cases\Aruna Divorce Petition.docx"


def test_the_relative_path_is_used_when_there_is_no_full_path(tmp_path):
    path = tmp_path / "x.lnk"
    path.write_bytes(build_lnk(relative=r"..\Aruna Divorce Petition.docx", name="Petition"))
    assert shortcut_target(str(path)) == r"..\Aruna Divorce Petition.docx"


def test_a_broken_shortcut_gives_no_target_and_does_not_crash(tmp_path):
    path = tmp_path / "bad.lnk"
    path.write_bytes(b"\x4c\x00\x00\x00" + b"\x00" * 10)
    assert shortcut_target(str(path)) is None
    assert shortcut_target(str(tmp_path / "missing.lnk")) is None


def test_lnk_is_now_a_supported_type_not_a_rejected_one(tmp_path):
    path = tmp_path / "s.lnk"
    path.write_bytes(build_lnk(base_path=r"C:.docx"))
    assert detect_type(str(path)) == ("lnk", None)
