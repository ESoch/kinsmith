import tempfile
import unittest
from pathlib import Path

from kinsmith import interview, plan, steps
from kinsmith.board import Board
from kinsmith.case import Case, Refused
from tests.family import tree
from tests.test_cli import run

ONE_PERSON = "0 HEAD\n0 @I1@ INDI\n1 NAME Ada /Quillfeather/\n1 BIRT\n2 DATE 1960\n2 PLAC Ohio\n0 TRLR\n"


class Setup(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.case = Case.create(Path(temp.name) / "mine", "Mine", "Ada Quillfeather")
        self.board = Board(self.case, clock=lambda: 1_800_000_000)  # January 2027

    def asked(self):
        found = interview.next_question(self.case.tree(), self.board.answers())
        return found and found["topic"]

    def say(self, topic, unknown=False, **given):
        return interview.answer(self.board, topic, given, unknown=unknown)

    def start(self, **root):
        self.say("tree-file", unknown=True)
        self.say("P1", **(root or {"born": "1989, Ohio", "life": "living"}))

    def person(self, key):
        return next(p for p in self.case.tree()["people"] if p["id"] == key)


class Order(Setup):
    def test_the_first_names_then_papers_at_home_then_grandparents(self):
        self.assertEqual(self.asked(), "P1")
        self.say("P1", born="1989, Ohio", life="living")
        self.assertEqual(self.asked(), "P1-father")
        self.say("P1-father", name="Bram Quillfeather", born="1960, Ohio", life="living")
        self.assertEqual(self.asked(), "P1-mother")
        self.say("P1-mother", name="Odile Marrowby", born="1962, Ohio", life="living")
        self.assertEqual(self.asked(), "tree-file")
        self.say("tree-file", unknown=True)
        self.assertEqual(self.asked(), "P2-father")
        self.say("P2-father", unknown=True)
        self.assertEqual(self.asked(), "P2-mother")
        self.say("P2-mother", unknown=True)
        self.assertEqual(self.asked(), "P3-father")

    def test_a_paper_saved_to_the_case_answers_the_question_about_papers(self):
        self.say("P1", born="1989, Ohio", life="living")
        self.say("P1-father", unknown=True)
        self.say("P1-mother", unknown=True)
        self.assertEqual(self.asked(), "tree-file")
        self.board.add("sources", {"citation": "Birth certificate, kept at home"})
        self.assertIsNone(self.asked())

    def test_the_question_about_papers_says_how_to_record_a_paper_a_tree_file_or_none(self):
        self.say("P1", born="1862, England", life="deceased")
        found = interview.next_question(self.case.tree(), self.board.answers())
        self.assertIn("add source", found["answer"])
        self.assertIn("import FILE", found["tree_file"])
        self.assertIn("answer tree-file --unknown", found["unknown"])

    def test_each_question_comes_with_the_command_that_records_the_answer(self):
        self.start()
        found = interview.next_question(self.case.tree(), self.board.answers())
        self.assertIn("Who is or was the father of Ada Quillfeather?", found["ask"])
        self.assertIn('answer P1-father --name "FULL NAME" --born', found["answer"])
        self.assertIn("answer P1-father --unknown", found["unknown"])

    def test_a_parent_who_has_died_is_still_asked_about_and_nothing_past_the_grandparents(self):
        self.start()
        self.say("P1-father", name="Bram Quillfeather", born="1930, Ohio", died="2004", life="deceased")
        self.say("P1-mother", name="Odile Marrowby", born="1952, Ohio", died="2010")
        for child in ("P2", "P3"):
            for role in ("father", "mother"):
                self.assertEqual(self.asked(), f"{child}-{role}")
                self.say(f"{child}-{role}", name=f"Tobias {child}{role}", born="1890, Ohio", died="1950")
        self.assertIsNone(self.asked())

    def test_a_starting_person_long_dead_needs_no_family_from_the_owner(self):
        self.start(born="1862, England", life="deceased")
        self.assertIsNone(self.asked())

    def test_a_starting_person_who_died_recently_is_asked_about(self):
        self.start(born="1950, Ohio", life="deceased")
        self.assertEqual(self.asked(), "P1-father")

    def test_i_dont_know_is_kept_in_the_case_not_in_the_tree(self):
        self.start()
        self.say("P1-father", unknown=True)
        self.assertEqual(self.asked(), "P1-mother")
        self.assertEqual((len(self.case.tree()["people"]), self.case.tree()["claims"]), (1, []))

    def test_what_is_already_in_the_tree_is_not_asked(self):
        self.case.write_tree(tree())
        self.board.set_person("P1", {"life": "living", "born": "1989"})
        self.assertEqual(self.asked(), "P2-mother")  # both parents and a grandfather are there already


class Answering(Setup):
    def test_one_answer_adds_the_person_and_the_family_claim_together(self):
        self.start()
        self.say("P1-mother", name="Odile Marrowby", aliases=["Odile Q"], born="about 1962, Ohio", life="living")
        odile, claim = self.person("P2"), self.case.tree()["claims"][0]
        self.assertEqual((odile["aliases"], odile["born"]), (["Odile Q"], "about 1962, Ohio"))
        link = claim["kind"], claim["role"], claim["person"], claim["other"]
        self.assertEqual(link, ("parent", "mother", "P1", "P2"))
        self.assertEqual(claim["rating"], "family")
        self.assertEqual(claim["summary"], "Odile Marrowby is the mother of Ada Quillfeather, as the family says")

    def test_a_life_nobody_stated_stays_unknown(self):
        self.start()
        self.say("P1-father", name="Bram Quillfeather")
        self.say("P1-mother", name="Odile Marrowby", born="1950", died="2001")
        self.assertEqual((self.person("P2")["life"], self.person("P3")["life"]), ("unknown", "deceased"))

    def test_answering_again_corrects_the_earlier_answer(self):
        self.start()
        self.say("P1-father", name="Bram Quilfether", born="1960")
        self.say("P1-father", name="Bram Quillfeather", died="2001")
        bram = self.person("P2")
        self.assertEqual((bram["name"], bram["born"], bram["died"]), ("Bram Quillfeather", "1960", "2001"))
        self.assertEqual((bram["life"], len(self.case.tree()["claims"])), ("deceased", 1))
        self.assertIn("Bram Quillfeather is the father", self.case.tree()["claims"][0]["summary"])

    def test_a_better_place_keeps_the_date_that_stood_before_a_house_number(self):
        self.start()
        self.say("P1-father", name="Bram Quillfeather", born="3 May 1890, 14 High Street, Leeds")
        self.say("P1-father", born="Whitby, England")
        self.assertEqual(self.person("P2")["born"], "3 May 1890, Whitby, England")

    def test_a_correction_keeps_what_the_owner_said_about_living(self):
        self.start()
        self.say("P1-mother", name="Odile Marrowby", life="living")
        self.say("P1-mother", born="1862, England")
        self.assertEqual(self.person("P2")["life"], "living")  # the owner said so

    def test_taking_an_answer_back_removes_what_it_added(self):
        self.start()
        self.say("P1-father", name="Bram Quillfeather")
        self.say("P1-father", unknown=True)
        self.assertEqual((len(self.case.tree()["people"]), self.case.tree()["claims"]), (1, []))
        self.say("P1-father", name="Tobias Quillfeather")
        self.assertEqual(self.person("P3")["name"], "Tobias Quillfeather")  # P2 is never given out again

    def test_a_reviewed_answer_is_no_longer_the_interviews_to_change(self):
        self.start()
        self.say("P1-father", name="Bram Quillfeather")
        t = self.case.tree()
        t["claims"][0]["review"] = {"task": "P1-father", "reviewer": "lou", "date": "2026-12-29", "packet": "abc"}
        self.case.write_tree(t)
        with self.assertRaisesRegex(Refused, "has been reviewed"):
            self.say("P1-father", name="Tobias Quillfeather")

    def test_a_parent_already_on_record_is_not_replaced(self):
        self.case.write_tree(tree())
        with self.assertRaisesRegex(Refused, "already has a father on record: Bram Quillfeather"):
            self.say("P1-father", name="Someone Else")

    def test_an_answer_must_say_something(self):
        for topic, given, message in (
            ("P1-father", {}, "--unknown"),
            ("P1-father", {"born": "1960"}, "--name"),
            ("P9-father", {"name": "X"}, "No person P9"),
            ("grandad", {"name": "X"}, "tree-file, a person such as P1"),
            ("tree-file", {}, "import FILE. If there is none"),
        ):
            with self.assertRaisesRegex(Refused, message):
                self.say(topic, **given)


class Imported(Setup):
    def bring(self):
        path = self.case.folder.parent / "one.ged"
        path.write_text(ONE_PERSON, encoding="utf-8")
        code, out, err = run("--case", str(self.case.folder), "import", str(path))
        self.assertEqual(code, 0, err)
        self.assertEqual(self.case.tree()["claims"][0]["kind"], "fact")

    def test_an_imported_tree_with_facts_can_be_interviewed_to_the_end(self):
        self.bring()
        asked = []
        for _ in range(20):
            topic = self.asked()
            if not topic:
                break
            asked.append(topic)
            if topic == "P1-mother":
                self.say(topic, name="Odile Marrowby", born="1935, Ohio")
                self.say(topic, born="1936, Ohio")
                self.say(topic, unknown=True)
            else:
                self.say(topic, unknown=True)
        self.assertEqual(asked[-2:], ["P1-father", "P1-mother"])
        self.assertIsNone(self.asked())


class NamesAlone(Setup):
    """Many owners give names and no dates."""

    def interviewed(self, grandparents):
        self.start(born="1950, Leeds, England", life="living")
        for number in range(20):  # the interview must end on its own
            topic = self.asked()
            if not topic:
                return
            if "-" not in topic:  # is this one still living?
                self.say(topic, unknown=True)
            elif topic.startswith("P1-") or grandparents:
                self.say(topic, name=f"Tobias Quillfeather {number}")
            else:
                self.say(topic, unknown=True)
        self.fail("the interview did not stop at the grandparents")

    def test_four_generations_of_names_lead_to_research_on_the_older_ones(self):
        self.interviewed(grandparents=True)
        older = {p["id"] for p in self.case.tree()["people"][3:]}
        asked = {q["place"][0] for q in plan.questions(self.case.tree()) if q["place"]}
        self.assertEqual((len(older), asked), (4, older))
        self.board.set_survey("skip", "owner")
        self.assertEqual(steps.next_steps(self.case, self.board)["steps"][0]["do"], "research")

    def test_and_to_a_stated_reason_where_nobody_looks(self):
        self.interviewed(grandparents=False)
        found = steps.next_steps(self.case, self.board)["steps"][0]
        self.assertEqual(found["do"], "done")
        self.assertEqual(len(found["stopped"]), 4)
        self.assertIn("may still be living", found["stopped"][0]["reason"])


if __name__ == "__main__":
    unittest.main()
