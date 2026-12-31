import contextlib
import io
import shutil
import struct
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

from kinsmith import cli, look, sheet
from kinsmith.case import Refused
from tests.test_fetch import Setup, Web

RED, GREEN, BLUE, WHITE = (220, 20, 20), (20, 200, 20), (20, 20, 220), (250, 250, 250)


def png(colour, width=300, height=400, top=None):
    """A page in one colour, or with its upper half in another."""

    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    rows = b"".join(b"\0" + bytes(top if top and y < height // 2 else colour) * width for y in range(height))
    head = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


def pdf(*colours):
    """A PDF of one page in each colour."""
    objects = ["<</Type/Catalog/Pages 2 0 R>>", ""]
    kids = []
    for colour in colours:
        draw = "{} {} {} rg 0 0 300 400 re f".format(*(round(c / 255, 3) for c in colour))
        kids.append(f"{len(objects) + 1} 0 R")
        objects.append(f"<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 400]/Contents {len(objects) + 2} 0 R>>")
        objects.append(f"<</Length {len(draw)}>>stream\n{draw}\nendstream")
    objects[1] = f"<</Type/Pages/Count {len(kids)}/Kids[{' '.join(kids)}]>>"
    out, places = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        places.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n".encode()
    start, size = len(out), len(objects) + 1
    out += f"xref\n0 {size}\n0000000000 65535 f \n".encode()
    out += "".join(f"{place:010d} 00000 n \n" for place in places).encode()
    return out + f"trailer\n<</Size {size}/Root 1 0 R>>\nstartxref\n{start}\n%%EOF\n".encode()


def pixels(path, folder):
    """A picture read back as rows of (red, green, blue)."""
    copy = Path(folder) / "read-back.bmp"
    look.cut(path, (0, 0, 1, 1), copy, longest=max(look.size(path)))
    width, height, data = sheet.read_bmp(copy)
    colours = [tuple(data[at : at + 3][::-1]) for at in range(0, len(data), 3)]
    return [colours[y * width : (y + 1) * width] for y in range(height)]


def near(found, colour):
    return max(abs(a - b) for a, b in zip(found, colour)) < 60


def middles(rows, across, down=1, row=0):
    """The colour in the middle of each tile of one row of the sheet."""
    height, width = len(rows) // down, len(rows[0])
    y = height * row + sheet.LABEL + (height - sheet.LABEL) // 2
    return [rows[y][width * (2 * i + 1) // (2 * across)] for i in range(across)]


def sheets(said):
    return [Path(line.split(": ")[0]) for line in said.splitlines() if ".jpg: " in line]


@unittest.skipUnless(look.tool(), "no program that can cut pictures")
class Folder(Setup):
    def setUp(self):
        super().setUp()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        self.scans = self.temp / "scans"
        self.scans.mkdir()

    def page(self, name, colour, **more):
        (self.scans / name).write_bytes(png(colour, **more))

    def make(self, *names, **more):
        return sheet.sheet(self.case, self.board, list(names or [str(self.scans)]), **more)

    def test_a_range_of_a_folder_is_one_picture_and_a_gap_is_not_an_empty_page(self):
        self.page("0001.png", RED)
        self.page("0003.png", BLUE)
        self.page("0004.png", GREEN)
        (self.scans / "0005.jpg.tmp").write_bytes(b"half a page")
        said = self.make(pages="1-3")
        [path] = sheets(said)
        self.assertEqual(path.parent, self.case.folder / "work" / "sheet")
        self.assertIn("0001, 0002 (NOT HAD), 0003", said)
        self.assertRegex(said, r"(?s)NOT HAD.*0002: there is no file with that number")
        rows = pixels(path, self.temp)
        first, gap, last = middles(rows, 3)
        self.assertTrue(near(first, RED) and near(last, BLUE), (first, last))
        y = sheet.LABEL + (len(rows) - sheet.LABEL) // 2
        across = rows[y][len(rows[0]) // 3 + 10 : 2 * len(rows[0]) // 3 - 10]
        self.assertTrue(any(near(p, RED) for p in across) and any(near(p, WHITE) for p in across), "striped")
        strip = rows[: sheet.LABEL]
        labels = [[p for row in strip for p in row[at : at + 200]] for at in (0, len(rows[0]) // 3)]
        self.assertTrue(all(any(near(p, WHITE) for p in label) for label in labels), "each tile is labelled")
        self.assertNotEqual(labels[0], labels[1])

    def test_the_same_part_of_each_page_is_shown(self):
        for number in (1, 2):
            self.page(f"page{number}.png", BLUE, top=RED)
        for box, colour in (((0, 0, 1, 0.5), RED), ((0, 0.5, 1, 1), BLUE)):
            [path] = sheets(self.make(box=box))
            found = middles(pixels(path, self.temp), 2)
            self.assertTrue(all(near(f, colour) for f in found), (box, found))

    def test_tiles_are_wide_enough_to_read_and_the_rest_go_on_further_sheets(self):
        for number in range(1, 15):
            self.page(f"{number:04d}.png", RED)
        said = self.make()
        made = sheets(said)
        self.assertEqual(len(made), 2)
        self.assertIn("0001, 0002", said)
        self.assertIn("0013, 0014", said)
        for path in made:
            width, height = look.size(path)
            self.assertLessEqual(width, sheet.WIDE)
            self.assertLessEqual(height, sheet.HIGH)
        self.assertGreaterEqual(look.size(made[0])[0] // 4, 400)

    def test_every_nth_page_leafs_through_a_long_book(self):
        for number in range(1, 10):
            self.page(f"{number:04d}.png", RED)
        self.assertIn("0001, 0004, 0007", self.make(pages="1-9/3"))

    def test_more_than_one_call_can_hold_is_refused_with_what_to_type(self):
        self.page("0001.png", RED)
        with self.assertRaisesRegex(Refused, r"500 pages.*at most 120.*--pages"):
            self.make(pages="1-500")
        for wrong in ("9-3", "a-b", "0-4/0", "", "7,", "7,,9", "7;9", "1,9-3"):
            with self.assertRaisesRegex(Refused, "--pages.*list such as 7,20-30"):
                self.make(pages=wrong)
        with self.assertRaisesRegex(Refused, r"200 pages.*at most 120.*--pages"):
            self.make(pages="1-100,201-300")

    def test_a_list_of_pages_and_ranges_is_shown_in_the_order_given(self):
        for number in range(1, 10):
            self.page(f"{number:04d}.png", RED)
        self.assertIn("0007, 0002, 0003, 0004", self.make(pages="7,2-4"))
        self.assertRegex(self.make(pages="4, 1-9/4, 4"), r"\.jpg: 0004, 0001, 0005, 0009\n")  # each page once

    def test_nothing_to_show_is_refused(self):
        with self.assertRaisesRegex(Refused, "no file"):
            self.make(str(self.scans / "nothing.png"))
        with self.assertRaisesRegex(Refused, "no pictures"):
            self.make()
        (self.scans / "0001.png").write_text("not a picture")
        with self.assertRaisesRegex(Refused, "None of those pages"):
            self.make()

    def test_a_file_that_cannot_be_read_is_said_to_be_missing(self):
        self.page("0001.png", RED)
        (self.scans / "0002.png").write_text("not a picture")
        said = self.make()
        self.assertRegex(said, r"(?s)NOT HAD.*0002: .*could not be read")

    def test_the_command(self):
        self.page("0001.png", RED)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(["--case", str(self.case.folder), "sheet", str(self.scans), "--box", "0", "0", "1", "0.5"])
        self.assertEqual(code, 0)
        self.assertTrue(sheets(out.getvalue())[0].is_file())
        self.assertIn("add source", out.getvalue())

    def test_pdf_pages_are_shown_where_something_can_draw_them(self):
        (self.scans / "census.pdf").write_bytes(pdf(RED, BLUE))
        found = shutil.which
        without = mock.patch.object(shutil, "which", lambda name: None if name.startswith("pdf") else found(name))
        with without, self.assertRaisesRegex(Refused, "census.pdf.*PDF.*your own tool"):
            self.make(str(self.scans / "census.pdf"))
        if not (shutil.which("pdftoppm") and shutil.which("pdfinfo")):
            self.skipTest("nothing here can draw a PDF page")
        said = self.make(str(self.scans / "census.pdf"))
        first, second = middles(pixels(sheets(said)[0], self.temp), 2)
        self.assertTrue(near(first, RED) and near(second, BLUE), (first, second))
        said = self.make(str(self.scans / "census.pdf"), pages="2,1")
        first, second = middles(pixels(sheets(said)[0], self.temp), 2)
        self.assertTrue(near(first, BLUE) and near(second, RED), (first, second))
        said = self.make(str(self.scans / "census.pdf"), pages="2-3")
        self.assertRegex(said, r"(?s)NOT HAD.*3: the PDF has 2 pages")


@unittest.skipUnless(look.tool(), "no program that can cut pictures")
class Addresses(Setup):
    URL = "https://example.org/book/scan_{nnnn}.png"

    def web(self, **special):
        pages = {f"https://example.org/book/scan_{n:04d}.png": (200, {}, png((220, 20, n * 20))) for n in range(1, 5)}
        pages.update({f"https://example.org/book/scan_{n[1:]}.png": answer for n, answer in special.items()})
        return Web(pages)

    def make(self, web, url=URL, pages="1-3", **more):
        return sheet.sheet(self.case, self.board, [url], pages=pages, opener=web, **more)

    def asked(self, web):
        return [u.rsplit("/", 1)[1] for u in web.asked]

    def test_pages_are_fetched_by_the_rules_and_none_becomes_a_source(self):
        web = self.web()
        said = self.make(web)
        self.assertEqual(self.asked(web), ["robots.txt", "scan_0001.png", "scan_0002.png", "scan_0003.png"])
        self.assertEqual(web.slept, [3.0, 3.0, 3.0])
        self.assertEqual(len(sheets(said)), 1)
        self.assertNotIn("the same picture", said)
        self.assertEqual(self.documents(), [])
        self.assertEqual(len(self.case.tree()["sources"]), 3)
        self.assertIn(f"./kinsmith save '{self.URL}' --citation", said)

    def test_a_second_look_asks_the_site_nothing(self):
        self.make(self.web())
        web = self.web()
        self.make(web, box=(0, 0, 1, 0.5))
        self.assertEqual(web.asked, [])

    def test_a_page_the_site_does_not_have_is_said_and_the_rest_are_fetched(self):
        web = self.web(p0002=(404, {}, b"no"), p0003=(200, {"content-type": "text/html"}, b"<html>sorry</html>"))
        said = self.make(web, pages="1-4")
        self.assertIn("scan_0004.png", self.asked(web))
        self.assertIn("0001, 0002 (NOT HAD), 0003 (NOT HAD), 0004", said)
        self.assertRegex(said, r"0002: example.org answered 404")
        self.assertRegex(said, r"0003: .*not a picture")

    def test_one_picture_under_two_numbers_is_said(self):
        same = (200, {}, png(BLUE))
        said = self.make(self.web(p0002=same, p0003=same), pages="1-4")
        self.assertRegex(said, r"0002, 0003: the same picture.*does not have")

    def test_a_refusal_stops_the_asking(self):
        web = self.web(p0002=(403, {}, b"no"))
        said = self.make(web, pages="1-4")
        self.assertEqual(self.asked(web), ["robots.txt", "scan_0001.png", "scan_0002.png"])
        self.assertRegex(said, r"0002: example.org answered 403")
        self.assertRegex(said, r"0003, 0004: not asked for")

    def test_a_site_that_refuses_at_once_gives_the_reason(self):
        for web, url, says in (
            (self.web(p0001=(429, {}, b"")), self.URL, "429"),
            (self.web(), "https://records.example/{n}.png", "in your own browser"),
            (self.web(), "https://example.org/ilse-quillfeather/{n}.png", "living"),
            (self.web(), "http://example.org/{n}.png", "https"),
        ):
            with self.assertRaisesRegex(Refused, says):
                self.make(web, url)
            self.assertLessEqual(len(web.asked), 2)

    def test_an_address_needs_to_say_where_the_number_goes(self):
        for url, pages in (("https://example.org/a.png", "1-3"), (self.URL, None)):
            web = self.web()
            with self.assertRaisesRegex(Refused, r"\{n\}|--pages"):
                self.make(web, url, pages=pages)
            self.assertEqual(web.asked, [])

    def test_fewer_pages_at_once_from_a_site(self):
        web = self.web()
        with self.assertRaisesRegex(Refused, "at most 30"):
            self.make(web, pages="1-31")
        self.assertEqual(web.asked, [])


if __name__ == "__main__":
    unittest.main()
