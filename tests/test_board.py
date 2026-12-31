import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

from kinsmith import coverage, steps
from kinsmith.board import Board
from kinsmith.case import Case, Refused, new_entries
from kinsmith.cli import plan
from tests.family import opened, tree

DATA = coverage.load(Path(__file__).parent / "records.json")


class Setup(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.now = 1_800_000_000
        self.case = Case.create(Path(temp.name) / "mine", "Mine", "Ada Quillfeather")
        self.case.write_tree(tree())
        self.board = Board(self.case, clock=lambda: self.now)

    def fill(self, card, ratings, **search):
        """Do the work a researcher would do in the folder the board handed out."""
        folder = self.case.folder / "work" / card["folder"]
        (folder / "research.md").write_text((folder / "research.md").read_text() + "\nRead the entry itself.\n")
        rows = json.loads((folder / "attempts.json").read_text())
        words = ("query", "locator", "finding", "alternative", "limit", "next")
        rows[0].update({k: f"{k} for {card['folder']}" for k in words})
        rows[0].update(read="original", result="absent", check="The entry above was plain to read")
        rows[0].update(search)
        (folder / "attempts.json").write_text(json.dumps(rows))
        (folder / "judgments.json").write_text(
            json.dumps({k: {"rating": v, "reason": "The entry names both of them"} for k, v in ratings.items()})
        )

    def submitted(self, task="P1-father", ratings=None):
        card = self.board.take("kit", task)
        self.fill(card, {"C1": "confirmed"} if ratings is None else ratings)
        return self.board.submit(task, "kit")

    def reviewed(self, *args, **kw):
        card = self.submitted(*args, **kw)
        said = opened(self.case)
        return self.board.review(card["id"], "lou", "pass", card["signature"], said, "Names and roles agree")

    def rating(self, key):
        return next(c for c in self.case.tree()["claims"] if c["id"] == key)["rating"]

    def read_the_baptism(self):
        """Until now C2 rested on an index line alone, and that is not enough to confirm it."""
        row = {"source": "S1", "where": "p. 4", "says": "and Odile", "stance": "supports", "access": "original"}
        self.board.add_reading("C2", row)

    def edit_tree(self, key, **changes):
        t = self.case.tree()
        next(c for c in t["claims"] if c["id"] == key).update(changes)
        self.case.write_tree(t)


class Taking(Setup):
    def test_the_most_useful_question_is_handed_out_first(self):
        self.assertEqual(self.board.take("kit")["id"], "P1-father")

    def test_the_work_folder_comes_ready_to_fill_in(self):
        card = self.board.take("kit")
        packet = self.case.packet(card["folder"])
        self.assertEqual(packet["judgments"], {"C1": {"rating": "", "reason": ""}})
        self.assertEqual(packet["attempts"][0]["people"], ["P1"])

    def test_a_new_round_does_not_carry_over_what_was_withdrawn(self):
        self.fill(self.board.take("kit", "P1-father"), {"C1": "uncertain"})
        self.board.release("P1-father", "kit", "The wrong entry")
        self.board.withdraw("C1", "The wrong entry")
        self.board.withdraw("S1", "The wrong register")
        card = self.board.take("sam", "P1-father")
        self.assertEqual([r["claims"] for r in self.case.packet(card["folder"])["attempts"]], [[]])
        self.assertEqual(self.board.submit("P1-father", "sam")["status"], "submitted")

    def test_two_agents_cannot_use_one_record_even_through_a_copy(self):
        self.board.take("kit", "P1-father")  # cites S1
        with self.assertRaisesRegex(Refused, "S1.*kit"):
            self.board.take("lou", "P1-mother")  # cites S2, an index made from S1

    def test_the_next_free_question_skips_locked_records(self):
        self.board.take("kit", "P1-father")
        self.assertEqual(self.board.take("lou")["origins"], [])

    def test_agents_asking_at_the_same_moment_never_share_a_record(self):
        with ThreadPoolExecutor(6) as pool:
            cards = list(pool.map(lambda n: Board(self.case).take(f"agent-{n}"), range(5)))
        self.assertEqual(len({c["id"] for c in cards}), 5)
        records = [r for c in cards for r in c["origins"]]
        self.assertEqual(len(records), len(set(records)))

    def test_one_question_at_a_time(self):
        self.board.take("kit", "P1-father")
        with self.assertRaisesRegex(Refused, "P1-father"):
            self.board.take("Kit", "P3-father")

    def test_an_expired_claim_returns_to_the_queue(self):
        self.board.take("kit", "P1-father", minutes=10)
        self.now += 601
        self.assertEqual(self.board.take("lou", "P1-father")["owner"], "lou")
        with self.assertRaisesRegex(Refused, "not yours"):
            self.board.submit("P1-father", "kit")

    def test_released_work_carries_its_notes_forward(self):
        card = self.board.take("kit", "P1-father")
        self.fill(card, {"C1": "uncertain"})
        self.board.release("P1-father", "kit", "Out of time")
        again = self.board.take("lou", "P1-father")
        self.assertNotEqual(again["folder"], card["folder"])
        self.assertIn("Read the entry itself.", self.case.packet(again["folder"])["notes"])

    def test_unreadable_earlier_files_do_not_block_the_next_attempt(self):
        card = self.board.take("kit", "P1-father")
        (self.case.folder / "work" / card["folder"] / "attempts.json").write_text("[{")
        self.board.release("P1-father", "kit", "Stopped halfway")
        again = self.board.take("lou", "P1-father")
        self.assertEqual(self.case.packet(again["folder"])["attempts"][0]["query"], "")


class Submitting(Setup):
    def test_the_first_submission_in_an_empty_log_works(self):
        self.assertEqual(self.submitted()["status"], "submitted")

    def test_an_untouched_template_is_refused(self):
        self.board.take("kit", "P1-father")
        with self.assertRaisesRegex(Refused, "research.md"):
            self.board.submit("P1-father", "kit")

    def test_every_claim_in_the_question_needs_a_judgment(self):
        card = self.board.take("kit", "P2-father")
        self.fill(card, {"C3": "confirmed"})
        with self.assertRaisesRegex(Refused, "C4"):
            self.board.submit("P2-father", "kit")

    def test_two_confirmed_fathers_are_refused_before_review(self):
        card = self.board.take("kit", "P2-father")
        self.fill(card, {"C3": "confirmed", "C4": "confirmed"})
        with self.assertRaisesRegex(Refused, "two confirmed fathers"):
            self.board.submit("P2-father", "kit")

    def test_nothing_is_confirmed_unless_someone_read_a_record(self):
        for access in ("index", "testimony"):
            t = self.case.tree()
            t["claims"][0]["evidence"] = [dict(t["claims"][0]["evidence"][0], access=access)]
            against = dict(t["claims"][0]["evidence"][0], access="original", stance="contradicts")
            t["claims"][0]["evidence"].append(against)
            self.case.write_tree(t)
            card = self.board.take("kit", "P1-father")
            self.fill(card, {"C1": "confirmed"})
            with self.assertRaisesRegex(Refused, "C1 cannot be confirmed.*original or copy"):
                self.board.submit("P1-father", "kit")
            self.fill(card, {"C1": "probable"})
            if access == "testimony":  # said once, then it goes in
                with self.assertRaisesRegex(Refused, "every reading that supports it is testimony"):
                    self.board.submit("P1-father", "kit")
            self.assertEqual(self.board.submit("P1-father", "kit")["status"], "submitted")
            self.board.release("P1-father", "kit", "To try the next one")

    def test_a_full_copy_of_the_record_counts_as_reading_it(self):
        t = self.case.tree()
        t["claims"][0]["evidence"][0]["access"] = "copy"
        self.case.write_tree(t)
        self.assertEqual(self.submitted()["status"], "submitted")

    def test_odd_values_in_the_work_files_are_refused_in_plain_words(self):
        card = self.board.take("kit", "P1-father")
        folder = self.case.folder / "work" / card["folder"]
        self.fill(card, {"C1": "confirmed"})
        rows, votes = ((folder / name).read_text() for name in ("attempts.json", "judgments.json"))
        row = json.loads(rows)[0]
        odd = [("judgments.json", {"C1": {"rating": "confirmed", "reason": x}}) for x in (5, ["x"], {"a": 1}, True)]
        odd += [("judgments.json", {"C1": {"rating": x, "reason": "Fine"}}) for x in (5, ["x"], {"a": 1})]
        odd += [("attempts.json", [dict(row, **{f: [{"a": 1}]})]) for f in ("people", "claims", "sources")]
        odd += [("attempts.json", [dict(row, **{f: [["P1"]]})]) for f in ("people", "claims", "sources")]
        odd += [("attempts.json", [dict(row, **{f: x})]) for f in row for x in (5, {"a": 1})]
        odd += [("attempts.json", x) for x in (5, "x", {"a": 1}, [5], [None])]
        odd += [
            ("attempts.json", [dict(row, finding="\ud800")]),
            ("judgments.json", {"C1": {"rating": "confirmed", "reason": "\ud800"}}),
        ]
        for name, value in odd:
            with self.subTest(name=name, value=str(value)[:90].encode("ascii", "replace")):
                (folder / "attempts.json").write_text(rows)
                (folder / "judgments.json").write_text(votes)
                (folder / name).write_text(json.dumps(value))
                with self.assertRaises(Refused):
                    self.board.submit("P1-father", "kit")
        (folder / "judgments.json").write_text(votes)
        (folder / "attempts.json").write_text("[" * 100000)
        with self.assertRaises(Refused):
            self.board.submit("P1-father", "kit")
        (folder / "attempts.json").write_text(rows)
        self.assertEqual(self.board.submit("P1-father", "kit")["status"], "submitted")

    def test_a_search_that_found_nothing_can_be_submitted(self):
        self.assertEqual(self.submitted("P3-father", {})["status"], "submitted")


class Reviewing(Setup):
    def refuse(self, agent, pattern="separate reviewer"):
        card = self.board.card("P1-father")
        with self.assertRaisesRegex(Refused, pattern):
            self.board.review("P1-father", agent, "pass", card["signature"], "p. 4", "Fine")

    def test_nobody_who_worked_on_it_can_approve_it(self):
        self.board.take("cat", "P1-father")
        self.board.release("P1-father", "cat", "Handing over")
        card = self.board.take("kit", "P1-father")
        self.fill(card, {"C1": "confirmed"})
        self.board.submit("P1-father", "kit")
        for agent in ("kit", "KIT", "cat", "coordinator"):
            self.refuse(agent)

    def test_history_says_the_reviewers_note_once(self):
        card = self.submitted(ratings={"C1": "uncertain"})
        self.board.review("P1-father", "lou", "pass", card["signature"], "p. 4", "Fine")
        self.board.accept("P1-father")
        found = [(step["action"], step["note"]) for step in self.board.history("P1-father")]
        self.assertEqual(found[-2:], [("pass", "Fine"), ("accept", "")])

    def test_nor_can_anyone_who_worked_on_it_in_an_earlier_round(self):
        card = self.submitted(ratings={"C1": "uncertain"})
        self.board.review("P1-father", "lou", "pass", card["signature"], "p. 4", "Fine")
        self.board.accept("P1-father")
        self.board.reopen("P1-father", "A new scan")
        self.fill(self.board.take("sam", "P1-father"), {"C1": "confirmed"}, query="The new scan")
        self.board.submit("P1-father", "sam")
        self.refuse("kit")
        card = self.board.card("P1-father")
        self.assertEqual(self.board.worked_on(card), ["kit", "sam"])
        self.board.review("P1-father", "lou", "pass", card["signature"], "S1", "Fine")

    def test_nor_can_anyone_who_worked_on_a_claim_that_joined_from_another_question(self):
        self.board.take("kit", "P1-mother")
        self.board.release("P1-mother", "kit", "One record names both")
        self.board.join("C2", "P1-father")
        self.fill(self.board.take("sam", "P1-father"), {"C1": "confirmed", "C2": "uncertain"})
        self.board.submit("P1-father", "sam")
        self.refuse("kit")

    def test_nor_can_anyone_who_worked_on_the_question_before_there_was_a_claim(self):
        self.fill(self.board.take("kit", "P3-father"), {})
        self.board.release("P3-father", "kit", "Nothing yet")
        self.board.add("claims", dict(kind="parent", person="P3", other="P5", role="father", summary="The carter"))
        self.fill(self.board.take("sam", "P3-father"), {"C5": "uncertain"})
        card = self.board.submit("P3-father", "sam")
        with self.assertRaisesRegex(Refused, "separate reviewer"):
            self.board.review("P3-father", "kit", "pass", card["signature"], "p. 4", "Fine")

    def test_changed_files_void_the_submission(self):
        card = self.submitted()
        path = self.case.folder / "work" / card["folder"] / "research.md"
        path.write_text(path.read_text() + "One more thing")
        self.refuse("lou", "changed after")

    def test_changed_evidence_voids_the_submission(self):
        self.submitted()
        t = self.case.tree()
        t["claims"][0]["evidence"][0]["says"] = "Ada, daughter of somebody else"
        self.case.write_tree(t)
        self.refuse("lou", "changed after")

    def test_the_reviewer_must_name_the_exact_packet(self):
        self.submitted()
        with self.assertRaisesRegex(Refused, "fingerprint"):
            self.board.review("P1-father", "lou", "pass", "0" * 64, "p. 4", "Fine")

    def test_the_reviewer_must_say_what_they_opened(self):
        card = self.submitted()
        with self.assertRaisesRegex(Refused, "opened"):
            self.board.review("P1-father", "lou", "pass", card["signature"], " ", "Fine")

    def test_a_pass_names_a_record_that_was_opened_for_each_link_it_settles(self):
        """What was not opened can be said in any words, so only IDs count, and only those of supporting sources."""
        for rating in ("probable", "confirmed"):
            card = self.submitted(ratings={"C1": rating})
            for said in ("nothing", "none", "-", "S99", "could not open S1", "S1 not opened", "S2", "S1 entry 14"):
                with self.subTest(rating=rating, said=said):
                    with self.assertRaisesRegex(Refused, r"C1 \(S1\)"):
                        self.board.review("P1-father", "lou", "pass", card["signature"], said, "ok")
                    self.assertEqual(self.board.card("P1-father")["status"], "submitted")
            passed = self.board.review("P1-father", "lou", "pass", card["signature"], "S1", "ok")
            self.assertEqual((passed["status"], passed["review"]["checked"]), ("passed", "S1"))
            self.board.review("P1-father", "lou", "return", card["signature"], "nothing", "Again")

    def test_one_record_can_serve_several_links_and_each_that_is_left_is_named(self):
        self.read_the_baptism()
        self.board.cards()
        self.board.join("C2", "P1-father")
        self.board.add_reading("C1", dict(source="S3", where="x", says="y", stance="contradicts", access="original"))
        card = self.submitted(ratings={"C1": "probable", "C2": "probable"})

        def passes(said):
            return self.board.review("P1-father", "lou", "pass", card["signature"], said, "ok")

        with self.assertRaisesRegex(Refused, r"C1 \(S1\), C2 \(S2 or S1\)"):
            passes("S3")
        with self.assertRaisesRegex(Refused, r"enough for C1 \(S1\)\. Open one"):
            passes("S2")
        self.assertEqual(passes("S1, S3")["status"], "passed")

    def test_a_confirmed_link_needs_the_record_itself_among_what_was_opened(self):
        """A family tree or an index line that agrees is enough for `probable`, and never for `confirmed`."""
        for access, enough in (("testimony", False), ("index", False), ("copy", True), ("original", True)):
            for rating in ("probable", "confirmed"):
                with self.subTest(access=access, rating=rating):
                    self.setUp()
                    self.board.add_reading(
                        "C1", dict(source="S3", where="x", says="y", stance="supports", access=access)
                    )
                    seal = self.submitted(ratings={"C1": rating})["signature"]
                    if rating == "confirmed" and not enough:
                        with self.assertRaisesRegex(Refused, r"C1 \(S1\)\. `confirmed` needs .* use --return"):
                            self.board.review("P1-father", "lou", "pass", seal, "S3", "The register would not load")
                        self.board.review("P1-father", "lou", "pass", seal, "S3 S1", "Both agree")
                    else:
                        self.board.review("P1-father", "lou", "pass", seal, "S3", "It agrees")
                    self.assertEqual(self.board.card("P1-father")["status"], "passed")

    def test_a_record_read_for_one_link_does_not_confirm_another_that_has_only_its_index_line(self):
        self.board.cards()
        self.board.join("C2", "P1-father")
        for link, access in (("C1", "index"), ("C2", "original")):
            self.board.add_reading(link, dict(source="S3", where="x", says="y", stance="supports", access=access))
        card = self.submitted(ratings={"C1": "confirmed", "C2": "confirmed"})
        with self.assertRaisesRegex(Refused, r"enough for C1 \(S1\)\. "):
            self.board.review("P1-father", "lou", "pass", card["signature"], "S3", "It agrees")

    def test_where_nothing_is_settled_the_reviewer_says_in_their_own_words_what_they_opened(self):
        card = self.submitted("P3-father", {})
        said = "The search page, which shows no such name"
        card = self.board.review(card["id"], "lou", "pass", card["signature"], said, "ok")
        self.assertEqual((card["status"], card["review"]["checked"]), ("passed", said))
        card = self.submitted(ratings={"C1": "uncertain"})
        card = self.board.review(card["id"], "lou", "pass", card["signature"], "p. 4", "ok")
        self.assertEqual(card["status"], "passed")

    def test_work_overtaken_by_a_change_can_still_be_returned(self):
        for passed in (False, True):
            card = self.reviewed() if passed else self.submitted()
            self.edit_tree("C1", summary=f"Reworded {passed}")
            with self.assertRaises(Refused):
                self.board.accept("P1-father")
            back = self.board.review(
                "P1-father", "lou", "return", card["signature"], "Nothing", "The claim was reworded"
            )
            self.assertEqual(back["status"], "ready")

    def test_the_author_can_take_back_a_submission(self):
        self.submitted()
        self.assertEqual(self.board.release("P1-father", "kit", "Found a mistake")["status"], "ready")

    def test_returned_work_goes_back_with_the_reason(self):
        card = self.submitted()
        back = self.board.review("P1-father", "lou", "return", card["signature"], "p. 4", "Check p. 5 too")
        self.assertEqual(back["status"], "ready")
        self.assertIn("Check p. 5 too", back["notes"][-1])
        with self.assertRaisesRegex(Refused, "nothing submitted"):
            self.board.accept("P1-father")


class Accepting(Setup):
    def test_unreviewed_work_is_refused(self):
        self.submitted()
        with self.assertRaisesRegex(Refused, "separate review"):
            self.board.accept("P1-father")
        self.assertEqual((self.rating("C1"), self.case.log()), ("uncertain", []))

    def test_reviewed_work_updates_the_tree_and_the_log(self):
        self.reviewed()
        self.assertEqual(self.board.accept("P1-father")["status"], "done")
        self.assertEqual(self.rating("C1"), "confirmed")
        self.assertEqual([e["id"] for e in self.case.log()], ["R1"])
        self.assertEqual(self.board.problems(), [])

    def born_in_england(self):
        t = self.case.tree()
        t["people"][0]["born"] = "1862, Nether Sallow, England"
        self.case.write_tree(t)

    def test_a_finished_question_says_what_was_searched_for_it(self):
        self.born_in_england()
        self.read_the_baptism()
        self.board.join("C2", "P1-father")
        self.submitted(ratings={"C1": "confirmed", "C2": "confirmed"})
        card = next(c for c in self.board.cards() if c["id"] == "P1-father")
        row = json.loads((self.case.folder / "work" / card["folder"] / "attempts.json").read_text())[0]["record"]
        self.board.review(card["id"], "lou", "pass", card["signature"], "S1", "Names and roles agree")
        self.board.accept("P1-father")
        for task in ("P1-father", "P1-mother"):  # one record names both, so its searches count for both
            with self.subTest(task=task):
                card = next(c for c in self.board.cards() if c["id"] == task)
                self.assertEqual(card["status"], "done")
                listed = {r["key"]: (r["status"], r["searches"]) for r in card["checklist"]}
                self.assertEqual(listed[row], ("absent", ["R1"]))
                self.assertIn(("untried", []), listed.values())

    def test_the_plan_of_a_finished_question_asks_for_nothing_more(self):
        self.born_in_england()
        self.reviewed()
        self.board.accept("P1-father")
        said = plan(self.board, "P1-father")
        tried, rest = said.split("\nNot tried\n")
        self.assertRegex(tried, r"\nTried\n  .*: nothing there \(R1\)\n$")
        self.assertIn(": not searched\n", rest + "\n")
        for words in ("Still to try", "Chance", "not searched yet", "Tip:"):
            self.assertNotIn(words, said)

    def test_a_question_no_longer_asked_says_what_was_searched_for_the_other_parent(self):
        self.born_in_england()
        self.read_the_baptism()
        self.board.cards()  # the mother has a question of her own until it joins the father's
        self.board.join("C2", "P1-father")
        card = self.submitted(ratings={"C1": "uncertain", "C2": "uncertain"})
        self.board.review(card["id"], "lou", "pass", card["signature"], "Opened p. 4", "Not enough yet")
        self.board.accept("P1-father")
        card = next(c for c in self.board.cards() if c["id"] == "P1-mother")
        self.assertEqual(card["status"], "stale")
        self.assertIn(("absent", ["R1"]), [(r["status"], r["searches"]) for r in card["checklist"]])

    def test_the_plan_never_calls_a_closed_question_work(self):
        def row(status, *searches):
            return {"name": "Will", "countries": [], "years": None, "tip": "T", "status": status, "searches": searches}

        told = {
            ("untried",): "Not tried\n  Will: not searched",
            ("untried", "R1"): "Tried\n  Will: searched, without settling it (R1)",  # its source was withdrawn, say
            ("partial", "R1"): "Tried\n  Will: only partly read (R1)",
            ("index-only", "R1"): "Tried\n  Will: checked in an index only (R1)",
            ("found", "R1"): "Tried\n  Will: found (R1)",
            ("absent", "R1"): "Tried\n  Will: nothing there (R1)",
            ("unreadable", "R1"): "Tried\n  Will: could not be read (R1)",
            ("blocked", "R1"): "Tried\n  Will: could not be reached (R1)",
            ("blocked",): "Not tried\n  Will: not searched",  # only asked of the owner
        }
        for status in ("done", "stale"):
            card = dict(id="P1-father", title="Who?", status=status, reason="", place=["P1", "father"], chance=0.9)
            for given, words in told.items():
                with self.subTest(status=status, row=given):
                    cards = {"cards.return_value": [dict(card, checklist=[row(*given)])]}
                    board = mock.Mock(case=self.case, **cards)
                    self.assertEqual(plan(board, "P1-father").split("\n\n")[1:], [words])

    def test_finished_questions_do_not_each_read_the_record_list_again(self):
        self.reviewed()
        self.board.accept("P1-father")
        card = next(c for c in self.board.cards() if c["id"] == "P1-father")
        with self.board.tx() as db:
            for number in range(20):
                self.board._save(db, dict(card, id=f"P1-father-{number}"), "sync", "board")
        board = Board(self.case)
        load = mock.patch.object(coverage, "load", wraps=coverage.load)
        known = mock.patch.object(coverage, "Known", wraps=coverage.Known)
        with load as loaded, known as built:
            board.cards()
        self.assertLess(loaded.call_count + built.call_count, 8)

    def test_a_change_between_review_and_acceptance_is_refused(self):
        card = self.reviewed()
        path = self.case.folder / "work" / card["folder"] / "judgments.json"
        path.write_text(path.read_text().replace("both", "all"))
        with self.assertRaisesRegex(Refused, "changed after"):
            self.board.accept("P1-father")

    def test_an_open_question_waits_for_something_to_change(self):
        self.reviewed("P3-father", {})
        card = self.board.accept("P3-father")
        self.assertEqual(card["status"], "blocked")
        self.assertIn("Nothing read so far says where they lived", card["reason"])
        self.assertEqual(self.board.card("P3-father")["status"], "blocked")

    def test_new_evidence_reopens_a_waiting_question(self):
        self.reviewed(ratings={"C1": "uncertain"})
        self.board.accept("P1-father")
        self.assertEqual(self.board.card("P1-father")["status"], "blocked")
        self.edit_tree("C1", summary="Bram the shoemaker is the father of Ada")
        self.assertEqual(self.board.card("P1-father")["status"], "ready")

    def test_a_waiting_question_can_be_reopened_with_a_reason(self):
        self.reviewed("P3-father", {})
        self.board.accept("P3-father")
        with self.assertRaisesRegex(Refused, "what changed"):
            self.board.reopen("P3-father", "")
        self.assertEqual(self.board.reopen("P3-father", "New scan online")["status"], "ready")

    def offers_it_again(self):
        """Nothing is left half done, and the approval still waits to be applied."""
        self.assertEqual((self.case.log(), self.rating("C1"), self.board.problems()), ([], "uncertain", []))
        self.assertEqual(self.board.card("P1-father")["status"], "passed")

    def test_an_interrupted_acceptance_is_undone_and_can_be_run_again(self):
        self.reviewed()
        real = self.case.write_tree

        def crash(t):
            raise OSError("disk full")

        self.case.write_tree = crash
        with self.assertRaises(OSError):
            self.board.accept("P1-father")
        self.case.write_tree = real
        self.offers_it_again()
        self.assertEqual(self.board.accept("P1-father")["status"], "done")
        self.assertEqual(len(self.case.log()), 1)
        self.assertEqual(self.board.problems(), [])

    def test_so_is_one_cut_off_after_the_tree_was_written(self):
        self.reviewed()
        real = self.board._save

        def crash(*args):
            raise OSError("power cut")

        self.board._save = crash
        with self.assertRaises(OSError):
            self.board.accept("P1-father")
        self.board._save = real
        self.offers_it_again()
        self.assertEqual(self.board.accept("P1-father")["status"], "done")
        self.assertEqual((len(self.case.log()), self.board.problems()), (1, []))

    def test_evidence_cannot_be_swapped_under_cover_of_a_cut_off_acceptance(self):
        card = self.reviewed()
        self.edit_tree(
            "C1",
            rating="confirmed",
            reason="The entry names both of them",
            review=card["review"]["stamp"],
            summary="Bram the king is the father of Ada",
        )
        with self.assertRaisesRegex(Refused, "changed after"):
            self.board.accept("P1-father")

    def test_the_next_attempt_does_not_repeat_searches_already_logged(self):
        self.reviewed("P3-father", {})
        self.board.accept("P3-father")
        self.board.reopen("P3-father", "New scan online")
        card = self.board.take("kit", "P3-father")
        self.assertEqual(self.case.packet(card["folder"])["attempts"][0]["finding"], "")


class Tampering(Setup):
    def found(self):
        return "\n".join(self.board.problems())

    def test_a_rating_raised_by_hand_is_found(self):
        for rating in ("probable", "confirmed", "rejected"):
            self.edit_tree("C1", rating=rating, reason="Obvious")
            self.assertIn(f"C1: rated {rating} without a signed review", self.found())

    def test_a_rating_lowered_by_hand_is_found_and_a_command_lowers_it(self):
        self.reviewed()
        self.board.accept("P1-father")
        self.edit_tree("C1", rating="uncertain")
        self.assertIn("C1: changed since its signed review in P1-father, and rated uncertain", self.found())
        self.board.reopen("C1", "The entry names another Ada")
        self.assertEqual(self.board.problems(), [])
        self.assertEqual(self.board.card("P1-father")["status"], "ready")

    def test_a_rewritten_log_is_found_even_with_fresh_fingerprints(self):
        self.reviewed()
        self.board.accept("P1-father")
        old = self.case.log()[0]
        row = {k: v for k, v in old.items() if k not in ("id", "date", "task", "packet", "previous", "hash", "named")}
        self.case.write_log(
            new_entries(
                [], [dict(row, finding="Something better")], self.case.tree(), old["task"], old["packet"], old["date"]
            )
        )
        self.assertIn("searches.jsonl: does not match", self.found())

    def test_an_emptied_log_is_found(self):
        self.reviewed()
        self.board.accept("P1-father")
        self.case.write_log([])
        self.assertIn("searches.jsonl: does not match", self.found())

    def test_accepted_notes_that_change_later_are_found(self):
        card = self.reviewed()
        self.board.accept("P1-father")
        (self.case.folder / "work" / card["folder"] / "research.md").write_text("Nothing to see")
        self.assertIn(f"work/{card['folder']}: changed after it was accepted", self.found())

    def test_nothing_is_accepted_while_the_case_fails_its_checks(self):
        self.reviewed()
        self.edit_tree("C2", rating="confirmed", reason="Obvious")
        with self.assertRaisesRegex(Refused, "C2: rated confirmed"):
            self.board.accept("P1-father")


class Again(Setup):
    """After an accepted packet: back on the list while anything is left to try, otherwise stopped."""

    def accepted(self, task="P3-father", ratings=None, **search):
        card = self.board.take("kit", task)
        self.fill(card, ratings or {}, **search)
        card = self.board.submit(task, "kit")
        self.board.review(task, "lou", "pass", card["signature"], "The page", "Fine")
        return self.board.accept(task)

    def test_a_question_with_a_row_left_goes_back_on_the_list(self):
        card = self.accepted(result="partial")
        self.assertEqual((card["status"], card["reason"]), ("ready", ""))

    def test_three_rounds_that_change_nothing_stop_it(self):
        for _ in range(3):
            card = self.accepted(result="partial")
        self.assertEqual(card["status"], "blocked")
        self.assertIn("Three rounds of research changed nothing.", card["reason"])
        self.assertEqual(self.board.card("P3-father")["status"], "blocked")

    def test_nobody_can_stop_a_branch_while_a_kind_of_record_is_untried(self):
        self.board.take("kit", "P3-father")
        with self.assertRaisesRegex(Refused, "1 kind of record has not been searched yet: Find out where they lived"):
            self.board.release("P3-father", "kit", "Searched everything, nothing there", blocked=True)
        self.assertEqual(self.board.card("P3-father")["status"], "active")

    def test_a_branch_that_is_stopped_early_gives_the_reason_from_the_log(self):
        self.accepted(result="partial")
        self.board.take("kit", "P3-father")
        card = self.board.release("P3-father", "kit", "Searched everything, nothing there", blocked=True)
        self.assertEqual((card["status"], card["reason"]), ("blocked", self.board.card("P3-father")["reason"]))
        self.assertEqual(card["reason"], "Searched 1 kind of record. 1 was only partly read.")
        self.assertIn("Searched everything, nothing there", card["notes"][-1])

    def test_a_question_with_no_list_of_records_is_stopped_by_a_review_only(self):
        self.board.add("claims", dict(kind="marriage", person="P2", other="P3", summary="Bram married Odile"))
        self.board.take("kit", "C5")
        with self.assertRaisesRegex(Refused, "Hand in what you found"):
            self.board.release("C5", "kit", "Nothing there", blocked=True)

    def test_a_new_place_brings_new_rows_and_reopens_it(self):
        self.assertEqual(self.accepted()["status"], "blocked")
        self.board.data = DATA
        self.assertEqual(self.board.card("P3-father")["status"], "blocked")  # still nowhere to look
        self.board.set_person("P3", {"born": "1862, Nether Sallow, England"})
        card = self.board.card("P3-father")
        self.assertEqual(card["status"], "ready")
        self.assertIn("civil-birth", [r["key"] for r in card["checklist"]])

    def test_a_search_is_remembered_with_the_country_it_covered(self):
        self.board.data = DATA
        self.board.set_person("P3", {"born": "1862, England"})
        card = self.board.take("kit", "P3-father")
        self.assertEqual(self.case.packet(card["folder"])["attempts"][0]["record"], "civil-birth")
        self.fill(card, {})
        card = self.board.submit("P3-father", "kit")
        self.board.review("P3-father", "lou", "pass", card["signature"], "The page", "Fine")

        def row():
            return next(r for r in self.board.accept("P3-father")["checklist"] if r["key"] == "civil-birth")

        self.assertEqual(row()["status"], "absent")
        self.board.set_person("P3", {"born": "1862, Scotland"})
        card = self.board.card("P3-father")
        self.assertEqual({r["key"]: r["status"] for r in card["checklist"]}["civil-birth"], "untried")

    def test_the_blank_rows_are_the_records_still_to_try(self):
        self.board.data = DATA
        self.board.set_person("P3", {"born": "1862, England"})
        card = self.board.take("kit", "P3-father")
        rows = self.case.packet(card["folder"])["attempts"]
        left = [r["key"] for r in card["checklist"]]
        self.assertEqual([r["record"] for r in rows], left[:6])
        self.assertEqual(rows[0]["scope"], "Civil birth record, England, 1862-1864")
        self.assertEqual((rows[0]["query"], rows[0]["result"], rows[0]["spellings"]), ("", "", []))

    def test_a_record_that_is_not_on_the_list_is_refused(self):
        card = self.board.take("kit", "P3-father")
        self.fill(card, {}, record="civil-brith")
        with self.assertRaisesRegex(Refused, "search 1: record must be other or one of find-place"):
            self.board.submit("P3-father", "kit")

    def test_a_document_that_changed_stops_acceptance(self):
        page = self.case.folder / "documents" / "will.txt"
        page.write_text("my son Bram")
        self.board.add("sources", {"citation": "A copy of the will", "file": "documents/will.txt"})
        self.reviewed()
        page.write_text("my son Tobias")
        with self.assertRaisesRegex(Refused, "has changed since it was saved"):
            self.board.accept("P1-father")


class Needs(Setup):
    def need(self, question="P3-father", **more):
        return self.board.add_need("open", question, "The baptism page", "It needs a sign-in", **more)

    def test_three_requests_for_one_question_are_enough(self):
        first = [self.need() for _ in range(3)][0]["id"]
        with self.assertRaisesRegex(
            Refused, "Three requests for this question are open already. Ask only for the ones most likely to settle it"
        ):
            self.need()
        self.need("P1-mother")
        self.board.need_skip(first)
        self.need()
        with self.assertRaisesRegex(Refused, "Three requests"):
            self.need()

    def test_a_question_with_an_open_need_is_not_handed_out(self):
        self.need("P1-father")
        card = self.board.card("P1-father")
        self.assertEqual((card["status"], card["reason"]), ("waiting", "Waiting for you: The baptism page"))
        with self.assertRaisesRegex(Refused, "P1-father is waiting"):
            self.board.take("kit", "P1-father")
        self.assertNotEqual(self.board.take("kit")["id"], "P1-father")

    def test_done_and_skip_free_it(self):
        for act in (self.board.need_done, self.board.need_skip):
            need = self.need("P1-father")
            act(need["id"])
            self.assertEqual(self.board.card("P1-father")["status"], "ready")
        self.assertEqual([n["status"] for n in self.board.needs()], ["done", "skipped"])
        with self.assertRaisesRegex(Refused, "already"):
            self.board.need_done(1)

    def test_an_answer_reopens_a_stopped_question_until_it_has_been_read(self):
        card = self.board.take("kit", "P3-father")
        self.fill(card, {}, result="blocked", check="No film and no index")
        self.need()
        card = self.board.submit("P3-father", "kit")
        self.board.review("P3-father", "lou", "pass", card["signature"], "The page", "Fine")
        self.assertEqual(self.board.accept("P3-father")["status"], "waiting")
        self.board.need_done(1)
        card = self.board.card("P3-father")
        self.assertEqual((card["status"], card["checklist"][0]["status"]), ("ready", "untried"))
        card = self.board.take("kit", "P3-father")
        self.fill(card, {}, query="Again", locator="The saved page")
        card = self.board.submit("P3-father", "kit")
        self.board.review("P3-father", "lou", "pass", card["signature"], "The page", "Fine")
        self.assertEqual(self.board.accept("P3-father")["status"], "blocked")
        self.assertTrue(self.board.needs()[0]["used"])

    def test_the_saved_file_can_be_attached_to_a_source(self):
        self.need("P1-father", save_as="documents/page.txt")
        with self.assertRaisesRegex(Refused, "documents/page.txt is missing"):
            self.board.need_done(1, file="documents/page.txt", source="S1")
        (self.case.folder / "documents" / "page.txt").write_text("Ada, of Bram")
        self.board.need_done(1, file="documents/page.txt", source="S1")
        source = self.case.tree()["sources"][0]
        self.assertEqual(source["file"], "documents/page.txt")
        self.assertEqual(len(source["sha256"]), 64)

    def test_a_need_says_what_why_and_which_question(self):
        for bad, message in (
            (("visit", "P1-father", "a", "b"), "open, order, ask, decide"),
            (("open", "P9-father", "a", "b"), "No question P9-father"),
            (("open", "P1-father", " ", "b"), "what to look for"),
        ):
            with self.assertRaisesRegex(Refused, message):
                self.board.add_need(*bad)
        with self.assertRaisesRegex(Refused, "documents/"):
            self.need("P1-father", save_as="../elsewhere")


class SentBack(Setup):
    """A reviewer asks for a correction while the owner still has a request to answer. Seen in a real run: four
    questions waited for the owner, although all that was left to do was for the researcher."""

    def sent_back(self):
        card = self.board.take("kit", "P1-father")
        self.board.add_need("open", "P1-father", "The baptism page", "It needs a sign-in")
        self.fill(card, {"C1": "confirmed"})
        card = self.board.submit("P1-father", "kit")
        return self.board.review("P1-father", "lou", "return", card["signature"], "Opened p. 4", "Cite the page")

    def test_it_goes_to_a_researcher_and_not_to_the_owner(self):
        card = self.sent_back()
        self.assertEqual((card["status"], card["reason"]), ("ready", "Cite the page"))
        self.assertEqual(self.board.take("ann", "P1-father")["status"], "active")

    def test_once_it_is_settled_the_question_waits_for_the_owner_as_before(self):
        self.sent_back()
        card = self.board.take("ann", "P1-father")
        self.fill(card, {"C1": "probable"})
        card = self.board.submit("P1-father", "ann")
        self.board.review("P1-father", "max", "pass", card["signature"], "S1", "Cited now")
        card = self.board.accept("P1-father")
        self.assertEqual(card["status"], "waiting")
        self.assertIn("The baptism page", card["reason"])

    def test_what_was_asked_stays_when_a_researcher_puts_it_down_and_a_second_one_leaves_it_with_the_owner(self):
        """In a real run one was handed in too early and put down to finish it. That left five corrections undone."""
        self.sent_back()
        for agent, status in (("ann", "ready"), ("bob", "waiting")):
            self.board.take(agent, "P1-father")
            card = self.board.release("P1-father", agent, "Only that page would show it")
            self.assertEqual((card["status"], card["sent_back"]), (status, "lou: Cite the page"))
        self.board.need_done(1)
        card = self.board.take("cat", "P1-father")
        self.assertEqual(card["sent_back"], "lou: Cite the page")
        self.board.add_need("open", "P1-father", "The marriage page", "It needs a sign-in")
        self.fill(card, {"C1": "confirmed"})
        card = self.board.submit("P1-father", "cat")
        self.board.review("P1-father", "lou", "return", card["signature"], "Opened p. 4", "And the year")
        self.board.take("dan", "P1-father")
        card = self.board.release("P1-father", "dan", "Too much for today")
        self.assertEqual((card["status"], card["sent_back"]), ("ready", "lou: And the year"))

    def test_a_question_that_ends_there_asks_for_no_correction_any_more(self):
        self.sent_back()
        self.board.take("ann", "P1-father")
        with mock.patch.object(Board, "_nothing_untried"):
            card = self.board.release("P1-father", "ann", "Every record was tried", blocked=True)
        self.assertEqual((card["status"], card["sent_back"]), ("waiting", ""))

    def test_a_round_that_runs_out_of_time_leaves_the_correction_to_be_made(self):
        self.sent_back()
        self.board.take("ann", "P1-father", minutes=1)
        self.now += 61
        self.assertEqual(self.board.card("P1-father")["status"], "ready")

    def test_after_five_rounds_in_a_row_it_is_left_with_the_owner(self):
        self.sent_back()
        for number in range(4):
            self.board.take(f"ann-{number}", "P1-father", minutes=1)
            self.now += 61
        self.assertEqual(self.board.card("P1-father")["status"], "waiting")

    def test_the_owners_answer_brings_it_back_after_five_rounds(self):
        self.test_after_five_rounds_in_a_row_it_is_left_with_the_owner()
        self.board.need_done(1)
        self.assertEqual(self.board.card("P1-father")["status"], "ready")

    def test_with_nothing_left_to_try_the_correction_is_still_asked_for(self):
        with mock.patch.object(coverage, "left", return_value=[]):
            card = self.sent_back()
            self.assertEqual(card["status"], "ready")


class Names(Setup):
    def test_agent_names_are_handed_out_once(self):
        self.assertEqual([self.board.name_for("researcher") for _ in range(2)], ["researcher-1", "researcher-2"])
        self.assertEqual(self.board.name_for("reviewer"), "reviewer-1")
        self.board.take("researcher-7", "P1-father")
        self.assertEqual(Board(self.case).name_for("researcher"), "researcher-8")


class With(Setup):
    def fact(self, target="P2-father"):
        return self.board.add(
            "claims", {"kind": "fact", "person": "P2", "summary": "Born at the mill", "with": target, "event": "birth"}
        )

    def test_it_is_judged_in_that_questions_packet(self):
        self.assertEqual(self.fact()["id"], "C5")
        card = self.board.take("kit", "P2-father")
        self.assertEqual(self.case.packet(card["folder"])["judgments"].keys(), {"C3", "C4", "C5"})
        self.fill(card, {"C3": "probable", "C4": "uncertain"})
        with self.assertRaisesRegex(Refused, "judgments.json must cover exactly: C3, C4, C5"):
            self.board.submit("P2-father", "kit")

    def test_it_must_name_an_open_question(self):
        with self.assertRaisesRegex(Refused, "P1-mothr is not an open question"):
            self.fact("P1-mothr")


FILE = {
    "people": [
        {"key": "@I1@", "name": "Ada Quillfeather", "aliases": [], "life": "living", "born": "1989", "died": ""},
        {"key": "@I2@", "name": "Bram Quillfeather", "aliases": ["Abe"], "life": "deceased", "born": "1960"},
        {"key": "@I3@", "name": "Tobias Quillfeather", "aliases": [], "life": "deceased", "born": "1930", "died": ""},
    ],
    "claims": [
        {"kind": "parent", "person": "@I1@", "other": "@I2@", "role": "father", "summary": "Bram, father of Ada"},
        {"kind": "parent", "person": "@I2@", "other": "@I3@", "role": "father", "summary": "Tobias, father of Bram"},
        {"kind": "fact", "person": "@I2@", "event": "birth", "date": "1960", "place": "England", "summary": "Born"},
        {"kind": "parent", "person": "@I2@", "other": "@I9@", "role": "mother", "summary": "A broken link"},
    ],
    "skipped": ["One adopted link was left out"],
}


class BringIn(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.case = Case.create(Path(temp.name) / "mine", "Mine", "Ada Quillfeather")
        (self.case.folder / "documents" / "tree.ged").write_text("0 HEAD")
        self.board = Board(self.case)

    def bring(self, rows=FILE, **options):
        return self.board.bring_in(rows, "A family tree file", "documents/tree.ged", **options)

    def test_everything_arrives_unreviewed_and_resting_on_the_file(self):
        result = self.bring()
        self.assertEqual((result["people"], result["claims"]), (2, 3))
        self.assertEqual(len(result["skipped"]), 2)
        tree = self.case.tree()
        self.assertEqual([p["name"] for p in tree["people"]][1:], ["Bram Quillfeather", "Tobias Quillfeather"])
        self.assertEqual(tree["people"][0]["life"], "living")
        self.assertEqual([c["rating"] for c in tree["claims"]], ["family", "uncertain", "uncertain"])
        self.assertEqual({c["evidence"][0]["access"] for c in tree["claims"]}, {"testimony"})
        self.assertEqual(tree["sources"][0]["file"], "documents/tree.ged")
        self.assertEqual(tree["claims"][2]["with"], "P2-father")
        self.assertEqual(self.board.problems(), [])

    def test_facts_at_the_top_of_a_line_are_judged_with_the_empty_place_above(self):
        said = {"kind": "fact", "person": "@I3@", "event": "occupation", "summary": "Tobias was a miller"}
        self.bring(dict(FILE, claims=FILE["claims"] + [said]))
        self.assertEqual(self.case.tree()["claims"][-1]["with"], "P3-father")
        self.assertNotIn("C4", [c["id"] for c in self.board.cards()])

    def test_a_person_already_on_the_line_is_not_added_twice(self):
        self.board.add("people", {"name": "Bram Quillfeather", "aliases": [], "life": "deceased"})
        parent = {"kind": "parent", "person": "P1", "other": "P2", "role": "father", "summary": "Bram, father of Ada"}
        self.board.add("claims", dict(parent, rating="family"))
        self.bring()
        self.assertEqual(len(self.case.tree()["people"]), 3)
        self.assertEqual(sum(c["kind"] == "parent" for c in self.case.tree()["claims"]), 2)

    def test_close_family_is_two_links_and_no_further(self):
        for n in range(2, 5):
            self.board.add("people", {"name": f"Elder {n}", "aliases": [], "life": "deceased"})
            self.board.add(
                "claims", {"kind": "parent", "person": f"P{n - 1}", "other": f"P{n}", "role": "father", "summary": "x"}
            )
        with self.assertRaisesRegex(Refused, "--add"):
            self.bring()

    def test_it_asks_who_the_starting_person_is_when_the_name_does_not_say(self):
        other = dict(FILE, people=[dict(FILE["people"][0], name="Addie Q")] + FILE["people"][1:])
        with self.assertRaisesRegex(Refused, "--as KEY.*@I1@ Addie Q"):
            self.bring(other)
        with self.assertRaisesRegex(Refused, "no person @I7@"):
            self.bring(other, start="@I7@")
        self.bring(other, start="@I1@")
        self.assertEqual(self.case.tree()["people"][0]["aliases"], ["Addie Q"])

    def test_it_refuses_a_case_that_already_has_a_tree_unless_told_to_add(self):
        self.bring()
        self.board.add("people", {"name": "Far Cousin", "aliases": [], "life": "deceased"})
        with self.assertRaisesRegex(Refused, "--add"):
            self.bring()
        self.assertEqual(self.bring(add=True)["claims"], 0)


class FoundToBeLiving(Setup):
    """A question about someone living is dropped at once, whoever holds it and however far it has come."""

    def reach(self, state):
        if state == "active":
            return self.board.take("kit", "P2-father")
        ratings = {"C3": "confirmed", "C4": "rejected"}
        return (self.submitted if state == "submitted" else self.reviewed)("P2-father", ratings)

    def test_it_drops_out_in_every_state_and_can_go_no_further(self):
        for person in ("P2", "P4"):  # the child, or someone put forward as the parent
            for state in ("active", "submitted", "passed"):
                with self.subTest(person=person, state=state):
                    self.reach(state)
                    self.board.set_person(person, {"life": "living"})
                    self.assertEqual(self.board.card("P2-father")["status"], "stale")
                    self.assertNotIn("P2-father", [s.get("question") for s in self.steps(6)])
                    name = {"P2": "Bram Quillfeather", "P4": "Tobias Quillfeather, miller"}[person]
                    for act in (
                        lambda: self.board.submit("P2-father", "kit"),
                        lambda: self.board.release("P2-father", "kit", "Stopping"),
                        lambda: self.board.review("P2-father", "lou", "pass", "0" * 64, "p. 4", "Fine"),
                        lambda: self.board.accept("P2-father"),
                        lambda: self.board.take("sam", "P2-father"),
                    ):
                        with self.assertRaisesRegex(Refused, f"{name} may be living.*Stop"):
                            act()
                    self.assertEqual((self.rating("C3"), self.case.log()), ("uncertain", []))
                    self.board.set_person(person, {"life": "deceased"})
                    self.assertEqual(self.board.card("P2-father")["status"], "ready")

    def steps(self, parallel):
        for topic in ("tree-file", "P1"):
            with self.board.tx() as db:
                self.board.note_answer(db, topic, {"unknown": True})
        return steps.next_steps(self.case, self.board, parallel)["steps"]

    def test_adding_to_it_is_refused_too(self):
        self.reach("active")
        self.board.set_person("P2", {"life": "living"})
        row = {"source": "S1", "where": "p. 9", "says": "Bram, son of Tobias", "stance": "supports"}
        with self.assertRaisesRegex(Refused, "Bram Quillfeather may be living.*Stop"):
            self.board.add_reading("C3", dict(row, access="original"))
        fact = {"kind": "fact", "person": "P2", "summary": "Born at the mill", "with": "P2-father"}
        with self.assertRaisesRegex(Refused, "Bram Quillfeather may be living.*Stop"):
            self.board.add("claims", fact)

    def test_the_familys_word_can_still_be_added(self):
        self.board.set_person("P2", {"life": "living"})
        row = {"source": "S1", "where": "A talk", "says": "Tobias was his father", "stance": "supports"}
        self.board.add_reading("C3", dict(row, access="testimony"))


class NewEvidence(Setup):
    """A rated claim can gain evidence. It then needs a new review, and the case carries on meanwhile."""

    def rated(self, rating):
        self.board = Board(self.case, clock=lambda: self.now, data=DATA)
        self.board.set_person("P1", {"born": "1862, England"})
        self.reviewed("P1-father", {"C1": rating})
        self.board.accept("P1-father")

    def read(self, stance="supports", claim="C1"):
        row = {"source": "S3", "where": "clause 4", "says": "my son Bram", "stance": stance, "access": "original"}
        return self.board.add_reading(claim, row)

    def test_a_probable_link_with_a_second_record_goes_back_to_review_and_nothing_is_out_of_order(self):
        self.rated("probable")
        card = self.board.take("sam", "P1-father")
        self.assertEqual(self.read()["rating"], "uncertain")
        self.assertEqual(self.board.problems(), [])
        self.fill(card, {"C1": "confirmed"})
        card = self.board.submit("P1-father", "sam")
        self.assertEqual(self.board.problems(), [])
        self.board.review("P1-father", "lou", "pass", card["signature"], opened(self.case), "Two records agree")
        self.board.accept("P1-father")
        self.assertEqual((self.rating("C1"), self.board.problems()), ("confirmed", []))

    def test_a_confirmed_link_takes_no_more_support(self):
        self.rated("confirmed")
        with self.assertRaisesRegex(Refused, "C1 is already confirmed.*--stance contradicts"):
            self.read()
        self.assertEqual((self.rating("C1"), self.board.problems()), ("confirmed", []))

    def test_evidence_against_a_confirmed_link_opens_its_question_again(self):
        self.rated("confirmed")
        self.assertEqual(self.board.card("P1-father")["status"], "done")
        self.read("contradicts")
        self.assertEqual((self.rating("C1"), self.board.problems()), ("uncertain", []))
        self.assertEqual(self.board.card("P1-father")["status"], "ready")

    def test_a_link_that_was_ruled_out_can_come_back_with_new_evidence(self):
        self.rated("rejected")
        self.read()
        self.assertEqual((self.rating("C1"), self.board.problems()), ("uncertain", []))


class BothParents(Setup):
    """One record often names both parents, so one agent can research both and one reviewer can judge both."""

    def setUp(self):
        super().setUp()
        self.board = Board(self.case, clock=lambda: self.now, data=DATA)
        self.board.set_person("P1", {"born": "1862, England"})

    def asked(self):
        return {c["id"]: c for c in self.board.cards() if c["status"] in ("ready", "active", "submitted", "blocked")}

    def test_joining_puts_both_parents_under_one_question(self):
        self.board.join("C2", "P1-father")
        asked = self.asked()
        self.assertNotIn("P1-mother", asked)
        self.assertEqual(asked["P1-father"]["claims"], ["C1", "C2"])
        self.assertEqual(asked["P1-father"]["covers"], ["P1-father", "P1-mother"])
        self.assertEqual(asked["P1-father"]["title"], "Who were the parents of Ada Quillfeather?")

    def test_one_review_settles_both(self):
        self.read_the_baptism()
        self.board.take("kit", "P1-father")
        card = self.board.join("C2", "P1-father")
        self.fill(self.board.card("P1-father"), {"C1": "confirmed", "C2": "confirmed"})
        card = self.board.submit("P1-father", "kit")
        self.board.review("P1-father", "lou", "pass", card["signature"], "S1", "It names both")
        self.board.accept("P1-father")
        self.assertEqual((self.rating("C1"), self.rating("C2"), self.board.problems()), ("confirmed", "confirmed", []))
        self.assertEqual({k: self.board.card(k)["status"] for k in ("P1-father", "P1-mother")},
                         {"P1-father": "done", "P1-mother": "done"})  # fmt: skip

    def test_what_stays_open_goes_back_to_its_own_question_without_being_judged_twice(self):
        self.board.take("kit", "P1-father")
        self.board.join("C2", "P1-father")
        self.fill(self.board.card("P1-father"), {"C1": "confirmed", "C2": "probable"})
        card = self.board.submit("P1-father", "kit")
        self.board.review("P1-father", "lou", "pass", card["signature"], "S1 S2", "The mother is less plain")
        self.board.accept("P1-father")
        mother = self.board.card("P1-mother")
        self.assertEqual((mother["claims"], mother["covers"]), (["C2"], ["P1-mother"]))
        self.assertEqual(mother["judged"], mother["basis"])

    def test_a_new_claim_for_the_other_parent_can_join_as_it_is_added(self):
        t = self.case.tree()
        t["claims"] = [c for c in t["claims"] if c["id"] != "C2"]
        self.case.write_tree(t)
        self.board.take("kit", "P1-father")
        row = {
            "kind": "parent",
            "person": "P1",
            "other": "P3",
            "role": "mother",
            "summary": "Odile",
            "with": "P1-father",
        }
        key = self.board.add("claims", row)["id"]
        self.assertEqual(self.board.card("P1-father")["claims"], ["C1", key])
        self.assertNotIn("P1-mother", self.asked())

    def test_rivals_for_the_other_parent_move_together(self):
        rival = self.board.add(
            "claims", {"kind": "parent", "person": "P1", "other": "P5", "role": "mother", "summary": "x"}
        )
        self.board.join("C2", "P1-father")
        self.assertEqual(self.board.card("P1-father")["claims"], ["C1", "C2", rival["id"]])

    def test_a_question_someone_is_working_on_cannot_be_joined_to_another(self):
        self.board.take("kit", "P3-father")
        self.board.release("P3-father", "kit", "To free it")
        t = self.case.tree()
        t["claims"][1]["evidence"] = []  # so that both can be taken at once
        self.case.write_tree(t)
        self.board.take("lou", "P1-mother")
        with self.assertRaisesRegex(Refused, "P1-mother is being worked on by lou"):
            self.board.join("C2", "P1-father")

    def test_only_the_other_parent_of_the_same_child_can_join(self):
        for claim, question in (("C3", "P1-father"), ("C1", "P1-father"), ("C2", "P2-father"), ("C2", "C1")):
            with self.assertRaisesRegex(Refused, "other parent of the same child", msg=(claim, question)):
                self.board.join(claim, question)

    def test_a_probable_link_that_joins_is_judged_again(self):
        self.reviewed("P1-mother", {"C2": "probable"})
        self.board.accept("P1-mother")
        self.board.join("C2", "P1-father")
        self.assertEqual((self.rating("C2"), self.board.problems()), ("uncertain", []))
        self.assertEqual(self.board.card("P1-father")["claims"], ["C1", "C2"])

    def test_a_confirmed_link_has_nothing_to_join_for(self):
        self.read_the_baptism()
        self.reviewed("P1-mother", {"C2": "confirmed"})
        self.board.accept("P1-mother")
        with self.assertRaisesRegex(Refused, "C2 is already confirmed"):
            self.board.join("C2", "P1-father")


if __name__ == "__main__":
    unittest.main()
