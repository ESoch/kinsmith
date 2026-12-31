"""Short accounts in which every sentence rests on a record, shown only while a second agent's approval holds."""

import copy
import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from kinsmith import coverage, interview, site, steps, stories
from kinsmith.board import Board
from kinsmith.case import START, Case, Refused, digest
from tests.test_cli import run
from tests.test_grounds import family
from tests.test_privacy import AWKWARD, NEEDLES

DEMO = START / "demo"
DATA = coverage.load(DEMO / "records.json")
NOW = 1_800_000_000
JUDGED = {
    "P1-father": {"C1": "confirmed"},
    "P1-mother": {"C2": "probable"},
    "P2-father": {"C3": "confirmed", "C4": "rejected"},
}


def says(text, *claims, **readings):
    """One sentence, with the claims and the words of records that it rests on."""
    return {
        "text": text,
        "claims": list(claims),
        "readings": [{"source": key, "says": words} for key, words in readings.items()],
    }


CARTER = "Tobias Quillfeather, carter, aged 40"
SON = "Bram, son of Tobias Quillfeather and Wenna"
TOBIAS = {
    "title": "Two men called Tobias",
    "people": ["P2", "P4", "P5"],
    "place": "Nether Sallow",
    "opening": says(
        "Two men called Tobias Quillfeather are in these records, and one was Bram's father.", "C3", S5=CARTER
    ),
    "paragraphs": [
        [
            says("One was a carter, buried in 1860 at the age of 40.", S5=CARTER),
            says("Two years later, in 1862, Bram was baptised as the son of a Tobias at the mill.", "C3", S5=CARTER),
        ],
        [
            says("The other Tobias left a will, proved in 1891.", "C3"),
            says("It names \u201cmy son Bram, shoemaker in Nether Sallow\u201d.", "C3"),
        ],
    ],
    "unknown": [
        says("The carter was put forward as Bram's father too, and was ruled out.", "C4"),
        says("No record here says whether the two men were related.", "C3", "C4"),
    ],
}


def settled(folder, edit=lambda rows: None):
    """The demo's family with its links judged, made with the commands' own code. `edit` changes it before that."""
    case = Case.create(folder, "Mine", "Ada Quillfeather")
    for page in (DEMO / "documents").iterdir():
        shutil.copy(page, folder / "documents" / page.name)
    board = Board(case, clock=lambda: NOW, data=DATA)
    interview.answer(board, "tree-file", {}, unknown=True)
    interview.answer(board, "P1", {"born": "1889, England", "life": "deceased"})
    board.set_survey("skip", "owner")
    tree = family()
    edit({row["id"]: row for group in ("people", "sources", "claims") for row in tree[group]})
    case.write_tree(tree)
    for question, ratings in JUDGED.items():
        judge(board, question, ratings)
    return case


def judge(board, question, ratings, accept=True, opened="S1 S2 S3 S4 S5"):
    """One question from research to acceptance."""
    card = board.take("researcher-1", question)
    folder = board.case.folder / "work" / card["folder"]
    rows = json.loads((folder / "attempts.json").read_text())
    for row in rows:
        row.update(query=question, locator=card["folder"], finding="Read", alternative="None", limit="None", next="x")
        row.update(read="original", result="absent", check="A neighbour's entry was plain")
    (folder / "attempts.json").write_text(json.dumps(rows))
    votes = {key: {"rating": rating, "reason": "What the page shows"} for key, rating in ratings.items()}
    (folder / "judgments.json").write_text(json.dumps(votes))
    (folder / "research.md").write_text("Read the pages listed.\n")
    try:
        board.submit(question, "researcher-1")
    except Refused:  # what a reviewer may send back is shown once
        board.submit(question, "researcher-1")
    if not accept:
        return
    seal = board.card(question)["signature"]
    board.review(question, "reviewer-1", "pass", seal, opened, "Agrees")
    board.accept(question)


class Setup(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.made = Path(temp.name) / "made"
        settled(cls.made)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name) / "mine"
        shutil.copytree(self.made, folder)
        self.now, self.case = NOW, Case(folder)
        self.board = Board(self.case, clock=lambda: self.now, data=DATA)

    def change(self, edit):
        """Something is changed in the tree, by a command or by hand."""
        tree = self.case.tree()
        edit({row["id"]: row for group in ("people", "sources", "claims") for row in tree[group]})
        self.case.write_tree(tree)

    def add_living(self, name, **more):
        tree = self.case.tree()
        key = f"P{len(tree['people']) + 1}"
        tree["people"].append(dict({"id": key, "name": name, "aliases": [], "life": "living"}, **more))
        self.case.write_tree(tree)

    def write(self, story=TOBIAS, key="P2", agent="writer-1"):
        """Fill in the file that `story start` lays out. Returns the story's ID."""
        found = stories.start(self.board, key, agent)
        (self.case.folder / found["file"]).write_text(json.dumps(story), encoding="utf-8")
        return found["story"]

    def hand_in(self, story=TOBIAS, key="P2", agent="writer-1"):
        """Written and submitted, twice if the first answer only names things to look at again."""
        told = self.write(story, key, agent)
        try:
            stories.submit(self.board, told, agent)
        except stories.LookAgain:
            stories.submit(self.board, told, agent)
        return told

    def state(self, key="T1"):
        return next(row["state"] for row in stories.listing(self.board)["stories"] if row["story"] == key)

    def passed(self, story=TOBIAS, key="P2", agent="writer-1", reviewer="reviewer-2"):
        """A story from its first word to the page."""
        told = self.hand_in(story, key, agent)
        self.decide(told, reviewer)
        return told

    def decide(self, told, reviewer="reviewer-2", opened="S1 S3 S4 S5"):
        stories.review(self.board, told, reviewer)
        return stories.review(self.board, told, reviewer, "pass", opened, "Each sentence is in the pages")

    def shown(self):
        """The IDs of the stories on the page."""
        return [row["id"] for row in stories.told(self.case, self.board)["stories"]]

    def kept(self):
        return self.case.folder / "stories.json"

    def by_hand(self, edit):
        """Somebody opens stories.json and changes it."""
        found = json.loads(self.kept().read_text(encoding="utf-8"))
        edit(found["stories"])
        self.kept().write_text(json.dumps(found), encoding="utf-8")

    def story(self, edit):
        changed = copy.deepcopy(TOBIAS)
        edit(changed)
        return changed

    def refused(self, *words, story=TOBIAS):
        """The story is not taken, and the answer names each of these."""
        with self.assertRaises(Refused) as caught:
            stories.submit(self.board, self.write(story), "writer-1")
        self.assertNotIsInstance(caught.exception, stories.LookAgain)
        for word in words:
            self.assertIn(word, str(caught.exception))
        return str(caught.exception)

    def first(self, sentence):
        """The story with this as the first sentence of its first paragraph."""
        return self.story(lambda s: s["paragraphs"][0].__setitem__(0, sentence))


class Form(Setup):
    def test_a_whole_story_is_taken(self):
        self.assertEqual(stories.submit(self.board, self.write(), "writer-1")["status"], "written")

    def test_what_is_missing_or_too_long_is_named(self):
        sentence = says("It names Bram.", "C3")
        for words, edit in (
            (("title",), lambda s: s.update(title=" ")),
            (("paragraphs",), lambda s: s.update(paragraphs=s["paragraphs"][:1])),
            (("paragraphs",), lambda s: s.update(paragraphs=[[sentence]] * 6)),
            (("250",), lambda s: s["paragraphs"].append([says("Bram " * 260 + "was named.", "C3")])),
            (("unknown",), lambda s: s.update(unknown=[])),
            (("opening",), lambda s: s.pop("opening")),
            (("notes",), lambda s: s.update(notes="To the reviewer")),
            (("P99",), lambda s: s["people"].append("P99")),
            (("P2",), lambda s: s.update(people=["P4"])),
            (("1.1", "one sentence"), lambda s: s["paragraphs"][0].__setitem__(0, says("He was. He is.", "C3"))),
            (("1.1",), lambda s: s["paragraphs"][0].__setitem__(0, "It names Bram.")),
        ):
            with self.subTest(words=words):
                self.refused(*words, story=self.story(edit))

    def test_a_file_that_cannot_be_read_says_where(self):
        told = self.write()
        work = self.case.folder / stories.start(self.board, told, "writer-1")["file"]
        work.write_text('{"title": "Two men",\n "people": [P2]}', encoding="utf-8")
        with self.assertRaisesRegex(Refused, "line 2"):
            stories.submit(self.board, told, "writer-1")

    def test_everything_wrong_is_said_at_once(self):
        def edit(s):
            s["title"] = ""
            s["paragraphs"][0][0]["text"] = "One was a carter, buried in 1861."

        self.refused("title", "1.1", "'1861'", story=self.story(edit))


class Grounds(Setup):
    def test_a_sentence_that_rests_on_nothing_is_refused(self):
        self.refused("1.1", "rests on nothing", story=self.first(says("One was a carter.")))
        bare = self.story(lambda s: s["unknown"].append(says("Nobody knows more.")))
        self.refused("unknown.3", "rests on nothing", story=bare)

    def test_each_rating_has_its_place(self):
        for claim, stands in (("C3", True), ("C2", True), ("C5", False), ("C4", False)):
            with self.subTest(claim=claim):
                self.setUp()  # a fresh copy of the case
                tale = self.first(says("This is what was found, and it is probably so.", claim))
                if stands:
                    self.hand_in(tale)
                    self.assertEqual(self.state(), "to review")
                else:
                    self.refused("1.1", claim, story=tale)
                    self.setUp()
                    self.hand_in(self.story(lambda s, key=claim: s["unknown"].append(says("This stayed open.", key))))
                    self.assertEqual(self.state(), "to review")

    def test_what_the_family_said_is_named_as_such(self):
        self.change(lambda rows: rows["C5"].update(rating="family", review=None))
        self.refused("1.1", "family", story=self.first(says("Wenna was his mother.", "C5")))
        self.assertTrue(self.hand_in(self.first(says("The family says that Wenna was his mother.", "C5"))))

    def test_a_reading_is_the_records_own_words_and_was_judged(self):
        self.refused("1.1", "S5", story=self.first(says("One was a carter.", S5="Tobias, a carter of forty")))
        self.refused("1.1", "S9", story=self.first(says("One was a carter.", S9="carter")))
        self.change(lambda rows: rows["C4"].update(rating="uncertain", review=None))
        self.refused("1.1", "S5", story=self.first(says("One was a carter.", S5=CARTER)))

    def test_words_written_into_a_reading_by_hand_carry_nothing(self):
        def invent(rows):
            rows["C4"]["evidence"][1]["says"] = f"{CARTER}, who drank"

        self.change(invent)
        self.refused("1.1", "S5", story=self.first(says("One was a carter who drank.", S5=f"{CARTER}, who drank")))

    def test_a_remark_of_an_agent_is_kept_apart_from_the_words_and_carries_nothing(self):
        remark = "no burial of a child is on the page"

        def remarked(rows):
            rows["C4"]["evidence"][1]["says"] += f" [{remark}]"

        self.case = settled(self.case.folder.parent / "other", remarked)
        self.board = Board(self.case, clock=lambda: self.now, data=DATA)
        for says_ in (remark, f"[{remark}]"):
            self.refused("1.1", "S5", story=self.first(says("No child was buried.", S5=says_)))
            stories.stop(self.board, "T1", "writer-1")
        known = json.loads((self.case.folder / "work" / "T1-1" / "known.json").read_text(encoding="utf-8"))
        read = [r for claim in known["claims"] for r in claim["readings"] if r["source"] == "S5"]
        self.assertEqual(read, [{"source": "S5", "says": f"20 January. {CARTER}", "remark": remark}])
        self.passed()  # it quotes the words alone, and so does what was copied with the remark
        self.passed(self.first(says("One was a carter.", S5=f"{CARTER} [{remark}]")), "P5", "writer-2")
        self.assertEqual(len(self.shown()), 2)

    def test_nor_do_they_where_the_story_says_what_is_not_known(self):
        self.change(lambda rows: rows["C4"]["evidence"][1].update(says=f"{CARTER}, who drank"))
        told = self.story(
            lambda s: s.update(unknown=[says("Whether he drank is not known.", S5=f"{CARTER}, who drank")])
        )
        self.refused("unknown.1", "S5", story=told)

    def test_a_rating_raised_by_hand_carries_nothing(self):
        self.change(lambda rows: rows["C2"].update(rating="confirmed"))
        self.refused("1.1", "C2", "review", story=self.first(says("Ada was the daughter of Odile.", "C2")))

    def test_what_was_read_and_never_judged_waits_for_a_review(self):
        def more(rows):
            read = rows["C5"]["evidence"]
            read.append(dict(read[0], says="the mill was sold"))

        self.change(more)
        self.refused("1.1", "nobody has judged", story=self.first(says("The mill was sold.", S3="the mill was sold")))

    def test_what_nothing_under_a_sentence_holds_is_refused_by_name(self):
        for word, text in (
            ("1861", "One was a carter, buried in 1861."),
            ("nine", "He left nine children."),
            ("June", "He was buried in June."),
            ("a good man", "The register calls him \u201ca good man\u201d."),
        ):
            with self.subTest(word=word):
                self.refused("1.1", f"'{word}'", story=self.first(says(text, S5=CARTER)))

    def test_the_title_is_held_against_the_whole_story(self):
        for word, title in (("Three", "Three men called Tobias"), ("1861", "Tobias in 1861")):
            answer = self.refused(f"title: '{word}'", story=self.story(lambda s, title=title: s.update(title=title)))
            self.assertIn("leave the number out of the title", answer)  # a title has no field for what is under it
            self.assertNotIn("under it", answer)

    def look_again(self, story, *words):
        told = self.write(story)
        with self.assertRaises(stories.LookAgain) as caught:
            stories.submit(self.board, told, "writer-1")
        for word in words:
            self.assertIn(word, str(caught.exception))
        return told

    def test_a_name_that_nothing_holds_is_pointed_at_once_and_then_shown_to_the_reviewer(self):
        told = self.look_again(self.first(says("One was a carter, a friend of Silas.", S5=CARTER)), "1.1", "Silas")
        self.assertEqual(stories.submit(self.board, told, "writer-1")["status"], "written")
        sheet = stories.review(self.board, told, "reviewer-2")
        self.assertIn("Silas", " ".join(sheet["look_at"]))

    def test_a_new_name_is_pointed_at_even_after_another_was(self):
        told = self.look_again(self.first(says("One was a carter, a friend of Silas.", S5=CARTER)), "Silas")
        folder = self.case.folder / stories.start(self.board, told, "writer-1")["file"]
        folder.write_text(json.dumps(self.first(says("One was a carter, a friend of Enoch.", S5=CARTER))))
        with self.assertRaisesRegex(stories.LookAgain, "Enoch"):
            stories.submit(self.board, told, "writer-1")

    def test_feelings_motives_and_weather_are_pointed_at(self):
        for word, text in (
            ("proud", "One was a proud carter."),
            ("because", "One was a carter, because it paid."),
            ("rain", "One was a carter, buried in the rain."),
        ):
            with self.subTest(word=word):
                self.look_again(self.first(says(text, S5=CARTER)), "1.1", word)
                stories.stop(self.board, "T1", "writer-1")

    def test_somebody_who_may_be_living_is_pointed_at_by_kinship_alone(self):
        """No name, and nobody the tree has to know of."""
        for text in (
            "Bram has a granddaughter who lives in the village.",
            "His granddaughter still has the watch.",
            "The watch is with a great-grandson today.",
        ):
            with self.subTest(text=text):
                self.look_again(self.first(says(text, "C3")), "1.1", "may be living")
                stories.stop(self.board, "T1", "writer-1")
        unknown = says("Whether a niece still keeps the watch is not said.", "C3")
        self.look_again(self.story(lambda s: s["unknown"].append(unknown)), "unknown.3", "may be living")
        stories.stop(self.board, "T1", "writer-1")
        for text in ("His son lived at the mill.", "The will says \u201cmy son Bram\u201d and the mill lives on."):
            told = self.write(self.first(says(text, "C3")))
            try:
                stories.submit(self.board, told, "writer-1")
            except stories.LookAgain as error:
                self.assertNotIn("living", str(error))
            stories.stop(self.board, "T1", "writer-1") if self.state() == "writing" else self.setUp()

    def test_the_place_is_held_to_the_records_too(self):
        def street(story):
            story["place"] = "12 Mill Street, Nether Sallow"

        self.refused("place", "'12'", story=self.story(street))

    def test_what_is_only_probable_has_to_be_said_so(self):
        self.look_again(self.first(says("Ada was the daughter of Odile.", "C2")), "1.1", "probable")
        stories.stop(self.board, "T1", "writer-1")
        told = self.write(self.first(says("Ada was probably the daughter of Odile.", "C2")))
        self.assertEqual(stories.submit(self.board, told, "writer-1")["status"], "written")


class Living(Setup):
    def add_son(self, name="Corin Quillfeather"):
        self.add_living(name)

    def test_a_claim_about_somebody_living_carries_nothing_named_or_not(self):
        self.change(lambda rows: rows["P1"].update(life="living"))
        self.refused("1.1", "C1", "living", story=self.first(says("His daughter was baptised in 1889.", "C1")))

    def test_words_of_a_record_that_name_somebody_living_carry_nothing(self):
        self.change(lambda rows: rows["P1"].update(life="living"))
        words = "Ada, daughter of Bram Quillfeather, shoemaker"
        self.refused("1.1", "S1", "living", story=self.first(says("Bram was a shoemaker.", S1=words)))

    def test_nor_do_they_in_what_was_read_for_somebody_dead(self):
        def told_by(rows):
            rows["C3"]["evidence"][0]["says"] += ", told by Ilse Quillfeather"

        self.case = settled(self.case.folder.parent / "other", told_by)
        self.board = Board(self.case, clock=lambda: self.now, data=DATA)
        words = self.case.tree()["claims"][2]["evidence"][0]
        self.add_living("Ilse Quillfeather")
        self.refused("1.1", "living", story=self.first(says("Bram had a father.", **{words["source"]: words["says"]})))

    def test_words_read_only_for_somebody_living_carry_nothing_even_without_the_name(self):
        self.add_living("Corin Quillfeather")
        tree = self.case.tree()
        read = {"source": "S1", "where": "entry 9", "says": "a child at Leeds in 1961", "stance": "supports"}
        fact = {"id": "C9", "kind": "fact", "person": "P7", "rating": "uncertain", "review": None, "reason": ""}
        fact.update(summary="Baptised at Leeds", event="baptism", evidence=[dict(read, access="original")])
        tree["claims"].append(fact)
        self.case.write_tree(tree)
        unknown = [says("Who the child at Leeds was is not said.", S1="a child at Leeds in 1961")]
        self.refused("unknown.1", "S1", "living", story=self.story(lambda s: s.update(unknown=unknown)))

    def test_no_agent_reads_a_living_name_in_what_it_is_given(self):
        def named(rows):
            rows["C3"]["summary"] += ", as Ilse Quillfeather found"
            rows["S3"]["citation"] += ", seen by Ilse Quillfeather"
            rows["P6"]["aliases"] = ["Grandmother of Ilse Quillfeather"]

        self.case = settled(self.case.folder.parent / "other", named)
        self.board = Board(self.case, clock=lambda: self.now, data=DATA)
        told = self.write()
        self.add_living("Ilse Quillfeather")
        folder = self.case.folder / "work"
        stories.stop(self.board, told, "writer-1")
        again = self.write(agent="writer-2")
        self.assertNotIn("Ilse", (folder / "T1-2" / "known.json").read_text(encoding="utf-8"))
        self.assertEqual(stories.submit(self.board, again, "writer-2")["status"], "written")
        sheet = stories.review(self.board, again, "reviewer-3")
        self.assertNotIn("Ilse", json.dumps(sheet))
        self.assertIn("Bram", json.dumps(sheet))

    def test_nothing_the_filter_hides_can_be_told(self):
        self.add_living("Ilse Quillfeather", born="3 March 1961, Leeds")
        self.add_living("Elizabeth Anne Quillfeather")
        for text in AWKWARD:
            with self.subTest(text=text):
                self.refused("1.1", "living", story=self.first(says(f"{text}.", "C3")))

    def test_nobody_living_can_be_what_a_story_is_about(self):
        self.add_son()
        with self.assertRaises(Refused):
            stories.start(self.board, "P7", "writer-1")
        self.refused("P7", story=self.story(lambda s: s["people"].append("P7")))

    def test_a_living_son_is_not_named_in_a_story_about_his_dead_father(self):
        self.add_son()
        for text in ("Bram had a son called Corin.", "Bram had a son, C. Quillfeather."):
            answer = self.refused("1.1", "living", story=self.first(says(text, "C3")))
            self.assertNotIn("Corin Quillfeather", answer)

    def test_a_claim_about_somebody_living_carries_no_sentence(self):
        self.change(lambda rows: rows["P1"].update(life="living", born="1990"))
        self.refused("1.1", "C1", story=self.first(says("Bram had a child.", "C1")))

    def test_a_first_name_the_living_share_with_the_dead_is_pointed_at(self):
        self.add_son("Bram Marrowby")
        told = self.write()
        with self.assertRaisesRegex(stories.LookAgain, "relatives"):
            stories.submit(self.board, told, "writer-1")

    def test_the_writer_is_not_shown_the_living(self):
        self.add_son()
        self.change(lambda rows: rows["P1"].update(life="living", born="1990"))
        found = stories.start(self.board, "P2", "writer-1")
        known = (self.case.folder / found["known"]).read_text(encoding="utf-8")
        self.assertNotIn("Ada", known)
        self.assertIn("C3", known)


class Review(Setup):
    def test_a_passed_story_is_shown_and_kept_in_its_file(self):
        self.passed()
        self.assertEqual(self.shown(), ["T1"])
        self.assertEqual(json.loads(self.kept().read_text())["stories"][0]["title"], "Two men called Tobias")

    def test_nothing_is_shown_before_it_is_passed(self):
        self.hand_in()
        self.assertEqual(self.shown(), [])
        stories.review(self.board, "T1", "reviewer-2")
        self.assertEqual(self.shown(), [])
        self.assertFalse(self.kept().exists())

    def test_who_wrote_it_cannot_pass_it_under_any_spelling_or_in_a_later_round(self):
        self.hand_in(agent="writer-1")
        with self.assertRaisesRegex(Refused, "separate reviewer"):
            stories.review(self.board, "T1", "Writer-1")
        stories.review(self.board, "T1", "reviewer-2")
        stories.review(self.board, "T1", "reviewer-2", "return", note="It says too much", sentences=["1.1"])
        self.hand_in(key="T1", agent="writer-2")
        for agent in ("writer-1", "writer-2", "coordinator"):
            with self.assertRaisesRegex(Refused, "separate reviewer"):
                stories.review(self.board, "T1", agent)

    def test_it_is_opened_before_it_is_decided(self):
        self.hand_in()
        with self.assertRaisesRegex(Refused, "Open it first"):
            stories.review(self.board, "T1", "reviewer-2", "pass", "S1 S3 S4 S5", "Fine")

    def test_a_pass_names_a_record_opened_for_every_sentence(self):
        self.hand_in()
        stories.review(self.board, "T1", "reviewer-2")
        for opened, missing in (("", "1.1"), ("S3", "1.1"), ("S3 not S5", "1.1"), ("S5", "2.1")):
            with self.assertRaisesRegex(Refused, missing):
                stories.review(self.board, "T1", "reviewer-2", "pass", opened, "Fine")
        self.assertEqual(self.shown(), [])

    def test_a_return_names_the_sentence_and_the_next_writer_is_told(self):
        self.hand_in()
        stories.review(self.board, "T1", "reviewer-2")
        for sentences in ([], ["7.1"]):
            with self.assertRaisesRegex(Refused, "1.1"):
                stories.review(self.board, "T1", "reviewer-2", "return", note="Too much", sentences=sentences)
        stories.review(self.board, "T1", "reviewer-2", "return", note="He was not old", sentences=["1.1"])
        self.assertEqual(self.state(), "to write")
        found = stories.start(self.board, "P2", "writer-2")
        self.assertRegex(found["sent_back"], r"1\.1.*He was not old")
        self.assertIn("Two men called Tobias", (self.case.folder / found["file"]).read_text(encoding="utf-8"))

    def test_the_reviewer_sees_every_sentence_with_its_ground_and_how_sure_it_is(self):
        self.hand_in(self.first(says("Ada was probably the daughter of Odile.", "C2", S5=CARTER)))
        sheet = stories.review(self.board, "T1", "reviewer-2")
        row = next(row for row in sheet["sentences"] if row["n"] == "1.1")
        self.assertEqual([(c["id"], c["rating"]) for c in row["claims"]], [("C2", "probable")])
        self.assertEqual([r["source"] for r in row["readings"]], ["S5"])
        self.assertEqual({row["id"] for row in sheet["sources"]}, {"S1", "S3", "S4", "S5"})

    def test_a_reading_from_what_was_ruled_out_is_pointed_at(self):
        self.hand_in()
        sheet = stories.review(self.board, "T1", "reviewer-2")
        self.assertTrue(any("1.1" in line and "C4" in line for line in sheet["look_at"]), sheet["look_at"])

    def test_a_number_that_was_only_counted_is_told_to_the_reviewer(self):
        told = self.write(self.first(says("Tobias was aged 29 when Bram was baptised.", "C3")))
        stories.submit(self.board, told, "writer-1")  # counting is allowed, so the writer is not asked again
        sheet = stories.review(self.board, told, "reviewer-2")
        self.assertRegex(" ".join(sheet["look_at"]), "1.1: '29': no record gives this number. .* 1862 and 1891")

    def test_words_that_the_saved_file_does_not_hold_are_pointed_at(self):
        folder = self.case.folder.parent / "misread"

        def edit(rows):
            page = folder / "documents" / "burial-1860.txt"
            page.write_text(page.read_text().replace("aged 40", "aged 44"))
            rows["S5"].update(sha256=digest(page.read_bytes()))  # it was saved like that, and read wrongly

        self.case = settled(folder, edit)
        self.board = Board(self.case, clock=lambda: self.now, data=DATA)
        self.hand_in()
        sheet = stories.review(self.board, "T1", "reviewer-2")
        self.assertTrue(any("1.1" in line and "saved file" in line for line in sheet["look_at"]), sheet["look_at"])

    def test_what_changed_after_it_was_opened_is_not_passed(self):
        self.hand_in()
        stories.review(self.board, "T1", "reviewer-2")
        self.change(lambda rows: rows["P2"].update(born="1863, Nether Sallow, England"))
        with self.assertRaisesRegex(Refused, "changed"):
            stories.review(self.board, "T1", "reviewer-2", "pass", "S1 S3 S4 S5", "Fine")

    def test_the_steps_are_in_the_history_and_answer_no_question(self):
        self.passed()
        found = [(row["action"], row["agent"]) for row in self.board.activity() if row["question"] == "T1"]
        self.assertEqual([agent for _, agent in found], ["writer-1", "writer-1", "reviewer-2"])
        self.assertFalse({"pass", "accept", "take", "submit", "return"} & {action for action, _ in found})


class WhileItIsOpen(Setup):
    def test_somebody_living_added_since_it_was_opened_stops_a_pass(self):
        self.hand_in(self.first(says("One was a carter, a friend of Enoch.", S5=CARTER)))
        stories.review(self.board, "T1", "reviewer-2")
        self.add_living("Enoch Marrowby")
        with self.assertRaisesRegex(Refused, "living"):
            stories.review(self.board, "T1", "reviewer-2", "pass", "S1 S3 S4 S5", "In the pages")
        self.assertEqual(self.shown(), [])


class Approval(Setup):
    def lapses(self, edit):
        self.passed()
        self.assertEqual(self.shown(), ["T1"])
        self.change(edit)
        self.assertEqual(self.shown(), [])
        self.assertEqual(stories.told(self.case, self.board)["stories_out"], 1)

    def test_a_changed_claim_takes_it_off(self):
        for edit in (
            lambda rows: rows["C3"].update(rating="probable"),
            lambda rows: rows["C3"].update(summary="Tobias of the mill was the father of Bram"),
            lambda rows: rows["C3"].update(other="P5"),
            lambda rows: rows["C4"].update(rating="uncertain"),  # under "What the records do not say"
        ):
            self.setUp()
            self.lapses(edit)

    def test_the_list_names_what_changed_under_a_story_that_is_off_the_page(self):
        def edit(name, old, new):
            path = self.case.folder / name
            path.write_text(path.read_text().replace(old, new))

        for change, named in (
            (lambda: self.change(lambda rows: rows["C3"].update(summary="Tobias was his father")), "C3"),
            (lambda: self.change(lambda rows: rows["P5"].update(born="about 1822, England")), "P5"),
            (lambda: edit("documents/burial-1860.txt", "carter", "Carter"), "S5"),
            (lambda: edit("stories.json", "buried", "laid to rest"), "stories.json"),
        ):
            self.setUp()
            self.passed()
            change()
            with self.subTest(named=named):
                (row,) = stories.listing(self.board)["stories"]
                self.assertEqual(row["state"], "to review again")
                self.assertRegex(row["why"], rf"^{named} changed")

    def test_a_changed_reading_takes_it_off(self):
        self.lapses(lambda rows: rows["C3"]["evidence"][1].update(says="To my son Abram, shoemaker in Nether Sallow"))

    def test_more_words_read_around_the_ones_it_quotes_take_it_off(self):
        self.lapses(lambda rows: rows["C4"]["evidence"][1].update(says=f"{CARTER}, unmarried"))

    def test_a_changed_person_takes_it_off(self):
        for edit in (
            lambda rows: rows["P4"].update(name="Tobias Quilter of the mill"),
            lambda rows: rows["P2"].update(born="9 February 1862, Nether Sallow, England"),
            lambda rows: rows["P5"].update(died="1861"),
        ):
            self.setUp()
            self.lapses(edit)

    def test_another_spelling_of_a_name_leaves_it_standing(self):
        self.passed()
        self.change(lambda rows: rows["P2"].update(aliases=["Abram Quilfether"]))
        self.assertEqual(self.shown(), ["T1"])

    def test_a_changed_source_takes_it_off(self):
        self.lapses(lambda rows: rows["S5"].update(citation="Over Sallow parish register, burials 1860, entry 2"))

    def test_a_saved_page_that_is_replaced_or_gone_takes_it_off(self):
        self.passed()
        page = self.case.folder / "documents" / "burial-1860.txt"
        words = page.read_bytes()
        page.write_bytes(words.replace(b"40", b"60"))
        self.assertEqual((self.shown(), self.state()), ([], "to review again"))
        page.unlink()
        self.assertEqual(self.shown(), [])
        page.write_bytes(words)
        self.assertEqual(len(self.shown()), 1)

    def test_a_claim_that_its_words_were_read_for_takes_it_off_though_the_story_does_not_name_it(self):
        self.passed(self.story(lambda s: s.update(unknown=[says("Bram's own words are not here.", "C3")])))
        self.change(lambda rows: rows["C4"].update(rating="uncertain"))
        self.assertEqual(self.shown(), [])

    def test_somebody_nobody_named_who_turns_out_to_be_living_takes_it_off(self):
        self.passed(self.first(says("His daughter was baptised in 1889.", "C1")))
        self.change(lambda rows: rows["P1"].update(life="living"))
        self.assertEqual(self.shown(), [])

    def test_somebody_living_for_whom_alone_its_words_were_read_takes_it_off(self):
        self.passed(self.first(says("Bram was a shoemaker.", S1="Bram Quillfeather, shoemaker")))
        self.change(lambda rows: rows["P1"].update(life="living"))
        self.assertEqual(self.shown(), [])

    def test_another_father_put_forward_takes_it_off(self):
        self.passed()
        read = ("--source", "S3", "--where", "entry 5", "--says", "Bram, son of Tobias", "--access", "original")
        rival = ("add", "parent", "P2", "Silas Quillfeather", "--role", "father", *read)
        self.assertEqual(run("--case", self.case.folder, *rival)[0], 0)
        self.assertEqual(self.shown(), [])

    def test_somebody_who_turns_out_to_be_living_takes_it_off(self):
        self.lapses(lambda rows: rows["P2"].update(life="living", born="1990"))

    def test_a_name_that_somebody_living_now_bears_takes_it_off(self):
        self.passed(self.first(says("One was a carter from Corin Street.", S5=CARTER)))
        self.assertEqual(self.shown(), ["T1"])
        self.add_living("Corin Quillfeather")
        self.assertEqual(self.shown(), [])

    def test_a_claim_ruled_out_since_sends_it_to_a_writer_with_the_reason(self):
        self.passed()
        self.board.reopen("P2-father", "Another record turned up")
        self.assertEqual(self.shown(), [])
        judge(self.board, "P2-father", {"C3": "rejected", "C4": "rejected"})
        self.assertEqual(self.state(), "to write again")
        self.assertIn("C3 was ruled out", stories.start(self.board, "T1", "writer-2")["sent_back"])

    def test_another_look_is_enough_where_every_sentence_still_holds(self):
        self.passed()
        self.change(lambda rows: rows["P2"].update(born="9 February 1862, Nether Sallow, England"))
        self.assertEqual(self.state(), "to review again")
        self.decide("T1", "reviewer-3")
        self.assertEqual(self.shown(), ["T1"])

    def test_a_claim_nothing_in_it_rests_on_can_change(self):
        self.passed()
        self.change(lambda rows: rows["C2"].update(rating="uncertain"))
        self.assertEqual(self.shown(), ["T1"])


HOUSE = "Tobias Quillfeather, head, 40, miller; Bram, son, 9"
AT_THE_MILL = {
    "title": "Bram's father at the mill",
    "people": ["P4"],
    "place": "Nether Sallow",
    "opening": says("In 1871 Bram was 9, and his father Tobias was a miller of 40.", "C6", S6=HOUSE),
    "paragraphs": [
        [says("Tobias was the head of the house.", "C6", S6=HOUSE)],
        [says("Bram is named as his son.", "C6", S6=HOUSE)],
    ],
    "unknown": [says("It does not say who else was in the house.", "C6")],
}


class Family(Setup):
    """Two men of one name, tried on a story: no sentence of it names the link that makes its people family."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        case = Case(cls.made)
        tree = case.tree()
        read = dict(source="S6", where="p. 9", says=HOUSE, stance="supports", access="original")
        fact = dict(id="C6", kind="fact", person="P4", event="residence", date="1871", place="Nether Sallow")
        fact.update(summary="Tobias lived at the mill in 1871", rating="uncertain", review=None, reason="")
        tree["sources"].append({"id": "S6", "citation": "Census of Nether Sallow, 1871, p. 9"})
        tree["claims"].append(dict(fact, evidence=[read]))
        case.write_tree(tree)
        judge(Board(case, clock=lambda: NOW, data=DATA), "C6", {"C6": "confirmed"}, opened="S6")

    def at_the_mill(self, **more):
        told = self.hand_in(dict(AT_THE_MILL, **more), more.get("people", ["P4"])[0])
        self.decide(told, opened="S6")
        self.assertEqual(self.shown(), [told])
        return told

    def link(self, key, person, other, rating="uncertain", kind="parent"):
        """One more link in the tree, or another rating for one that is there."""
        tree = self.case.tree()
        tree["claims"] = [row for row in tree["claims"] if row["id"] != key]
        role = {"role": "father"} if kind == "parent" else {}
        read = dict(source="S6", where="p. 9", says="A line", stance="supports", access="original")
        row = dict(id=key, kind=kind, person=person, other=other, rating=rating, summary="A link", **role)
        tree["claims"].append(dict(row, evidence=[read], review=None, reason="Read"))
        self.case.write_tree(tree)

    def rated(self, key, rating):
        self.change(lambda rows: rows[key].update(rating=rating, reason="Read"))

    def why(self):
        return stories.listing(self.board)["stories"][0]["why"]

    def test_a_story_goes_with_the_link_that_makes_its_people_family(self):
        self.at_the_mill()
        self.board.reopen("P2-father", "The census is of another Tobias and another Bram")
        self.assertEqual((self.shown(), self.state()), ([], "to review again"))
        self.assertEqual(self.why(), "C3 changed since it was approved")
        judge(self.board, "P2-father", {"C3": "rejected", "C4": "rejected"})
        self.assertEqual((self.shown(), self.why()), ([], "C3 changed since it was approved"))

    def test_it_goes_with_any_link_on_the_way_to_the_starting_person(self):
        self.at_the_mill()
        self.rated("C1", "probable")
        self.assertEqual((self.shown(), self.why()), ([], "C1 changed since it was approved"))
        self.rated("C1", "confirmed")
        self.assertEqual(self.shown(), ["T1"])
        self.change(lambda rows: rows["P2"].update(name="Bram Quill"))
        self.assertEqual(self.shown(), ["T1"])  # who else is on the way does not matter, only the links
        self.case.write_tree(dict(self.case.tree(), claims=self.case.tree()["claims"][1:]))
        self.assertEqual((self.shown(), self.why()), ([], "C1 changed since it was approved"))

    def test_a_link_of_somebody_who_is_only_in_its_records_counts_too(self):
        self.at_the_mill(people=["P2"], opening=says("Bram was 9, and his father Tobias a miller.", S6=HOUSE))
        self.rated("C3", "uncertain")
        self.assertEqual(self.shown(), [])

    def test_a_link_that_becomes_surer_leaves_it_where_it_is(self):
        """It says no less than is known, and otherwise research would empty the page as it goes well."""
        self.rated("C3", "uncertain")
        self.at_the_mill()
        for rating in ("probable", "confirmed"):
            self.rated("C3", rating)
            self.assertEqual(self.shown(), ["T1"])
        self.rated("C3", "rejected")
        self.assertEqual(self.shown(), [])

    def test_a_link_that_is_not_on_the_way_changes_nothing(self):
        self.link("C20", "P4", "P6")
        self.at_the_mill()
        for key in ("C2", "C4", "C5", "C20"):
            self.rated(key, "rejected" if key != "C4" else "uncertain")
            self.assertEqual(self.shown(), ["T1"], key)

    def test_of_two_lines_to_one_person_the_surer_one_counts(self):
        """Cousins married, so Tobias is behind Ada's mother too, and nobody is sure of that."""
        self.link("C20", "P3", "P4")
        self.at_the_mill()
        self.rated("C20", "rejected")
        self.assertEqual(self.shown(), ["T1"])
        self.rated("C20", "confirmed")
        self.rated("C3", "rejected")
        self.assertEqual((self.shown(), self.why()), ([], "C3 changed since it was approved"))

    def test_a_surer_way_through_a_marriage_does_not_hide_the_line_of_descent(self):
        """The husband of Bram's mother is family. That he is Bram's father is another thing."""
        self.rated("C5", "confirmed")
        self.rated("C3", "probable")
        self.link("C20", "P4", "P6", "confirmed", kind="marriage")
        self.at_the_mill()
        self.rated("C3", "rejected")
        self.assertEqual((self.shown(), self.why()), ([], "C3 changed since it was approved"))

    def test_other_family_stays_when_a_way_to_them_is_found(self):
        self.passed(dict(TOBIAS, people=["P5"]), "P5")
        self.link("C20", "P4", "P5", "confirmed")
        self.assertEqual(self.shown(), ["T1"])
        self.assertEqual(steps.next_steps(self.case, self.board, 1, "P5")["steps"][0]["do"], "story")  # if asked for

    def test_the_reviewer_who_looks_again_is_told_which_link_fell(self):
        self.at_the_mill()
        self.board.reopen("P2-father", "The census is of another Tobias and another Bram")
        judge(self.board, "P2-father", {"C3": "rejected", "C4": "rejected"})
        for _ in range(2):  # also when it is opened a second time
            sheet = stories.review(self.board, "T1", "reviewer-3")
            self.assertRegex(sheet["look_at"][0], "^whole: C3 .*ruled out")
        stories.review(self.board, "T1", "reviewer-3", "pass", "S6", "It says nothing of a father")
        self.assertEqual(self.shown(), ["T1"])  # it no longer rests on that link

    def test_a_link_that_falls_while_it_is_read_stops_the_pass(self):
        told = self.hand_in(AT_THE_MILL, "P4")
        stories.review(self.board, told, "reviewer-2")
        self.rated("C3", "uncertain")
        with self.assertRaisesRegex(Refused, "changed"):
            stories.review(self.board, told, "reviewer-2", "pass", "S6", "Fine")

    def test_a_word_of_kinship_needs_the_link_under_it(self):
        """The record names only Tobias. That he is ours is the link's to say, and it says so in no sentence."""
        census = {"S6": "Tobias Quillfeather, head, 40, miller"}
        ours = says("In 1871 our great-grandfather Tobias was a miller of 40.", "C6", **census)
        plain = [[says("He was the head of the house.", "C6", **census)]] * 2
        tale = dict(AT_THE_MILL, title="Tobias at the mill", opening=ours, paragraphs=plain)
        told = self.write(tale, "P4")
        with self.assertRaisesRegex(stories.LookAgain, "opening: great-grandfather: no link under it"):
            stories.submit(self.board, told, "writer-1")
        stories.submit(self.board, told, "writer-1")
        sheet = stories.review(self.board, told, "reviewer-2")
        self.assertTrue(any("great-grandfather" in line for line in sheet["look_at"]), sheet["look_at"])
        stories.review(self.board, told, "reviewer-2", "return", note="Name the link", sentences=["opening"])
        told = self.write(dict(tale, opening=dict(ours, claims=["C6", "C3"])), "T1")
        self.assertEqual(stories.submit(self.board, told, "writer-1")["status"], "written")

    def test_an_approval_that_does_not_say_who_is_family_by_which_link_is_looked_at_again(self):
        self.at_the_mill()
        with self.board.tx() as db:
            row = json.loads(db.execute("SELECT data FROM story WHERE id = 'T1'").fetchone()[0])
            del row["approval"]["under"]["links"]
            db.execute("UPDATE story SET data = ? WHERE id = 'T1'", (json.dumps(row),))
        self.assertEqual(self.shown(), [])
        self.assertIn("since it was approved", self.why())
        stories.review(self.board, "T1", "reviewer-3")
        stories.review(self.board, "T1", "reviewer-3", "pass", "S6", "As the census has it")
        self.assertEqual(self.shown(), ["T1"])


class Page(Setup):
    PARTS = "id title opening people branch first last place paragraphs unknown rating review".split()

    def both(self):
        """The data of the private page and of the copy for relatives."""
        return site.data(self.case, self.board), site.share_data(self.case, self.board)

    def left_out(self, words="Two men"):
        mine, copy_ = self.both()
        self.assertEqual([len(data["stories"]) for data in (mine, copy_)], [1, 0])
        self.assertEqual((mine["stories_out"], mine["stories_why"]), (0, ""))
        self.assertEqual(copy_["stories_out"], 1)
        self.assertIn("1 story", copy_["stories_why"])
        self.assertNotIn(words, json.dumps(copy_))

    def test_an_old_case_has_none_and_says_nothing_about_it(self):
        for data in self.both():
            self.assertEqual((data["stories"], data["stories_out"], data["stories_why"]), ([], 0, ""))
        self.assertFalse(self.kept().exists())

    def test_the_page_has_every_part_and_the_years_and_the_rating_are_read_from_the_story(self):
        self.passed()
        story = site.data(self.case, self.board)["stories"][0]
        self.assertEqual(sorted(story), sorted(self.PARTS))
        self.assertEqual((story["first"], story["last"], story["rating"]), (1860, 1891, "confirmed"))
        self.assertEqual(story["review"]["reviewer"], "reviewer-2")
        self.assertEqual(story["opening"], TOBIAS["opening"])

    def test_the_rating_is_that_of_the_weakest_ground(self):
        self.passed(self.first(says("Ada was probably the daughter of Odile.", "C2")))
        self.assertEqual(site.data(self.case, self.board)["stories"][0]["rating"], "probable")

    def test_the_copy_has_the_story_and_no_agent(self):
        self.passed()
        _, copy_ = self.both()
        self.assertEqual([story["id"] for story in copy_["stories"]], ["T1"])
        self.assertNotIn("reviewer-2", json.dumps(copy_))
        self.assertNotIn("writer-1", json.dumps(copy_))

    def test_everything_a_shared_story_points_to_is_in_the_copy(self):
        self.passed()
        _, copy_ = self.both()
        story = copy_["stories"][0]
        rows = [story["opening"], *(row for part in story["paragraphs"] for row in part), *story["unknown"]]
        self.assertLessEqual({key for row in rows for key in row["claims"]}, {c["id"] for c in copy_["claims"]})
        sources = {r["source"] for row in rows for r in row["readings"]}
        self.assertLessEqual(sources, {s["id"] for s in copy_["sources"]})

    def test_one_with_a_first_name_that_somebody_living_bears_is_left_out_whole(self):
        self.add_living("Bram Marrowby")
        self.passed()
        self.left_out()

    def test_one_whose_own_words_alone_have_a_living_first_name_is_left_out_whole(self):
        self.add_living("Odile Smith")
        self.passed(self.story(lambda s: s.update(title="Two men before Odile")))
        self.left_out("Two men before Odile")

    def test_one_on_a_claim_that_the_copy_cuts_is_left_out_whole(self):
        def named(rows):
            rows["C3"]["summary"] += ", as Ilse Quillfeather found"

        self.case = settled(self.case.folder.parent / "other", named)
        self.board = Board(self.case, clock=lambda: self.now, data=DATA)
        self.passed()
        self.add_living("Ilse Quillfeather")
        self.left_out()

    def test_one_that_rests_on_words_held_back_is_left_out_whole(self):
        def recent(rows):
            rows["S5"]["citation"] = "Nether Sallow parish register, burials 1960, entry 2"

        self.case = settled(self.case.folder.parent / "other", recent)
        self.board = Board(self.case, clock=lambda: self.now, data=DATA)

        def no_carter(story):
            story["opening"] = says("Bram was a shoemaker.", "C3")
            story["paragraphs"][0] = [says("A carter was buried in 1960.", S5=CARTER)]

        self.passed(self.story(no_carter))
        self.left_out("A carter was buried")

    def test_nothing_the_filter_hides_reaches_the_copy_in_a_story(self):
        self.passed()
        self.add_living("Ilse Quillfeather", born="3 March 1961, Leeds")
        for text in AWKWARD:
            self.by_hand(lambda rows, text=text: rows[0]["paragraphs"][0][0].update(text=f"{text}."))
            for data in self.both():
                for needle in NEEDLES:
                    self.assertNotIn(needle, json.dumps(data["stories"], ensure_ascii=False))


class ByHand(Setup):
    def test_an_edited_text_is_off_until_somebody_has_looked(self):
        self.passed()
        self.by_hand(lambda rows: rows[0]["paragraphs"][0][0].update(text="One was a carter, buried in 1860."))
        self.assertEqual((self.shown(), self.state()), ([], "to review again"))
        self.decide("T1", "reviewer-3")
        shown = stories.told(self.case, self.board)["stories"][0]
        self.assertEqual(shown["paragraphs"][0][0]["text"], "One was a carter, buried in 1860.")

    def test_an_edit_that_says_too_much_goes_to_a_writer(self):
        self.passed()
        self.by_hand(lambda rows: rows[0]["paragraphs"][0][0].update(text="One was a carter, buried in 1861."))
        self.assertEqual((self.shown(), self.state()), ([], "to write again"))

    def test_a_story_put_in_by_hand_is_not_shown(self):
        self.passed()
        self.by_hand(lambda rows: rows.append(dict(rows[0], id="T2", title="Tobias again")))
        self.assertEqual(self.shown(), ["T1"])
        self.assertEqual(self.state("T2"), "to review again")

    def test_a_story_taken_out_by_hand_stays_out(self):
        self.passed()
        self.by_hand(lambda rows: rows.clear())
        self.assertEqual((self.shown(), self.state()), ([], "taken out"))

    def test_every_kind_of_damage_shows_nothing_and_is_named(self):
        self.passed()
        whole = self.kept().read_text(encoding="utf-8")
        for damage in (
            "",
            "{",
            "[]",
            '{"stories": 3}',
            '{"stories": [3]}',
            '{"stories": [{}]}',
            '{"stories": [{"id": 1}]}',
        ):
            with self.subTest(damage=damage):
                self.kept().write_text(damage)
                self.assertEqual(self.shown(), [])
                self.assertIn("stories.json", stories.told(self.case, self.board)["stories_why"])
                self.assertTrue(any("stories.json" in line for line in stories.trouble(self.case)))
        twice = json.loads(whole)
        twice["stories"] *= 2
        self.kept().write_text(json.dumps(twice))
        self.assertEqual(self.shown(), [])
        self.kept().write_text(whole)
        self.assertEqual((self.shown(), stories.trouble(self.case)), (["T1"], []))

    def test_every_kind_of_nonsense_inside_a_story_shows_nothing(self):
        self.passed()
        whole = self.kept().read_text(encoding="utf-8")
        for part in ("title", "people", "place", "opening", "paragraphs", "unknown"):
            for value in (None, 7, "words", [], [7], {}, [[]], [[7]]):
                with self.subTest(part=part, value=value):
                    self.kept().write_text(whole)
                    self.by_hand(lambda rows, part=part, value=value: rows[0].update({part: value}))
                    self.assertEqual(self.shown(), [])
                    self.assertIn("again", self.state())

    def test_without_the_file_the_board_still_has_what_was_approved(self):
        self.passed()
        self.kept().unlink()
        self.assertEqual(self.shown(), ["T1"])

    def test_a_link_is_not_followed(self):
        self.passed()
        away = self.case.folder.parent / "elsewhere.json"
        self.kept().rename(away)
        self.kept().symlink_to(away)
        self.assertEqual(self.shown(), [])


class Ids(Setup):
    def test_an_id_that_is_no_story_of_this_case_is_named_and_stops_nothing(self):
        self.passed()
        for key in ("T" + "9" * 5000, "T\u0663", "T0", "P2", ""):
            self.kept().write_text(json.dumps({"stories": [{"id": key}]}), encoding="utf-8")
            with self.subTest(key=key[:9]):
                self.assertIn("ID of its own", stories.trouble(self.case)[0])
                self.assertEqual(self.shown(), [])


class Together(Setup):
    def test_one_person_has_one_writer_at_a_time(self):
        stories.start(self.board, "P2", "writer-1")
        with self.assertRaisesRegex(Refused, "writer-1"):
            stories.start(self.board, "P2", "writer-2")
        self.assertEqual(stories.start(self.board, "P4", "writer-2")["story"], "T2")

    def test_who_ran_out_of_time_can_hand_in_until_another_has_it(self):
        told = self.write()
        self.now += 3 * 3600
        self.assertEqual(self.state(), "to write")
        self.assertEqual(stories.submit(self.board, told, "writer-1")["status"], "written")
        self.setUp()
        told = self.write()
        self.now += 3 * 3600
        self.assertEqual(stories.start(self.board, "P2", "writer-2")["story"], told)
        with self.assertRaisesRegex(Refused, "writer-1 is not writing"):
            stories.submit(self.board, told, "writer-1")

    def test_one_reviewer_at_a_time_until_their_time_is_over(self):
        self.hand_in()
        stories.review(self.board, "T1", "reviewer-2")
        with self.assertRaisesRegex(Refused, "reviewer-2"):
            stories.review(self.board, "T1", "reviewer-3")
        self.now += 3600
        self.decide("T1", "reviewer-3")
        self.assertEqual(self.shown(), ["T1"])

    def test_two_passed_at_once_are_both_kept(self):
        from concurrent.futures import ThreadPoolExecutor

        self.hand_in()
        self.hand_in(self.story(lambda s: s.update(title="The carter")), "P5", "writer-2")
        for told, agent in (("T1", "reviewer-2"), ("T2", "reviewer-3")):
            stories.review(self.board, told, agent)

        def decide(pair):
            board = Board(self.case, clock=lambda: self.now, data=DATA)
            stories.review(board, pair[0], pair[1], "pass", "S1 S3 S4 S5", "In the pages")

        with ThreadPoolExecutor(2) as pool:
            list(pool.map(decide, (("T1", "reviewer-2"), ("T2", "reviewer-3"))))
        self.assertEqual(sorted(self.shown()), ["T1", "T2"])

    def test_a_command_killed_after_the_file_was_written_shows_nothing_new(self):
        self.hand_in()
        stories.review(self.board, "T1", "reviewer-2")
        write = stories.write

        def killed(path, text):
            write(path, text)
            raise KeyboardInterrupt

        stories.write = killed
        self.addCleanup(setattr, stories, "write", write)
        with self.assertRaises(KeyboardInterrupt):
            stories.review(self.board, "T1", "reviewer-2", "pass", "S1 S3 S4 S5", "Fine")
        stories.write = write
        self.assertTrue(self.kept().exists())
        self.assertEqual((self.shown(), self.state()), ([], "in review"))
        self.decide("T1", "reviewer-2")
        self.assertEqual(self.shown(), ["T1"])

    def test_an_approved_story_stays_while_it_is_written_again(self):
        self.passed()
        self.hand_in(self.story(lambda s: s.update(title="The carter and the miller")), "T1", "writer-2")
        self.assertEqual(stories.told(self.case, self.board)["stories"][0]["title"], "Two men called Tobias")
        self.decide("T1", "reviewer-3")
        self.assertEqual(stories.told(self.case, self.board)["stories"][0]["title"], "The carter and the miller")


class Skipping(Setup):
    def test_a_story_taken_away_is_not_shown(self):
        self.passed()
        stories.skip(self.board, "T1", note="Not this one")
        self.assertEqual((self.shown(), self.state()), ([], "skipped"))
        self.assertEqual(stories.told(self.case, self.board)["stories_out"], 0)

    def test_a_writer_who_finds_nothing_to_tell_says_so(self):
        told = self.write()
        with self.assertRaises(Refused):
            stories.skip(self.board, told, note="", agent="writer-1")
        stories.skip(self.board, told, note="Three dates and nothing else", agent="writer-1")
        self.assertEqual(self.state(), "skipped")


class Order(Setup):
    def next(self, parallel=1, story=""):
        return steps.next_steps(self.case, self.board, parallel, story)

    def does(self, parallel=1):
        return [step["do"] for step in self.next(parallel)["steps"]]

    def accept(self, count=100):
        """Research, review and accept this many questions, or all there are."""
        for _ in range(count):
            ready = [card for card in self.board.cards() if card["status"] == "ready"]
            if not ready:
                return
            judge(self.board, ready[0]["id"], dict.fromkeys(ready[0]["claims"], "uncertain"))

    def follow(self, step, story=TOBIAS):
        """What the agent does whom this step names, by the commands in its brief."""
        key = step.get("story") or step["person"]
        self.assertIn(step["agent"], steps.brief(self.case, self.board, key, step["agent"]))
        if step["do"] == "story":
            self.hand_in(dict(story, people=[step["person"], *story["people"]]), key, step["agent"])
        else:
            self.decide(key, step["agent"])

    def test_a_story_waits_for_five_accepted_questions(self):
        self.assertEqual(self.does(), ["research"])  # three so far
        self.accept(1)
        self.assertEqual(self.does(), ["research"])
        self.accept(1)
        self.assertEqual(self.does(), ["story"])
        self.assertEqual(self.next()["steps"][0]["person"], "P2")

    def test_then_the_story_is_reviewed_and_research_goes_on(self):
        self.accept(2)
        self.follow(self.next()["steps"][0])
        found = self.next()["steps"][0]
        self.assertEqual((found["do"], found["story"]), ("story-review", "T1"))
        self.follow(found)
        self.assertEqual((self.shown(), self.does()), (["T1"], ["research"]))

    def test_a_review_of_research_comes_before_a_story(self):
        self.accept(2)
        ready = next(card for card in self.board.cards() if card["status"] == "ready")
        judge(self.board, ready["id"], dict.fromkeys(ready["claims"], "uncertain"), accept=False)
        self.assertEqual(self.does(), ["review"])

    def test_the_rest_come_when_no_research_is_left(self):
        self.accept()
        for _ in range(20):
            found = self.next()["steps"]
            if found[0]["do"] not in ("story", "story-review"):
                break
            self.follow(found[0])
        self.assertEqual(found[0]["do"], "done")
        self.assertEqual(self.shown(), ["T1"])  # nobody else has three dated things

    def with_records(self, edit):
        """All research done on the family with other records."""
        self.case = settled(self.case.folder.parent / "other", edit)
        self.board = Board(self.case, clock=lambda: self.now, data=DATA)
        self.accept()

    def test_only_somebody_with_three_dated_things_from_two_records(self):
        self.with_records(lambda rows: rows["S4"].update(citation="Will of Tobias Quillfeather of the mill"))
        self.assertEqual(self.does(), ["done"])

    def test_three_dates_in_one_record_are_not_enough(self):
        def one_record(rows):
            rows["S1"]["citation"] = "Notes on the families of Nether Sallow: 1862, 1889, 1891"
            rows["S3"]["copy_of"] = rows["S4"]["copy_of"] = "S1"

        self.with_records(one_record)
        self.assertEqual(self.does(), ["done"])

    def test_what_is_dated_only_by_somebody_living_does_not_count(self):
        self.assertEqual([step["person"] for step in stories.due(self.board)], ["P2"])
        self.change(lambda rows: rows["P1"].update(life="living"))
        self.assertEqual(stories.due(self.board), [])

    def test_where_the_owner_wants_none_a_lapsed_one_is_not_offered_either(self):
        self.passed()
        self.change(lambda rows: rows["P2"].update(born="9 February 1862, Nether Sallow, England"))
        self.assertEqual([step["do"] for step in stories.due(self.board)], ["story-review"])
        stories.skip(self.board)
        self.assertEqual(stories.due(self.board), [])

    def test_room_for_more_agents_brings_no_more_stories_while_research_is_left(self):
        self.assertNotIn("story", self.does(6))

    def test_a_story_runs_beside_research_and_its_writer_counts(self):
        self.accept(2)
        found = self.next(parallel=2)["steps"]
        self.assertEqual([step["do"] for step in found], ["story", "research"])
        told = stories.start(self.board, "P2", found[0]["agent"])["story"]
        again = self.next(parallel=2)
        self.assertEqual([step["do"] for step in again["steps"]], ["research"])
        self.assertEqual([row["agent"] for row in again["still_out"]], [found[0]["agent"]])
        back = again["still_out"][0]["hand_back"].split()[1:]
        self.assertEqual(back, ["story", "stop", told, "--agent", found[0]["agent"]])

    def test_with_everybody_at_work_it_waits_for_the_writer(self):
        self.accept()
        step = self.next()["steps"][0]
        stories.start(self.board, step["person"], step["agent"])
        self.assertEqual(self.does(), ["wait"])
        self.now += 2 * 3600
        self.assertEqual(self.does(), ["story"])

    def test_the_owner_can_say_no_stories(self):
        self.accept(2)
        stories.skip(self.board)
        self.assertEqual(self.does(), ["research"])
        stories.skip(self.board, undo=True)
        self.assertEqual(self.does(), ["story"])

    def test_the_owner_can_say_not_about_this_person(self):
        self.accept(2)
        stories.skip(self.board, "P2")
        self.assertEqual(self.does(), ["research"])

    def test_the_owner_can_ask_for_one_at_any_time(self):
        stories.skip(self.board)
        step = self.next(story="P4")["steps"][0]
        self.assertEqual((step["do"], step["person"]), ("story", "P4"))
        self.follow(step)
        self.assertEqual(self.does(), ["story-review"])
        for key in ("P99", "P4"):  # nobody, and somebody whose story is waiting for its review
            if key == "P4":
                self.assertEqual(self.next(story=key)["steps"][0]["do"], "story-review")
            else:
                with self.assertRaises(Refused):
                    self.next(story=key)

    def test_a_story_sent_back_three_times_is_left_alone(self):
        self.accept()
        for _ in range(3):
            self.follow(self.next()["steps"][0])
            step = self.next()["steps"][0]
            stories.review(self.board, "T1", step["agent"])
            stories.review(self.board, "T1", step["agent"], "return", note="No", sentences=["1.1"])
        self.assertEqual(self.does(), ["done"])
        self.assertEqual(self.next(story="P2")["steps"][0]["do"], "story")

    def test_one_that_lost_its_approval_comes_before_a_new_one(self):
        self.accept()
        self.follow(self.next()["steps"][0])
        self.follow(self.next()["steps"][0])
        self.change(lambda rows: rows["P2"].update(born="9 February 1862, Nether Sallow, England"))
        self.assertEqual(self.does(), ["story-review"])

    def test_damage_to_the_file_does_not_stop_research(self):
        self.accept(2)
        self.kept().write_text("{")
        self.assertEqual(self.does(), ["research"])

    def test_a_brief_is_for_the_one_it_names(self):
        self.accept(2)
        step = self.next()["steps"][0]
        self.assertIn("story start P2", steps.brief(self.case, self.board, "P2", step["agent"]))
        self.follow(step)
        with self.assertRaises(Refused):
            steps.brief(self.case, self.board, "T1", step["agent"])
        with self.assertRaises(Refused):
            steps.brief(self.case, self.board, "T1", "reviewer-9")  # nobody was given this name
        reviewer = self.next()["steps"][0]["agent"]
        self.assertIn("story review T1", steps.brief(self.case, self.board, "T1", reviewer))


class Commands(Setup):
    def kin(self, *args, code=0):
        got, out, err = run("--case", self.case.folder, *args)
        self.assertEqual(got, code, out + err)
        return json.loads(out) if out.startswith("{") else out + err

    def test_a_story_from_the_owners_wish_to_the_page(self):
        self.kin("page")
        step = self.kin("next", "--story", "P2")["steps"][0]
        self.assertIn("story start P2", self.kin("brief", "P2", "--agent", step["agent"]))
        found = self.kin("story", "start", "P2", "--agent", step["agent"])
        (self.case.folder / found["file"]).write_text(json.dumps(TOBIAS), encoding="utf-8")
        self.kin("story", "submit", "T1", "--agent", step["agent"])
        reviewer = self.kin("next", "--story", "P2")["steps"][0]["agent"]
        self.assertIn("story review T1", self.kin("brief", "T1", "--agent", reviewer))
        decide = ("story", "review", "T1", "--agent", reviewer)
        self.assertEqual(len(self.kin(*decide)["sentences"]), 7)
        self.kin(*decide, "--return", "--sentence", "1.1", "unknown.2", "--note", "Say it plainly")
        again = self.kin("story", "start", "T1", "--agent", "writer-7")
        self.assertIn("unknown.2", again["sent_back"])
        self.kin("story", "submit", "T1", "--agent", "writer-7")
        self.kin(*decide)
        self.kin(*decide, "--pass", "--opened", "S3", "S4", "S5", "--note", "Each is there")
        page = (self.case.folder / "site" / "data.js").read_text(encoding="utf-8")
        self.assertIn("Two men called Tobias", page)
        self.assertEqual(self.kin("story", "list")["stories"][0]["state"], "shown")
        self.assertIn("story-pass", self.kin("history", "T1"))

    def test_the_page_is_right_after_each_of_these_commands(self):
        def page():
            script = (self.case.folder / "site" / "data.js").read_text(encoding="utf-8")
            return json.loads(script[len("window.KIN = ") :].rstrip().rstrip(";"))

        self.kin("page")
        self.kin("story", "start", "P2", "--agent", "writer-1")
        (self.case.folder / "work" / "T1-1" / "story.json").write_text(json.dumps(TOBIAS), encoding="utf-8")
        review = ("story", "review", "T1", "--agent", "reviewer-2")
        for args, count in (
            (("story", "submit", "T1", "--agent", "writer-1"), 0),
            (review, 0),
            ((*review, "--pass", "--opened", "S3", "S4", "S5", "--note", "Each is there"), 1),
            (("story", "skip", "T1"), 0),
            (("story", "skip", "T1", "--undo"), 1),
            (("set", "P2", "--born", "1861, Nether Sallow, England"), 0),
        ):
            with self.subTest(args=args):
                self.kin(*args)
                self.assertEqual(len(page()["stories"]), count)
                self.assertEqual(page()["revision"], site.data(self.case, Board(self.case))["revision"])

    def test_a_wrong_sentence_is_refused_with_its_place_and_its_word(self):
        found = self.kin("story", "start", "P2", "--agent", "writer-1")
        wrong = self.first(says("One was a carter, buried in 1861.", S5=CARTER))
        (self.case.folder / found["file"]).write_text(json.dumps(wrong), encoding="utf-8")
        answer = self.kin("story", "submit", "T1", "--agent", "writer-1", code=1)
        self.assertIn("1.1: '1861'", answer)

    def test_the_owner_asks_for_one_that_lost_its_approval_and_it_is_looked_at_again(self):
        self.passed()
        self.change(lambda rows: rows["P2"].update(born="9 February 1862, Nether Sallow, England"))
        step = self.kin("next", "--story", "P2")["steps"][0]
        self.assertEqual((step["do"], step["story"]), ("story-review", "T1"))

    def test_the_owner_can_stop_and_start_them(self):
        self.assertEqual(self.kin("story", "skip")["skipped"], "all")
        self.assertFalse(self.kin("story", "list")["offered"])
        self.kin("story", "skip", "--undo")
        self.assertTrue(self.kin("story", "list")["offered"])
        self.kin("story", "skip", "P4", "--note", "Not him")
        self.assertEqual(self.kin("story", "list")["stories"][0]["state"], "skipped")
        self.kin("story", "skip", "P4", "--undo")
        self.assertEqual(self.kin("story", "list")["stories"], [])

    def test_an_agent_that_is_gone_is_handed_back(self):
        self.kin("story", "start", "P2", "--agent", "writer-1")
        self.kin("story", "stop", "T1", "--agent", "writer-1")
        self.kin("story", "start", "P2", "--agent", "writer-2")

    def test_update_brings_an_old_case_the_skill_that_the_writers_brief_names(self):
        skill = self.case.folder / ".agents" / "skills" / "family-stories"
        shutil.rmtree(skill)
        self.kin("update")
        agent = self.kin("next", "--story", "P2")["steps"][0]["agent"]
        named = re.findall(r"\.agents/\S+\.md", self.kin("brief", "P2", "--agent", agent))
        self.assertEqual(named, [".agents/skills/family-stories/SKILL.md"])
        self.assertTrue((self.case.folder / named[0]).is_file())

    def test_the_reviewer_is_told_a_thing_once_for_all_its_sentences(self):
        self.hand_in()
        found = self.kin("story", "review", "T1", "--agent", "reviewer-2")["look_at"]
        self.assertEqual(len([line for line in found if "S5 was read only for C4" in line]), 1, found)
        self.assertTrue(found[0].startswith("opening, 1.1 and 1.2: "), found)

    def test_check_names_a_file_it_cannot_read_and_no_lapsed_approval(self):
        self.passed()
        self.kin("check")
        self.change(lambda rows: rows["P2"].update(born="9 February 1862, Nether Sallow, England"))
        self.kin("check")
        self.kept().write_text("{")
        self.assertIn("stories.json", self.kin("check", code=1))

    def share(self, *more):
        """A copy for relatives: what the terminal said, and the stories in it."""
        self.copies = getattr(self, "copies", 0) + 1
        folder = self.case.folder.parent / f"copy-{self.copies}"
        said = self.kin("page", "--share", folder, *more)
        script = (folder / "data.js").read_text(encoding="utf-8")
        return said, [row["id"] for row in json.loads(script[len("window.KIN = ") :].rstrip(" ;\n"))["stories"]]

    def resting_on(self, edit):
        """An approved story in a case whose sources were changed before anybody judged them."""
        self.case = settled(self.case.folder.parent / "other", edit)
        self.board = Board(self.case, clock=lambda: self.now, data=DATA)
        self.passed()

    @staticmethod
    def recent(rows):
        for key in ("S4", "S5"):
            rows[key]["citation"] += ", in a book of 2005"

    def from_a_file(self, rows):
        """The link in the story came with a family tree file, as every link of an import does."""
        self.recent(rows)
        path = self.case.folder.parent / "other" / "documents" / "import-1a2b3c4d.ged"
        path.write_text("0 HEAD\n0 TRLR\n")
        rows["S2"].update(citation="Family tree file ours.ged, handed over by the owner")
        rows["S2"].update(file=f"documents/{path.name}", sha256=digest(path.read_bytes()))
        rows["C1"]["evidence"][1]["access"] = "testimony"
        told = {"source": "S2", "where": "the family tree file", "says": "Tobias is the father of Bram"}
        rows["C3"]["evidence"].append(dict(told, stance="supports", access="testimony"))

    def test_sharing_names_each_story_that_stays_and_every_source_it_needs_at_once(self):
        self.resting_on(self.recent)
        said, there = self.share()
        self.assertEqual(there, [])
        self.assertIn('T1 "Two men called Tobias" needs S4 and S5', said)
        self.assertIn("Read S4 and S5. If they name nobody living, T1 goes along: ", said)
        self.assertIn("goes along: ./kinsmith page --share FOLDER --with S4 S5\n", said)
        said, there = self.share("--with", "S4", "S5")
        self.assertEqual(there, ["T1"])
        self.assertNotIn("at home", said)

    def test_one_that_names_somebody_living_is_said_to_stay_and_no_source_is_offered_for_it(self):
        self.resting_on(self.recent)
        self.add_living("Bram Marrowby")
        said, there = self.share()
        self.assertEqual(there, [])
        self.assertIn('T1 "Two men called Tobias" may name somebody living, so it cannot go along', said)
        self.assertNotIn("goes along:", said)

    def test_the_family_tree_file_is_never_offered_like_a_record(self):
        self.resting_on(self.from_a_file)
        said, there = self.share("--with", "S4", "S5")
        self.assertEqual(there, [])
        self.assertIn('T1 "Two men called Tobias" needs S2, your family tree file', said)
        self.assertNotRegex(said, r"Read S2|if it names nobody living let it|--with S2\b(?! S4 S5)")
        self.assertRegex(said, r"names living people too.*--with S2 S4 S5")
        self.assertEqual(self.share("--with", "S2", "S4", "S5")[1], ["T1"])
        said, _ = self.share()
        self.assertIn('T1 "Two men called Tobias" needs S4, S5 and S2, your family tree file', said)

    def test_a_story_does_not_stop_the_page_when_its_file_is_damaged(self):
        self.passed()
        self.kept().write_text("{")
        self.assertIn("Built", self.kin("page"))


if __name__ == "__main__":
    unittest.main()
