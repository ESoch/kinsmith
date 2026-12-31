import struct
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

from kinsmith import look
from kinsmith.case import Case, Refused
from tests.test_cli import run

needs_a_tool = unittest.skipUnless(
    look.tool(), "NOT TESTED: `look` was not run, because this computer has no sips, ImageMagick or Pillow"
)
RED, GREEN, BLUE, YELLOW = (220, 20, 20), (20, 200, 20), (20, 20, 220), (220, 220, 20)


def picture(path, size=80):
    """A square in four colours: red and green above, blue and yellow below."""
    half, rows = size // 2, b""
    for y in range(size):
        left, right = (RED, GREEN) if y < half else (BLUE, YELLOW)
        rows += b"\0" + bytes(left) * half + bytes(right) * half

    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    head = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")
    )


def middle(path):
    """The colour in the middle of a PNG file, read back without any image library."""
    data, at, body, head = path.read_bytes(), 8, b"", None
    while at < len(data):
        length, kind = struct.unpack(">I4s", data[at : at + 8])
        part = data[at + 8 : at + 8 + length]
        head = struct.unpack(">IIBBBBB", part) if kind == b"IHDR" else head
        body += part if kind == b"IDAT" else b""
        at += 12 + length
    width, height, depth, colour = head[:4]
    step = {2: 3, 6: 4}[colour] * depth // 8
    rows, stride, last = zlib.decompress(body), width * step + 1, bytearray(width * step)
    for y in range(height // 2 + 1):
        kind, row = rows[y * stride], bytearray(rows[y * stride + 1 : (y + 1) * stride])
        for x in range(len(row)):
            a, b = row[x - step] if x >= step else 0, last[x]
            c = last[x - step] if x >= step else 0
            guess = min((abs(b - c), 0, a), (abs(a - c), 1, b), (abs(a + b - 2 * c), 2, c))[2]
            row[x] = (row[x] + (0, a, b, (a + b) // 2, guess)[kind]) % 256
        last = row
    at = width // 2 * step
    return (width, height), tuple(last[at + i * depth // 8] for i in range(3))


class Look(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        self.page = self.temp / "page.png"
        picture(self.page)

    @needs_a_tool
    def test_the_command_enlarges_a_page_of_the_case_into_its_work_folder(self):
        case = Case.create(self.temp / "mine", "Mine", "Ada Quillfeather").folder
        picture(case / "documents" / "page.png")
        code, out, err = run("--case", str(case), "look", "documents/page.png", "0.5", "0", "1", "0.5")
        self.assertEqual((code, err), (0, ""))
        made = Path(out.strip())
        self.assertEqual(made.parent, case / "work" / "look")
        size, found = middle(look.cut(made, (0, 0, 1, 1), self.temp / "seen.png"))
        self.assertEqual(size, (look.LONGEST, look.LONGEST))
        self.assertLess(max(abs(a - b) for a, b in zip(found, GREEN)), 60, found)

    @needs_a_tool
    def test_the_part_asked_for_is_cut_out_and_enlarged(self):
        for box, colour in (
            ((0, 0, 0.5, 0.5), RED),
            ((0.5, 0, 1, 0.5), GREEN),
            ((0, 0.5, 0.5, 1), BLUE),
            ((0.5, 0.5, 1, 1), YELLOW),
        ):
            out = self.temp / "part.png"
            with mock.patch.object(look, "LONGEST", 200):
                look.cut(self.page, box, out)
            size, found = middle(out)
            self.assertEqual(size, (200, 200))
            self.assertLess(max(abs(a - b) for a, b in zip(found, colour)), 60, (box, found))

    def test_a_box_that_is_not_on_the_page_is_refused(self):
        for box in ((0.5, 0, 0.2, 1), (0, 0, 1.2, 1), (-0.1, 0, 1, 1), (0, 0.3, 1, 0.3)):
            with self.assertRaisesRegex(Refused, "from 0 to 1"):
                look.cut(self.page, box, self.temp / "part.png")

    def test_a_pdf_is_refused_with_what_to_do_instead(self):
        (self.temp / "census.pdf").write_bytes(b"%PDF-1.4")
        with self.assertRaisesRegex(Refused, "census.pdf is a PDF.*Open it with your own tool.*picture"):
            look.cut(self.temp / "census.pdf", (0, 0, 1, 1), self.temp / "out.png")

    @needs_a_tool
    def test_a_file_that_is_not_a_picture_is_refused(self):
        (self.temp / "note.png").write_text("not a picture")
        with self.assertRaisesRegex(Refused, "That picture could not be read"):
            look.cut(self.temp / "note.png", (0, 0, 1, 1), self.temp / "part.png")


if __name__ == "__main__":
    unittest.main()
