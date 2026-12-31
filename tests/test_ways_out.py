"""Nothing leaves the case while `check` finds something wrong with it."""

import json
import sqlite3
from contextlib import closing

from kinsmith.cli import parser
from tests import test_approval
from tests.test_cli import run

# Whatever writes the links and facts of the tree for somebody to keep or pass on.
OUT = {
    "page": [("page",), ("page", "--share", "FILE")],
    "export": [("export", "FILE"), ("export", "FILE", "--living"), ("export", "FILE", "--version", "7.0")],
}
# Why each other command goes on in a case that is broken. A new command has to be put here or above.
STAYS = {
    "it says what is wrong": "check next report",
    "it puts things right, or records what is said, and every rating it gives needs a review": (
        "restore correct withdraw reopen add set join answer need survey only allow import save story"
    ),
    "agents work with it, also on what is not broken, and nothing is written to keep": (
        "questions brief search lines plan needs packet history take release submit review accept"
    ),
    "it gives no link and no rating as an answer": (
        "new demo update spellings archives archive-search lookup look sheet"
    ),
}


class Broken(test_approval.Case):
    def setUp(self):
        super().setUp()
        self.settle()
        self.places = 0

    def at(self, *args):
        return run("--case", str(self.case.folder), *args)

    def ways(self):
        """Every way out, each with a new place to write to."""
        for words in (way for ways in OUT.values() for way in ways):
            self.places += 1
            place = self.case.folder.parent / f"out-{self.places}"
            yield place, [str(place) if word == "FILE" else word for word in words]

    def breaks(self):
        def record():
            self.page.write_text("Ada, daughter of Gideon Quillfeather, shoemaker")

        def forget():
            with closing(sqlite3.connect(self.board.path)) as db, db:
                db.execute("DELETE FROM decision")

        return {
            "a changed record": record,
            "a rating raised by hand": lambda: self.edit_tree("C2", rating="probable", reason="Obvious"),
            "a judged rating changed by hand": lambda: self.edit_tree("C1", rating="probable"),
            "a review taken out of the tree": lambda: self.edit_tree("C1", review=None),
            "a review taken off the board": forget,
            "a rewritten search": lambda: self.case.write_log([dict(self.case.log()[0], finding="Something else")]),
        }

    def test_every_way_out_refuses_what_check_refuses_and_writes_nothing(self):
        files = {name: self.case.folder / name for name in ("tree.json", "searches.jsonl", "board.sqlite")}
        files["entry"] = self.page
        sound = {name: path.read_bytes() for name, path in files.items()}
        for name, spoil in self.breaks().items():
            spoil()
            wrong = self.board.problems()
            self.assertTrue(wrong, name)
            self.assertEqual(self.at("check")[0], 1, name)
            for place, words in self.ways():
                with self.subTest(name, way=" ".join(words)):
                    code, out, err = self.at(*words)
                    self.assertEqual((code, out), (1, ""))
                    for line in wrong:
                        self.assertIn(line, err)
                    self.assertFalse(place.exists())
                    self.assertFalse((self.case.folder / "site").exists())
            for key, path in files.items():
                path.write_bytes(sound[key])
        self.assertEqual(self.at("check")[0], 0)
        for _, words in self.ways():  # and with all of it put back, each of them works
            with self.subTest("sound", way=" ".join(words)):
                self.assertEqual(self.at(*words)[0], 0)

    def test_a_page_that_is_there_is_not_brought_up_to_date_while_something_is_wrong(self):
        self.assertEqual(self.at("page")[0], 0)
        before = (self.case.folder / "site" / "data.js").read_bytes()
        self.edit_tree("C1", rating="probable")
        asked = ("--question", "P2-father", "--kind", "ask", "--what", "The Bible page", "--why", "It may name him")
        code, out, err = self.at("need", "add", *asked)
        self.assertEqual((code, json.loads(out)["status"]), (0, "open"))
        self.assertIn("C1: changed since its signed review", err)
        self.assertEqual((self.case.folder / "site" / "data.js").read_bytes(), before)

    def test_every_command_is_a_way_out_or_is_said_to_be_none(self):
        every = next(action for action in parser()._actions if action.dest == "command").choices
        named = [*OUT, *(name for names in STAYS.values() for name in names.split())]
        self.assertEqual(sorted(named), sorted(every))
