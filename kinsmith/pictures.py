"""A picture for a story: how large it is, and a copy without what a camera or a program wrote into the file.

Only the parts that draw the picture are copied, by a list of what may stay. So a kind of note that nobody knows yet is
left out like the others. The saved file itself is never changed.
"""

import functools
import re
import struct
from collections import namedtuple

from .case import digest, require

MOST = 2_000_000  # bytes. A page with four of these still opens at once from a memory stick
SMALLER = (
    "Save a copy of at most 1600 pixels on its longer side as a JPEG. On a Mac: sips -s format jpeg -Z 1600 PICTURE "
    "--out documents/SMALLER.jpg. With ImageMagick: magick PICTURE -resize 1600x1600 documents/SMALLER.jpg"
)
BROKEN = "the picture is not whole: its file ends or breaks off inside"

Picture = namedtuple("Picture", "data suffix width height")

_FRAMES = {*range(0xC0, 0xD0)} - {0xC4, 0xC8, 0xCC}  # they give the size
_DRAWN = {*_FRAMES, 0xC4, 0xCC, 0xDA, 0xDB, 0xDC, 0xDD}  # tables, scans and restarts
_NEXT = re.compile(rb"\xff+[^\x00\xd0-\xd7\xff]")  # inside a scan, the only bytes that begin something else
_CHUNKS = {b"IHDR", b"PLTE", b"IDAT", b"IEND", b"tRNS", b"gAMA", b"cHRM", b"sRGB", b"sBIT", b"bKGD"}
_JFIF = b"\xff\xe0\x00\x10JFIF\0\1\1\0\0\1\0\1\0\0"  # says how the colours are stored, and nothing else
_ADOBE = b"Adobe\0\x64\0\0\0\0"  # the same in another way, with one byte more that says which
_PNG = b"\x89PNG\r\n\x1a\n"


@functools.lru_cache(maxsize=8)  # one command asks for the same few pictures again and again
def clean(data):
    """The picture as a page may have it. Refuses what is no whole JPEG or PNG, or too large to send around."""
    require(len(data) <= MOST, f"it has {len(data) / 1e6:.1f} MB, and {MOST // 10**6} MB is the most. {SMALLER}")
    require(data[:2] == b"\xff\xd8" or data[:8] == _PNG, f"it is no JPEG and no PNG. {SMALLER}")
    found = _png(data) if data[:8] == _PNG else _jpeg(data)
    require(found.width and found.height, BROKEN)
    return found


def name(picture):
    """What its copy is called, from the bytes in it, so that a changed picture is never taken for the old one."""
    return f"pictures/{digest(picture.data)[:16]}{picture.suffix}"


def _segment(marker, data):
    return bytes((0xFF, marker)) + struct.pack(">H", len(data) + 2) + data


def _jpeg(data):
    kept, size, turn, drawn, at = [], None, 1, False, 2
    while True:
        start = re.compile(rb"\xff+([^\xff])", re.S).match(data, at)
        require(start, BROKEN)
        marker, at = start[1][0], start.end()
        if marker == 0xD9:
            require(size and drawn, BROKEN)
            width, height = size if turn < 5 else size[::-1]
            head = b"\xff\xd8" + (_JFIF if data[6:11] == b"JFIF\0" else b"") + _turned(turn)
            return Picture(head + b"".join(kept) + b"\xff\xd9", ".jpg", width, height)
        length = int.from_bytes(data[at : at + 2], "big")
        part = data[at + 2 : at + length]
        require(length >= 2 and len(part) == length - 2, BROKEN)
        at += length
        if marker in _FRAMES:
            require(len(part) > 5, BROKEN)
            height, width = struct.unpack(">HH", part[1:5])
            size = width, height
        if marker in _DRAWN:
            kept.append(_segment(marker, part))
        elif marker == 0xEE and part[:5] == b"Adobe" and part[11:12] in (b"\0", b"\1", b"\2"):
            kept.append(_segment(marker, _ADOBE + part[11:12]))
        elif marker == 0xE1 and part[:6] == b"Exif\0\0":
            turn = _turn(part[6:])
        if marker == 0xDA:
            end = _NEXT.search(data, at)
            require(end, BROKEN)
            kept.append(data[at : end.start()])
            at, drawn = end.start(), True


def _turn(tiff):
    """How the camera was held, 1 to 8. A picture is stored as the camera saw it, and a page turns it by this."""
    order = {b"MM": ">", b"II": "<"}.get(tiff[:2])
    try:
        at = struct.unpack(order + "I", tiff[4:8])[0]
        for row in range(struct.unpack(order + "H", tiff[at : at + 2])[0]):
            tag, kind, _, value = struct.unpack(order + "HHIH", tiff[at + 2 + 12 * row : at + 12 + 12 * row])
            if (tag, kind) == (0x0112, 3):
                return value if 1 <= value <= 8 else 1
    except (TypeError, struct.error):
        pass
    return 1


def _turned(turn):
    """The one thing kept from what a camera wrote, written anew."""
    if turn == 1:
        return b""
    return _segment(0xE1, b"Exif\0\0MM\0*" + struct.pack(">IHHHIHHI", 8, 1, 0x0112, 3, 1, turn, 0, 0))


def _png(data):
    kept, size, drawn, at = [_PNG], None, False, 8
    while True:
        length, kind = int.from_bytes(data[at : at + 4], "big"), data[at + 4 : at + 8]
        whole = data[at : at + 12 + length]
        require(len(whole) == 12 + length, BROKEN)
        at += len(whole)
        if kind == b"IHDR":
            require(length == 13, BROKEN)
            size = struct.unpack(">II", whole[8:16])
        drawn = drawn or kind == b"IDAT"
        if kind in _CHUNKS:
            kept.append(whole)
        if kind == b"IEND":
            require(size and drawn, BROKEN)
            return Picture(b"".join(kept), ".png", *size)
