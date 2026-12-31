"""Pictures in stories: what is taken out of a file, and what of it is never taken for something else."""

import base64
import json
import struct
import unittest
import zlib

from kinsmith import pictures, site, stories
from kinsmith.case import Refused
from tests import test_stories as S
from tests.test_cli import run

# 12 by 8 pixels, made for this test. The second is written in several passes, as many web pictures are.
PLAIN = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAASABIAAD/2wBDAAkJCQkJCRAJCRAWEBAQFh4WFhYWHiYeHh4eHiYuJiYmJiYmLi4uLi4uLi43Nzc3NzdA"
    "QEBAQEhISEhISEhISEj/2wBDAQsMDBIREh8RER9LMyozS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tL"
    "S0tLS0tLS0v/wAARCAAIAAwDASIAAhEBAxEB/8QAFgABAQEAAAAAAAAAAAAAAAAAAAUG/8QAGhAAAgIDAAAAAAAAAAAAAAAAACIB"
    "BgMEMf/EABUBAQEAAAAAAAAAAAAAAAAAAAIE/8QAGhEAAgIDAAAAAAAAAAAAAAAAAAQDMQUREv/aAAwDAQACEQMRAD8Ah6db4ppM"
    "VbSFAJmHJd2DDvzcWf/Z"
)
PASSES = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAASABIAAD/2wBDAAkJCQkJCRAJCRAWEBAQFh4WFhYWHiYeHh4eHiYuJiYmJiYmLi4uLi4uLi43Nzc3NzdA"
    "QEBAQEhISEhISEhISEj/2wBDAQsMDBIREh8RER9LMyozS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tLS0tL"
    "S0tLS0tLS0v/wgARCAAIAAwDASIAAhEBAxEB/8QAFgABAQEAAAAAAAAAAAAAAAAAAAQF/8QAFQEBAQAAAAAAAAAAAAAAAAAAAgP/"
    "2gAMAwEAAhADEAAAAYdIkf/EABcQAAMBAAAAAAAAAAAAAAAAAAABBAL/2gAIAQEAAQUCxMKY/8QAGBEAAgMAAAAAAAAAAAAAAAAA"
    "AAIDBBH/2gAIAQMBAT8Bpzvh/8QAFhEBAQEAAAAAAAAAAAAAAAAAAwAC/9oACAECAQE/AUbV/8QAFBABAAAAAAAAAAAAAAAAAAAA"
    "EP/aAAgBAQAGPwI//8QAFxABAAMAAAAAAAAAAAAAAAAAACExYf/aAAgBAQABPyHBBT//2gAMAwEAAgADAAAAEA//xAAVEQEBAAAA"
    "AAAAAAAAAAAAAAAAQf/aAAgBAwEBPxCq/8QAFhEAAwAAAAAAAAAAAAAAAAAAABEx/9oACAECAQE/EGaf/8QAFhABAQEAAAAAAAAA"
    "AAAAAAAAACEx/9oACAEBAAE/EMCU/9k="
)
GPS = b"Leeds 53.8008 N 1.5491 W, camera of I. Quillfeather"


def segment(marker, data):
    return bytes((0xFF, marker)) + struct.pack(">H", len(data) + 2) + data


def turned(way, order=">"):
    """What a camera writes: how it was held, then where."""
    head = b"MM\0*" if order == ">" else b"II*\0"
    rows = struct.pack(order + "HHIHH", 0x0112, 3, 1, way, 0) + struct.pack(order + "HHII", 0x8825, 4, 1, 38)
    return segment(0xE1, b"Exif\0\0" + head + struct.pack(order + "IH", 8, 2) + rows + b"\0\0\0\0" + GPS)


def jpeg(*segments, of=PLAIN, after=b""):
    """A picture with these segments behind its first two bytes."""
    return of[:2] + b"".join(segments) + of[2:] + after


def chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def png(*chunks, width=12, height=8, after=b""):
    head = chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0))
    rows = chunk(b"IDAT", zlib.compress((b"\0" + b"\x80" * width) * height))
    return b"\x89PNG\r\n\x1a\n" + head + b"".join(chunks) + rows + chunk(b"IEND", b"") + after


class Clean(unittest.TestCase):
    def test_its_size_and_its_kind_are_read_from_the_file(self):
        for data, suffix in ((PLAIN, ".jpg"), (PASSES, ".jpg"), (png(), ".png")):
            found = pictures.clean(data)
            self.assertEqual((found.suffix, found.width, found.height), (suffix, 12, 8))

    def test_what_makes_the_picture_stays_byte_for_byte(self):
        self.assertEqual(pictures.clean(png()).data, png())
        for data in (PLAIN, PASSES):
            found = pictures.clean(data).data
            start = data.index(b"\xff\xdb")  # the first table
            self.assertTrue(found.endswith(data[start:]))
            self.assertEqual(pictures.clean(found).data, found)

    def test_nothing_a_camera_or_a_program_wrote_stays(self):
        for data in (
            jpeg(turned(1)),
            jpeg(turned(6, "<")),
            jpeg(segment(0xE1, b"http://ns.adobe.com/xap/1.0/\0" + GPS)),
            jpeg(segment(0xE0, b"JFIF\0\1\1\0\0\1\0\1\1\1" + GPS)),  # a small picture inside the picture
            jpeg(segment(0xE2, b"ICC_PROFILE\0\1\1" + GPS)),  # a screen's profile can have its owner's name
            jpeg(segment(0xED, b"Photoshop 3.0\0" + GPS)),
            jpeg(segment(0xFE, GPS)),
            jpeg(segment(0xEE, b"Adobe\0\x64\0\0\0\0\1" + GPS)),
            jpeg(segment(0xEE, b"Adobe" + GPS)),
            jpeg(after=GPS),  # phones put a film behind the picture
            PASSES[:-2] + segment(0xFE, GPS) + PASSES[-2:],
            png(chunk(b"tEXt", b"Comment\0" + GPS)),
            png(chunk(b"zzZz", GPS)),  # one that nobody knows yet
            png(chunk(b"eXIf", GPS)),
            png(chunk(b"iTXt", GPS)),
            png(after=GPS),
        ):
            self.assertIn(GPS, data)
            self.assertNotIn(GPS, pictures.clean(data).data)

    def test_of_what_adobe_wrote_only_how_the_colours_are_stored_stays(self):
        for way in b"\0\1\2":
            found = pictures.clean(jpeg(segment(0xEE, b"AdobeI.Quil" + bytes((way,))))).data
            self.assertIn(segment(0xEE, b"Adobe\0\x64\0\0\0\0" + bytes((way,))), found)
            self.assertNotIn(b"Quil", found)
        for part in (b"Adobe", b"AdobeI.Quil", b"AdobeI.Quill"):
            self.assertNotIn(b"Adobe", pictures.clean(jpeg(segment(0xEE, part))).data)

    def test_a_picture_taken_on_its_side_still_stands_upright(self):
        for order in "<>":
            found = pictures.clean(jpeg(turned(6, order)))
            self.assertEqual((found.width, found.height), (8, 12))
            again = pictures.clean(found.data)
            self.assertEqual((again.width, again.height), (8, 12))
        self.assertEqual(pictures.clean(jpeg(turned(3))).width, 12)

    def test_a_turning_mark_that_makes_no_sense_turns_nothing(self):
        for data in (b"Exif\0\0", b"Exif\0\0MM\0*\xff\xff\xff\xff", b"Exif\0\0II*\0\x08\0\0\0\xff\xff"):
            self.assertEqual(pictures.clean(jpeg(segment(0xE1, data))).width, 12)
        self.assertEqual(pictures.clean(jpeg(turned(99))).width, 12)

    def test_what_is_no_whole_jpeg_or_png_is_refused(self):
        whole = (PLAIN, PASSES, png())
        for data in (b"", b"GIF89a", b"<svg onload='x'/>", b"\xff\xd8", b"\xff\xd8\xff", png(width=0)):
            with self.assertRaises(Refused):
                pictures.clean(data)
        for data in whole:
            for end in range(len(data)):
                with self.assertRaises(Refused):
                    pictures.clean(data[:end])

    def test_one_that_is_too_large_is_refused_with_a_way_to_make_it_smaller(self):
        with self.assertRaisesRegex(Refused, "1600"):
            pictures.clean(jpeg(after=b"x" * pictures.MOST))


class InAStory(S.Setup):
    CARD = "Picture postcard of the mill at Nether Sallow, about 1905, printed by Harl and Sons"

    def setUp(self):
        super().setUp()
        self.photo = self.keep("photo.jpg", jpeg(turned(6)), "Photograph of Bram Quillfeather at the mill")
        self.card = self.keep("card.png", png(chunk(b"tEXt", GPS)), self.CARD)
        self.on_it("family")

    def on_it(self, rating):
        """What the case says of who is on the photograph: the family's word, or whatever else this rating means."""
        read = dict(source=self.photo, where="the back", says="Bram at the mill, 1881", stance="supports")
        fact = dict(id="C30", kind="fact", person="P2", event="other", summary="Bram is on the photograph")
        tree = self.case.tree()
        tree["claims"] = [row for row in tree["claims"] if row["id"] != "C30"]
        fact.update(rating=rating, review=None, reason="", evidence=[dict(read, access="original")])
        self.case.write_tree(dict(tree, claims=[*tree["claims"], *([fact] if rating else [])]))

    def keep(self, name, data, citation):
        """A picture is a source like any other, with its saved file."""
        path = self.case.folder / "documents" / name
        path.write_bytes(data)
        code, out, err = run("--case", self.case.folder, "add", "source", citation, "--file", f"documents/{name}")
        self.assertEqual(code, 0, err)
        return json.loads(out)["id"]

    def family(self, **more):
        caption = S.says("Bram Quillfeather, shoemaker.", "C3")
        row = dict(source=self.photo, kind="family", after=0, caption=caption)
        row.update(credit="A photograph kept by the family.", words="A man in an apron in a doorway.")
        return dict(row, **more)

    def place(self, **more):
        row = dict(source=self.card, kind="place", after=1, caption=S.says("The mill about 1905.", "C3"))
        return dict(dict(row, credit="Harl and Sons, about 1905.", words="A mill beside a stream."), **more)

    def with_(self, *rows):
        return self.story(lambda s: s.update(pictures=list(rows)))

    def data(self):
        return site.data(self.case, self.board)["stories"][0]

    def files(self, folder=None):
        folder = (folder or self.case.folder / "site") / "pictures"
        return {f"pictures/{path.name}": path.read_bytes() for path in folder.iterdir()} if folder.exists() else {}

    def kin(self, *args, code=0):
        got, out, err = run("--case", self.case.folder, *args)
        self.assertEqual(got, code, out + err)
        return out + err


class Written(InAStory):
    def test_a_picture_that_is_not_whole_is_named(self):
        for words, *rows in (
            ("four", *(self.place(after=n) for n in (1, 1, 1, 1, 1))),
            ("kind", self.place(kind="painting")),
            ("after", self.place(after=3)),
            ("after", self.place(after=True)),
            ("one picture", self.family(), self.place(after=0)),
            ("credit", self.place(credit=" ")),
            ("words", self.place(words="")),
            ("caption", self.place(caption="The mill.")),
            ("twice", self.place(), self.place()),
            ("source", {key: value for key, value in self.place().items() if key != "source"}),
            ("map", self.place(map="here")),
        ):
            with self.subTest(words=words):
                self.refused("picture", words, story=self.with_(*rows))

    def test_a_caption_rests_on_something_like_every_sentence(self):
        self.refused("picture.1", "rests on nothing", story=self.with_(self.place(caption=S.says("The mill."))))
        self.refused("picture.1", "'1906'", story=self.with_(self.place(caption=S.says("The mill in 1906.", "C3"))))
        ruled_out = self.place(caption=S.says("The mill about 1905.", "C4"))
        self.refused("picture.1", "C4", story=self.with_(ruled_out))

    def test_the_name_of_the_picture_itself_holds_what_it_says(self):
        """`1905` stands in the citation of the postcard, and in no claim."""
        told = self.write(self.with_(self.family(), self.place()))
        self.assertEqual(stories.submit(self.board, told, "writer-1")["status"], "written")

    def test_what_a_credit_says_beyond_the_citation_is_pointed_at(self):
        told = self.write(self.with_(self.place(credit="Silas Tarrow, 1911.")))
        with self.assertRaises(stories.LookAgain) as caught:
            stories.submit(self.board, told, "writer-1")
        for word in ("picture.1", "Tarrow", "1911"):
            self.assertIn(word, str(caught.exception))

    def test_a_name_in_the_words_for_the_blind_is_pointed_at(self):
        """Above all one from the tree: nobody of the family is on a picture because a writer thinks so."""
        for words, name in (("Silas Tarrow in an apron.", "Tarrow"), ("A door. Odile stands in it.", "Odile")):
            told = self.write(self.with_(self.family(words=words)))
            with self.assertRaisesRegex(stories.LookAgain, name):
                stories.submit(self.board, told, "writer-1")
            stories.stop(self.board, told, "writer-1")

    def test_a_word_that_only_opens_a_credit_or_a_description_is_no_name(self):
        """And what is to be seen, such as snow, is on the picture. No record has to say so."""
        row = self.place(credit="Harl and Sons, about 1905. Free to use.", words="Lines of carts before a mill. Snow.")
        self.assertEqual(stories.submit(self.board, self.write(self.with_(row)), "writer-1")["status"], "written")

    def test_a_picture_said_to_be_of_the_family_needs_a_claim_that_says_so(self):
        for rating in ("", "uncertain", "rejected"):
            self.on_it(rating)
            told = self.write(self.with_(self.family()))
            with self.assertRaisesRegex(stories.LookAgain, f"picture.1: no claim that counts rests on {self.photo}"):
                stories.submit(self.board, told, "writer-1")
            stories.stop(self.board, told, "writer-1")
        told = self.hand_in(self.with_(self.family()))
        sheet = stories.review(self.board, told, "reviewer-2")
        self.assertIn(f"rests on {self.photo}", " ".join(sheet["look_at"]))
        self.decide(told, opened=f"S1 S3 S4 S5 {self.photo}")
        self.assertEqual(self.data()["pictures"][0]["kind"], "place")  # so the page says "Not the family"
        self.on_it("family")
        self.assertEqual(self.data()["pictures"][0]["kind"], "family")

    def test_the_file_has_to_be_a_picture_in_the_case(self):
        self.refused("picture.1", "S99", story=self.with_(self.place(source="S99")))
        self.refused("picture.1", "S5", "JPEG", story=self.with_(self.place(source="S5")))
        bare = json.loads(self.kin("add", "source", "A picture seen at a museum"))["id"]
        self.refused("picture.1", bare, "no saved file", story=self.with_(self.place(source=bare)))
        large = self.keep("large.jpg", jpeg(after=b"x" * pictures.MOST), "A large picture of the mill")
        self.refused("picture.1", large, "1600", story=self.with_(self.place(source=large)))

    def test_nobody_living_is_named_beside_a_picture(self):
        self.add_living("Corin Quillfeather")
        for row in (
            self.place(caption=S.says("The mill, seen by Corin.", "C3")),
            self.place(credit="Corin Quillfeather."),
            self.place(words="Corin at the mill."),
        ):
            self.refused("picture.1", "living", story=self.with_(row))
        named = self.keep("named.jpg", PLAIN, "Photograph of Corin Quillfeather at the mill")
        self.refused("picture.1", "living", story=self.with_(self.place(source=named)))

    def test_a_picture_that_the_case_knows_only_from_somebody_living_is_refused(self):
        """Its name says nothing of them, and only the tree knows who it is about."""
        self.add_living("Corin Quillfeather")
        read = dict(source=self.card, where="the back", says="Corin, aged 3", stance="supports", access="original")
        fact = dict(id="C6", kind="fact", person="P7", event="other", date="", place="", summary="Corin was there")
        tree = self.case.tree()
        tree["claims"].append(dict(fact, rating="uncertain", review=None, reason="", evidence=[read]))
        self.case.write_tree(tree)
        self.refused("picture.1", "living", story=self.with_(self.place()))
        self.change(lambda rows: rows["P7"].update(life="deceased", born="1850"))
        told = self.hand_in(self.with_(self.place()))
        self.decide(told, opened=f"S1 S3 S4 S5 {self.card}")
        self.assertEqual(self.shown(), [told])
        self.change(lambda rows: rows["P7"].update(life="living", born=""))
        self.assertEqual(self.shown(), [])

    def test_a_writer_is_shown_which_pictures_there_are(self):
        self.add_living("Corin Quillfeather")
        self.keep("named.jpg", PLAIN, "Photograph of Corin Quillfeather at the mill")
        self.write()
        known = json.loads((self.case.folder / "work" / "T1-1" / "known.json").read_text(encoding="utf-8"))
        self.assertEqual([row["id"] for row in known["pictures"]], [self.photo, self.card])


class Reviewed(InAStory):
    def test_the_reviewer_opens_each_picture(self):
        self.hand_in(self.with_(self.family(), self.place()))
        sheet = stories.review(self.board, "T1", "reviewer-2")
        self.assertEqual([row["file"] for row in sheet["pictures"]], ["documents/photo.jpg", "documents/card.png"])
        self.assertEqual([row["n"] for row in sheet["pictures"]], ["picture.1", "picture.2"])
        self.assertLessEqual({self.photo, self.card}, {row["id"] for row in sheet["sources"]})
        opened = f"S1 S3 S4 S5 {self.photo}"
        with self.assertRaisesRegex(Refused, f"picture.2.*{self.card}"):
            stories.review(self.board, "T1", "reviewer-2", "pass", opened, "Fine")
        stories.review(self.board, "T1", "reviewer-2", "pass", f"{opened} {self.card}", "Fine")
        self.assertEqual(self.shown(), ["T1"])

    def test_a_picture_can_be_what_a_story_comes_back_for(self):
        self.hand_in(self.with_(self.place()))
        stories.review(self.board, "T1", "reviewer-2")
        stories.review(self.board, "T1", "reviewer-2", "return", "", "It is another mill", ["picture.1"])
        self.assertIn("picture.1", stories.start(self.board, "T1", "writer-1")["sent_back"])


class Passed(InAStory):
    def setUp(self):
        super().setUp()
        self.passed_with(self.family(), self.place())

    def passed_with(self, *rows):
        told = self.hand_in(self.with_(*rows))
        self.decide(told, opened=f"S1 S3 S4 S5 {self.photo} {self.card}")


class OnThePage(Passed):
    def test_the_page_has_each_picture_with_its_size_and_its_words(self):
        large, small = self.data()["pictures"]
        self.assertEqual((large["width"], large["height"], large["after"], large["kind"]), (8, 12, 0, "family"))
        self.assertEqual((small["width"], small["height"], small["after"], small["kind"]), (12, 8, 1, "place"))
        self.assertEqual(small["caption"], S.says("The mill about 1905.", "C3"))
        self.assertEqual((small["credit"], small["words"]), ("Harl and Sons, about 1905.", "A mill beside a stream."))
        self.assertRegex(large["file"], r"^pictures/[0-9a-f]{16}\.jpg$")

    def test_a_story_without_pictures_says_nothing_of_them(self):
        self.passed(key="P5", agent="writer-2")
        self.assertNotIn("pictures", self.data())

    def test_where_it_is_only_the_place_the_page_says_so_and_the_caption_need_not(self):
        caption = S.says("The mill about 1905. Not the family.", "C3")
        self.hand_in(self.with_(self.place(caption=caption)), "P5", "writer-2")
        self.decide("T2", opened=f"S1 S3 S4 S5 {self.card}")
        self.assertEqual(self.data()["pictures"][0]["caption"]["text"], "The mill about 1905.")

    def test_the_files_on_the_page_hold_nothing_a_camera_wrote(self):
        self.kin("page")
        found = self.files()
        self.assertEqual(sorted(found), sorted(row["file"] for row in self.data()["pictures"]))
        for path in (self.case.folder / "site").rglob("*"):
            self.assertNotIn(b"53.8008", path.read_bytes() if path.is_file() else b"")
        self.assertIn(GPS, (self.case.folder / "documents" / "photo.jpg").read_bytes())  # the saved file is as it was

    def test_a_picture_goes_when_its_story_goes(self):
        self.kin("page")
        self.kin("story", "skip", "T1")
        self.assertEqual(self.files(), {})
        self.kin("story", "skip", "T1", "--undo")
        self.assertEqual(len(self.files()), 2)

    def test_another_picture_under_the_same_name_takes_the_story_off(self):
        self.case.folder.joinpath("documents", "photo.jpg").write_bytes(PASSES)
        self.assertEqual(self.shown(), [])

    def test_a_changed_citation_of_a_picture_takes_the_story_off(self):
        self.change(lambda rows: rows[self.card].update(citation="Picture postcard of another mill, about 1905"))
        self.assertEqual(self.shown(), [])


class NoRecord(Passed):
    """A picture of a place says where, and nothing about the family. It is counted as a picture only."""

    def of_the_place(self):
        return next(row["source"] for row in self.data()["stories"][0]["pictures"] if row["kind"] == "place")

    def data(self):
        return site.data(self.case, self.board)

    def counted(self):
        """The sources that some number of the page counts."""
        data = self.data()
        groups = [set(sum((group["sources"] for group in data["stats"][by]), [])) for by in ("kinds", "sites")]
        self.assertEqual(*groups)
        self.assertEqual(data["counts"]["records"], len(groups[0]))
        return groups[0]

    def test_it_is_in_no_count_of_records_and_has_a_heading_of_its_own(self):
        data, key = self.data(), self.of_the_place()
        source = next(row for row in data["sources"] if row["id"] == key)
        self.assertEqual((source["picture"], source["kind"]), (True, "Pictures of places"))
        self.assertNotIn(key, self.counted())
        self.assertEqual(data["counts"]["sources"], len([row for row in data["sources"] if not row["picture"]]))

    def test_its_year_is_not_the_earliest_of_the_family(self):
        key = self.of_the_place()
        self.change(lambda rows: rows[key].update(citation="The mill at Nether Sallow, an engraving of 1701"))
        self.assertNotEqual(self.data()["earliest"]["year"], "1701")

    def test_one_that_a_claim_rests_on_is_a_record(self):
        key = self.of_the_place()
        reading = {"source": key, "where": "the sign", "says": "T. Quill, miller", "stance": "context"}
        self.change(lambda rows: rows["C5"]["evidence"].append(dict(reading, access="original")))
        self.assertIn(key, self.counted())

    def test_it_is_none_either_while_its_story_waits_for_another_look(self):
        key = self.of_the_place()
        self.change(lambda rows: rows["P2"].update(name="Bram Quill"))
        self.assertEqual(self.data()["stories"], [])
        self.assertNotIn(key, self.counted())


class ForRelatives(Passed):
    def share(self, *more, code=0):
        out = self.kin("page", "--share", self.case.folder.parent / "copy", *more, code=code)
        return out, self.files(self.case.folder.parent / "copy")

    def pictures(self):
        script = (self.case.folder.parent / "copy" / "data.js").read_text(encoding="utf-8")
        return json.loads(script[len("window.KIN = ") :].rstrip().rstrip(";"))["stories"][0].get("pictures", [])

    def test_no_picture_goes_out_until_the_owner_has_looked_at_it(self):
        out, files = self.share()
        self.assertEqual((files, self.pictures()), ({}, []))
        self.assertIn(f"--pictures {self.photo} {self.card}", out)

    def test_the_owner_lets_one_out_by_its_name_and_the_other_stays(self):
        out, files = self.share("--pictures", self.photo)
        self.assertEqual([row["file"] for row in self.pictures()], list(files))
        self.assertEqual([row["kind"] for row in self.pictures()], ["family"])
        self.assertNotIn(b"53.8008", b"".join(files.values()))
        self.assertIn(f"--pictures {self.photo} {self.card}", out)
        self.assertNotIn("--pictures", self.share("--pictures", self.photo, self.card)[0])

    def test_the_owner_is_not_asked_about_a_picture_whose_story_stays_at_home_anyway(self):
        self.add_living("Bram Marrowby")
        out, files = self.share()
        self.assertEqual(files, {})
        self.assertNotIn("--pictures", out)
        self.assertIn(self.photo, self.share("--pictures", self.photo, code=1)[0])

    def test_a_first_name_that_somebody_living_bears_beside_a_picture_keeps_the_story_at_home(self):
        self.add_living("Odile Smith")
        for key, row in (("credit", self.place(credit="Kept by Odile.")), ("words", self.place(words="Odile's mill."))):
            with self.subTest(key=key):
                told = self.hand_in(self.with_(row), "P5", f"writer-{key}")
                self.decide(told, opened=f"S1 S3 S4 S5 {self.card}")
                self.assertIn(told, self.shown())
                copy_ = site.share_data(self.case, self.board, seen=[self.card])
                self.assertNotIn(told, [story["id"] for story in copy_["stories"]])

    def test_one_let_out_before_is_gone_when_the_owner_no_longer_says_so(self):
        self.assertEqual(len(self.share("--pictures", self.photo, self.card)[1]), 2)
        self.assertEqual(self.share()[1], {})

    def test_letting_the_words_of_a_source_through_lets_no_picture_out(self):
        self.assertEqual(self.share("--with", self.photo, self.card)[1], {})

    def test_a_name_that_is_no_picture_in_a_story_is_refused(self):
        self.assertIn("S5", self.share("--pictures", "S5", code=1)[0])
        self.assertIn("--share", self.kin("page", "--pictures", self.photo, code=1))

    def test_a_folder_with_other_pictures_in_it_is_not_touched(self):
        other = self.case.folder.parent / "copy" / "pictures" / "holiday.jpg"
        other.parent.mkdir(parents=True)
        other.write_bytes(b"mine")
        self.assertIn("not empty", self.share(code=1)[0])
        self.assertEqual(other.read_bytes(), b"mine")


if __name__ == "__main__":
    unittest.main()
