"""What an approval covers, and what takes it back."""

import json
import unittest

from kinsmith import approval, coverage
from kinsmith.case import Refused, digest
from tests import test_stories as stories
from tests.family import tree
from tests.test_board import Setup, opened
from tests.test_cli import run


class Case(Setup):
    """The invented family with dates and a saved page, so that there is something to change."""

    def setUp(self):
        super().setUp()
        self.page = self.case.folder / "documents" / "entry.txt"
        self.page.write_text("Ada, daughter of Bram Quillfeather, shoemaker")
        t = tree()
        for person, born in zip(t["people"], ("1889, England", "about 1862, England", "", "1830", "1820")):
            person.update({"born": born} if born else {})
        t["sources"][0].update(file="documents/entry.txt", sha256=digest(self.page.read_bytes()))
        copied = dict(source="S2", where="line 3", says="Ada, of Bram", stance="supports", access="index")
        t["claims"][0]["evidence"].append(copied)
        self.case.write_tree(t)

    def settle(self, task="P1-father", ratings=None):
        self.reviewed(task, {"C1": "confirmed"} if ratings is None else ratings)
        self.board.accept(task)
        self.assertEqual(self.board.problems(), [])

    def found(self):
        return "\n".join(self.board.problems())

    def row(self, t, key):
        return next(r for group in ("people", "sources", "claims") for r in t[group] if r["id"] == key)

    def by_hand(self, change):
        t = self.case.tree()
        change(t)
        self.case.write_tree(t)


class Covers(Case):
    """An approval covers the claims, who the people in them are and what the cited sources are."""

    def test_a_hand_edit_of_any_person_or_source_behind_a_settled_claim_is_found(self):
        self.settle()
        good = self.case.tree()
        edits = [
            ("P2", dict(name="Percival Ashgrove")),
            ("P1", dict(name="Someone Else")),
            ("P2", dict(born="1701, London, England")),
            ("P2", dict(born="")),
            ("P1", dict(born="1889, Scotland")),
            ("S1", dict(citation="Peerage roll 1701")),
            ("S1", dict(sha256="0" * 64)),
            ("S1", dict(sha256=None, file=None)),
            ("S1", dict(url="https://example.org/other")),
            ("S1", dict(copy_of="S3")),
            ("S2", dict(copy_of=None)),
        ]
        for key, changes in edits:
            with self.subTest(key=key, changes=changes):

                def change(t, key=key, changes=changes):
                    row = self.row(t, key)
                    row.update(changes)
                    for field in [f for f, value in changes.items() if value is None]:
                        del row[field]

                self.by_hand(change)
                self.assertIn(f"C1: changed since its signed review in P1-father: {key}", self.found())
                self.case.write_tree(good)
        self.assertEqual(self.board.problems(), [])

    def test_a_signed_claim_that_has_gone_is_reported_whatever_it_was_rated(self):
        self.settle("P2-father", {"C3": "confirmed", "C4": "rejected"})
        good = self.case.tree()
        for key in ("C3", "C4"):
            self.by_hand(lambda t, key=key: t["claims"].remove(self.row(t, key)))
            self.assertIn(f"{key}: judged in P2-father and no longer in the tree", self.found())
            self.case.write_tree(good)

    def test_what_changed_about_a_source_is_said_in_a_sentence(self):
        self.settle()
        for changes, said in (
            (dict(sha256="0" * 64), "S1 no longer has the same contents in its file"),
            (dict(copy_of="S3", url="https://example.org/other"), "S1 no longer has the same original behind it and "),
        ):
            good = self.case.tree()
            self.by_hand(lambda t, changes=changes: self.row(t, "S1").update(changes))
            self.assertIn(said, self.found())
            self.case.write_tree(good)

    def test_two_names_cannot_be_swapped(self):
        self.settle("P2-father", {"C3": "confirmed", "C4": "rejected"})

        def swap(t):
            one, two = self.row(t, "P4"), self.row(t, "P5")
            one["name"], two["name"] = two["name"], one["name"]

        self.by_hand(swap)
        self.assertIn("C3: changed since its signed review", self.found())
        self.assertIn("C4: changed since its signed review", self.found())

    def test_the_starting_person_cannot_be_swapped(self):
        self.settle()
        self.by_hand(lambda t: t.update(root="P2"))
        self.assertIn("the starting person was P1 and is now P2", self.found())

    def test_a_command_that_changes_who_someone_is_takes_the_approval_back_and_says_so(self):
        self.settle()
        out = self.board.set_person("P2", {"name": "Percival Ashgrove"})
        self.assertEqual(len(out["taken_back"]), 1)
        self.assertIn("C1 (Bram is the father of Ada)", out["taken_back"][0])
        self.assertIn("P2 was Bram Quillfeather", out["taken_back"][0])
        self.assertEqual((self.rating("C1"), self.board.problems()), ("uncertain", []))
        self.assertEqual(self.board.card("P1-father")["status"], "ready")

    def test_a_command_does_not_hide_what_was_changed_by_hand_before_it(self):
        self.settle()
        self.by_hand(lambda t: self.row(t, "P2").update(name="Percival Ashgrove"))
        self.board.add("people", {"name": "Wenna", "aliases": [], "life": "deceased"})
        self.assertIn("C1: changed since its signed review", self.found())

    def test_a_date_made_more_exact_and_another_spelling_keep_the_approval(self):
        self.settle()
        for changes in (
            {"aliases": ["Abram Quilfether", "Bram Quilfeather"]},
            {"born": "3 May 1862, Nether Sallow, England"},
            {"died": "1931, Nether Sallow, England"},
        ):
            self.assertNotIn("taken_back", self.board.set_person("P2", changes))
        self.assertEqual((self.rating("C1"), self.board.problems()), ("confirmed", []))
        # Each change is held against what was approved, so small steps cannot add up to another person.
        self.assertIn("taken_back", self.board.set_person("P2", {"born": "3 May 1892, Nether Sallow, England"}))

    def test_what_changes_between_the_review_and_acceptance_is_refused(self):
        for change in (
            lambda: self.board.set_person("P2", {"name": "Percival Ashgrove"}),
            lambda: self.by_hand(lambda t: self.row(t, "S1").update(citation="Peerage roll")),
        ):
            card = self.reviewed()
            change()
            with self.assertRaisesRegex(Refused, "P1-father was submitted"):
                self.board.accept("P1-father")
            self.assertIn("P1-father was submitted", self.board.overtaken("P1-father"))
            self.board.review("P1-father", "lou", "return", card["signature"], "Nothing", "Overtaken")

    def test_changed_evidence_cannot_be_given_a_fresh_fingerprint_under_an_approval(self):
        self.settle()
        self.page.write_text("Ada, daughter of Percival")
        self.assertIn("S1: documents/entry.txt has changed", self.found())
        self.board.add_need("open", "P1-mother", "Save the page again", "A clearer copy")
        out = self.board.need_done(1, file="documents/entry.txt", source="S1")
        self.assertIn("C1", out["taken_back"][0])
        self.assertEqual((self.rating("C1"), self.board.problems()), ("uncertain", []))


class EditedPage(Case):
    """A saved page that was edited is no longer what the packet was judged from."""

    def test_a_packet_that_rests_on_it_cannot_be_passed(self):
        card, was = self.submitted(), self.page.read_text()
        self.page.write_text("Ada, daughter of Percival")
        decide = ("P1-father", "lou", "pass", card["signature"], opened(self.case), "Fine")
        with self.assertRaises(Refused) as caught:
            self.board.review(*decide)
        for words in ("S1: documents/entry.txt has changed since it was saved", "Put the original back"):
            self.assertIn(words, str(caught.exception))
        self.assertEqual(self.board.card("P1-father")["status"], "submitted")
        self.page.write_text(was)
        self.assertEqual(self.board.review(*decide)["status"], "passed")

    def test_it_can_be_sent_back_and_holds_up_no_other_packet(self):
        will = self.case.folder / "documents" / "will.txt"
        will.write_text("To my grandson Jory")
        more = dict(file="documents/will.txt", sha256=digest(will.read_bytes()))
        self.by_hand(lambda t: self.row(t, "S3").update(more))
        card = self.submitted()
        will.write_text("To my grandson Percival")  # nothing in this packet cites it
        decide = ("P1-father", "lou", "pass", card["signature"], opened(self.case), "Fine")
        self.assertEqual(self.board.review(*decide)["status"], "passed")
        self.page.write_text("Ada, daughter of Percival")
        told = self.board.review("P1-father", "lou", "return", card["signature"], "", "The page was edited")
        self.assertEqual(told["status"], "ready")


class StoryOnAProbableLink(stories.Setup):
    def test_another_mother_put_forward_takes_it_off(self):
        self.passed(self.first(stories.says("Ada was probably the daughter of Odile.", "C2")))
        self.assertEqual(self.shown(), ["T1"])
        read = ("--source", "S1", "--where", "entry 14", "--says", "Ada, daughter of Bram", "--access", "original")
        rival = ("add", "parent", "P1", "Sabina Marrowby", "--role", "mother", *read)
        code, out, err = run("--case", self.case.folder, *rival)
        self.assertEqual(code, 0, err)
        self.assertIn("C2", json.loads(out)["taken_back"][0])
        self.assertEqual(self.shown(), [])


class LateRival(Case):
    """Rivals are judged together, whenever they turn up."""

    def rival(self, **more):
        row = dict(kind="parent", person="P1", other="P4", role="father", summary="Tobias is the father of Ada")
        return self.board.add("claims", dict(row, **more))

    def both(self):
        card = self.board.card("P1-father")
        self.assertEqual((card["status"], card["claims"]), ("ready", ["C1", "C5"]))

    def test_one_that_comes_before_the_review_voids_the_packet(self):
        card = self.submitted()
        self.rival()
        with self.assertRaisesRegex(Refused, "C5 is another candidate"):
            self.board.review("P1-father", "lou", "pass", card["signature"], "p. 4", "Fine")
        self.board.review("P1-father", "lou", "return", card["signature"], "p. 4", "A rival came in")
        self.both()

    def test_one_that_comes_after_the_review_stops_the_acceptance(self):
        card = self.reviewed()
        self.rival()
        self.assertIn("C5 is another candidate", self.board.overtaken("P1-father"))
        with self.assertRaisesRegex(Refused, "C5 is another candidate"):
            self.board.accept("P1-father")
        self.board.review("P1-father", "lou", "return", card["signature"], "p. 4", "A rival came in")
        self.both()

    def test_one_that_comes_after_acceptance_opens_the_question_again(self):
        self.settle()
        out = self.rival()
        self.assertIn("C1 (Bram is the father of Ada)", out["taken_back"][0])
        self.assertIn("C5", out["taken_back"][0])
        self.assertEqual((self.rating("C1"), self.board.problems()), ("uncertain", []))
        self.both()

    def test_a_probable_link_goes_back_as_a_confirmed_one_does(self):
        """Both take a second agent, so neither keeps its rating beside a candidate that nobody held against it."""
        entry = {"source": "S1", "where": "p. 4", "says": "and Odile", "stance": "supports", "access": "original"}
        self.board.add_reading("C2", entry)
        self.settle("P1-father", {"C1": "probable"})
        self.settle("P1-mother", {"C2": "probable"})
        out = self.rival()
        self.assertIn("C1 (Bram is the father of Ada)", out["taken_back"][0])
        self.assertIn("C5 is another candidate, and rivals are judged together", out["taken_back"][0])
        self.assertIn("C2", out["taken_back"][1])  # from the same record, so it falls with the first
        self.assertEqual([self.rating(key) for key in ("C1", "C2")], ["uncertain"] * 2)
        self.assertIsNone(self.row(self.case.tree(), "C1")["review"])
        self.assertEqual(self.board.problems(), [])
        self.both()

    def test_one_that_was_judged_and_then_gains_evidence_does_too(self):
        self.settle("P2-father", {"C3": "confirmed", "C4": "uncertain"})
        self.assertEqual(self.board.card("P2-father")["status"], "done")
        row = {"source": "S1", "where": "p. 9", "says": "Bram, son of Tobias, carter"}
        out = self.board.add_reading("C4", dict(row, stance="supports", access="original"))
        self.assertIn("C3", out["taken_back"][0])
        card = self.board.card("P2-father")
        self.assertEqual((card["status"], card["claims"]), ("ready", ["C3", "C4"]))

    def test_one_that_was_written_in_by_hand_is_asked_about_too(self):
        self.settle()

        def change(t):
            row = dict(self.row(t, "C1"), id="C5", other="P4", rating="uncertain", review=None)
            t["claims"].append(row)

        self.by_hand(change)
        self.both()

    def test_one_from_a_family_tree_file_does_too(self):
        self.settle()
        (self.case.folder / "documents" / "tree.ged").write_text("0 HEAD")
        people = [
            {"key": "I1", "name": "Ada Quillfeather", "aliases": [], "life": "deceased"},
            {"key": "I2", "name": "Jory Quillfeather", "aliases": [], "life": "deceased"},
        ]
        link = {"kind": "parent", "person": "I1", "other": "I2", "role": "father", "summary": "Jory, father of Ada"}
        rows = {"people": people, "claims": [link], "skipped": []}
        out = self.board.bring_in(rows, "A family tree file", "documents/tree.ged", add=True)
        self.assertIn("C1", out["taken_back"][0])
        self.both()

    def test_the_same_link_cannot_be_added_twice(self):
        with self.assertRaisesRegex(Refused, "C1 already says that"):
            self.rival(other="P2")


class SameRecord(Case):
    """Links of one child that rest on one record stand or fall together."""

    def both(self, father="confirmed"):
        """One baptism names both of Ada's parents: C1 cites it, and C2 cites an index made from it."""
        entry = {"source": "S1", "where": "p. 4", "says": "and Odile", "stance": "supports", "access": "original"}
        self.board.add_reading("C2", entry)
        self.settle("P1-father", {"C1": father})
        self.settle("P1-mother", {"C2": "confirmed"})

    def against(self, claim="C1", source="S3"):
        row = {"source": source, "where": "clause 4", "says": "Ada, daughter of my son Jory"}
        return self.board.add_reading(claim, dict(row, stance="contradicts", access="original"))

    def test_evidence_against_one_parent_opens_the_other_from_the_same_record(self):
        self.both()
        out = self.against()
        self.assertEqual([x[:2] for x in out["taken_back"]], ["C1", "C2"])
        self.assertIn("C2 (Odile is the mother of Ada)", out["taken_back"][1])
        self.assertIn("same record as C1", out["taken_back"][1])
        self.assertEqual((self.rating("C1"), self.rating("C2"), self.board.problems()), ("uncertain", "uncertain", []))
        self.assertEqual({self.board.card(q)["status"] for q in ("P1-father", "P1-mother")}, {"ready"})

    def test_so_does_a_change_that_takes_the_approval_back(self):
        self.both()
        out = self.board.set_person("P2", {"name": "Percival Ashgrove"})
        self.assertEqual([x[:2] for x in out["taken_back"]], ["C1", "C2"])

    def test_so_does_ruling_one_out(self):
        self.both(father="uncertain")  # the entry was plain about the mother alone
        self.reviewed("P1-father", {"C1": "rejected"})
        card = self.board.accept("P1-father")
        self.assertIn("C2 (Odile is the mother of Ada)", card["taken_back"][0])
        self.assertEqual((self.rating("C1"), self.rating("C2"), self.board.problems()), ("rejected", "uncertain", []))
        self.assertEqual(self.board.card("P1-mother")["status"], "ready")

    def test_a_link_on_another_record_stands(self):
        self.settle()
        t = self.case.tree()
        self.row(t, "C2")["evidence"] = [dict(self.row(t, "C2")["evidence"][0], source="S3", access="original")]
        self.case.write_tree(t)
        self.settle("P1-mother", {"C2": "confirmed"})
        self.assertEqual([x[:2] for x in self.against()["taken_back"]], ["C1"])
        self.assertEqual(self.rating("C2"), "confirmed")

    def test_a_family_tree_file_is_no_record_so_it_ties_nothing_together(self):
        t = self.case.tree()
        t["sources"].append({"id": "S4", "citation": "A family tree file"})
        said = dict(source="S4", where="the file", says="Their parents", stance="supports", access="testimony")
        self.row(t, "C1")["evidence"].append(said)
        self.row(t, "C2")["evidence"] = [dict(said), dict(said, source="S3", access="original")]
        self.case.write_tree(t)
        self.settle()
        self.settle("P1-mother", {"C2": "confirmed"})
        self.assertEqual([x[:2] for x in self.against()["taken_back"]], ["C1"])

    def test_rivals_ruled_out_in_one_packet_do_not_open_each_other_for_ever(self):
        self.settle("P2-father", {"C3": "rejected", "C4": "rejected"})
        self.assertEqual((self.rating("C3"), self.rating("C4")), ("rejected", "rejected"))


class Exact(unittest.TestCase):
    def test_what_counts_as_more_exact(self):
        for old, new, kept in (
            ("", "1701, London", True),
            ("about 1862", "3 May 1862", True),
            ("about 1862, England", "3 May 1862, Nether Sallow, England", True),
            ("1862, England", "Nether Sallow, England, 1862", False),  # no year is read behind a place
            ("May 1862", "3 May 1862", True),
            ("3 Mar 1862", "3rd March 1862", True),
            ("between 1860 and 1864", "1863", True),
            ("before 1862", "1840", True),
            ("after 1891", "1901", True),
            ("1860s", "1865", True),
            ("about 1862", "1880", False),
            ("between 1860 and 1864", "1866", False),
            ("before 1862", "1864", False),
            ("after 1891", "1889", False),
            ("3 May 1862", "4 May 1862", False),
            ("3 May 1862", "3 June 1862", False),
            ("3 May 1862", "1862", False),
            ("1862", "about 1862", False),
            ("1862", "", False),
            ("1862, England", "1862, Scotland", False),
            ("1862, England", "1862", False),
            ("Leeds", "Leeds or Hull", False),
            ("England", "New England, United States", False),
            ("1860, England", "1860-75, England", False),
            ("1860, England", "not 1860, England", False),
            ("1860, England", "until 1860, England", False),
            ("1860, England", "1860 (doubtful), England", False),
            ("1860, England", "roughly 1860, England", False),
            ("1860, England", "1860 or 1861, England", False),
            ("1860, England", "since 1860, England", False),
            ("before 1860, England", "1855, England", True),
            ("1860-75, England", "1860-75, Leeds, England", True),
        ):
            with self.subTest(old=old, new=new):
                self.assertEqual(approval.refines(old, new, coverage.load()), kept)


if __name__ == "__main__":
    unittest.main()
