"""Windows shortcuts (.lnk). A shortcut holds no document text, only the path of the file it points to.

The pipeline records where it points, so a person can see which real file it stands for, instead of rejecting the
shortcut as an unreadable file.
"""
import struct
from typing import Optional

LNK_HEADER_SIZE = 0x4C
HAS_TARGET_ID_LIST, HAS_LINK_INFO, HAS_NAME, HAS_RELATIVE_PATH, IS_UNICODE = 0x1, 0x2, 0x4, 0x8, 0x80
LOCAL_BASE_PATH_PRESENT = 0x1
MAX_READ_BYTES = 65536


def c_string(data: bytes, offset: int) -> str:
    end = data.find(b"\x00", offset)
    return data[offset:end if end >= 0 else len(data)].decode("cp1252", "replace")


def link_info_target(data: bytes, position: int) -> Optional[str]:
    """The local path stored in the LinkInfo block (base path + suffix), if there is one."""
    info = data[position:]
    flags = struct.unpack("<I", info[8:12])[0]
    if not flags & LOCAL_BASE_PATH_PRESENT:
        return None
    base = c_string(info, struct.unpack("<I", info[16:20])[0])
    suffix = c_string(info, struct.unpack("<I", info[24:28])[0])
    return (base + suffix) or None


def read_string(data: bytes, position: int, unicode: bool):
    """One length-prefixed string of the shortcut's StringData section; returns (text, position after it)."""
    count = struct.unpack("<H", data[position:position + 2])[0]
    size = count * 2 if unicode else count
    raw = data[position + 2:position + 2 + size]
    return raw.decode("utf-16le" if unicode else "cp1252", "replace"), position + 2 + size


def shortcut_target(path: str) -> Optional[str]:
    """Where a .lnk file points (its full path, else its relative path, else its label). None if unreadable."""
    try:
        with open(path, "rb") as handle:
            data = handle.read(MAX_READ_BYTES)
        if len(data) < LNK_HEADER_SIZE or struct.unpack("<I", data[:4])[0] != LNK_HEADER_SIZE:
            return None
        flags = struct.unpack("<I", data[20:24])[0]
        position = LNK_HEADER_SIZE
        if flags & HAS_TARGET_ID_LIST:
            position += 2 + struct.unpack("<H", data[position:position + 2])[0]
        full_path = None
        if flags & HAS_LINK_INFO:
            full_path = link_info_target(data, position)
            position += struct.unpack("<I", data[position:position + 4])[0]
        name = relative = None
        if flags & HAS_NAME:
            name, position = read_string(data, position, bool(flags & IS_UNICODE))
        if flags & HAS_RELATIVE_PATH:
            relative, position = read_string(data, position, bool(flags & IS_UNICODE))
        return full_path or relative or name or None
    except (struct.error, OSError):
        return None
