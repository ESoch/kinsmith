"""Every problem the program reports comes with a command, and that command puts it right."""

import json
import re
import shlex
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kinsmith import coverage, steps
from kinsmith.board import Board
from kinsmith.case import Case, digest
from kinsmith.tree import origins
from tests.family import opened, tree
from tests.test_cli import run


class Setup(unittest.TestCase):
    """P1-father is confirmed on a saved page. P2-father has one man confirmed and one ruled out."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        patch = mock.patch.object(coverage, "DEFAULT", Path(__file__).parent / "records.json")
        patch.start()
        self.addCleanup(patch.stop)
        self.case = Case.create(Path(temp.name) / "mine", "Mine", "Ada Quillfeather")
        self.page = self.case.folder / "documents" / "entry.txt"
        self.page.write_text("Ada, daughter of Bram Quillfeather, shoemaker")
        t = tree()
        t["people"][0]["born"] = "1889, England"
        t["sources"][0].update(file="documents/entry.txt", sha256=digest(self.page.read_bytes()))
        self.case.write_tree(t)
        self.board = Board(self.case)
        for topic in ("tree-file", "P1"):
            self.ok("answer", topic, "--unknown")
        self.settle("P1-father", {"C1": "confirmed"})
        self.settle("P2-father", {"C3": "confirmed", "C4": "rejected"})
        self.ok("check")

    def at(self, *args):
        return run("--case", str(self.case.folder), *args)

    def ok(self, *args):
        code, out, err = self.at(*args)
        self.assertEqual((code, err), (0, ""), out)
        return json.loads(out) if out.startswith(("{", "[")) else out

    def handed_in(self, task, ratings, **search):
        card = self.board.take("kit", task)
        folder = self.case.folder / "work" / card["folder"]
        (folder / "research.md").write_text("Read the entry itself.")
        rows = json.loads((folder / "attempts.json").read_text())
        rows[0].update(dict.fromkeys(("query", "locator", "finding", "alternative", "limit", "next"), card["folder"]))
        rows[0].update(dict(read="original", result="partial"), **search)
        (folder / "attempts.json").write_text(json.dumps(rows))
        votes = {k: {"rating": v, "reason": "The entry says so"} for k, v in ratings.items()}
        (folder / "judgments.json").write_text(json.dumps(votes))
        return self.board.submit(task, "kit")

    def settle(self, task, ratings):
        card = self.handed_in(task, ratings)
        self.board.review(task, "lou", "pass", card["signature"], opened(self.case), "It says so")
        return self.board.accept(task)

    def rating(self, key):
        return next(c for c in self.case.tree()["claims"] if c["id"] == key)["rating"]

    def by_hand(self, change):
        t = self.case.tree()
        change({r["id"]: r for group in ("people", "sources", "claims") for r in t[group]}, t)
        (self.case.folder / "tree.json").write_text(json.dumps(t))


class WaysOut(Setup):
    def ways(self, problems):
        """The commands offered under the first problem, ready to run."""
        line = next(line for line in problems if "./kinsmith" in line)
        offered = re.findall(r"\./kinsmith ([^,]+?)(?:, or|$|\. )", line)
        return [shlex.split(command.replace("WHY", "'It was wrong'")) for command in offered]

    def mended(self, spoil, said, each=1):
        """Break the case, then do only what is printed until `check` passes, once for each way that is offered."""
        self.ok("check")
        keep = {p: p.read_bytes() for p in self.case.folder.rglob("*") if p.is_file()}
        for choice in range(each):
            with self.subTest(said=said, choice=choice):
                spoil()
                self.assertIn(said, self.at("check")[2])
                for _ in range(6):
                    step = self.ok("next")["steps"][0]
                    if step["do"] != "fix":
                        break
                    self.assertTrue(step["problems"][-1].count("./kinsmith"), step["problems"])
                    ways = self.ways(step["problems"])
                    self.ok(*ways[min(choice, len(ways) - 1)])
                self.ok("check")
            for path in [p for p in self.case.folder.rglob("*") if p.is_file() and p not in keep]:
                path.unlink()
            for path, data in keep.items():
                path.write_bytes(data)

    def test_a_claim_changed_by_hand_is_mended_by_what_is_offered(self):
        def rate(rows, t):
            rows["C2"].update(rating="confirmed", reason="Obvious")

        def reword(rows, t):
            rows["C1"].update(summary="Bram is certainly the father")

        def drop(rows, t):
            t["claims"].remove(rows["C4"])

        def rename(rows, t):
            rows["P2"].update(name="Percival Ashgrove")

        def recite(rows, t):
            rows["S1"].update(citation="Peerage roll")

        for change, said in (
            (rate, "C2: rated confirmed without a signed review"),
            (reword, "C1: changed since its signed review"),
            (drop, "C4: judged in P2-father and no longer in the tree"),
            (rename, "C1: changed since its signed review in P1-father: P2"),
            (recite, "C1: changed since its signed review in P1-father: S1"),
        ):
            self.mended(lambda change=change: self.by_hand(change), said, each=2)

    def test_a_source_that_a_search_names_and_that_was_deleted_by_hand(self):
        key = self.ok("add", "source", "Nether Sallow marriages, 1885")["id"]
        card = self.handed_in("P1-mother", {"C2": "uncertain"}, result="found", sources=[key])
        self.board.review("P1-mother", "lou", "pass", card["signature"], "The entry", "It says so")
        self.board.accept("P1-mother")
        self.mended(
            lambda: self.by_hand(lambda rows, t: t["sources"].remove(rows[key])),
            f"{key}: search {self.case.log()[-1]['id']} names it",
            each=2,
        )

    def test_the_tree_as_a_whole(self):
        file = self.case.folder / "tree.json"
        for spoil, said in (
            (lambda: file.write_text("{"), "tree.json: line 1 is not valid JSON"),
            (lambda: file.write_text("{}"), "tree.json: this version reads format 1"),
            (lambda: file.write_bytes(b"\xff\xfe"), "tree.json: is not UTF-8 text"),
            (lambda: file.unlink(), "tree.json: is missing"),
            (lambda: self.by_hand(lambda rows, t: rows["C1"].update(rating="certain")), "C1: rating must be one of"),
            (lambda: self.by_hand(lambda rows, t: t.update(root="P2")), "the starting person was P1 and is now P2"),
        ):
            self.mended(spoil, said)

    def test_a_tree_that_holds_the_wrong_kind_of_thing(self):
        file = self.case.folder / "tree.json"
        for text in ("null", "[]", "5", "[" * 100000):
            self.mended(lambda text=text: file.write_text(text), "tree.json: ")
        for change in (
            dict(root=["P1"]),
            dict(people=[dict(id=5)]),
            dict(sources=[dict(id="S1", citation="x", copy_of=[])]),
            dict(withdrawn=5),
        ):
            self.mended(lambda change=change: self.by_hand(lambda rows, t: t.update(change)), "Put it back")
        for field, value in (
            ("id", 5),
            ("person", {}),
            ("evidence", 5),
            ("evidence", [5]),
            ("rating", []),
            ("with", {}),
        ):
            row = {field: value}
            self.mended(lambda row=row: self.by_hand(lambda rows, t: rows["C1"].update(row)), "Put it back")

    def test_a_damaged_search_log_is_mended_by_what_is_offered(self):
        file = self.case.folder / "searches.jsonl"
        for spoil, said in (
            (lambda: file.write_text(file.read_text().splitlines()[0] + "\n"), "searches.jsonl: does not match"),
            (lambda: file.write_text(file.read_text().replace("P1-father-1", "p. 9")), "changed after it was logged"),
            (lambda: file.write_text("{\n"), "searches.jsonl: line 1 is not valid JSON"),
            (lambda: file.unlink(), "searches.jsonl: is missing"),
            (lambda: file.write_text("null\n"), "searches.jsonl: "),
            (lambda: file.write_text(file.read_text() + "[5]\n"), "searches.jsonl: "),
        ):
            self.mended(spoil, said)

    def test_notes_changed_after_acceptance_are_mended_by_what_is_offered(self):
        notes = self.case.folder / "work" / "P1-father-1" / "research.md"
        for spoil in (lambda: notes.write_text("Later thought"), notes.unlink):
            self.mended(spoil, "work/P1-father-1: changed after it was accepted")

    def test_a_saved_page_changed_or_lost_is_mended_by_what_is_offered(self):
        self.mended(lambda: self.page.write_text("Turned"), "S1: documents/entry.txt has changed since it was saved")
        self.mended(self.page.unlink, "S1: documents/entry.txt is missing")
        self.mended(
            lambda: self.by_hand(lambda rows, t: rows["S1"].update(file="../entry.txt")),
            "S1: ../entry.txt is outside the case",
        )

    def test_a_question_that_needs_fixing_does_not_stop_the_others(self):
        self.page.write_text("Turned")
        found = self.ok("next", "--parallel", "6")["steps"]
        self.assertEqual(found[0]["do"], "fix")
        self.assertIn("research", {s["do"] for s in found[1:]})
        # C2 rests on an index made from that page, so its question is not handed out until the page is put right.
        self.assertNotIn("P1-mother", [s.get("question") for s in found])
        out = self.ok("correct", "S1", "--file", "documents/entry.txt")
        self.assertIn("C1 (Bram is the father of Ada)", out["taken_back"][0])
        found = self.ok("next", "--parallel", "6")["steps"]
        self.assertEqual({s["do"] for s in found}, {"research"})
        self.assertIn("P1-father", [s["question"] for s in found])

    def test_nothing_is_accepted_and_nothing_is_called_done_until_it_is_fixed(self):
        card = self.handed_in("P4-father", {})
        self.board.review("P4-father", "lou", "pass", card["signature"], "The entry", "It says so")
        self.page.write_text("Turned")
        self.assertNotIn("accept", [s["do"] for s in self.ok("next", "--parallel", "6")["steps"]])
        with mock.patch.object(steps, "_work", return_value=[]):
            self.assertEqual([s["do"] for s in self.ok("next")["steps"]], ["fix"])
        self.ok("correct", "S1", "--file", "documents/entry.txt")
        self.assertEqual(self.ok("next")["steps"][0]["do"], "accept")


class Reopening(Setup):
    def test_a_settled_question_can_be_opened_again_and_says_what_was_taken_back(self):
        out = self.ok("reopen", "P1-father", "--note", "The page was misread")
        self.assertEqual((out["status"], out["reason"]), ("ready", "The page was misread"))
        self.assertIn("C1 (Bram is the father of Ada)", out["taken_back"][0])
        self.assertEqual(self.rating("C1"), "uncertain")

    def test_an_open_question_has_nothing_to_open(self):
        for busy in (False, True):
            if busy:
                self.board.take("kit", "P1-mother")
            code, _, err = self.at("reopen", "P1-mother", "--note", "x")
            self.assertEqual(code, 1)
            self.assertIn("Only a question that stopped or was settled can be opened again", err)

    def test_an_old_packet_can_be_let_go_while_someone_works_on_the_question(self):
        self.settle("P4-father", {})
        self.board.take("sam", "P4-father")
        (self.case.folder / "work" / "P4-father-1" / "research.md").write_text("Later thought")
        self.assertIn("P4-father-1", self.at("check")[2])
        self.assertEqual(self.ok("reopen", "P4-father", "--note", "Notes changed")["owner"], "sam")
        self.ok("check")


class Restoring(Setup):
    def test_later_work_is_kept_and_the_changed_file_is_set_aside(self):
        self.by_hand(lambda rows, t: rows["P2"].update(name="Percival Ashgrove"))
        self.ok("add", "person", "Wenna Quillfeather")
        out = self.ok("restore")
        self.assertEqual(out["restored"], ["tree.json"])
        names = [p["name"] for p in self.case.tree()["people"]]
        self.assertIn("Bram Quillfeather", names)
        self.assertIn("Wenna Quillfeather", names)
        aside = json.loads((self.case.folder / out["set_aside"][0]).read_text())
        self.assertIn("Percival Ashgrove", [p["name"] for p in aside["people"]])
        self.assertEqual(self.rating("C1"), "confirmed")

    def test_a_log_that_was_never_kept_is_not_replaced_with_an_empty_one(self):
        with self.board.tx() as db:  # as a board from before there was a kept copy
            db.execute("DELETE FROM kept WHERE name = 'searches.jsonl'")
        file = self.case.folder / "searches.jsonl"
        file.write_text(file.read_text().replace("P1-father-1", "p. 9"))
        before = file.read_text()
        self.assertIn("no earlier version of searches.jsonl", self.at("restore")[2])
        self.assertEqual(file.read_text(), before)

    def test_with_nothing_wrong_there_is_nothing_to_put_back(self):
        self.assertIn("nothing to put back", self.at("restore")[2])


class Outsiders(Setup):
    """What was withdrawn is kept for the owner only."""

    def setUp(self):
        super().setUp()
        self.ok("add", "person", "Wenna Quillfeather", "--life", "living")
        wenna = self.case.tree()["people"][-1]["id"]
        claim = self.ok("add", "claim", "fact", "P2", "--summary", "Wenna Quillfeather keeps his marblework")["id"]
        source = self.ok("add", "source", "Letter about the marblework")["id"]
        self.ok("add", "reading", claim, source, "--where", "p. 1", "--says", "marblework", "--access", "original")
        self.ok("set", wenna, "--alias", "Wenna Ashgrove")
        for key in (claim, source):
            self.ok("withdraw", key, "--note", "Not about marblework")

    def test_it_is_in_no_page_and_no_export(self):
        shared, exported = self.case.folder.parent / "for-relatives", self.case.folder.parent / "tree.ged"
        self.ok("page", "--share", str(shared))
        self.ok("export", str(exported))
        files = [p for p in shared.rglob("*") if p.is_file()]
        self.assertIn("data.js", [p.name for p in files])
        for path in [*files, exported]:
            with self.subTest(path.name):
                self.assertNotIn(b"marblework", path.read_bytes())
                self.assertNotIn(b"Wenna", path.read_bytes())

    def test_a_living_person_it_named_still_never_reaches_a_web_address(self):
        for name in ("wenna-quillfeather", "wenna-ashgrove"):
            url = f"https://example.org/{name}"
            with mock.patch("socket.getaddrinfo", side_effect=AssertionError("it went to the web")):
                self.assertIn("may be living", self.at("save", url, "--citation", "A page")[2])
            self.assertIn("may be living", self.at("correct", "S1", "--url", url)[2])


class Correcting(Setup):
    def test_a_slip_in_any_part_can_be_put_right_and_what_rests_on_it_is_reviewed_again(self):
        for args, where in (
            (("S1", "--citation", "Nether Sallow baptisms, 1889, p. 4"), "citation"),
            (("S1", "--copy-of", "S3"), "copy_of"),
            (("C1", "--summary", "Bram, shoemaker, is the father of Ada"), "summary"),
            (("C1", "--reading", "1", "--says", "Ada, dau. of Bram"), "says"),
        ):
            with self.subTest(args=args):
                out = self.ok("correct", *args)
                row = out["evidence"][0] if where == "says" else out
                self.assertEqual(row[where], args[-1])
                self.assertIn("C1", out["taken_back"][0])
                self.assertEqual(self.rating("C1"), "uncertain")
                self.ok("check")
                self.settle("P1-father", {"C1": "confirmed"})

    def test_a_reading_a_claim_or_a_source_can_be_withdrawn(self):
        out = self.ok("withdraw", "C1", "--reading", "1", "--note", "Read from the wrong line")
        self.assertIn("C1", out["taken_back"][0])
        self.assertEqual(next(c for c in self.case.tree()["claims"] if c["id"] == "C1")["evidence"], [])
        self.ok("withdraw", "C1", "--note", "Added by mistake")
        self.assertNotIn("C1", [c["id"] for c in self.case.tree()["claims"]])
        out = self.ok("withdraw", "S3", "--note", "The wrong will")
        self.assertIn("C3", out["taken_back"][0])
        self.assertEqual(next(c for c in self.case.tree()["claims"] if c["id"] == "C3")["evidence"], [])
        self.ok("check")
        kept = self.case.tree()["withdrawn"]
        self.assertEqual(
            [(w["id"], w["note"]) for w in kept][1:], [("C1", "Added by mistake"), ("S3", "The wrong will")]
        )

    def test_a_copy_of_a_withdrawn_source_stands_by_itself_and_its_claims_are_reviewed_again(self):
        self.settle("P1-mother", {"C2": "probable"})
        self.ok("withdraw", "S1", "--note", "The wrong register")
        self.assertNotIn("copy_of", next(s for s in self.case.tree()["sources"] if s["id"] == "S2"))
        self.assertEqual((self.rating("C1"), self.rating("C2")), ("uncertain", "uncertain"))
        self.ok("check")

    def test_a_link_that_was_ruled_out_and_would_now_make_a_loop_has_a_way_out(self):
        other = next(c for c in self.case.tree()["claims"] if c["id"] == "C4")["other"]
        self.board.add("claims", dict(kind="parent", person=other, other="P1", role="mother", summary="A slip"))
        for command in (("reopen", "C4", "--note", "Look again"), ("reopen", "P2-father", "--note", "Look again")):
            said = self.at(*command)[2]
            self.assertIn("P1: is their own ancestor if C4 counts again", said)
            self.assertIn("./kinsmith withdraw C4 --note WHY", said)
        self.ok("withdraw", "C4", "--note", "Ruled out, and it makes a loop")
        self.ok("reopen", "P2-father", "--note", "Look again")
        self.ok("check")

    def test_copies_of_a_withdrawn_source_are_still_one_witness(self):
        for name in ("A", "B"):
            source = self.ok("add", "source", f"Transcript {name}", "--copy-of", "S1")["id"]
            self.ok("add", "reading", "C2", source, "--where", "l. 1", "--says", "Odile", "--access", "copy")
        self.ok("withdraw", "S1", "--note", "Never seen")
        self.assertEqual(
            {k: v for k, v in origins(self.case.tree()).items() if k != "S3"}, dict.fromkeys(("S2", "S4", "S5"), "S2")
        )
        self.handed_in("P1-mother", {"C2": "probable"})
        records = {r["id"]: r.get("copy_of") for r in self.ok("packet", "P1-mother")["records"]}
        self.assertEqual(records, {"S2": None, "S4": "S2", "S5": "S2"})
        self.ok("withdraw", "S2", "--note", "Nor this")
        self.assertEqual({k: v for k, v in origins(self.case.tree()).items() if k != "S3"}, {"S4": "S4", "S5": "S4"})

    def test_a_kind_of_record_whose_only_source_was_withdrawn_is_open_again(self):
        def row(key):
            return next(r for r in self.board.card("P4-father")["checklist"] if r["key"] == key)

        key = self.board.card("P4-father")["checklist"][0]["key"]
        first, second = (self.ok("add", "source", f"Entry {n}")["id"] for n in (1, 2))
        self.handed_in("P4-father", {}, result="found", sources=[first, second])
        card = self.board.card("P4-father")
        self.board.review("P4-father", "lou", "pass", card["signature"], "The entry", "It says so")
        self.board.accept("P4-father")
        self.assertEqual(row(key)["status"], "found")
        chance = self.board.card("P4-father")["chance"]
        self.ok("withdraw", first, "--note", "The wrong page")
        self.assertEqual(row(key)["status"], "found")
        self.ok("withdraw", second, "--note", "The wrong family")
        self.assertEqual((row(key)["status"], row(key)["searches"]), ("untried", [self.case.log()[-1]["id"]]))
        self.assertGreater(self.board.card("P4-father")["chance"], chance)
        self.assertEqual(self.board.card("P4-father")["status"], "ready")

    def test_an_id_is_never_used_twice(self):
        claim = ("add", "claim", "fact", "P2", "--summary", "Born at the mill")
        first = self.ok(*claim)["id"]
        self.ok("withdraw", first, "--note", "A slip")
        second = self.ok(*claim)["id"]
        self.assertNotEqual(second, first)
        self.ok("withdraw", second, "--note", "A slip")
        source = self.ok("add", "source", "A letter")["id"]
        self.ok("withdraw", source, "--note", "A slip")
        self.assertNotEqual(self.ok("add", "source", "A letter")["id"], source)
        withdrawn = {w["id"] for w in self.case.tree()["withdrawn"]}
        self.ok("answer", "P5-mother", "--name", "Wenna Quillfeather", "--died", "1890")
        self.assertNotIn(self.case.tree()["claims"][-1]["id"], withdrawn)

    def test_what_cannot_be_corrected_says_what_to_do(self):
        for args, message in (
            (("P2", "--summary", "x"), "./kinsmith set P2"),
            (("S9", "--citation", "x"), "No source S9"),
            (("C1",), "Say what to put right"),
            (("S1", "--summary", "x"), "For a source you can correct"),
            (("C1", "--says", "x"), "Say which reading with --reading"),
            (("C1", "--reading", "3", "--says", "x"), "C1 has 1 reading"),
            (("S1", "--copy-of", "S2"), "copies form a loop"),
        ):
            code, _, err = self.at("correct", *args)
            self.assertEqual(code, 1, args)
            self.assertIn(message, err)

    def test_changed_while_handed_in_it_goes_back(self):
        self.settle("P4-father", {})
        self.ok("reopen", "P1-father", "--note", "Look again")
        self.handed_in("P1-father", {"C1": "confirmed"})
        self.ok("withdraw", "C1", "--reading", "1", "--note", "A slip")
        self.assertIn("changed after P1-father was submitted", self.board.overtaken("P1-father"))


if __name__ == "__main__":
    unittest.main()
