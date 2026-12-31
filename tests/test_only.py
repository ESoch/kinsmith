"""The owner says which records there are, and nothing else is searched."""

import json

from kinsmith import coverage
from kinsmith import tree as T
from kinsmith.case import Refused
from tests.family import told
from tests.test_cli import run
from tests.test_steps import Setup

GIVEN = "The two registers in volumes/"


class Given(Setup):
    def only(self, *args):
        code, out, err = run("--case", str(self.case.folder), "only", *(args or [GIVEN]))
        self.assertEqual(code, 0, err)

    def card(self, key="P1-father"):
        return self.board.card(key)

    def round(self, result="absent", ratings=None):
        """One round of research on the father, reviewed and accepted."""
        self.research({"agent": "researcher", "question": "P1-father"}, result=result, ratings=ratings)
        self.review({"agent": "reviewer", "question": "P1-father"})
        self.board.accept("P1-father")

    def bram(self):
        self.board.add("people", {"name": "Bram Quillfeather", "aliases": [], "life": "deceased"})
        parent = {"kind": "parent", "person": "P1", "other": "P2", "role": "father"}
        self.board.add("claims", dict(parent, summary="Bram is the father of Ada"))
        self.board.add("sources", {"citation": "Register 1, entry 4"})
        reading = {"source": "S1", "where": "entry 4", "says": "Ada, of Bram"}
        self.board.add_reading("C1", dict(reading, stance="supports", access="original"))

    def test_every_parent_question_has_the_one_row(self):
        self.ready()
        self.only()
        for key in ("P1-mother", "P1-father"):
            row = self.card(key)["checklist"]
            self.assertEqual(
                [(r["key"], r["name"], r["parent"], r["status"]) for r in row],
                [("given", f"The records given: {GIVEN}", "strong", "untried")],
            )

    def test_no_place_is_needed_first(self):
        t = T.empty("Mine", "Ada Quillfeather")
        t["only"] = GIVEN
        rows = coverage.checklist(t, [], [], "P1", "mother", coverage.load())
        self.assertEqual([r["key"] for r in rows], ["given"])

    def test_the_question_stops_when_nothing_there_names_them(self):
        self.ready()
        self.only()
        self.round()
        card = self.card()
        self.assertEqual((card["status"], card["reason"]), ("blocked", "Nothing in the records given names them."))

    def test_a_probable_answer_says_what_would_make_it_firmer(self):
        self.ready()
        self.bram()
        self.only()
        self.round(ratings={"C1": "probable"})
        card = self.card()
        self.assertEqual(card["status"], "blocked")
        self.assertIn("only probable", card["reason"])
        self.assertIn("What the page shows", card["reason"])
        self.assertNotIn("Nothing in the records given", card["reason"])

    def test_the_brief_sends_nobody_anywhere_else(self):
        self.ready()
        self.only()
        step = self.next()["steps"][0]
        self.assertIn(f"These are the only records: {GIVEN}", told(self, step))
        self.assertIn("Do not search anywhere else", told(self, step))
        self.assertNotIn("need add", told(self, step))

    def test_the_owner_is_asked_for_nothing_more(self):
        self.ready()
        self.only()
        with self.assertRaisesRegex(Refused, "You said these are the only records"):
            self.board.add_need("open", "P1-father", "A passenger list", "To find Bram")

    def test_clearing_brings_the_usual_list_back_and_keeps_the_log(self):
        self.ready()
        self.only()
        self.round()
        self.only("--clear")
        card = self.card()
        self.assertEqual(card["status"], "ready")
        self.assertIn("civil-birth", [r["key"] for r in card["checklist"]])
        self.assertIn("given", [e["record"] for e in self.case.log()])
        self.assertNotIn("only", self.case.tree())

    def test_a_description_that_names_the_living_is_not_kept(self):
        self.ready()
        self.board.add("people", {"name": "Tamsin Quillfeather", "aliases": [], "life": "living"})
        code, _, err = run("--case", str(self.case.folder), "only", "The box from Tamsin Quillfeather")
        self.assertEqual(code, 1)
        self.assertIn("may be living", err)
        self.assertNotIn("only", self.case.tree())

    def test_say_which_records_or_clear(self):
        for args in ([], ["  "], [GIVEN, "--clear"]):
            code, _, err = run("--case", str(self.case.folder), "only", *args)
            self.assertEqual(code, 1, args)
            self.assertIn("Say which records", err)

    def test_the_tree_refuses_an_empty_description(self):
        for value in ("", 3):
            tree = dict(json.loads((self.case.folder / "tree.json").read_text()), only=value)
            self.assertIn("tree.json: only must say which records", T.problems(tree))
