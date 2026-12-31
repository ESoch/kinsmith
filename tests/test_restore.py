"""A command that was killed leaves nothing half done, and `restore` undoes only what was changed by hand."""

import json
import re
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from unittest import mock

from kinsmith.case import Refused
from tests.family import opened
from tests.test_mending import Setup

ROOT = Path(__file__).parent.parent
KILLED = """
import os, sys
from kinsmith import board, case, cli
real, left = case.write, [int(sys.argv[1])]
def write(path, text):
    real(path, text)
    left[0] -= path.name in ("tree.json", "searches.jsonl")
    if not left[0]:
        os._exit(9)
case.write = board.write = write
sys.exit(cli.main(sys.argv[2:]))
"""


class Killed(Setup):
    def files(self):
        return {name: (self.case.folder / name).read_bytes() for name in ("tree.json", "searches.jsonl")}

    def kill(self, *args, after=1):
        """Run a command in a process of its own that dies right after it has written a file."""
        words = [sys.executable, "-c", KILLED, str(after), "--case", str(self.case.folder), *args]
        found = subprocess.run(words, cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(found.returncode, 9, found.stderr)

    def test_the_next_command_undoes_it_whatever_it_was(self):
        card = self.handed_in("P1-mother", {"C2": "probable"})
        self.board.review("P1-mother", "lou", "pass", card["signature"], opened(self.case), "It says so")
        family = self.case.folder / "documents" / "family.ged"
        family.write_text("0 HEAD\n1 CHAR UTF-8\n0 @I1@ INDI\n1 NAME Ada /Quillfeather/\n1 OCCU Miller\n0 TRLR\n")
        for args, after in (
            (("withdraw", "C1", "--note", "Typed twice"), 1),
            (("withdraw", "S1", "--note", "The wrong register"), 1),
            (("correct", "C1", "--reading", "1", "--says", "Ada, dau. of Bram"), 1),
            (("set", "P2", "--born", "1871, France"), 1),
            (("add", "person", "Wenna Quillfeather"), 1),
            (("add", "reading", "C4", "S3", "--where", "x", "--says", "y", "--access", "original"), 1),
            (("reopen", "P1-father", "--note", "Look again"), 1),
            (("only", "The box"), 1),
            (("import", str(family), "--add"), 1),
            (("accept", "P1-mother"), 1),
            (("accept", "P1-mother"), 2),
        ):
            with self.subTest(args=args, after=after):
                before = self.files()
                self.kill(*args, after=after)
                self.assertNotEqual(self.files(), before)
                self.ok("check")
                self.assertEqual(self.files(), before)
        self.assertEqual(self.ok("next")["steps"][0]["run"], "./kinsmith accept P1-mother")
        self.assertEqual(self.ok("accept", "P1-mother")["status"], "ready")
        self.ok("check")

    def test_what_the_owner_says_next_stands(self):
        self.kill("withdraw", "C1", "--note", "Typed twice")
        self.ok("set", "P1", "--life", "living")
        self.assertNotIn("fix", [s["do"] for s in self.ok("next")["steps"]])
        self.assertEqual((self.case.tree()["people"][0]["life"], self.rating("C1")), ("living", "confirmed"))

    def test_a_restore_that_was_killed_can_be_run_again(self):
        self.by_hand(lambda rows, t: rows["C1"].update(summary="Bram the king"))
        self.kill("restore")
        self.assertIn("C1: changed since its signed review", self.at("check")[2])
        self.ok("restore")
        self.ok("check")

    def test_a_file_changed_by_hand_after_the_kill_is_not_overwritten_unseen(self):
        self.kill("add", "person", "Wenna Quillfeather")
        self.by_hand(lambda rows, t: rows["C1"].update(summary="Bram the king"))
        self.assertIn("C1: changed since its signed review", self.at("check")[2])
        self.assertIn("C1", [row["id"] for row in self.ok("restore")["changed"]])

    def test_a_command_that_was_saved_is_not_undone(self):
        with mock.patch.object(Path, "unlink", side_effect=OSError("killed")), self.assertRaises(OSError):
            self.board.add("people", dict(name="Wenna Quillfeather", aliases=[], life="unknown"))
        self.assertTrue(self.board.undo.exists())
        self.ok("check")
        self.assertFalse(self.board.undo.exists())
        self.assertEqual(self.case.tree()["people"][-1]["name"], "Wenna Quillfeather")

    def test_an_undo_record_that_makes_no_sense_stops_nothing(self):
        before = self.files()
        self.board.undo.write_text("{")
        self.ok("check")
        self.assertEqual((self.files(), self.board.undo.exists()), (before, False))

    def test_an_error_part_way_leaves_nothing_half_done_either(self):
        before = self.files()

        def full(*args):
            raise OSError("disk full")

        self.board._sync = full
        with self.assertRaises(OSError):
            self.board.edit(lambda tree, db: tree["people"][0].update(name="Someone") or {})
        del self.board._sync
        self.assertEqual(self.files(), before)


class OnlyWhatIsWrong(Setup):
    def values(self):
        tree, groups = self.case.tree(), ("people", "sources", "claims")
        rows = [r for group in groups for r in tree[group]]
        rows.append({"id": "tree.json", **{key: value for key, value in tree.items() if key not in groups}})
        return {(r["id"], field): value for r in rows for field, value in r.items() if value is not None}

    def restored(self):
        """What `restore` says it changed, which has to be all that it changed."""
        was = self.values()
        out = self.ok("restore")
        self.ok("check")
        now, said = self.values(), {}
        for row in out["changed"]:
            if "field" in row:
                said[(row["id"], row["field"])] = (row["was"], row["now"])
            else:
                fields = {**(row["was"] or {}), **(row["now"] or {})}
                said.update({(row["id"], f): ((row["was"] or {}).get(f), (row["now"] or {}).get(f)) for f in fields})
        said = {key: pair for key, pair in said.items() if pair != (None, None)}
        self.assertEqual(said, {k: (was.get(k), now.get(k)) for k in {*was, *now} if was.get(k) != now.get(k)})
        return {(row["id"], row.get("field")) for row in out["changed"]}, out

    def person(self, key):
        return next(p for p in self.case.tree()["people"] if p["id"] == key)

    def test_what_commands_changed_after_the_hand_edit_stays(self):
        said = self.case.tree()["claims"][0]["evidence"]
        self.by_hand(lambda rows, t: rows["C1"]["evidence"][0].update(says="Changed by hand"))
        self.ok("set", "P2", "--life", "living")
        self.ok("set", "P2", "--alias", "Bramwell")
        self.ok("set", "P3", "--name", "Odile Ashgrove")
        self.ok("correct", "S1", "--url", "https://example.org/new")
        wenna = self.ok("add", "person", "Wenna Quillfeather")["id"]
        changed, out = self.restored()
        self.assertIn(("C1", "evidence"), changed)
        self.assertEqual({key for key, _ in changed}, {"C1"})
        self.assertEqual(self.case.tree()["claims"][0]["evidence"], said)
        self.assertEqual((self.person("P2")["life"], self.person("P3")["name"]), ("living", "Odile Ashgrove"))
        self.assertIn("Bramwell", self.person("P2")["aliases"])
        self.assertEqual(self.case.tree()["sources"][0]["url"], "https://example.org/new")
        self.assertEqual(self.person(wenna)["name"], "Wenna Quillfeather")
        self.assertIn("C1", out["taken_back"][0])  # its source has another address now

    def test_a_hand_edit_that_nothing_is_wrong_with_stays_too(self):
        def edit(rows, t):
            rows["P2"]["aliases"].append("Bramwell")
            rows["C2"]["summary"] = "Odile, spinner, is the mother of Ada"
            t["people"].append(dict(id="P9", name="Wenna Quillfeather", aliases=[], life="unknown"))
            rows["P2"]["name"] = "Percival Ashgrove"

        self.by_hand(edit)
        self.ok("add", "claim", "marriage", "P9", "P3", "--summary", "They married")  # rests on a row made by hand
        changed, out = self.restored()
        self.assertEqual(changed, {("P2", "name")})
        self.assertEqual(
            (out["changed"][0]["was"], out["changed"][0]["now"]), ("Percival Ashgrove", "Bram Quillfeather")
        )
        self.assertIn("Bramwell", self.person("P2")["aliases"])

    def test_every_kind_of_change_is_named(self):
        def edit(rows, t):
            rows["S1"]["citation"] = "Another register"
            rows["C2"].update(rating="confirmed", review=rows["C1"]["review"], reason="Because")
            t["claims"].remove(rows["C3"])

        self.by_hand(edit)
        changed, _ = self.restored()
        self.assertEqual(
            changed, {("S1", "citation"), ("C2", "rating"), ("C2", "review"), ("C2", "reason"), ("C3", None)}
        )
        self.assertEqual((self.rating("C2"), self.rating("C3")), ("uncertain", "confirmed"))

    def test_nobody_said_to_be_living_is_ever_put_back(self):
        for wrong in (
            lambda rows, t: rows["C1"].update(summary="Bram the king"),
            lambda rows, t: rows["C1"].update(rating="certain"),
            lambda rows, t: t.update(root="P2"),
            lambda rows, t: t.update(claims=5),
        ):
            with self.subTest(wrong):
                self.by_hand(lambda rows, t, wrong=wrong: [rows["P1"].update(life="living"), wrong(rows, t)])
                self.ok("restore")
                self.assertEqual(self.person("P1")["life"], "living")
                self.ok("set", "P1", "--life", "deceased")

    def test_what_cannot_be_read_is_put_back_as_the_commands_left_it(self):
        self.ok("add", "person", "Wenna Quillfeather")
        before = self.case.tree()
        (self.case.folder / "tree.json").write_text("{")
        (row,) = self.ok("restore")["changed"]
        self.assertEqual((row["id"], row["was"]), ("tree.json", "could not be read"))
        self.assertEqual(self.case.tree(), before)

    def test_a_changed_search_is_named(self):
        file = self.case.folder / "searches.jsonl"
        first = self.case.log()[0]
        file.write_text(file.read_text().replace("P1-father-1", "p. 9"))
        changed = self.ok("restore")["changed"]
        self.assertEqual([(row["id"], row["now"]) for row in changed], [("R1", first)])
        self.assertEqual(changed[0]["was"]["locator"], "p. 9")

    def test_a_claim_comes_back_without_what_a_command_withdrew_meanwhile(self):
        self.by_hand(lambda rows, t: (t["claims"].remove(rows["C3"]), rows["S2"].pop("copy_of")))
        self.ok("withdraw", "S3", "--note", "The wrong will")
        self.ok("withdraw", "S1", "--note", "The wrong register")
        changed, out = self.restored()
        self.assertIn(("C3", None), changed)
        claim = next(c for c in self.case.tree()["claims"] if c["id"] == "C3")
        self.assertEqual((claim["evidence"], claim["rating"]), ([], "uncertain"))
        self.assertIn("C3", " ".join(out["taken_back"]))

    def test_a_claim_that_no_longer_fits_what_commands_added_stays_out(self):
        self.by_hand(lambda rows, t: t["claims"].remove(rows["C3"]))
        self.ok("add", "claim", "parent", "P4", "P1", "--role", "mother", "--summary", "A slip")  # a loop with C3
        _, out = self.restored()
        self.assertIn("C3: judged in P2-father and no longer in the tree", out["taken_back"])
        self.assertNotIn("C3", [c["id"] for c in self.case.tree()["claims"]])
        gone = self.case.tree()["withdrawn"][-1]
        self.assertEqual(gone["id"], "C3")
        self.assertIn("deleted by hand and could not be put back. Search R2 names it", gone["note"])
        self.assertNotIn("deleted_by_hand", out)

    def test_what_was_deleted_by_hand_and_stays_out_is_named(self):
        """C2 was not judged yet and P3 stands in nothing else, so the tree passes its checks without them."""
        self.ok("set", "P5", "--born", "1840, England")
        kept = {row["id"]: row for group in ("people", "claims") for row in self.case.tree()[group]}
        self.by_hand(lambda rows, t: (t["claims"].remove(rows["C1"]), t["claims"].remove(rows["C2"])))
        self.by_hand(lambda rows, t: (t["people"].remove(rows["P3"]), t["people"].remove(rows["P2"])))
        self.by_hand(lambda rows, t: rows["P5"].pop("born"))  # no row went, so this is a change like any other
        changed, out = self.restored()
        self.assertEqual({key for key, _ in changed}, {"C1", "P2"})
        self.assertCountEqual(out["deleted_by_hand"], [dict(id=k, was=kept[k], now=None) for k in ("C2", "P3")])
        self.ok("check")
        self.by_hand(lambda rows, t: rows["C1"].update(summary="Bram the king"))
        self.assertNotIn("deleted_by_hand", self.restored()[1])  # said once

    def test_a_command_works_when_the_board_or_its_copy_of_the_tree_was_lost(self):
        path = self.case.folder / "board.sqlite"

        def no_copy():
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("DELETE FROM kept WHERE name = 'tree.json'")
                db.execute('UPDATE seen SET data = \'{"people": [], "sources": []}\'')

        for lose in (no_copy, path.unlink):
            with self.subTest(lose=lose):
                self.by_hand(lambda rows, t: rows["C2"].update(rating="confirmed", reason="Obvious"))
                lose()
                self.assertEqual(self.at("check")[0], 1)
                self.assertEqual(self.ok("set", "P2", "--born", "1861, England")["born"], "1861, England")
                self.ok("add", "source", "Parish magazine, 1950")

    def test_a_judgment_that_was_taken_back_long_ago_weighs_on_nothing(self):
        """C1 was reopened, so it is judged no longer. The mother is judged after that."""
        self.ok("add", "reading", "C2", "S1", "--where", "p. 4", "--says", "and Odile", "--access", "original")
        self.by_hand(lambda rows, t: rows["C1"].update(rating="uncertain", reason="By hand"))
        self.assertIn("C1: changed since its signed review in P1-father, and rated uncertain", self.at("check")[2])
        self.ok("reopen", "C1", "--note", "The entry names another Ada")
        self.ok("check")
        self.settle("P1-mother", {"C2": "confirmed"})
        self.ok("check")
        self.assertNotIn("taken_back", self.ok("withdraw", "C1", "--note", "n"))
        self.ok("check")
        self.assertEqual(self.rating("C2"), "confirmed")

    def test_nothing_is_accepted_while_the_tree_starts_from_someone_else(self):
        card = self.handed_in("P1-mother", {"C2": "probable"})
        self.board.review("P1-mother", "lou", "pass", card["signature"], opened(self.case), "It says so")
        self.by_hand(lambda rows, t: t.update(root="P2"))
        with self.assertRaisesRegex(Refused, "the starting person was P1"):
            self.board.accept("P1-mother")
        self.assertEqual(self.ok("restore")["changed"], [dict(id="tree.json", field="root", was="P2", now="P1")])
        self.assertEqual(self.board.accept("P1-mother")["id"], "P1-mother")

    def test_a_link_does_not_come_back_confirmed_beside_a_rival_nobody_judged(self):
        self.by_hand(lambda rows, t: t["claims"].remove(rows["C1"]))
        self.ok("add", "claim", "parent", "P1", "P5", "--role", "father", "--summary", "Someone else")
        changed, out = self.restored()
        self.assertIn(("C1", None), changed)
        self.assertEqual(self.rating("C1"), "uncertain")
        self.assertIn("is another candidate, and rivals are judged together", " ".join(out["taken_back"]))

    def test_an_approval_a_later_command_undermines_does_not_come_back(self):
        self.by_hand(lambda rows, t: rows["C1"].update(summary="Bram the king"))
        self.ok("set", "P2", "--name", "Percival Ashgrove")
        changed, out = self.restored()
        self.assertIn(("C1", "summary"), changed)
        self.assertIn("C1", out["taken_back"][0])
        self.assertEqual((self.rating("C1"), self.person("P2")["name"]), ("uncertain", "Percival Ashgrove"))


class Lost(Setup):
    """The board is gone or cannot be read. What is said can be followed, one command at a time, to a clean check."""

    def setUp(self):
        super().setUp()
        self.path = self.case.folder / "board.sqlite"
        self.held = self.path.read_bytes()

    def damages(self):
        yield "gone", self.path.unlink
        yield "empty", lambda: self.path.write_bytes(b"")
        yield "no database", lambda: self.path.write_text("Not a database, whatever its name says. " * 200)
        yield "torn", lambda: self.path.write_bytes(self.held[:4096] + b"x" * (len(self.held) - 4096))

    def said(self, *args):
        code, out, err = self.at(*args)
        self.assertEqual(code, 1, out)
        self.assertTrue(err.startswith("Refused: "), err)
        return err

    def follow(self):
        """Do what `check` says when there is no copy, by the commands in it alone. Returns every command that ran."""
        ran = []
        while self.at("check")[0]:
            told = re.search(r"Only if there is none, run: (.*)$", self.said("check"), re.M)
            self.assertTrue(told, self.said("check"))
            self.assertNotIn(told[1], ran)
            ran.append(told[1])
            if told[1].startswith("./kinsmith "):
                self.ok(*told[1].split()[1:])
            else:
                subprocess.run(told[1], shell=True, cwd=self.case.folder, capture_output=True)
        return ran

    def test_what_is_said_leads_to_a_clean_check_with_every_rating_open_again(self):
        tree, log = self.files_now()
        for name, damage in self.damages():
            with self.subTest(damage=name):
                damage()
                aside = ["mv board.sqlite board.sqlite.damaged && ./kinsmith check"]
                moved = aside if name in ("no database", "torn") else []
                self.assertEqual(self.follow(), [*moved, "./kinsmith restore"])
                self.assertEqual({c["rating"] for c in self.case.tree()["claims"]}, {"uncertain"})
                self.assertEqual({c["id"] for c in self.case.tree()["claims"]}, {"C1", "C2", "C3", "C4"})
                self.assertEqual((self.case.folder / "searches.jsonl.set-aside-1").read_text(), log)
                self.assertNotIn("fix", [s["do"] for s in self.ok("next")["steps"]])
                self.settle("P1-father", {"C1": "confirmed"})
                self.ok("check")
            for file in self.case.folder.glob("*.set-aside-*"):
                file.unlink()
            self.path.write_bytes(self.held)
            (self.case.folder / "tree.json").write_text(tree)
            (self.case.folder / "searches.jsonl").write_text(log)

    def files_now(self):
        return [(self.case.folder / name).read_text() for name in ("tree.json", "searches.jsonl")]

    def test_a_copy_of_it_put_back_is_all_it_takes(self):
        before = self.files_now()
        for name, damage in self.damages():
            with self.subTest(damage=name):
                damage()
                self.assertIn("Look for a copy of it", self.said("check"))
                self.path.write_bytes(self.held)
                self.ok("check")
                self.assertEqual(self.files_now(), before)

    def test_next_says_the_same_and_no_rating_is_opened_one_by_one(self):
        self.path.unlink()
        (step,) = self.ok("next")["steps"]
        self.assertEqual(step["do"], "fix")
        self.assertIn("board.sqlite", step["problems"][0])
        self.assertNotIn("reopen", " ".join(step["problems"]))

    def test_it_says_so_too_when_only_searches_were_accepted_and_after_another_command_ran(self):
        for task in ("P1-father", "P2-father"):
            self.ok("reopen", task, "--note", "n")
        for before in ((), ("set", "P2", "--born", "1861, England")):
            with self.subTest(before=before):
                self.path.unlink()
                if before:
                    self.at(*before)
                self.assertIn("Look for a copy of it", self.said("check"))
        self.assertEqual(self.follow(), ["./kinsmith restore"])

    def test_restore_works_when_the_searches_are_gone_as_well(self):
        for gone in (Path.unlink, lambda path: path.write_text("")):
            with self.subTest(gone=gone):
                self.path.unlink()
                gone(self.case.folder / "searches.jsonl")
                self.assertIn("./kinsmith restore", self.said("check"))
                self.ok("restore")
                self.ok("check")
                self.by_hand(lambda rows, t: rows["C1"].update(rating="confirmed", reason="As before"))

    def test_a_board_that_is_only_busy_is_not_called_damaged(self):
        with mock.patch("kinsmith.board.sqlite3.connect", side_effect=sqlite3.OperationalError("database is locked")):
            self.assertEqual(self.at("check")[2], "Could not finish: database is locked\n")

    def test_what_was_ruled_out_and_would_now_make_a_loop_has_a_way_on(self):
        ruled_out = dict(id="C5", person="P4", other="P1", rating="rejected", summary="Ada as her own forebear")
        self.by_hand(lambda rows, t: t["claims"].append(dict(rows["C3"], **ruled_out)))
        self.path.unlink()
        self.assertIn("restore", self.said("check"))
        said = self.said("restore")
        self.assertIn("C5 (Ada as her own forebear)", said)
        self.ok(*re.search(r"\./kinsmith (withdraw C5 --note WHY)", said)[1].split())
        self.ok("restore")
        self.ok("check")

    def test_a_tree_that_is_broken_as_well_is_not_taken_for_how_the_commands_left_it(self):
        self.path.unlink()
        path, tree = self.case.folder / "tree.json", self.case.tree()
        for broken in ("{", json.dumps(dict(tree, sources=[]))):
            with self.subTest(tree=broken[:20]):
                path.write_text(broken)
                self.said("check")
                self.assertIn("copy of the whole case folder", self.said("restore"))
                self.assertEqual(path.read_text(), broken)


class Pair(Setup):
    """One entry names both parents of P1, and one review confirmed both links: C1 and C2."""

    def setUp(self):
        super().setUp()
        self.ok("add", "reading", "C2", "S1", "--where", "p. 4", "--says", "and Odile", "--access", "original")
        self.ok("reopen", "P1-father", "--note", "Judge both")
        self.ok("join", "C2", "P1-father")
        self.settle("P1-father", {"C1": "confirmed", "C2": "confirmed"})
        self.ok("check")
        self.start = {p: p.read_bytes() for p in self.case.folder.rglob("*") if p.is_file()}

    def ratings(self):
        return {c["id"]: c["rating"] for c in self.case.tree()["claims"]}

    def again(self):
        """Back to the start, so that the next case is this one's twin."""
        for path in [p for p in self.case.folder.rglob("*") if p.is_file() and p not in self.start]:
            path.unlink()
        for path, data in self.start.items():
            path.write_bytes(data)

    @staticmethod
    def lower(key, rating="uncertain"):
        return lambda rows, t: rows[key].update(rating=rating, reason="By hand")


class Together(Pair):
    """What was judged from one record stands and falls together."""

    def test_a_link_that_was_lowered_by_hand_is_named_and_the_other_one_stands_or_falls_with_it(self):
        for rating in ("uncertain", "family"):
            self.by_hand(self.lower("C1", rating))
            code, _, said = self.at("check")
            self.assertEqual(code, 1, said)
            self.assertIn(f"C1: changed since its signed review in P1-father, and rated {rating}", said)
            self.assertNotIn("C2:", said)
            self.again()
        self.by_hand(self.lower("C1"))
        self.ok("restore")
        self.assertEqual((self.rating("C1"), self.rating("C2")), ("confirmed", "confirmed"))
        self.by_hand(self.lower("C1"))
        self.ok("reopen", "C2", "--note", "Look again")
        self.ok("check")
        self.assertEqual((self.rating("C1"), self.rating("C2")), ("uncertain", "uncertain"))

    def test_a_link_that_was_changed_by_hand_still_takes_the_other_one_with_it(self):
        for change in (
            self.lower("C1"),
            lambda rows, t: rows["C1"]["evidence"][0].update(source="S3"),  # the board still knows the true one
            lambda rows, t: rows["C1"].update(evidence=[], rating="uncertain"),
        ):
            for command in (("withdraw", "C1"), ("reopen", "C1")):
                self.by_hand(change)
                out = self.ok(*command, "--note", "The wrong man")
                self.assertIn("C2 (Odile is the mother of Ada)", " ".join(out["taken_back"]))
                self.assertEqual(self.rating("C2"), "uncertain")
                self.ok("check")
                self.again()
        self.by_hand(lambda rows, t: t["claims"].remove(rows["C1"]))
        self.ok("reopen", "C1", "--note", "The wrong man")
        self.assertEqual(self.rating("C2"), "uncertain")

    def test_a_command_says_that_it_took_back_a_link_which_a_hand_had_lowered_or_deleted(self):
        """C2 is taken back by a command, and C1 falls with it. tree.json no longer shows C1 as judged, so nothing
        changes there, and the command still has to say that the review of C1 is over."""
        for change in (self.lower("C1"), lambda rows, t: t["claims"].remove(rows["C1"])):
            self.by_hand(change)
            out = self.ok("reopen", "C2", "--note", "The wrong woman")
            self.assertIn("C1 (Bram is the father of Ada) has to be reviewed again", " ".join(out["taken_back"]))
            self.again()
        self.by_hand(self.lower("C1"))
        out = self.ok("withdraw", "S1", "--note", "A forgery")  # the record of both links
        self.assertIn("C1 (Bram is the father of Ada) has to be reviewed again", out["taken_back"])

    def test_another_command_leaves_it_for_check_to_say(self):
        self.by_hand(self.lower("C1"))
        out = self.ok("add", "person", "Wenna Quillfeather")
        self.assertNotIn("taken_back", out)
        self.assertIn("C1: changed since its signed review in P1-father, and rated uncertain", self.at("check")[2])
        self.ok("restore")
        self.assertEqual((self.rating("C1"), self.rating("C2")), ("confirmed", "confirmed"))

    # Ada as the father of the man recorded as hers, and as the father of his father
    OPPOSITE = tuple(
        ("add", "claim", "parent", child, "P1", "--role", "father", "--summary", "It is the other way round")
        for child in ("P2", "P4")
    )

    def test_a_link_that_was_deleted_and_has_no_place_any_more_takes_the_other_one_with_it(self):
        for command in self.OPPOSITE:
            for way in (("restore",), ("reopen", "C1", "--note", "n"), ("reopen", "P1-father", "--note", "n")):
                with self.subTest(child=command[3], way=way[:2]):
                    self.by_hand(lambda rows, t: t["claims"].remove(rows["C1"]))
                    self.ok(*command)
                    self.assertIn("C1: judged in P1-father and no longer in the tree", self.at("check")[2])
                    said = " ".join(self.ok(*way)["taken_back"])
                    self.ok("check")
                    self.assertEqual(self.rating("C2"), "uncertain")
                    self.assertIn("C2 (Odile is the mother of Ada) has to be reviewed again", said)
                    self.assertEqual("the same record as C1" in said, way[-3:-2] != ("P1-father",), said)
                self.again()

    def test_when_a_hand_took_both_out_or_down_and_one_is_opened_again_neither_comes_back_confirmed(self):
        def out(rows, t, *keys):
            t["claims"] = [c for c in t["claims"] if c["id"] not in keys]

        for key, other in (("C1", "C2"), ("C2", "C1")):
            for edit, change in (
                ("both out", lambda rows, t, key=key, other=other: out(rows, t, key, other)),
                (
                    "lowered and out",
                    lambda rows, t, key=key, other=other: (self.lower(key)(rows, t), out(rows, t, other)),
                ),
                (
                    "out and lowered",
                    lambda rows, t, key=key, other=other: (self.lower(other)(rows, t), out(rows, t, key)),
                ),
            ):
                for command in (("reopen", key), ("withdraw", key)):
                    with self.subTest(command=command, edit=edit):
                        self.by_hand(change)
                        if self.at(*command, "--note", "n")[0]:
                            self.ok("restore")
                            self.ok(*command, "--note", "n")
                        if self.at("check")[0]:
                            self.ok("restore")
                        self.ok("check")
                        self.assertEqual(self.ratings().get(other), "uncertain")
                    self.again()

    def test_so_does_one_that_was_judged_before_the_board_kept_what_it_rested_on(self):
        with closing(sqlite3.connect(self.case.folder / "board.sqlite")) as db, db:
            for claim, data in db.execute("SELECT claim, data FROM seen").fetchall():
                old = {key: value for key, value in json.loads(data).items() if key != "rests"}
                db.execute("UPDATE seen SET data = ? WHERE claim = ?", (json.dumps(old), claim))
        self.by_hand(lambda rows, t: t["claims"].remove(rows["C1"]))
        self.ok(*self.OPPOSITE[0])
        self.ok("restore")
        self.ok("check")
        self.assertEqual(self.rating("C2"), "uncertain")

    def test_a_twin_that_was_edited_by_hand_and_restored_has_no_rating_the_other_has_not(self):
        """The same command in two cases. In one of them the tree was edited by hand first, and restored after.

        A link that the untouched twin refuses is added there the ordinary way: C1 is withdrawn first.
        """
        edits = {
            "nothing": lambda rows, t: None,
            "a reading reworded": lambda rows, t: rows["C1"]["evidence"][0].update(where="p. 4, line 2"),
            "a reading gone": lambda rows, t: rows["C1"].update(evidence=[]),
            "a link gone": lambda rows, t: t["claims"].remove(rows["C1"]),
            "the father lowered": self.lower("C1"),
            "the father ruled out": self.lower("C1", "rejected"),
            "the mother lowered": self.lower("C2"),
        }
        commands = (
            ("set", "P2", "--name", "Abel Kimber"),
            ("set", "P3", "--name", "Lark Penrose"),
            ("withdraw", "C1", "--note", "n"),
            ("withdraw", "S1", "--note", "n"),
            ("reopen", "C2", "--note", "n"),
            ("correct", "S1", "--citation", "Another register"),
            ("add", "claim", "parent", "P1", "P5", "--role", "father", "--summary", "Another man"),
            *self.OPPOSITE,
        )
        for command in commands:
            plain = None
            for edit, change in edits.items():
                with self.subTest(command=command[:2], edit=edit):
                    self.by_hand(change)
                    refused = self.at(*command)[0]
                    if self.at("check")[0] and self.at("restore")[0]:
                        self.ok("withdraw", "C1", "--note", "It is the other way round")  # one of the ways it names
                        if self.at("check")[0]:
                            self.ok("restore")
                    if refused and self.at(*command)[0]:
                        self.assertIn(command, self.OPPOSITE)
                        self.ok("withdraw", "C1", "--note", "It is the other way round")
                        self.ok(*command)
                    self.ok("check")
                    found = {key: rating for key, rating in self.ratings().items() if rating != "uncertain"}
                    plain = found if plain is None else plain
                    self.assertEqual(found, plain)
                self.again()

    def test_a_loop_that_stops_a_restore_names_the_links_that_make_it(self):
        self.by_hand(self.lower("C1", "rejected"))
        new = self.ok("add", "claim", "parent", "P2", "P1", "--role", "mother", "--summary", "A slip")["id"]
        said = self.at("restore")[2]
        self.assertIn("P1: is their own ancestor if C1 counts again", said)
        self.assertIn(f"{new} (A slip) and C1 (Bram is the father of Ada) cannot both be true", said)
        self.assertIn(f"./kinsmith withdraw {new} --note WHY, or ./kinsmith withdraw C1 --note WHY", said)
        self.ok("withdraw", new, "--note", "A slip")
        self.ok("restore")
        self.ok("check")
        self.assertEqual((self.rating("C1"), self.rating("C2")), ("uncertain", "uncertain"))

    def test_what_was_deleted_by_hand_does_not_give_its_number_to_something_new(self):
        last = self.case.tree()["claims"][-1]["id"]
        self.by_hand(lambda rows, t: t["claims"].remove(rows[last]))
        self.by_hand(
            lambda rows, t: t["people"].append({"id": "P9", "name": "Wenna", "aliases": [], "life": "unknown"})
        )
        new = self.ok("add", "claim", "fact", "P2", "--event", "burial", "--summary", "Buried")["id"]
        self.assertNotEqual(new, last)
        self.assertIn(f"{last}: judged in", self.at("check")[2])
        self.ok("restore")
        self.assertEqual({last, new} - {c["id"] for c in self.case.tree()["claims"]}, set())
        self.assertEqual(self.ok("add", "person", "Lark Penrose")["id"], "P10")


class AfterAReadingWasWithdrawn(Together):
    """The same, where a reading of each link was withdrawn before the review. That is no withdrawal of the link."""

    def setUp(self):
        super().setUp()
        against = ("--where", "clause 5", "--says", "No Ada here", "--access", "copy", "--stance", "contradicts")
        for key, place in (("C1", "2"), ("C2", "3")):
            self.ok("add", "reading", key, "S3", *against)
            self.ok("withdraw", key, "--reading", place, "--note", "The will means another Ada")
        self.ok("join", "C2", "P1-father")
        self.settle("P1-father", {"C1": "confirmed", "C2": "confirmed"})
        self.ok("check")
        self.start = {p: p.read_bytes() for p in self.case.folder.rglob("*") if p.is_file()}

    def test_a_link_that_is_gone_can_be_put_back_or_taken_out_for_good_as_check_says(self):
        self.by_hand(lambda rows, t: t["claims"].remove(rows["C1"]))
        out = "take it out for good with: ./kinsmith reopen C1 --note WHY"
        self.assertIn(f"Put it back with: ./kinsmith restore, or {out}", self.at("check")[2])
        self.ok("reopen", "C1", "--note", "Another family")
        self.ok("check")
        self.assertIn("C1", [row["id"] for row in self.case.tree()["withdrawn"] if "source" not in row["was"]])

    def test_a_link_that_was_deleted_by_hand_comes_back_whatever_ran_since(self):
        for command in (
            ("add", "source", "Census 1891"),
            ("add", "person", "Wenna Quillfeather"),
            ("set", "P4", "--born", "1830, England"),
            ("answer", "P1", "--born", "1889, Nether Sallow, England"),
            ("correct", "S3", "--citation", "Will of Tobias Quillfeather, 1891"),
        ):
            with self.subTest(command=command[:2]):
                self.by_hand(lambda rows, t: t["claims"].remove(rows["C1"]))
                self.ok(*command)
                self.assertIn("C1: judged in P1-father and no longer in the tree", self.at("check")[2])
                self.ok("restore")
                self.ok("check")
                self.assertEqual(self.ratings().get("C1"), "confirmed")
            self.again()

    def test_one_that_cannot_come_back_is_listed_as_withdrawn_beside_its_reading(self):
        self.by_hand(lambda rows, t: t["claims"].remove(rows["C1"]))
        self.ok(*self.OPPOSITE[0])
        self.ok("restore")
        self.ok("check")
        listed = [gone["was"] for gone in self.case.tree()["withdrawn"] if gone["id"] == "C1"]
        self.assertEqual(["a reading" if "source" in was else "the link" for was in listed], ["a reading", "the link"])


class Standing(Pair):
    """A link is confirmed where its signed review, the board's copy of the tree and the tree all say so."""

    def split(self):
        """Links that stand in the tree with a signed review, and that the board's copy holds without a judgment."""
        with closing(sqlite3.connect(self.case.folder / "board.sqlite")) as db:
            signed = {key for (key,) in db.execute("SELECT claim FROM decision")}
            (kept,) = db.execute("SELECT data FROM kept WHERE name = 'tree.json'").fetchone()
        unjudged = {c["id"] for c in json.loads(kept)["claims"] if c["rating"] not in ("confirmed", "rejected")}
        return sorted(unjudged & signed & {key for key, rating in self.ratings().items() if rating == "confirmed"})

    def alone(self):
        ratings = self.ratings()
        return (ratings.get("C1") == "confirmed") != (ratings.get("C2") == "confirmed")

    def put_right(self, choice=0):
        """Do only what is printed until `check` passes: `restore`, and the step that `restore` prints."""
        for _ in range(6):
            if not self.at("check")[0]:
                return
            code, out, said = self.at("restore")
            ways = re.findall(r"\./kinsmith (withdraw \S+) --note WHY", out + said)
            self.assertTrue(not code or ways, said)
            if ways:
                self.ok(*ways[min(choice, len(ways) - 1)].split(), "--note", "It is the other way round")
        self.ok("check")

    def test_a_record_that_a_hand_moved_does_not_hide_the_other_link_from_a_command(self):
        """S1 is made a copy of the will by hand, so in the tree the two links no longer cite one record."""
        against = ("--where", "p. 5", "--says", "No Bram here", "--access", "original", "--stance", "contradicts")
        for edit, change in (
            ("lowered", self.lower("C1")),
            ("deleted", lambda rows, t: t["claims"].remove(rows["C1"])),
        ):
            for command in (
                ("reopen", "C1", "--note", "n"),
                ("reopen", "P1-father", "--note", "n"),
                ("withdraw", "C1", "--note", "n"),
                ("correct", "C1", "--reading", "1", "--says", "Ada, dau. of Bram"),
                ("add", "reading", "C1", "S3", *against),
            ):
                with self.subTest(edit=edit, command=command[:2]):
                    self.by_hand(lambda rows, t, change=change: (rows["S1"].update(copy_of="S3"), change(rows, t)))
                    self.at(*command)
                    self.assertEqual(self.split(), [])
                    self.put_right()
                    self.assertFalse(self.alone(), self.ratings())
                self.again()

    def test_a_judgment_that_a_hand_lowered_does_not_pass_and_returns_as_it_was_signed(self):
        """Both links were lowered by hand, and `check` names both. Then one is put back as it was signed."""
        signed = self.case.tree()
        self.by_hand(lambda rows, t: (self.lower("C1")(rows, t), self.lower("C2")(rows, t)))
        said = self.at("check")[2]
        for key in ("C1", "C2"):
            self.assertIn(f"{key}: changed since its signed review in ", said)
        self.by_hand(lambda rows, t: rows["C2"].update(next(c for c in signed["claims"] if c["id"] == "C2")))
        self.assertEqual(self.split(), [])
        code, _, said = self.at("check")
        self.assertEqual(code, 1, said)
        self.assertNotIn("C2:", said)
        self.put_right()
        self.assertEqual((self.rating("C1"), self.rating("C2")), ("confirmed", "confirmed"))
        self.assertEqual(self.case.tree()["claims"], signed["claims"])

    def test_one_fault_of_a_link_does_not_hide_a_second_one_from_the_copy_on_the_board(self):
        """S1 is reworded by hand and then by a command, so both links are known to have lapsed. Then a hand puts the
        old words back and lowers C1. C2 is as it was signed again, and stands alone."""
        old = self.case.tree()
        for command in (
            ("add", "source", "Census 1891"),
            ("set", "P4", "--name", "Tobias Kimber"),
            ("reopen", "C3", "--note", "n"),
            ("correct", "S3", "--citation", "Will of Tobias Quillfeather, 1891"),
        ):
            with self.subTest(command=command[:2]):
                self.by_hand(lambda rows, t: rows["S1"].update(citation="By hand"))
                self.ok("correct", "S1", "--citation", "By a command")
                (self.case.folder / "tree.json").write_text(json.dumps(old))
                self.by_hand(self.lower("C1"))
                self.assertIn(
                    "C1: changed since its signed review in P1-father, and rated uncertain", self.at("check")[2]
                )
                self.ok(*command)
                self.assertEqual(self.split(), [])
                self.put_right()
                self.assertFalse(self.alone(), self.ratings())
            self.again()

    def test_a_record_that_a_command_moved_does_not_hide_the_other_link_either(self):
        """C2 has lapsed, so the command leaves it for `check`. S1 becomes a copy, and C1 falls for that."""
        page = self.case.folder / "tree.json"
        before = page.read_text()
        self.by_hand(lambda rows, t: rows["P3"].update(name="Odile Typed"))
        self.assertIn("C2: changed since its signed review", self.at("check")[2])
        self.ok("correct", "S1", "--copy-of", "S3")
        self.assertEqual(self.ratings()["C1"], "uncertain")
        page.write_text(before)  # by hand, as it all was
        self.put_right()
        self.assertFalse(self.alone(), self.ratings())

    def test_a_link_with_no_row_left_anywhere_still_takes_the_other_one_down(self):
        """C1 is deleted by hand, and a command adds a link that leaves it no place in the board's copy either."""
        self.by_hand(lambda rows, t: t["claims"].remove(rows["C1"]))
        self.ok("add", "claim", "parent", "P2", "P1", "--role", "father", "--summary", "The other way round")
        self.by_hand(lambda rows, t: t["claims"].remove(rows["C2"]))
        self.ok("reopen", "C1", "--note", "It was the other way round")
        self.put_right()
        self.assertNotEqual(self.ratings().get("C2"), "confirmed")

    def test_a_loop_and_a_tree_that_is_broken_as_well_still_have_a_printed_way_on(self):
        """`restore` cannot finish before the owner says which link is wrong, and no command runs on a broken tree."""
        for choice in (0, 1):
            with self.subTest(choice=choice):
                self.by_hand(self.lower("C1", "rejected"))
                self.ok("add", "claim", "parent", "P2", "P1", "--role", "father", "--summary", "The other way round")
                self.by_hand(lambda rows, t: t["sources"].remove(rows["S1"]))  # its readings are left
                self.assertIn("unknown source S1", self.at("check")[2])
                self.put_right(choice)
                self.assertEqual(self.split(), [])
                self.assertFalse(self.alone(), self.ratings())
            self.again()

    def test_what_it_could_put_back_is_put_back_and_the_rest_is_said(self):
        self.by_hand(self.lower("C1", "rejected"))
        new = self.ok("add", "claim", "parent", "P2", "P1", "--role", "father", "--summary", "The other way round")
        self.by_hand(lambda rows, t: t["sources"].remove(rows["S1"]))
        out = self.ok("restore")
        self.assertEqual([row["id"] for row in out["changed"]], ["S1"])
        self.assertIn("P1: is their own ancestor if C1 counts again", out["left_to_do"])
        self.assertIn(
            f"./kinsmith withdraw {new['id']} --note WHY, or ./kinsmith withdraw C1 --note WHY", out["left_to_do"]
        )
        self.assertNotIn("taken_back", out)
        self.assertEqual(self.ratings()["C1"], "rejected")
        self.assertIn("C1: changed since its signed review", self.at("check")[2])
        self.assertIn("P1: is their own ancestor if C1 counts again", self.at("restore")[2])  # as with a sound file


class JudgedApart(Standing):
    """The same, where each of the two links was confirmed by a review of its own."""

    def setUp(self):
        Setup.setUp(self)
        self.ok("add", "reading", "C2", "S1", "--where", "p. 4", "--says", "and Odile", "--access", "original")
        self.settle("P1-mother", {"C2": "confirmed"})
        self.ok("check")
        self.start = {p: p.read_bytes() for p in self.case.folder.rglob("*") if p.is_file()}

    def test_a_second_row_that_says_the_same_does_not_leave_the_other_link_standing(self):
        def twice(rows, t):
            rows["C1"].update(rating="rejected", reason="Obvious")
            t["claims"].append(dict(json.loads(json.dumps(rows["C1"])), id="C92"))

        for child in ("P2", "P4"):
            with self.subTest(child=child):
                self.by_hand(twice)
                self.ok("add", "claim", "parent", child, "P1", "--role", "father", "--summary", "The other way round")
                self.put_right()
                self.assertEqual(self.split(), [])
                self.assertFalse(self.alone(), self.ratings())
            self.again()


class OlderFile(Setup):
    """A judged claim and its rating change by a command and by nothing else.

    An agent writes back the tree.json it read an hour ago, an editor saves an old buffer, a folder syncs the wrong
    way: the file is older than the reviews, and none of them may go with it.
    """

    AGES = ("before the record", "before the readings", "before the reviews", "between the reviews")
    BETWEEN = ((), ("check",), ("next",), ("page",), ("add", "source", "Another register"))

    def setUp(self):
        super().setUp()
        self.ok("add", "person", "Hester Kimber", "--life", "deceased")
        mother = ("--role", "mother", "--summary", "Hester is the mother of Bram")
        self.hers = self.ok("add", "claim", "parent", "P2", "P6", *mother)["id"]
        self.page = self.case.folder / "tree.json"
        self.start = {p: p.read_bytes() for p in self.case.folder.rglob("*") if p.is_file()}

    def again(self):
        for path in [p for p in self.case.folder.rglob("*") if p.is_file() and p not in self.start]:
            path.unlink()
        for path, data in self.start.items():
            path.write_bytes(data)

    def judged(self, task, ratings, named):
        search = dict(result="found", sources=[self.record]) if named else {}
        card = self.handed_in(task, ratings, **search)
        self.board.review(task, "lou", "pass", card["signature"], opened(self.case), "It says so")
        self.board.accept(task)

    def grown(self, named=True):
        """Both mothers are read in a new record and confirmed by two reviews. Returns tree.json at four ages."""
        ages = {"before the record": self.page.read_text()}
        self.record = self.ok("add", "source", "Baptisms 1860")["id"]
        ages["before the readings"] = self.page.read_text()
        for key in ("C2", self.hers):
            self.ok("add", "reading", key, self.record, "--where", "entry 2", "--says", "her child", "--access", "copy")
        ages["before the reviews"] = self.page.read_text()
        self.judged("P1-mother", {"C2": "confirmed"}, named)
        ages["between the reviews"] = self.page.read_text()
        self.judged("P2-mother", {self.hers: "confirmed"}, named)
        self.ok("check")
        return ages

    def lowered(self, old):
        """The judged claims that the older file holds otherwise than the tree does now, or not at all."""
        rows = {c["id"]: c for c in json.loads(old)["claims"]}
        return [c["id"] for c in self.case.tree()["claims"] if c["review"] and rows.get(c["id"]) != c]

    def test_check_names_every_judged_claim_that_an_older_file_lowered_and_both_ways_on(self):
        for age in self.AGES:
            with self.subTest(age=age):
                old = self.grown()[age]
                lowered = self.lowered(old)
                self.assertIn(self.hers, lowered)
                self.page.write_text(old)
                code, _, said = self.at("check")
                self.assertEqual(code, 1, said)
                for key in lowered:
                    self.assertIn(f"  {key}: ", said)
                    again = f"have it reviewed again with: ./kinsmith reopen {key} --note WHY"
                    self.assertIn(f"Put it back with: ./kinsmith restore, or {again}", said)
            self.again()

    def test_restore_brings_back_all_that_an_older_file_took_whatever_ran_since(self):
        for named in (True, False):
            for age in self.AGES:
                for between in self.BETWEEN:
                    with self.subTest(named=named, age=age, between=between[:1]):
                        old, good = self.grown(named)[age], self.case.tree()
                        self.page.write_text(old)
                        self.at(*between or ("questions",))
                        self.ok("restore")
                        now = self.case.tree()
                        self.assertEqual(now["claims"], good["claims"])
                        self.assertEqual([s for s in now["sources"] if s in good["sources"]], good["sources"])
                        self.ok("check")
                    self.again()

    def test_the_right_file_put_back_by_hand_is_right_again(self):
        for age in self.AGES:
            with self.subTest(age=age):
                old, good = self.grown()[age], self.page.read_text()
                self.page.write_text(old)
                self.at("check")
                self.page.write_text(good)
                self.ok("check")
                self.assertEqual((self.rating("C2"), self.rating(self.hers)), ("confirmed", "confirmed"))
            self.again()

    def test_a_file_with_every_link_made_uncertain_loses_no_review(self):
        self.grown()
        good = self.case.tree()
        self.by_hand(lambda rows, t: [c.update(rating="uncertain", review=None) for c in t["claims"]])
        code, _, said = self.at("check")
        self.assertEqual(code, 1, said)
        for claim in good["claims"]:
            self.assertIn(f"  {claim['id']}: changed since its signed review", said)
        self.ok("restore")
        self.assertEqual(self.case.tree()["claims"], good["claims"])
        self.ok("check")

    def test_a_judged_link_is_lowered_for_good_by_reopening_it(self):
        self.grown()
        self.by_hand(lambda rows, t: rows["C2"].update(rating="uncertain", review=None))
        self.assertEqual(self.at("check")[0], 1)
        self.ok("reopen", "C2", "--note", "The entry names another Ada")
        self.ok("check")
        self.assertEqual((self.rating("C2"), self.rating(self.hers)), ("uncertain", "confirmed"))
        self.assertEqual(self.at("restore")[0], 1)  # nothing is left to put back


class Numbers(Setup):
    """A number belongs to one thing for good, or a search that names it would point to something else."""

    def searched(self, source, **more):
        """A search accepted into the log that names this source. No claim cites it."""
        card = self.handed_in("P1-mother", {"C2": "uncertain"}, result="found", sources=[source], **more)
        self.board.review("P1-mother", "lou", "pass", card["signature"], opened(self.case), "It says so")
        self.board.accept("P1-mother")
        return self.case.log()[-1]["id"]

    def citations(self):
        return {s["id"]: s["citation"] for s in self.case.tree()["sources"]}

    def test_a_source_that_a_search_names_cannot_go_unnoticed_or_give_its_number_away(self):
        key = self.ok("add", "source", "Nether Sallow marriages, 1885")["id"]
        search = self.searched(key)
        self.ok("check")
        self.by_hand(lambda rows, t: t["sources"].remove(rows[key]))
        code, _, said = self.at("check")
        self.assertEqual(code, 1)
        self.assertIn(f"{key}: search {search} names it and it is no longer in the tree", said)
        self.assertIn("./kinsmith restore", said)
        self.assertNotEqual(self.ok("add", "source", "Parish magazine, 1950")["id"], key)
        self.ok("restore")
        self.ok("check")
        self.assertEqual(self.citations()[key], "Nether Sallow marriages, 1885")
        self.ok("withdraw", key, "--note", "The wrong parish")
        self.ok("check")

    def test_so_it_is_with_a_claim(self):
        """One that nobody judged. A judged one is missed already."""
        said = ("--event", "burial", "--summary", "Buried")
        key = self.ok("add", "claim", "fact", "P2", *said)["id"]
        search = self.searched("S3", claims=["C2", key])
        self.by_hand(lambda rows, t: t["claims"].remove(rows[key]))
        self.assertIn(f"{key}: search {search} names it", self.at("check")[2])
        self.assertNotEqual(self.ok("add", "claim", "fact", "P3", *said)["id"], key)
        self.ok("restore")
        self.ok("check")
        self.assertEqual(next(c for c in self.case.tree()["claims"] if c["id"] == key)["person"], "P2")

    def test_so_it_is_with_a_claim_that_had_a_reading_withdrawn(self):
        key = self.ok("add", "claim", "fact", "P2", "--event", "burial", "--summary", "Buried")["id"]
        self.ok("add", "reading", key, "S3", "--where", "clause 1", "--says", "to be buried", "--access", "original")
        self.ok("withdraw", key, "--reading", "1", "--note", "Another man's will")
        search = self.searched("S3", claims=["C2", key])
        self.by_hand(lambda rows, t: t["claims"].remove(rows[key]))
        self.assertIn(f"{key}: search {search} names it", self.at("check")[2])
        self.ok("restore")
        self.ok("check")
        self.assertEqual(next(c for c in self.case.tree()["claims"] if c["id"] == key)["person"], "P2")

    def test_what_no_copy_holds_any_more_is_listed_as_withdrawn(self):
        """A case in which it was deleted before `check` looked for it."""
        key = self.ok("add", "source", "Nether Sallow marriages, 1885")["id"]
        self.searched(key)
        self.by_hand(lambda rows, t: t["sources"].remove(rows[key]))
        with closing(sqlite3.connect(self.case.folder / "board.sqlite")) as db, db:
            db.execute("UPDATE kept SET data = ? WHERE name = 'tree.json'", (json.dumps(self.case.tree()),))
            db.execute("DELETE FROM kept WHERE name = 'numbers'")
        self.assertEqual(self.at("check")[0], 1)
        self.assertNotEqual(self.ok("add", "source", "Parish magazine, 1950")["id"], key)
        out = self.ok("restore")
        self.assertIn(key, json.dumps(out["changed"]))
        self.ok("check")
        self.assertEqual([w["id"] for w in self.case.tree()["withdrawn"]], [key])

    def test_no_number_is_given_twice_though_nothing_names_it(self):
        for group, command in (
            ("people", ("add", "person", "Wenna Quillfeather")),
            ("sources", ("add", "source", "Parish magazine, 1950")),
            ("claims", ("add", "claim", "fact", "P2", "--event", "burial", "--summary", "Buried")),
        ):
            with self.subTest(group=group):
                key = self.ok(*command)["id"]
                self.by_hand(lambda rows, t, key=key, group=group: t[group].remove(rows[key]))
                self.ok("check")
                self.ok("set", "P2", "--born", "1861, England")  # the hand edit counts from here on
                self.assertNotEqual(self.ok(*command)["id"], key)


class Damaged(Pair):
    """Something the board keeps is half gone or makes no sense. That gets plain words, never a traceback."""

    NO_COPY = "There is no earlier version of {} to put back"
    TREES = ("", "null", "[]", "{}", '{"people": [{"id": "P1"')
    LOGS = ("", "null", "{}", "[{}]", '[{"id"')
    SEEN = ("", "null", "{}", '{"peo', '{"people": [], "sources": [], "rests": 3}', '{"people": [{}], "sources": []}')
    OTHERS = {"numbers": ("", '["P4"', '{"a": 1}', '["x", 3]', "null"), "root": ("", '"P', "[]", "3")}

    def kept(self, name, text=None):
        """What the board keeps under this name, or put this there instead."""
        with closing(sqlite3.connect(self.case.folder / "board.sqlite")) as db, db:
            if text is not None:
                db.execute("INSERT OR REPLACE INTO kept VALUES (?, ?)", (name, text))
            return db.execute("SELECT data FROM kept WHERE name = ?", (name,)).fetchone()[0]

    def seen(self, text):
        with closing(sqlite3.connect(self.case.folder / "board.sqlite")) as db, db:
            db.execute("UPDATE seen SET data = ?", (text,))

    def trees(self):
        """Copies of the tree with one part gone."""
        yield from self.TREES
        tree = json.loads(self.kept("tree.json"))
        for part in ("people", "sources", "claims", "format", "root"):
            yield json.dumps({k: v for k, v in tree.items() if k != part})
        for group, field in (("people", "life"), ("sources", "citation"), ("claims", "rating"), ("claims", "evidence")):
            yield json.dumps(dict(tree, **{group: [{k: v for k, v in r.items() if k != field} for r in tree[group]]}))
        yield json.dumps(dict(tree, claims=[dict(c, evidence=[{}]) for c in tree["claims"]]))
        yield json.dumps(dict(tree, withdrawn=["C9"]))

    def test_no_command_ends_in_a_traceback(self):
        damages = [(self.kept, "tree.json", text) for text in self.trees()]
        damages += [(self.kept, "searches.jsonl", text) for text in self.LOGS]
        damages += [(self.kept, name, text) for name, texts in self.OTHERS.items() for text in texts]
        damages += [(self.seen, text) for text in self.SEEN]
        for damage, *given in damages:
            for edit in (None, lambda rows, t: t["claims"].remove(rows["C1"])):
                for args in (
                    ("check",),
                    ("next",),
                    ("set", "P2", "--born", "1861, England"),
                    ("reopen", "P1-father", "--note", "n"),
                    ("withdraw", "S1", "--note", "n"),
                    ("restore",),
                ):
                    with self.subTest(given=[g[:60] for g in given], edited=bool(edit), args=args):
                        if edit:
                            self.by_hand(edit)
                        damage(*given)
                        code, _, said = self.at(*args)
                        self.assertTrue(not code or said.startswith("Refused: "), said)
                    self.again()

    def test_half_a_copy_of_the_tree_is_no_copy_until_the_next_check_that_passes(self):
        for text in self.trees():
            with self.subTest(text=text[:60]):
                self.by_hand(lambda rows, t: rows["C1"].update(summary="Bram the king"))
                edited = (self.case.folder / "tree.json").read_bytes()
                self.kept("tree.json", text)
                self.assertIn(self.NO_COPY.format("tree.json"), self.at("restore")[2])
                self.assertEqual((self.case.folder / "tree.json").read_bytes(), edited)
                self.again()
                self.kept("tree.json", text)
                self.ok("check")
                self.by_hand(lambda rows, t: rows["C1"].update(summary="Bram the king"))
                self.ok("restore")
                self.ok("check")
                self.assertEqual(self.ratings()["C1"], "confirmed")
            self.again()

    def test_a_log_that_was_not_accepted_is_never_put_back(self):
        log = json.loads(self.kept("searches.jsonl"))
        path = self.case.folder / "searches.jsonl"
        for text in (*self.LOGS, json.dumps(log[:-1]), json.dumps([dict(e, note="Changed") for e in log])):
            with self.subTest(text=text[:60]):
                self.kept("searches.jsonl", text)
                self.ok("check")
                self.assertEqual(json.loads(self.kept("searches.jsonl")), log)
                path.write_text("")
                self.kept("searches.jsonl", text)
                self.assertIn(self.NO_COPY.format("searches.jsonl"), self.at("restore")[2])
                self.assertEqual(path.read_text(), "")
            self.again()

    def test_a_review_that_can_no_longer_be_read_backs_nothing(self):
        for text in self.SEEN:
            again = [("reopen", place, "--note", "n") for place in ("P1-father", "P2-father")]
            for commands in ([("restore",)], again):
                with self.subTest(text=text, commands=commands):
                    self.seen(text)
                    for before in ((), ("set", "P4", "--born", "1830, England")):
                        if before:
                            self.ok(*before)
                        code, _, said = self.at("check")
                        self.assertEqual(code, 1)
                        for key in ("C1", "C2"):
                            self.assertIn(
                                f"{key}: what was seen in its signed review in P1-father cannot be read", said
                            )
                            self.assertIn(f"./kinsmith reopen {key}", said)
                    for args in commands:
                        self.ok(*args)
                    self.ok("check")
                    self.assertEqual({self.ratings()[k] for k in ("C1", "C2", "C3", "C4")}, {"uncertain"})
                self.again()

    def test_the_starting_person_is_still_looked_after(self):
        for text in self.OTHERS["root"]:
            with self.subTest(text=text):
                self.kept("root", text)
                self.by_hand(lambda rows, t: t.update(root="P2"))
                self.assertIn("the starting person was P1 and is now P2", self.at("check")[2])
                self.ok("restore")
                self.ok("check")
                self.assertEqual(json.loads(self.kept("root")), "P1")
            self.again()

    def test_a_lost_copy_does_not_settle_what_an_older_judgment_rested_on(self):
        def older(db):
            for key, data in db.execute("SELECT claim, data FROM seen").fetchall():
                seen = {k: v for k, v in json.loads(data).items() if k != "rests"}
                db.execute("UPDATE seen SET data = ? WHERE claim = ?", (json.dumps(seen), key))

        with closing(sqlite3.connect(self.case.folder / "board.sqlite")) as db, db:
            older(db)
            db.execute("DELETE FROM kept WHERE name = 'tree.json'")
        self.ok("set", "P4", "--born", "1830, England")
        self.by_hand(lambda rows, t: t["claims"].remove(rows["C1"]))
        self.ok("reopen", "C1", "--note", "n")
        self.assertEqual(self.ratings()["C2"], "uncertain")
