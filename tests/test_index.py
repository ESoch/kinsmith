import contextlib
import io
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from kinsmith import cli, index
from kinsmith.board import Board
from kinsmith.case import Case, Refused, new_entries
from tests.family import tree
from tests.pdfs import small_pdf, stand_in
from tests.test_case import attempt


class Setup(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.case = Case.create(Path(temp.name) / "mine", "Mine", "Ada Quillfeather")

    def load(self):
        t = tree()
        t["sources"][0]["file"] = "documents/register.txt"
        page = self.case.folder / "documents" / "register.txt"
        page.write_text("Nether Sallow\nSøren Tarrock, thatcher\n")
        page.chmod(0o600)
        self.case.write_tree(t)
        self.case.write_log(new_entries([], [attempt()], t, "P1-father", "f" * 64, "2026-01-02"))


class InOneSource(Setup):
    TEXT = (
        "A History of Nether Sallow\n"
        + "Nothing of note happened in the parish that year.\n" * 40
        + "Tobias Quillfeather, thatcher, married Odile.\n"
        + "The church was mended.\n" * 40
        + "Their daughter Ada Quilfether was born in the winter.\n"
        + "The church was mended.\n" * 40
        + "Quillfeathers were thatchers for years. Tobias was the last.\n"
    )

    def setUp(self):
        super().setUp()
        self.load()
        data = self.case.tree()
        data["people"][0]["aliases"] = ["Ada Quilfether", "Ada Church"]
        self.case.write_tree(data)
        (self.case.folder / "documents" / "register.txt").write_text(self.TEXT, encoding="utf-8")

    def test_each_place_is_printed_with_the_text_around_it_and_its_line(self):
        said = index.within(self.case, "tobias quillfeather", "s1")
        self.assertIn("documents/register.txt", said)
        self.assertIn("line 42\n", said)
        self.assertIn("Tobias Quillfeather, thatcher, married Odile.", said)
        self.assertIn("that year. Tobias", said)
        self.assertIn("line 124\n", said)
        self.assertIn("Quillfeathers were thatchers", said)
        self.assertLess(len(said), 1500)

    def test_spellings_the_case_knows_are_tried_and_other_surnames_are_not(self):
        said = index.within(self.case, "quillfeather", "S1")
        self.assertIn("Ada Quilfether was born", said)
        self.assertIn("(also tried: quilfether)", said)  # "church" is another surname, not another spelling

    def test_a_name_in_another_alphabet_is_tried(self):
        data = self.case.tree()
        data["people"][0]["aliases"] = ["Ада Перо"]
        self.case.write_tree(data)
        page = self.case.folder / "documents" / "register.txt"
        page.write_text("Дочь Ада Перо\n", encoding="utf-8")
        self.assertIn("Дочь Ада Перо", index.within(self.case, "quillfeather", "S1"))

    def test_in_a_very_long_line_it_says_how_far_in(self):
        page = self.case.folder / "documents" / "register.txt"
        page.write_text("Sallow. " * 1000 + "Odile. " + "Sallow. " * 250, encoding="utf-8")
        self.assertIn("line 1, 80% through the file", index.within(self.case, "odile", "S1"))

    def test_places_with_every_word_come_before_places_with_some(self):
        said = index.within(self.case, "odile thatcher", "S1")
        self.assertIn("1 place with all of", said)
        self.assertNotIn("Quillfeathers were", said)
        said = index.within(self.case, "odile winter", "S1")
        self.assertIn("2 places with some of", said)

    def test_it_says_how_many_more_places_there_are(self):
        said = index.within(self.case, "mended", "S1", limit=2)
        self.assertRegex(said, r"\d+ more places?\. .*--limit")
        self.assertEqual(said.count("\nline "), 2)
        self.assertLess(len(said), 1500)

    def test_a_word_that_is_not_there_is_said(self):
        self.assertIn("Not found", index.within(self.case, "unicorn", "S1"))

    def test_what_cannot_be_searched_says_why(self):
        with self.assertRaisesRegex(Refused, "no source S9"):
            index.within(self.case, "ada", "S9")
        with self.assertRaisesRegex(Refused, "S2 has no saved file"):
            index.within(self.case, "ada", "S2")
        data = self.case.tree()
        data["sources"][1]["file"] = "documents/scan.jpg"
        (self.case.folder / "documents" / "scan.jpg").write_bytes(b"\xff\xd8\xff")
        self.case.write_tree(data)
        with self.assertRaisesRegex(Refused, "not text.*sheet"):
            index.within(self.case, "ada", "S2")

    def test_the_command(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(["--case", str(self.case.folder), "search", "Odile", "--in", "S1"])
        self.assertEqual(code, 0)
        self.assertIn("married Odile", out.getvalue())


class Excerpts(Setup):
    AROUND = "Sallow. " * 400

    def saved(self, text):
        self.load()
        (self.case.folder / "documents" / "register.txt").write_text(text, encoding="utf-8")

    def hit(self, words, **more):
        return index.search(self.case, words, layer="page", **more)[0]

    def test_a_book_saved_as_one_line_shows_only_what_is_around_the_match(self):
        self.saved(self.AROUND + "Søren Tarrock, thatcher. " + self.AROUND)
        hit = self.hit("soren tarrock")
        self.assertIn("Søren Tarrock, thatcher.", hit["text"])
        self.assertTrue(500 < len(hit["text"]) < 620, len(hit["text"]))
        self.assertTrue(hit["text"].startswith("... ") and hit["text"].endswith(" ..."), hit["text"])

    def test_accented_words_are_shown_where_they_stand(self):
        for written, asked in (
            ("Rene\u0301e Tarrock", "renee"),
            ("Іва\u0301нов Петро", "іванов"),
            ("Łukasz Weiß", "lukasz weiss"),
        ):
            self.saved(self.AROUND + written + ". " + self.AROUND)
            self.assertIn(written, self.hit(asked)["text"], asked)
            self.assertIn(written, index.within(self.case, asked, "S1"), asked)

    def test_a_book_in_short_lines_shows_the_lines_around(self):
        self.saved("\n".join(f"entry {n} Sallow" for n in range(1, 200)).replace("entry 50 ", "entry 50 Odile "))
        hit = self.hit("odile")
        self.assertEqual(hit["where"], "line 50")
        for near in ("entry 40 Sallow", "entry 50 Odile Sallow", "entry 60 Sallow"):
            self.assertIn(near, hit["text"])
        self.assertLess(len(hit["text"]), 620)

    def test_a_long_reading_is_cut_the_same_way(self):
        self.load()
        data = self.case.tree()
        data["claims"][0]["evidence"][0]["says"] = self.AROUND + "Odile, wife of Bram. " + self.AROUND
        self.case.write_tree(data)
        hit = index.search(self.case, "odile wife", layer="reading")[0]
        self.assertIn("Odile, wife of Bram.", hit["text"])
        self.assertLess(len(hit["text"]), 620)

    def test_another_spelling_is_shown_when_asked_for(self):
        self.saved(self.AROUND + "Ada Quilfether. " + self.AROUND)
        data = self.case.tree()
        data["people"][0]["aliases"] = ["Ada Quilfether"]
        self.case.write_tree(data)
        self.assertIn("Ada Quilfether.", self.hit("quillfeather", spellings=True)["text"])

    def test_one_source_shows_as_much(self):
        self.saved(self.AROUND + "Odile. " + self.AROUND)
        said = index.within(self.case, "odile", "S1")
        self.assertTrue(500 < len(said.splitlines()[-1]) < 620, said)


def page(text, charset="utf-8"):
    return f'<html><head><meta charset="{charset}"></head><body><p>{text}</p></body></html>'


def gedcom(text, charset="UTF-8"):
    return f"0 HEAD\n1 CHAR {charset}\n0 @I1@ INDI\n1 NAME Odile /Quillfeather/\n1 NOTE {text}\n0 TRLR\n"


class Reading(Setup):
    """A word that stands in a file is found, or the file is said to be one that could not be read."""

    def setUp(self):
        super().setUp()
        self.load()

    def saved(self, data, suffix=".txt"):
        documents = self.case.folder / "documents"
        for old in documents.iterdir():
            old.unlink()
        (documents / f"register{suffix}").write_bytes(data)
        tree = self.case.tree()
        tree["sources"][0]["file"] = f"documents/register{suffix}"
        self.case.write_tree(tree)

    def found(self, name, suffix):
        self.assertIn("1 place with all of", index.within(self.case, name, "S1"))
        if suffix != ".ged":  # a GEDCOM file's people are in the tree, which search reads
            (hit,) = index.search(self.case, name, layer="page")
            self.assertIn(name, hit["text"])

    def test_a_name_is_found_in_every_character_set(self):
        both, latin = ("Müller", "Мюллер"), ("Müller",)
        declared = {"utf-16": "UNICODE", "utf-16-le": "UNICODE", "utf-16-be": "UNICODE", "cp1252": "ANSI"}
        for codec in ("utf-8", "utf-8-sig", "utf-16", "utf-16-le", "utf-16-be", "cp1252", "latin-1", "cp1251"):
            names = latin if codec in ("cp1252", "latin-1") else ("Мюллер",) if codec == "cp1251" else both
            text = f"Odile {' and '.join(names)}, thatchers of Sallow."
            files = {
                ".html": page(text, codec.removesuffix("-sig")),
                ".ged": gedcom(text, declared.get(codec, "ISO-8859-1" if codec == "latin-1" else "UTF-8")),
                ".txt": text,
            }
            for suffix, content in files.items():
                if codec == "cp1251" and suffix != ".html":
                    continue  # nothing but the page says that it is in this one
                self.saved(content.encode(codec), suffix)
                for name in names:
                    with self.subTest(codec=codec, suffix=suffix, name=name):
                        self.found(name, suffix)

    def test_what_cannot_be_seen_is_dropped_and_entities_are_read(self):
        for written in ("Mul\u00adler", "Mul&shy;ler", "Mu\u200bller", "Mul\u2060ler", "M&#117;ller"):
            for suffix, content in ((".txt", f"Odile {written}."), (".html", page(f"Odile {written}."))):
                with self.subTest(written=ascii(written), suffix=suffix):
                    self.saved(content.encode("utf-8"), suffix)
                    self.found("Muller", suffix)
        self.saved(page("Odile M&uuml;ller, &#1052;юллер").encode("ascii", "xmlcharrefreplace"), ".html")
        self.found("Müller", ".html")
        self.found("Мюллер", ".html")

    def test_a_name_broken_over_two_lines_is_found_at_the_first(self):
        for suffix, line, content in (
            (".ged", 3, "0 HEAD\r\n1 CHAR UTF-8\r\n0 @N1@ NOTE Odile M\u00fcl\r\n1 CONC ler of Sallow\r\n0 TRLR\r\n"),
            (".txt", 4, "Nether Sallow\nSallow\nSallow\nOdile M\u00fcl\u00ad\nler of Sallow\n"),
        ):
            with self.subTest(suffix=suffix):
                self.saved(content.encode("utf-8"), suffix)
                said = index.within(self.case, "Müller", "S1")
                self.assertIn("1 place with all of", said)
                self.assertIn(f"line {line}\n", said)
                self.assertIn("Müller of Sallow", said)

    def test_a_word_in_the_code_of_a_page_alone_is_not_said_to_be_missing(self):
        self.saved(page('</p><script>var who = "Odile Müller";</script><p>Loading').encode(), ".html")
        with self.assertRaisesRegex(Refused, "(?i)code.*open it and look"):
            index.within(self.case, "Müller", "S1")
        self.assertIn("Not found", index.within(self.case, "unicorn", "S1"))

    def in_doubt(self, name):
        """A search of everything finds nothing and says beside it which file nobody could read for sure."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["--case", str(self.case.folder), "search", "unicorn"])
        self.assertEqual((code, out.getvalue()), (0, "[]\n"))
        self.assertRegex(err.getvalue(), f"(?i){name}.*open .* look")

    def test_a_file_with_no_words_to_read_is_never_not_found(self):
        for suffix, data in (
            (".txt", b""),
            (".txt", b" \n \n"),
            (".html", b"<html><body><script>var a = 1;</script></body></html>"),
            (".txt", bytes(range(256)) * 20),
            (".md", b"PK\x03\x04\x00\x00\x08\x00" + bytes(300)),
            (".ged", gedcom("Odile", "ANSEL").encode("ascii")),
            (".rtf", rb"{\rtf1 Odile M\'fcller}"),
            (".txt", b"%PDF-1.7\n1 0 obj << >> endobj\n%%EOF\n"),
            (".docx", b"PK\x03\x04" + bytes(300)),
        ):
            with self.subTest(suffix=suffix, data=data[:20]):
                self.saved(data, suffix)
                with self.assertRaisesRegex(Refused, "(?i)open it and look") as refused:
                    index.within(self.case, "Müller", "S1")
                self.assertNotIn("sheet", str(refused.exception))
                if suffix in (".txt", ".md", ".html"):
                    self.in_doubt(f"register{suffix}")

    def test_words_not_found_in_a_guess_are_not_said_to_be_missing(self):
        for data, there in (
            ("Odile Мюллер, thatcher".encode("cp1251"), "thatcher"),  # no character set is named
            ("Odile Müller, thatcher".encode("cp1252"), "Müller"),
            ("Одиль Мюллер, ".encode() * 20 + b"\xff thatcher", "Мюллер"),  # one broken byte in UTF-8
        ):
            with self.subTest(there=there):
                self.saved(data)
                said = index.within(self.case, there, "S1")
                self.assertIn("may be read wrongly", said)
                with self.assertRaisesRegex(Refused, "(?i)cannot be sure.*open it and look"):
                    index.within(self.case, "unicorn", "S1")
                self.in_doubt("register.txt")
                self.assertTrue(index.search(self.case, there, layer="page"))

    def test_a_sign_outside_ascii_does_not_make_a_file_a_guess(self):
        self.saved("Odile\u2019s register\u00ae \u2014 \u201cSallow\u201d parish\u2014book".encode("cp1252"))
        self.assertIn("Not found", index.within(self.case, "unicorn", "S1"))
        self.assertEqual((index.search(self.case, "unicorn"), index.doubt(self.case)), ([], ""))
        for data in ("Ren\u00e9 Tarrock", "Ren\u00bfe Tarrock"):  # a letter, or a sign inside a word
            self.saved(data.encode("cp1252"))
            with self.assertRaisesRegex(Refused, "(?i)cannot be sure"):
                index.within(self.case, "unicorn", "S1")

    def test_a_word_processors_file_is_searched_as_a_guess(self):
        self.saved(rb"{\rtf1 Odile Tarrock, M\'fcller}")
        self.assertIn("1 place with all of", index.within(self.case, "tarrock", "S1"))
        with self.assertRaisesRegex(Refused, "(?i)cannot be sure.*open it and look"):
            index.within(self.case, "Müller", "S1")

    def test_a_file_that_is_read_for_sure_can_say_not_found(self):
        self.saved("Odile Müller".encode())
        self.assertIn("Not found", index.within(self.case, "unicorn", "S1"))
        self.assertEqual(index.search(self.case, "unicorn"), [])


class SavedPdf(Setup):
    """A source whose saved file is a PDF."""

    def setUp(self):
        super().setUp()
        self.load()
        (self.case.folder / "documents" / "register.txt").unlink()
        data = self.case.tree()
        data["sources"][0]["file"] = "documents/register.pdf"
        self.case.write_tree(data)
        self.save(small_pdf("Baptisms", "Odile Delano, daughter of Noah"))

    def save(self, data):
        (self.case.folder / "documents" / "register.pdf").write_bytes(data)

    def as_before(self):
        """As for any picture: it cannot be searched, `sheet` shows it and a plain search says it has not read it."""
        with self.assertRaisesRegex(Refused, "register.pdf is not text.*./kinsmith sheet documents/register.pdf"):
            index.within(self.case, "delano", "S1")
        self.assertEqual(index.search(self.case, "delano", layer="page"), [])
        said = index.doubt(self.case)
        self.assertIn("1 saved picture or PDF has no words to search: documents/register.pdf", said)
        self.assertNotIn("Not every saved file", said)


@unittest.skipUnless(os.name == "posix", "the stand-in for pdftotext is a script")
class Pdfs(SavedPdf):
    def setUp(self):
        super().setUp()
        tool = stand_in()
        self.runs = tool.__enter__()
        self.addCleanup(tool.__exit__, None, None, None)

    def test_search_in_finds_its_words_and_gives_the_page(self):
        said = index.within(self.case, "delano", "S1")
        for part in ("1 place with all of: delano", "\npage 2\n", "Odile Delano", "often a machine's reading"):
            self.assertIn(part, said)
        self.assertIn("./kinsmith sheet documents/register.pdf --pages N", said)

    def test_what_is_shown_for_a_page_holds_only_words_of_that_page(self):
        self.save(small_pdf("Tithe list\nWhitby farm", "Saltcote lane", "Harbour dues"))
        said = index.within(self.case, "whitby saltcote", "S1")
        self.assertIn("2 places with some of", said)
        self.assertTrue(said.endswith("\n\npage 1\n  Tithe list Whitby farm\n\npage 2\n  Saltcote lane"), said)
        (hit,) = index.search(self.case, "whitby", layer="page")
        self.assertEqual(hit["text"], "Tithe list Whitby farm")

    def test_a_long_page_is_cut_inside_itself(self):
        self.save(small_pdf("Before", "lane " * 150 + "\nWhitby farm\n" + "dues " * 10, "After"))
        said = index.within(self.case, "whitby", "S1").split("page 2\n")[1]
        (hit,) = index.search(self.case, "whitby", layer="page")
        for text in (said.strip(), hit["text"]):
            self.assertTrue(text.startswith("... lane ") and text.endswith("Whitby farm" + " dues" * 10), text)

    def test_a_word_that_is_not_found_is_never_said_to_be_missing(self):
        with self.assertRaisesRegex(Refused, "(?s)Cannot be sure.*machine's reading.*sheet documents/register.pdf"):
            index.within(self.case, "unicorn", "S1")

    def test_a_plain_search_finds_them_and_says_how_they_were_read(self):
        (hit,) = index.search(self.case, "delano", layer="page")
        self.assertEqual(
            (hit["ref"], hit["source"], hit["where"]),
            ("documents/register.pdf", "S1", "page 2 of the PDF, often a machine's reading"),
        )
        self.assertEqual(index.search(self.case, "unicorn"), [])
        said = index.doubt(self.case)
        self.assertIn("documents/register.pdf: only the words the PDF holds as text were read", said)
        self.assertNotIn("no words to search", said)

    def test_a_scan_or_a_damaged_one_is_as_before(self):
        cut_short = small_pdf("Odile Delano")[:-20]  # some words come out before it fails
        for label, data in (("a scan", small_pdf("", "")), ("damaged", cut_short)):
            with self.subTest(label):
                self.save(data)
                self.as_before()

    def test_one_that_takes_too_long_is_given_up(self):
        self.save(small_pdf("SLOW\nDelano"))
        with mock.patch.object(index, "PDF_SECONDS", 1):
            self.as_before()

    def test_without_pdftotext_it_is_as_before_and_it_is_read_once_the_tool_is_there(self):
        with mock.patch.object(index, "SETTLED", 0):  # or a file only just written would be read again anyway
            with mock.patch.dict(os.environ, {"PATH": ""}):
                self.as_before()
            self.assertEqual(self.runs(), 0)
            self.assertTrue(index.search(self.case, "delano", layer="page"))

    def test_each_is_read_once_however_often_the_index_is_brought_up_to_date(self):
        with mock.patch.object(index, "SETTLED", 0):  # or a file only just written would be read again
            for number, data in enumerate((small_pdf("Odile Delano"), small_pdf("")), 1):
                self.save(data)
                for name in (f"Ada Quillworthy {number}", f"Ada Quilfether {number}"):
                    index.search(self.case, "delano")
                    tree = self.case.tree()
                    tree["people"][0]["aliases"] = [name]
                    self.case.write_tree(tree)
                index.doubt(self.case)
                self.assertEqual(self.runs(), number)

    def test_one_with_its_words_saved_beside_it_is_read_from_those(self):
        (self.case.folder / "documents" / "register.txt").write_text("Odile Tarrock\n", encoding="utf-8")
        self.assertEqual(index.search(self.case, "delano", layer="page"), [])
        self.assertTrue(index.search(self.case, "tarrock", layer="page"))
        self.assertEqual((self.runs(), index.doubt(self.case)), (0, ""))


@unittest.skipUnless(shutil.which("pdftotext"), "pdftotext is not installed")
class RealPdfs(SavedPdf):
    def test_pdftotext_reads_the_words_and_the_pages(self):
        said = index.within(self.case, "delano noah", "S1")
        self.assertIn("\npage 2\n", said)
        self.assertEqual(index.search(self.case, "baptisms", layer="page")[0]["where"][:6], "page 1")

    def test_a_scan_and_a_damaged_one_are_as_before(self):
        for label, data in (("a scan", small_pdf("", "")), ("damaged", b"%PDF-1.4 and no more")):
            with self.subTest(label):
                self.save(data)
                self.as_before()


class Search(Setup):
    def test_saved_pictures_and_pdfs_with_no_words_are_counted_beside_an_empty_search(self):
        documents = self.case.folder / "documents"
        for name in ("reg.jpg", "book.pdf", "deed.png"):
            (documents / name).write_bytes(b"\xff\xd8\xff")
        (documents / "deed.txt").write_text("Odile Tarrock\n")  # its words are saved beside it
        said = index.doubt(self.case)
        self.assertIn("2 saved pictures and PDFs have no words to search, such as documents/book.pdf", said)
        self.assertNotIn("reg.jpg", said)
        (documents / "book.pdf").unlink()
        self.assertIn("1 saved picture or PDF has no words to search: documents/reg.jpg", index.doubt(self.case))
        (documents / "reg.jpg").unlink()
        self.assertEqual(index.doubt(self.case), "")

    def tree_file(self):
        """An imported family tree, saved as the second source's file."""
        self.load()
        note = "0 HEAD\n1 NOTE Raised by her aunt Hepzibah Thorne\n"
        (self.case.folder / "documents" / "import-1.ged").write_text(note, encoding="utf-8")
        data = self.case.tree()
        data["sources"][1]["file"] = "documents/import-1.ged"
        self.case.write_tree(data)

    def test_a_saved_file_that_a_plain_search_does_not_read_is_named(self):
        self.tree_file()
        for name in ("list.csv", "letter.rtf", "page.json", "page.txt", ".DS_Store"):
            (self.case.folder / "documents" / name).write_text("Sallow\n", encoding="utf-8")
        self.assertEqual(index.search(self.case, "Hepzibah"), [])  # a tree file is no evidence, and names the living
        said = index.doubt(self.case)
        self.assertIn(
            "3 saved files are not read by this search: "
            "documents/import-1.ged (search it with: ./kinsmith search WORDS --in S2); "
            "documents/letter.rtf (open it); documents/list.csv (open it)",
            said,
        )
        for name in ("page.json", "DS_Store", "register"):  # their words are read, or they are no saved file
            self.assertNotIn(name, said)
        self.assertIn("Hepzibah", index.within(self.case, "Hepzibah", "S2"))

    def test_what_is_said_stays_short_with_hundreds_of_files(self):
        self.tree_file()
        for number in range(300):
            (self.case.folder / "documents" / f"a{number:03}.csv").write_text("Sallow\n", encoding="utf-8")
            (self.case.folder / "documents" / f"a{number:03}.jpg").write_bytes(b"\xff\xd8\xff")
        said = index.doubt(self.case)
        for part in ("300 saved pictures", "301 saved files", "import-1.ged (search", "; and 298 more"):
            self.assertIn(part, said)
        self.assertLess(len(said), 600)

    def test_a_search_that_finds_only_some_of_the_words_says_what_it_did_not_read(self):
        self.load()
        (self.case.folder / "documents" / "reg.jpg").write_bytes(b"\xff\xd8\xff")
        for words, all_there in (("Sallow", True), ("Sallow unicorn", False)):
            with self.subTest(words=words):
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    cli.main(["--case", str(self.case.folder), "search", *words.split()])
                self.assertEqual({hit["all_words"] for hit in json.loads(out.getvalue())}, {all_there})
                self.assertEqual("reg.jpg" in err.getvalue(), not all_there)

    def refs(self, *args, **kw):
        return [h["ref"] for h in index.search(self.case, *args, **kw)]

    def test_an_empty_case_can_be_searched(self):
        self.assertEqual(self.refs("ada"), ["P1"])
        self.assertEqual(self.refs("nobody"), [])

    def test_copies_of_one_record_count_once(self):
        self.load()
        grouped = index.search(self.case, "quillfeather", layer="reading")
        self.assertEqual(sorted(h["origin"] for h in grouped), ["S1"])
        self.assertEqual(grouped[0]["more_from_this_record"], 2)
        self.assertEqual(len(index.search(self.case, "quillfeather", layer="reading", copies=True)), 3)

    def test_accents_do_not_matter(self):
        self.load()
        hit = index.search(self.case, "soren")[0]
        self.assertEqual((hit["ref"], hit["where"], hit["origin"]), ("documents/register.txt", "line 2", "S1"))

    def test_past_searches_are_found(self):
        self.load()
        self.assertEqual(self.refs("torn", layer="search"), ["R1"])

    def test_known_spellings_are_used_when_asked(self):
        self.load()
        self.assertEqual(self.refs("quilfether", layer="reading"), [])
        self.assertTrue(self.refs("quilfether", layer="reading", spellings=True))

    def test_a_partial_match_says_so(self):
        self.load()
        hits = index.search(self.case, "thatcher unicorn")
        self.assertEqual([h["all_words"] for h in hits], [False])

    def test_the_index_follows_the_case(self):
        self.assertEqual(self.refs("tobias"), [])
        self.load()
        self.assertTrue(self.refs("tobias"))

    def test_search_syntax_is_plain_text(self):
        self.load()
        self.refs('ada" OR (NEAR')
        with self.assertRaisesRegex(Refused, "word"):
            self.refs("  ?! ")


QUERIES = ("sallow", "odile thatcher", "quillfeather unicorn", "tarrock", "muller")
# What a command prints, in another process: ROOT CASE
ASKING = """
import json, sys
sys.path.insert(0, sys.argv[1])
from pathlib import Path
from tests.test_index import answers
from kinsmith.case import Case
print(json.dumps(answers(Case(Path(sys.argv[2])))))
"""


KILLED = """
import os, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from kinsmith import index
from kinsmith.case import Case
os.replace = lambda *args: os._exit(9)  # as if the process were stopped just before the new index takes its place
index.connect(Case(Path(sys.argv[2])))
"""


def answers(case):
    """Everything the index is asked, with every hit and in the order it gives them."""
    said = {words: index.search(case, words, limit=10**6, copies=True, spellings=True) for words in QUERIES}
    said.update({f"page {words}": index.search(case, words, layer="page", limit=7) for words in QUERIES})
    tree, log = case.tree(), case.log()
    keys = [row["id"] for group in (tree["people"], tree["sources"], tree["claims"], log) for row in group]
    for key in [*keys, "P1-father"]:
        said[key] = index.brief(case, key)
    said["doubt"] = index.doubt(case)
    return said


class Updated(Setup):
    """The index that is kept up to date says what one built from nothing says."""

    def setUp(self):
        super().setUp()
        self.load()
        settled = mock.patch.object(index, "SETTLED", 0)  # or each page written here would be read again, not kept
        settled.start()
        self.addCleanup(settled.stop)
        for name, text in (("deeds", "Sallow deed\nOdile Tarrock of Sallow\n" * 3), ("list", "Sallow list, Müller\n")):
            self.write(f"{name}.txt", text)

    def write(self, name, text):
        (self.case.folder / "documents" / name).write_bytes(text.encode("utf-8") if isinstance(text, str) else text)

    def documents(self):
        return sorted((self.case.folder / "documents").iterdir())

    def fresh(self):
        """What a case with no index at all says."""
        with tempfile.TemporaryDirectory() as temp:
            copy = Path(temp) / "copy"
            shutil.copytree(self.case.folder, copy, ignore=shutil.ignore_patterns("index.sqlite"))
            return answers(Case(copy))

    def rows(self, name):
        with contextlib.closing(index.connect(self.case)) as db:
            return [r[0] for r in db.execute("SELECT id FROM passage WHERE layer = 'page' AND ref = ?", (name,))]

    def alias(self, name):
        data = self.case.tree()
        data["people"][0]["aliases"] = [name]
        self.case.write_tree(data)

    def assert_as_fresh(self, after=""):
        kept, built = answers(self.case), self.fresh()
        for question in built:
            self.assertEqual(kept[question], built[question], f"{question} after {after}")

    def add_reading(self):
        data = self.case.tree()
        data["claims"][0]["evidence"].append(dict(data["claims"][0]["evidence"][0], says="Sallow again"))
        self.case.write_tree(data)

    def test_a_page_that_did_not_change_is_not_read_again(self):
        before = self.rows("documents/deeds.txt")
        self.add_reading()
        self.assertEqual(self.rows("documents/deeds.txt"), before)  # built from nothing, each line would move up one
        self.assert_as_fresh("a new reading")

    def edit(self, chance, number):
        """One change of the kinds that a case goes through, and what it was."""
        pages = self.documents()
        page = chance.choice(pages) if pages else None
        data = self.case.tree()
        source, other = chance.sample(data["sources"], 2)
        words = chance.choice(["Sallow Odile", "Sallow thatcher Tarrock", "Sallow Müller", "Sallow unicorn"])
        kind = chance.choice("add same delete rename move copy unread alias claim search".split())
        if kind == "add" or not page:
            suffix = chance.choice([".txt", ".md", ".html"])
            self.write(f"new{number}{suffix}", f"{words} {number}\n" * chance.randint(1, 4))
        elif kind == "same":  # the same size, and the time it was written put back
            before, text = page.stat(), page.read_bytes()
            self.write(page.name, text.replace(b"Sallow", b"Gallow", 1) if b"Sallow" in text else text[::-1])
            os.utime(page, ns=(before.st_atime_ns, before.st_mtime_ns))
        elif kind == "delete":
            page.unlink()
        elif kind == "rename":
            page.rename(page.with_name(f"{chance.choice('abmz')}{number}{page.suffix}"))
        elif kind == "move":
            source["file"] = f"documents/{page.name}"
            other.pop("file", None)
        elif kind == "copy":
            if source.pop("copy_of", None) is None and "copy_of" not in other:
                source["copy_of"] = other["id"]
        elif kind == "unread":
            self.write(page.name, chance.choice([b"", bytes(400), "Sallow Müller".encode("cp1252"), b"Sallow back"]))
        elif kind == "alias":
            data["people"][0]["aliases"] = [f"Ada Tarrock{number}"]
        elif kind == "claim":
            data["claims"][0]["summary"] = f"{words} {number}"
        else:
            log = self.case.log()
            log[0]["record"] = f"{words} register {number}"
            self.case.write_log(log)
        if kind in ("move", "copy", "alias", "claim"):
            self.case.write_tree(data)
        return kind

    def test_after_any_run_of_changes_it_is_as_if_built_from_nothing(self):
        for seed in range(4):
            chance, done = random.Random(seed), []
            for number in range(25):
                done.append(self.edit(chance, f"{seed}-{number}"))
                if chance.random() < 0.3:  # several changes can come before the next question
                    continue
                self.assert_as_fresh(f"seed {seed}: {' '.join(done[-6:])}")

    def test_an_index_that_cannot_be_trusted_is_built_from_nothing(self):
        path = self.case.folder / "index.sqlite"

        def altered(data):
            self.assertIn(b"Odile Tarrock", data)
            return data.replace(b"Odile Tarrock", b"Odile Tarrocq")

        for what, damage in (
            ("a letter changed in it", altered),
            ("cut short", lambda data: data[: len(data) // 2]),
            ("overwritten", lambda data: data[:4096] + bytes(len(data) - 4096)),
            ("not a database", lambda data: b"nothing"),
            ("missing", None),
            ("closed to reading", "closed"),
        ):
            with self.subTest(what=what):
                index.connect(self.case).close()
                if damage == "closed":
                    path.chmod(0o000)
                elif damage:
                    path.write_bytes(damage(path.read_bytes()))
                else:
                    path.unlink()
                self.alias(f"Ada {what}")
                self.assert_as_fresh(what)

    def left(self):
        return sorted(p.name for p in self.case.folder.iterdir() if p.name.startswith("tmp"))

    def test_a_build_clears_what_a_killed_one_left_long_ago(self):
        root = str(Path(__file__).resolve().parent.parent)
        command = [sys.executable, "-c", KILLED, root, str(self.case.folder)]
        self.assertEqual(subprocess.run(command, timeout=60).returncode, 9)
        (left,) = self.left()
        old = [left, f"{left}-journal", "tmpa1b2c3"]  # the last is not the index's own
        for name in [*old, f"{left}9"]:
            (self.case.folder / name).touch()
        for name in old:
            os.utime(self.case.folder / name, (time.time() - 7200,) * 2)
        self.alias("Ada Quillworthy")
        index.connect(self.case).close()
        self.assertEqual(self.left(), sorted(["tmpa1b2c3", f"{left}9"]))

    def test_an_index_of_another_version_is_not_built_on(self):
        with mock.patch.object(index, "VERSION", "older"):  # whole and sealed, as an earlier kit would have left it
            before = self.rows("documents/deeds.txt")
        self.add_reading()
        self.assertEqual(self.rows("documents/deeds.txt"), [number + 1 for number in before])

    def test_an_index_another_process_put_back_meanwhile_is_not_answered_from(self):
        path = self.case.folder / "index.sqlite"
        index.connect(self.case).close()
        stale = path.read_bytes()
        self.alias("Ada Quillworthy")
        replace, others = os.replace, [stale]

        def late(source, target):
            replace(source, target)
            if others:  # another process began before the change and finishes just after this one
                path.write_bytes(others.pop())

        with mock.patch("os.replace", late):
            found = index.search(self.case, "quillworthy", layer="name")
        self.assertEqual([hit["ref"] for hit in found], ["P1"])

    def test_two_processes_at_once_both_answer_as_a_fresh_build_does(self):
        root = str(Path(__file__).resolve().parent.parent)
        chance = random.Random(7)
        index.connect(self.case).close()
        for number in range(4):
            for again in range(3):
                self.edit(chance, f"{number}-{again}")
            command = [sys.executable, "-c", ASKING, root, str(self.case.folder)]
            running = [subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE) for _ in range(2)]
            said = [process.communicate(timeout=60) for process in running]
            built = json.loads(json.dumps(self.fresh()))
            for out, err in said:
                self.assertEqual(err, b"")
                self.assertEqual(json.loads(out), built)
        self.assertEqual([p.name for p in self.case.folder.iterdir() if p.name.startswith("tmp")], [])


class JustWritten(Setup):
    """A file changed moments before it was read is not trusted to keep its stamp if it changes again."""

    @contextlib.contextmanager
    def whole_seconds(self, page, written):
        """A disk that keeps whole seconds: the page has one time, `written`, however often it is changed."""
        real, second = Path.stat, int(written)

        def stat(path, **kw):
            found = real(path, **kw)
            if path != page:
                return found
            kept = {name: getattr(found, name) for name in dir(found) if name.startswith("st_")}
            kept.update(st_mtime=second, st_ctime=second, st_mtime_ns=second * 10**9, st_ctime_ns=second * 10**9)
            return SimpleNamespace(**kept)

        with mock.patch.object(Path, "stat", stat):
            yield

    def test_a_page_changed_again_within_the_same_second_is_read_again(self):
        self.load()
        page = self.case.folder / "documents" / "list.txt"
        with self.whole_seconds(page, time.time()):
            page.write_text("Odile Tarrock\n", encoding="utf-8")
            self.assertEqual(index.search(self.case, "muller", layer="page"), [])
            page.write_text("Odile Muller.\n", encoding="utf-8")  # the same size
            found = index.search(self.case, "muller", layer="page")
        self.assertEqual([hit["ref"] for hit in found], ["documents/list.txt"])

    def test_pages_that_were_not_new_when_read_are_left_as_they_are(self):
        self.load()
        time.sleep(2.1)
        index.connect(self.case).close()
        before = (self.case.folder / "index.sqlite").stat().st_ino
        index.connect(self.case).close()
        self.assertEqual((self.case.folder / "index.sqlite").stat().st_ino, before)


class Brief(Setup):
    def test_a_brief_on_a_person_shows_their_claims_and_questions(self):
        self.load()
        b = index.brief(self.case, "P2")
        self.assertEqual([c["id"] for c in b["claims"]], ["C1", "C3", "C4"])
        self.assertEqual([q["id"] for q in b["questions"]], ["P1-father", "P2-father", "P2-mother"])

    def test_a_claim_shows_its_records_searches_and_neighbours(self):
        self.load()
        b = index.brief(self.case, "c1")
        self.assertEqual(
            b["records"],
            [
                {
                    "id": "S1",
                    "citation": "Nether Sallow baptisms, 1850-1899",
                    "file": "documents/register.txt",
                    "copies": ["S2"],
                }
            ],
        )
        self.assertEqual([s["id"] for s in b["searches"]], ["R1"])
        self.assertEqual([c["id"] for c in b["same_record"]], ["C2", "C4"])

    def test_a_question_a_source_and_a_search(self):
        self.load()
        self.assertEqual([c["id"] for c in index.brief(self.case, "P2-father")["claims"]], ["C3", "C4"])
        self.assertEqual([c["id"] for c in index.brief(self.case, "S2")["claims"]], ["C1", "C2", "C4"])
        self.assertEqual([c["id"] for c in index.brief(self.case, "R1")["claims"]], ["C1"])

    def test_a_brief_does_not_wait_for_an_index(self):
        self.load()
        index.brief(self.case, "P2")
        self.assertFalse((self.case.folder / "index.sqlite").exists())

    def test_unknown_id(self):
        with self.assertRaisesRegex(Refused, "P77"):
            index.brief(self.case, "P77")


class Adding(Setup):
    def test_ids_are_given_out_in_order(self):
        board = Board(self.case)
        self.assertEqual(
            board.add("people", {"name": "Bram Quillfeather", "aliases": [], "life": "deceased"})["id"], "P2"
        )
        self.assertEqual(board.add("sources", {"citation": "A register"})["id"], "S1")

    def test_a_person_can_be_corrected(self):
        row = Board(self.case).set_person("P1", {"born": "1889, Nether Sallow", "life": "deceased"})
        self.assertEqual((row["name"], row["born"]), ("Ada Quillfeather", "1889, Nether Sallow"))
        self.assertEqual([h["ref"] for h in index.search(self.case, "1889 sallow")], ["P1"])
        with self.assertRaisesRegex(Refused, "P9"):
            Board(self.case).set_person("P9", {"born": "1889"})

    def test_a_new_claim_always_starts_unreviewed(self):
        self.load()
        row = Board(self.case).add(
            "claims",
            {
                "kind": "sibling",
                "person": "P4",
                "other": "P5",
                "summary": "The two were brothers",
                "rating": "confirmed",
            },
        )
        self.assertEqual((row["id"], row["rating"], row["review"]), ("C5", "uncertain", None))

    def test_a_reading_is_added_to_its_claim(self):
        self.load()
        reading = {
            "source": "S3",
            "where": "clause 1",
            "says": "Tobias, miller",
            "stance": "context",
            "access": "original",
        }
        self.assertEqual(len(Board(self.case).add_reading("C1", reading)["evidence"]), 2)

    def test_a_bad_addition_changes_nothing(self):
        self.load()
        before = self.case.tree()
        with self.assertRaisesRegex(Refused, "P99"):
            Board(self.case).add("claims", {"kind": "sibling", "person": "P4", "other": "P99", "summary": "x"})
        self.assertEqual(self.case.tree(), before)

    def test_a_missing_document_is_reported(self):
        self.load()
        self.case.write_log([])  # searches beside an empty board would be said to mean that the board was lost
        (self.case.folder / "documents" / "register.txt").unlink()
        self.assertIn("S1: documents/register.txt is missing", Board(self.case).problems())

    def test_a_document_must_be_inside_the_case(self):
        self.load()
        self.case.write_log([])
        t = self.case.tree()
        t["sources"][0]["file"] = "../secrets.txt"
        self.case.write_tree(t)
        self.assertIn("S1: ../secrets.txt is outside the case", Board(self.case).problems())


if __name__ == "__main__":
    unittest.main()
