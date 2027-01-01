import contextlib
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from kinsmith import cli, coverage, interview, site, steps
from kinsmith.board import Board
from kinsmith.case import Case, Refused
from tests.family import opened, told, tree

DATA = coverage.load(Path(__file__).parent / "records.json")


class Setup(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.now = 1_800_000_000
        self.case = Case.create(Path(temp.name) / "mine", "Mine", "Ada Quillfeather")
        self.board = Board(self.case, clock=lambda: self.now, data=DATA)

    def rows(self, question):
        return self.board.card(question)["checklist"]

    def next(self, parallel=1):
        return steps.next_steps(self.case, self.board, parallel)

    def does(self, parallel=1):
        return [s["do"] for s in self.next(parallel)["steps"]]

    def ready(self):
        """A case with an interview behind it, and no survey."""
        interview.answer(self.board, "tree-file", {}, unknown=True)
        interview.answer(self.board, "P1", {"born": "1862, England", "life": "deceased"})
        if self.board.survey()["status"] == "ready":
            self.board.set_survey("skip", "owner")

    def family(self):
        """The invented family, so that there are several children to research."""
        self.ready()
        t = tree()
        t["people"][0].update(born="1862, England")
        self.case.write_tree(t)

    def research(self, step, result="absent", ratings=None, card=None):
        """Do what the brief asks of a researcher."""
        card = card or self.board.take(step["agent"], step["question"])
        folder = self.case.folder / "work" / card["folder"]
        rows = json.loads((folder / "attempts.json").read_text())
        for n, row in enumerate(rows):
            row.update(query=f"q{n}", locator=card["folder"], finding="Read")
            row.update(alternative="None", limit="None", next="x")
            row.update(read="original", result=result, check="A neighbour's entry was plain")
        (folder / "attempts.json").write_text(json.dumps(rows))
        votes = ratings or dict.fromkeys(card["claims"], "uncertain")
        votes = {k: {"rating": v, "reason": "What the page shows"} for k, v in votes.items()}
        (folder / "judgments.json").write_text(json.dumps(votes))
        (folder / "research.md").write_text("Read the pages listed.\n")
        return self.board.submit(step["question"], step["agent"])

    def review(self, step):
        signature = self.board.card(step["question"])["signature"]
        self.board.review(step["question"], step["agent"], "pass", signature, opened(self.case), "Agrees")

    def look_in_print(self, step):
        """A survey that finds nothing."""
        self.board.set_survey("take", step["agent"])
        self.board.set_survey("done", step["agent"], "Nothing is published")

    def follow(self, limit=300):
        """Carry out whatever `next` says until it says done."""
        for _ in range(limit):
            found = self.next(3)
            for step in found["steps"]:
                if step["do"] == "done":
                    return found
                acts = {"survey": self.look_in_print, "research": self.research, "review": self.review}
                acts.get(step["do"], lambda s: self.board.accept(s["question"]))(step)
        self.fail("next never said done")


class AfterAnHour(Setup):
    """One "let's start" once ran for five hours. The owner is asked after one, unless they said not to."""

    def later(self, minutes):
        self.now += minutes * 60

    def step(self, parallel=1):
        return self.next(parallel)["steps"][0]

    def question(self, minutes):
        """One question researched, reviewed and accepted, with this long before each of the last two."""
        self.research(self.step())
        self.later(minutes)
        self.review(self.step())
        self.later(minutes)
        self.board.accept(self.step()["question"])

    def test_the_pause_comes_after_an_hour_and_not_before(self):
        self.family()
        self.question(20)
        self.later(19)
        self.assertEqual(self.step()["do"], "research")
        self.later(2)
        found = self.next()
        self.assertEqual([s["do"] for s in found["steps"]], ["pause"])
        pause = found["steps"][0]
        self.assertEqual(pause["go_on"], "./kinsmith next --go-on")
        self.assertEqual(pause["run_through"], "./kinsmith next --run-through")
        self.assertTrue(pause["open"], "what is still open")
        for words in ("about an hour", f"Questions still open: {pause['open_in_all']}", "Shall I go on"):
            self.assertIn(words, found["say"])
        self.assertNotRegex(found["say"], r"kinsmith|\b[PSC]\d")
        self.assertEqual(self.does(), ["pause"], "it waits for the owner")

    def test_a_probable_link_is_not_told_as_open_and_the_list_stays_short(self):
        # A link that waits for a better record has an answer. One agent told the owner their own father was open.
        self.family()
        step = self.step()
        card = self.board.take(step["agent"], step["question"])
        self.board.add_need("open", step["question"], "The marriage page", "It needs a sign-in")
        self.research(step, ratings=dict.fromkeys(card["claims"], "probable"), card=card)
        self.review(self.step())
        self.board.accept(step["question"])
        self.assertEqual(self.board.card(step["question"])["status"], "waiting")
        with mock.patch.object(self.board, "worked", return_value=3600), mock.patch.object(steps, "MOST", 1):
            found = self.next()
        pause = found["steps"][0]
        self.assertEqual((pause["do"], len(pause["open"])), ("pause", 1))
        cards = [c for c in self.board.cards() if c["status"] in ("ready", "waiting")]
        self.assertEqual(pause["open_in_all"], len(cards) - 1, "all but the probable one")
        self.assertIn(f"Questions still open: {len(cards) - 1}.", found["say"])
        self.assertNotIn(card["title"], pause["open"])
        self.assertLess(list(pause).index("run_through"), list(pause).index("open"), "a long answer may be cut")
        # In the five hours 116 links were checked, and six ancestors reached: the rest hung on a link that was not
        known = len(steps.T.Descent(self.case.tree()).nearest) - 1
        self.assertEqual((pause["people_reached"], pause["people_found"]), (1, known))
        self.assertIn(
            f"reached by checked links alone: 1. Further names that hang on an unchecked link: {known - 1}.",
            found["say"],
        )

    def test_the_familys_word_about_a_living_child_reaches_their_parent(self):
        self.family()
        t = self.case.tree()
        link = next(c for c in t["claims"] if c["kind"] == "parent" and c["person"] == t["root"])
        for rating, alive, reached in (("family", True, 1), ("family", False, 0), ("uncertain", True, 0)):
            with mock.patch.object(steps.T, "living", return_value={t["root"]} if alive else set()):
                self.assertEqual(steps._reached(dict(t, claims=[dict(link, rating=rating)])), reached, rating)

    def test_agents_at_work_finish_and_are_reviewed_first(self):
        self.family()
        one, two = self.next(2)["steps"]
        cards = [self.board.take(step["agent"], step["question"], 180) for step in (one, two)]
        self.later(25)
        self.research(one, card=cards[0])
        self.later(25)
        review = next(s for s in self.next(2)["steps"] if s["do"] == "review")
        self.review(review)
        self.later(15)
        self.assertEqual(self.does(2), ["accept"])
        self.board.accept(one["question"])
        found = self.next(2)
        self.assertEqual([s["do"] for s in found["steps"]], ["wait"], "nothing new is begun")
        self.research(two, card=cards[1])
        self.assertEqual(self.does(2), ["review"], "what was handed in is still checked")
        self.review(self.step(2))
        self.board.accept(two["question"])
        found = self.next(2)
        self.assertEqual([s["do"] for s in found["steps"]], ["pause"])
        self.assertNotIn("still_out", found)

    def test_going_on_gives_a_full_new_hour(self):
        self.family()
        self.question(25)
        self.later(11)
        self.assertEqual(self.does(), ["pause"])
        self.board.go_on()
        self.assertEqual(self.step()["do"], "research")
        self.question(20)
        self.later(19)
        self.assertEqual(self.step()["do"], "research")
        self.later(2)
        self.assertEqual(self.does(), ["pause"])

    def test_an_owner_who_said_to_run_through_is_not_asked(self):
        self.family()
        self.board.go_on(through=True)
        for _ in range(3):
            self.question(25)
            self.assertNotEqual(self.step()["do"], "pause")
        self.board.go_on()  # and they may want the pauses back
        self.question(25)
        self.later(11)
        self.assertEqual(self.does(), ["pause"])

    def test_the_days_a_case_stood_still_do_not_count(self):
        self.family()
        self.question(20)
        self.later(3 * 24 * 60)
        self.assertEqual(self.step()["do"], "research")
        self.assertEqual(self.board.worked(), 40 * 60)

    def test_nothing_is_paused_while_the_owner_is_asked_or_when_nothing_is_left(self):
        with mock.patch.object(steps, "STRETCH", 0):
            self.assertEqual(self.does(), ["ask"])
        self.family()
        self.follow()
        with mock.patch.object(steps, "STRETCH", 0):
            self.assertEqual(self.does(), ["done"])

    def test_the_owner_s_two_answers_are_options_of_next(self):
        def said(*options):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(cli.main(["--case", str(self.case.folder), "next", *options]), 0)
            return json.loads(out.getvalue())["steps"][0]["do"]

        self.now = int(time.time()) - 70 * 60  # the command goes by the real clock
        self.family()
        self.question(25)
        self.assertEqual(said(), "pause")
        self.assertEqual(said("--go-on"), "research")
        self.assertEqual(said(), "research")
        self.assertEqual(said("--run-through"), "research")
        with mock.patch.object(steps, "STRETCH", 1):
            self.assertEqual(said(), "research", "no more pauses, however long it runs")


class Order(Setup):
    def test_a_broken_case_is_fixed_before_anything(self):
        t = tree()
        t["claims"][0].update(rating="confirmed", reason="Obvious")
        self.case.write_tree(t)
        found = self.next()
        self.assertEqual([s["do"] for s in found["steps"]], ["fix"])
        self.assertIn("without a signed review", found["steps"][0]["problems"][0])

    def test_a_file_that_cannot_be_read_is_also_something_to_fix(self):
        (self.case.folder / "tree.json").write_text("{")
        self.assertEqual(self.does(), ["fix"])

    def test_the_owner_is_asked_before_anything_is_researched(self):
        found = self.next()
        self.assertEqual([s["do"] for s in found["steps"]], ["ask"])
        self.assertEqual(found["steps"][0]["topic"], "P1")
        self.assertTrue(found["say"].endswith("?"), found["say"])

    def test_then_research_with_a_new_agent_and_a_brief_that_stands_alone(self):
        self.ready()
        step = self.next()["steps"][0]
        self.assertEqual((step["do"], step["question"], step["agent"]), ("research", "P1-father", "researcher-1"))
        for needed in (
            str(self.case.folder),
            "researcher-1",
            "Who was the father of Ada Quillfeather?",
            "born 1862, England",
            "civil-birth",
            "Search the registration district",
            ".agents/skills/family-research/SKILL.md",
            "take P1-father --agent researcher-1",
            "submit P1-father --agent researcher-1",
            "need add --question P1-father --kind",
            "absent needs a check",
        ):
            self.assertIn(needed, told(self, step))
        self.assertEqual(self.next()["steps"][0]["agent"], "researcher-2")

    def test_the_parents_of_one_child_are_not_researched_by_two_agents_at_once(self):
        self.ready()
        (step,) = self.next(6)["steps"]
        self.assertEqual(step["question"], "P1-father")
        self.board.take(step["agent"], step["question"])
        self.assertEqual(self.does(6), ["wait"])

    def test_the_brief_names_the_field_methods_and_the_skill_says_how_to_count_a_book(self):
        self.ready()
        brief = told(self, self.next()["steps"][0])
        (named,) = re.findall(r"Before your first search, read (\S+\.md)", brief)
        methods = Path(steps.__file__).parent / "start" / named.replace(".agents/", "")
        self.assertIn("Prove the silence", methods.read_text(encoding="utf-8"))
        skill = methods.parent.parent / "SKILL.md"  # agents often read no further than this
        self.assertIn("count them and open the last one", skill.read_text(encoding="utf-8"))

    def test_the_brief_says_how_to_judge_the_other_parent_along_with_this_one(self):
        self.ready()
        brief = told(self, self.next()["steps"][0])
        self.assertIn("If a record also names the mother", brief)
        self.assertIn("--role mother --with P1-father", brief)
        self.family()
        brief = told(self, self.next()["steps"][0])
        self.assertIn("C2 (uncertain): Odile is the mother of Ada", brief)
        self.assertIn("join C2 P1-father", brief)
        self.board.join("C2", "P1-father")
        self.assertNotIn("If a record also names", told(self, self.next()["steps"][0]))

    def test_review_comes_before_new_research_and_accept_before_both(self):
        self.family()
        self.research(self.next()["steps"][0])
        found = self.next(2)["steps"]
        self.assertEqual([s["do"] for s in found], ["review", "research"])
        self.assertEqual(found[0]["question"], "P1-father")
        self.assertNotEqual(found[1]["question"], "P1-mother")
        reviewer = found[0]
        self.assertEqual(reviewer["agent"], "reviewer-1")
        self.assertIn(".agents/skills/evidence-review/SKILL.md", told(self, reviewer))
        self.assertIn("packet P1-father --conclusions", told(self, reviewer))
        self.assertNotIn("What the page shows", told(self, reviewer))
        self.assertIn("--opened 'IDS OF THE SOURCES YOU OPENED' --note 'WHERE IN EACH, AND WHY'", told(self, reviewer))
        self.review(reviewer)
        self.assertEqual(self.does(3), ["accept"])

    def test_steps_never_share_a_record(self):
        self.family()
        found = self.next(6)["steps"]
        cards = {c["id"]: c for c in self.board.cards()}
        held = [k for s in found for k in cards[s["question"]]["origins"] + cards[s["question"]]["claims"]]
        self.assertEqual(len(held), len(set(held)))
        self.assertGreater(len(found), 1)

    def test_from_one_to_six_at_a_time(self):
        self.family()
        self.assertEqual(len(self.next(2)["steps"]), 2)
        for wrong in (0, 7):
            with self.assertRaisesRegex(Refused, "1 to 6"):
                self.next(wrong)

    def test_when_everything_is_in_hand_it_says_wait_and_who_holds_what(self):
        self.ready()
        for step in self.next(6)["steps"]:
            self.board.take(step["agent"], step["question"])
        found = self.next()
        self.assertEqual([s["do"] for s in found["steps"]], ["wait"])
        holding = [(h["question"], h["agent"]) for h in found["steps"][0]["holding"]]
        self.assertIn(("P1-father", "researcher-1"), holding)

    def test_waiting_says_until_when_and_how_to_hand_back_what_a_lost_agent_holds(self):
        self.ready()
        step = self.next()["steps"][0]
        self.board.take(step["agent"], step["question"])
        found = self.next()
        (held,) = found["steps"][0]["holding"]
        self.assertIn("Waiting for another agent", found["say"])
        self.assertEqual((held["agent"], held["question"]), ("researcher-1", "P1-father"))
        words = shlex.split(held["hand_back"])
        self.assertEqual(words[:4], ["./kinsmith", "release", "P1-father", "--agent"])
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["--case", str(self.case.folder), *words[1:]]), 0)
        self.assertEqual(self.does(), ["research"])

    def test_a_correction_outlives_the_agent_that_was_making_it(self):
        self.ready()
        card = self.research(self.next()["steps"][0])
        self.board.add_need("open", "P1-father", "The marriage page", "It needs a sign-in")
        self.board.review("P1-father", "lou", "return", card["signature"], "Opened p. 4", "Cite the page")
        for _ in range(3):  # the last times after an agent stopped
            (step,) = self.next()["steps"]
            self.assertEqual((step["do"], step["question"]), ("research", "P1-father"))
            self.assertIn("Sent back by a reviewer. Correct this first:\n- lou: Cite the page", told(self, step))
            self.assertIn("Asked of the owner and still open:\n- The marriage page", told(self, step))
            self.board.take(step["agent"], "P1-father")
            (held,) = self.next()["steps"][0]["holding"]
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(cli.main(["--case", str(self.case.folder), *shlex.split(held["hand_back"])[1:]]), 0)

    def test_a_lost_agent_does_not_hold_what_the_tree_no_longer_asks(self):
        self.ready()
        claim = self.board.add("claims", dict(kind="fact", person="P1", summary="Ada was a miller"))["id"]
        self.board.take("kit", claim)
        self.board.withdraw(claim, "A slip")
        self.now += 7201
        self.assertEqual(self.board.card(claim)["status"], "stale")

    def test_when_only_the_owner_can_move_it(self):
        self.ready()
        for question in ("P1-father", "P1-mother"):
            self.board.add_need("open", question, "The baptism page", "It needs a sign-in", url="https://example.org/")
        found = self.next()
        self.assertEqual([s["do"] for s in found["steps"]], ["person"])
        needs = found["steps"][0]["needs"]
        self.assertEqual([n["id"] for n in needs], [1, 2])
        self.assertIn("need done 1", needs[0]["done"])
        self.assertIn("2 things", found["say"])

    def test_it_does_not_say_all_is_done_while_other_kinds_of_record_are_open(self):
        self.ready()
        for question in ("P1-father", "P1-mother"):
            self.board.add_need("open", question, "The baptism page", "It needs a sign-in")
        said = self.next()["say"]
        self.assertNotIn("Everything", said)
        self.assertIn("2 questions wait for you", said)
        left = sum(r["status"] == "untried" for k in ("P1-father", "P1-mother") for r in self.rows(k))
        self.assertGreater(left, 1)
        self.assertIn(f"{left} other searches are still open there", said)

    def test_the_owner_can_answer_for_a_person_found_to_be_living_when_the_tree_holds_facts(self):
        self.ready()
        self.board.add("claims", dict(kind="fact", person="P1", summary="Ada was a miller"))
        self.board.set_person("P1", {"life": "living"})
        interview.answer(self.board, "P1-mother", {}, unknown=True)
        self.assertEqual(interview.answer(self.board, "P1-father", {"name": "Bram Quillfeather"})["person"]["id"], "P2")

    def test_the_owner_is_not_asked_about_a_question_nobody_is_asking_any_more(self):
        self.ready()
        for question in ("P1-father", "P1-mother"):
            self.board.add_need("open", question, "The baptism page", "It needs a sign-in")
        self.board.set_person("P1", {"life": "living"})
        for topic in ("P1-father", "P1-mother"):  # a living person's parents are the owner's to say
            interview.answer(self.board, topic, {}, unknown=True)
        self.assertEqual(self.does(), ["done"])


class AtWork(Setup):
    """The main session starts agents in the background, and asks again as soon as one of them reports."""

    def setUp(self):
        super().setUp()
        self.family()

    def kp(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(["--case", str(self.case.folder), *args]), 0)
        return json.loads(out.getvalue())

    def handed_in(self):
        """P1-father waits for a review. Returns the step for its reviewer."""
        self.research(self.next()["steps"][0])
        (step,) = self.next()["steps"]
        self.assertEqual((step["do"], step["question"]), ("review", "P1-father"))
        return step

    def reviews(self, parallel=6):
        return [s["agent"] for s in self.next(parallel)["steps"] if s["do"] == "review"]

    def out(self):
        return [(held["question"], held["agent"]) for held in self.next(6).get("still_out", [])]

    def test_a_review_somebody_has_opened_is_not_given_to_a_second_agent(self):
        step = self.handed_in()
        self.assertEqual(len(self.reviews()), 1)  # `next` alone gives nothing away: its agent may never start
        self.board.hold(step["question"], step["agent"])
        self.assertEqual((self.reviews(), self.out()), ([], [("P1-father", step["agent"])]))
        self.review(step)
        self.assertEqual((self.does(6), self.out()), (["accept"], []))

    def test_it_is_offered_again_when_it_is_handed_back_or_its_time_is_up(self):
        step = self.handed_in()
        self.board.hold(step["question"], step["agent"])
        (held,) = self.next(6)["still_out"]
        self.assertEqual(self.kp(*shlex.split(held["hand_back"])[1:])["status"], "submitted")
        (again,) = self.reviews()
        self.assertEqual(self.out(), [])
        self.board.hold("P1-father", again)
        self.now += 1801
        self.assertEqual((len(self.reviews()), self.out()), (1, []))
        self.board.hold("P1-father", "reviewer-9")
        self.review(dict(step, agent=again))  # it was only slow
        self.assertEqual(self.does(6), ["accept"])

    def test_a_review_that_sends_the_work_back_lets_go_of_it_too(self):
        step = self.handed_in()
        self.board.hold("P1-father", step["agent"])
        seal = self.board.card("P1-father")["signature"]
        self.board.review("P1-father", step["agent"], "return", seal, "The page", "Cite it")
        self.assertEqual(self.out(), [])
        self.research(self.next()["steps"][0])
        self.assertEqual(len(self.reviews()), 1)

    def test_only_one_agent_who_took_no_part_can_hold_it(self):
        step = self.handed_in()
        for agent in ("researcher-1", "coordinator"):
            with self.assertRaisesRegex(Refused, "separate reviewer"):
                self.board.hold("P1-father", agent)
        self.board.hold("P1-father", step["agent"])
        self.board.hold("P1-father", step["agent"])  # it looks at the packet again
        with self.assertRaisesRegex(Refused, f"{step['agent']} is reviewing P1-father until "):
            self.board.hold("P1-father", "reviewer-9")
        with self.assertRaisesRegex(Refused, "nothing waiting for review"):
            self.board.hold("P2-father", "reviewer-9")

    def test_the_command_in_the_brief_holds_it(self):
        step = self.handed_in()
        words = next(line for line in told(self, step).splitlines() if line.startswith("1. "))
        self.kp("packet", "P1-father")  # looking without a name holds nothing
        self.assertNotIn("still_out", self.kp("next"))
        self.assertIn("claims", self.kp(*shlex.split(words)[2:]))
        self.kp("packet", "P1-father", "--conclusions")
        (held,) = self.kp("next", "--parallel", "6")["still_out"]
        self.assertEqual((held["question"], held["agent"]), ("P1-father", step["agent"]))

    def test_so_many_at_a_time_counts_those_who_are_at_work(self):
        steps_now = self.next(2)["steps"]
        self.assertEqual(len(steps_now), 2)
        for step in steps_now:
            self.board.take(step["agent"], step["question"])
        self.assertEqual([s["do"] for s in self.next(2)["steps"]], ["wait"])
        self.assertEqual(len(self.next(2)["steps"][0]["holding"]), 2)
        self.board.release(steps_now[0]["question"], steps_now[0]["agent"], "Not today")
        found = self.next(2)
        self.assertEqual([s["do"] for s in found["steps"]], ["research"])
        self.assertEqual([h["agent"] for h in found["still_out"]], [steps_now[1]["agent"]])

    def test_when_all_have_reported_there_is_room_for_as_many_again(self):
        """As for a tool that can only wait for all its agents."""
        for step in self.next(2)["steps"]:
            self.research(step)
        self.assertEqual(self.does(2), ["review", "review"])


class Fetched(Setup):
    """`next` prints two lines for each agent, and the agent fetches the rest. Six whole briefs were cut off."""

    def refuses(self, key, agent, why):
        with self.assertRaisesRegex(Refused, why):
            steps.brief(self.case, self.board, key, agent)

    def test_two_lines_say_who_it_is_where_it_works_and_how_to_get_the_rest(self):
        self.family()
        step = self.next()["steps"][0]
        first, second = step["brief"].splitlines()
        self.assertIn(f"You are researcher-1. Work only in the case folder {self.case.folder}.", first)
        self.assertEqual(second, "./kinsmith brief P1-father --agent researcher-1")
        self.assertTrue(told(self, step).startswith("You are researcher-1. Work only in the case folder "))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(["--case", str(self.case.folder), *shlex.split(second)[1:]]), 0)
        self.assertIn("\nStart with: ./kinsmith take P1-father --agent researcher-1\n", out.getvalue())

    def test_six_on_a_big_case_are_never_cut_off(self):
        self.ready()
        t = tree()
        lead = (
            "Nether Sallow parish registers, volume {}, page {}, as the last keeper of the family papers wrote it down"
        )
        t.update(sources=[], claims=[], people=[t["people"][0]])
        for n in range(2, 32):  # everyone's parents are known, four generations up
            cited = [lead.format(n, page) + ", in a long hand" * 40 for page in range(5)]
            name = f"Bram {'abcdefghijklmnopqrstuvwxyzäöüßøå'[n]} Quillfeather"
            who = dict(id=f"P{n}", name=name, aliases=[], life="deceased", born="1801, England", cited=cited)
            t["people"].append(who)
            role = ("father", "mother")[n % 2]
            link = dict(id=f"C{n - 1}", kind="parent", person=f"P{n // 2}", other=f"P{n}", role=role, review=None)
            t["claims"].append(dict(link, rating="family", summary=f"{name} is the {role}", reason="", evidence=[]))
        self.case.write_tree(t)
        found = self.next(6)
        self.assertEqual([s["do"] for s in found["steps"]], ["research"] * 6)
        self.assertGreater(sum(len(told(self, step)) for step in found["steps"]), 30_000)
        self.assertLess(len(json.dumps(found, indent=2)), 5_000)

    def test_it_is_for_the_agent_that_was_named_and_what_is_to_do_there_now(self):
        self.family()
        self.refuses("P1-father", "researcher-1", "`next` has named no researcher-1")
        first, other = self.next(2)["steps"]
        for agent in ("kit", "researcher-9", "researcher-01", "owner-1"):
            self.refuses("P1-father", agent, f"`next` has named no {agent}")
        self.refuses("P1-father", "../researcher-1", "agent name")
        self.refuses("P9-father", first["agent"], "No question P9-father")
        self.refuses("survey", first["agent"], "nothing for researcher-1")
        self.board.name_for("reviewer")
        self.refuses("P1-father", "reviewer-1", "nothing for reviewer-1 to do on P1-father, which is ready")
        self.board.take(first["agent"], "P1-father")
        self.assertIn("P1-father", told(self, first))  # it may have forgotten what it was told
        self.refuses("P1-father", other["agent"], "nothing for researcher-2 to do on P1-father, which is active")
        self.refuses(other["question"], first["agent"], "researcher-1 was named for P1-father")

    def test_a_reviewer_gets_what_waits_for_a_review_and_a_researcher_does_not(self):
        self.family()
        first = self.next()["steps"][0]
        self.research(first)
        step = self.next()["steps"][0]
        self.assertIn("You took no part in the research", told(self, step))
        self.refuses("P1-father", first["agent"], "nothing for researcher-1")
        self.board.hold("P1-father", step["agent"])
        self.assertIn("You took no part in the research", told(self, step))
        second = self.board.name_for("reviewer")
        self.refuses("P1-father", second, "reviewer-1 is reviewing P1-father until ")
        self.review(step)
        self.refuses("P1-father", second, "nothing for reviewer-2 to do on P1-father, which is passed")

    def test_a_surveyor_gets_the_survey_until_somebody_else_has_it(self):
        interview.answer(self.board, "tree-file", {}, unknown=True)
        interview.answer(self.board, "P1", {"born": "1862, England", "life": "deceased"})
        for parent in ("P1-father", "P1-mother"):
            interview.answer(self.board, parent, {}, unknown=True)
        step = self.next()["steps"][0]
        self.assertEqual((step["do"], step["brief"].splitlines()[1][:24]), ("survey", "./kinsmith brief survey "))
        self.assertIn("already published", told(self, step))
        self.board.set_survey("take", step["agent"])
        self.assertIn("already published", told(self, step))
        self.refuses(
            "survey", self.board.name_for("surveyor"), "nothing for surveyor-2 to do on survey, which is active"
        )
        self.board.set_survey("done", step["agent"], "Nothing is published")
        self.refuses("survey", step["agent"], "which is done")


class Decided(Setup):
    """Bram is Ada's father. The carter was ruled out, and the baptism that named him is about another Ada."""

    def setUp(self):
        super().setUp()
        self.family()
        t = self.case.tree()
        t["sources"].append({"id": "S4", "citation": "Marriage of Ada Quillfeather, 1890"})
        first, second = t["claims"][:2]
        rival = dict(first, id="C5", other="P5", summary="The carter is the father of Ada")
        rival["evidence"] = [dict(first["evidence"][0], says="Ada, daughter of Tobias and Odile")]
        first["evidence"] = [dict(first["evidence"][0], source="S4", says="Ada, daughter of Bram")]
        t["claims"].append(rival)
        t["claims"][3]["evidence"] = []  # so that nothing else needs the baptisms
        self.case.write_tree(t)
        step = dict(question="P1-father", agent="kit")
        self.research(step, ratings={"C1": "confirmed", "C5": "rejected"})
        self.review(dict(step, agent="lou"))
        self.board.accept("P1-father")

    def asks(self, text):
        for needed in (
            "The father is Bram Quillfeather (C1, confirmed): What the page shows",
            "Ruled out as the father: Tobias Quillfeather, carter (C5): What the page shows",
            "S1 Nether Sallow baptisms, 1850-1899 spoke for C5",
            "C2 cites it",
        ):
            self.assertIn(needed, text)

    def mother(self):
        return next(s for s in self.next(6)["steps"] if s["question"] == "P1-mother")

    def test_the_researcher_of_one_parent_is_told_what_was_decided_about_the_other(self):
        self.asks(told(self, self.mother()))

    def test_so_is_the_reviewer_in_the_brief_and_in_the_packet(self):
        self.research(dict(question="P1-mother", agent="kit"))
        self.asks(told(self, self.mother()))
        shown = cli.packet(self.case, self.board, "P1-mother")
        self.asks("\n".join(shown["decided"] + shown["warnings"]))

    def test_a_record_that_also_spoke_for_the_right_parent_is_not_doubted(self):
        t = self.case.tree()
        t["claims"][0]["evidence"].append(dict(t["claims"][4]["evidence"][0]))
        self.assertEqual(steps.doubtful(t, self.board.card("P1-mother")), [])


class Overtaken(Setup):
    """A packet that can no longer be accepted goes back, so that `next` never repeats a step that cannot work."""

    def passed(self):
        self.research(self.next()["steps"][0])
        self.review(self.next()["steps"][0])

    def sent_back(self, why):
        step = self.next()["steps"][0]
        self.assertEqual((step["do"], step["question"]), ("review", "P1-father"))
        self.assertIn(why, told(self, step))
        self.assertIn("--return", told(self, step))
        command = next(line for line in told(self, step).splitlines() if "--return" in line)
        words = shlex.split(command[command.index("./kinsmith") :])
        note = words[words.index("--note") + 1]
        self.assertTrue(note.startswith("Overtaken: ") and why in note, note)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["--case", str(self.case.folder), *words[1:]]), 0)
        step = self.next()["steps"][0]
        self.assertEqual(step["do"], "research")
        self.assertIn(why, told(self, step))  # whoever goes on with it is told what was wrong
        return command, note

    def test_the_work_folder_is_gone(self):
        self.ready()
        self.passed()
        shutil.rmtree(self.case.folder / "work" / "P1-father-1")
        self.sent_back("work/P1-father-1 does not exist")

    def test_the_tree_changed_after_the_review_passed(self):
        self.ready()
        interview.answer(self.board, "P1-father", {"name": "Bram Quillfeather", "born": "1830, England"})
        self.passed()
        t = self.case.tree()
        t["claims"][0]["summary"] = "Reworded"
        self.case.write_tree(t)
        self.sent_back("changed after P1-father was submitted")

    def test_the_same_search_reached_the_log_first(self):
        self.ready()
        first = dict(question="P1-father", agent="kit")
        for step in (first, dict(question="P1-mother", agent="lou")):
            card = self.board.take(step["agent"], step["question"])
            folder = self.case.folder / "work" / card["folder"]
            rows = json.loads((folder / "attempts.json").read_text())
            rows[0].update(query="Quillfeather", locator="entry 3", finding="Read", alternative="None", limit="None")
            rows[0].update(next="x", read="original", result="partial", scope="Births 1862")
            (folder / "attempts.json").write_text(json.dumps(rows))
            (folder / "research.md").write_text("Read.")
            self.board.submit(step["question"], step["agent"])
        for question in ("P1-father", "P1-mother"):
            self.review(dict(question=question, agent="sam"))
        self.board.accept("P1-mother")
        self.sent_back("already logged as R1")

    def test_the_reason_is_quoted_for_a_shell_and_names_nobody_living(self):
        self.ready()
        interview.answer(self.board, "P1-father", {"name": "Bram Quillfeather", "born": "1830, England"})
        t = self.case.tree()
        t["people"].append({"id": "P9", "name": "Corin Marrowby", "aliases": [], "life": "living"})
        awkward = 'the clerk\'s "Bible";\n$(echo no) `echo no`'
        t["sources"].append({"id": "S8", "citation": f"Corin Marrowby has {awkward}"})
        t["sources"].append({"id": "S9", "citation": "A copy of it", "copy_of": "S8"})
        claim = next(c for c in t["claims"] if c["kind"] == "parent")
        reading = {"source": "S9", "where": "p. 1", "says": "Bram", "stance": "supports", "access": "copy"}
        claim["evidence"].append(reading)
        self.case.write_tree(t)
        self.passed()
        t = self.case.tree()
        del next(s for s in t["sources"] if s["id"] == "S9")["copy_of"]
        t["sources"] = [s for s in t["sources"] if s["id"] != "S8"]
        self.case.write_tree(t)
        step = self.next()["steps"][0]
        self.assertNotIn("Marrowby", told(self, step))
        command, note = self.sent_back(" ".join(awkward.split()))
        self.assertNotIn("Corin", note)
        if os.name == "posix":  # a shell, not only shlex, has to take it as these very words
            quoted = command.split("--note ", 1)[1]
            said = subprocess.run(["sh", "-c", f"printf %s {quoted}"], capture_output=True, text=True).stdout
            self.assertEqual(said, note)


class Done(Setup):
    def test_it_ends_and_says_why_each_branch_stopped(self):
        self.ready()
        found = self.follow()
        summary = found["steps"][0]
        self.assertEqual(
            (summary["links_proved"], summary["people_found"], [s["question"] for s in summary["stopped"]]),
            (0, 0, ["P1-father", "P1-mother"]),
        )
        self.assertIn("had nothing", summary["stopped"][0]["reason"])
        self.assertIn("2 branches stopped", found["say"])

    def test_a_line_that_ends_at_someone_who_may_be_living_says_so(self):
        interview.answer(self.board, "tree-file", {}, unknown=True)
        interview.answer(self.board, "P1", {"born": "1990, England", "life": "living"})
        interview.answer(self.board, "P1-father", {}, unknown=True)
        interview.answer(self.board, "P1-mother", {"name": "Odile Marrowby", "born": "about 1930", "life": "unknown"})
        for role in ("father", "mother"):
            interview.answer(self.board, f"P2-{role}", {}, unknown=True)
        interview.answer(self.board, "P2", {}, unknown=True)  # nobody knows whether Odile is living
        found = self.next()
        why = {s["question"]: s["reason"] for s in found["steps"][0]["stopped"]}
        self.assertEqual(sorted(why), ["P1-father", "P2-father", "P2-mother"])
        self.assertEqual(why["P1-father"], "Ada Quillfeather is living, so only the family can say.")
        self.assertIn("Odile Marrowby may still be living, so nobody has looked.", why["P2-father"])
        self.assertIn("If they have died", why["P2-father"])
        self.assertIn("3 branches stopped", found["say"])
        shown = {q["id"]: q for q in site.data(self.case, self.board)["questions"]}
        self.assertEqual((shown["P2-father"]["status"], shown["P2-father"]["reason"]), ("blocked", why["P2-father"]))

    def test_an_invented_family_runs_to_the_end(self):
        self.ready()
        t = tree()
        t["people"][0].update(born="1862, England")
        self.case.write_tree(t)
        summary = self.follow()["steps"][0]
        self.assertGreater(summary["people_found"], 0)
        self.assertTrue(all(s["reason"] for s in summary["stopped"]))

    def test_research_that_only_ever_reads_part_of_a_record_still_ends(self):
        self.ready()
        keep = self.research
        self.research = lambda step: keep(step, result="partial")
        summary = self.follow()["steps"][0]
        self.assertIn("Three rounds of research changed nothing.", summary["stopped"][0]["reason"])

    def ends(self, research, limit=40):
        """Do every research step this way and pass nothing. The run has to end by itself."""
        for turn in range(limit):
            step = self.next()["steps"][0]
            if step["do"] == "done":
                return turn, step["stopped"]
            if step["do"] == "research":
                research(step)
            else:
                signature = self.board.card(step["question"])["signature"]
                self.board.review(step["question"], step["agent"], "return", signature, "The page", "Not enough")
        self.fail("next never said done")

    def put_down(self, step):
        self.board.take(step["agent"], step["question"])
        self.board.release(step["question"], step["agent"], "The site refused me")

    def leave(self, step):
        self.board.take(step["agent"], step["question"], minutes=10)
        self.now += 601

    def test_rounds_that_are_never_finished_end_too(self):
        self.ready()
        self.board.go_on(through=True)  # more than an hour of rounds, with an owner who does not want to be asked
        for unfinished in (self.put_down, self.research, self.leave):
            with self.subTest(unfinished.__name__):
                turns, stopped = self.ends(unfinished)
                self.assertGreaterEqual(turns, 10)  # five for each parent
                self.assertEqual([s["question"] for s in stopped], ["P1-father", "P1-mother"])
                for row in stopped:
                    self.assertIn("Five rounds in a row were put down, sent back or ran out of time.", row["reason"])
                    self.assertIn("Searched 0 kinds of record.", row["reason"])
                for question in ("P1-father", "P1-mother"):  # someone looked at it and starts it again
                    self.assertEqual(self.board.reopen(question, "The site works again")["status"], "ready")

    def test_a_round_that_is_accepted_starts_the_count_again(self):
        self.ready()
        for _ in range(4):
            self.put_down(self.next()["steps"][0])
        self.research(self.next()["steps"][0], result="partial")
        self.review(self.next()["steps"][0])
        self.assertEqual(self.board.accept("P1-father")["status"], "ready")
        self.put_down(dict(question="P1-father", agent="kit"))
        self.assertEqual(self.board.card("P1-father")["status"], "ready")


class Heard(Setup):
    """What next says is for the owner's ears: no command and no ID. Those stand in other fields."""

    def heard(self, parallel=1):
        said = self.next(parallel)["say"]
        self.assertNotRegex(said, r"kinsmith|\b[PCSRL]\d|-(father|mother)|hand_back|--")
        return said

    def test_no_answer_of_next_says_a_command_or_an_id(self):
        self.family()
        self.assertIn("searching the records", self.heard(6).lower())
        held = self.next(6)["steps"]
        for step in held:
            self.board.take(step["agent"], step["question"])
        self.assertIn("Waiting", self.heard(6))
        for step in held:
            self.board.release(step["question"], step["agent"], "Later")
        step = self.next()["steps"][0]
        self.research(step)
        self.assertIn("second agent", self.heard())
        self.review({"agent": "lou", "question": step["question"]})
        self.assertEqual(self.does(), ["accept"])
        self.heard()
        self.board.accept(step["question"])
        self.heard()

    def test_the_way_to_leave_out_the_survey_stands_in_its_step(self):
        self.ready()
        self.board = Board(Case.create(self.case.folder.parent / "two", "Two", "Ada Quillfeather"), data=DATA)
        self.case = self.board.case
        interview.answer(self.board, "tree-file", {}, unknown=True)
        interview.answer(self.board, "P1", {"born": "1862, England", "life": "deceased"})
        for role in ("father", "mother"):
            interview.answer(self.board, f"P1-{role}", {}, unknown=True)
        self.assertIn("already published", self.heard())
        (step,) = self.next()["steps"]
        self.assertEqual((step["do"], step["skip"]), ("survey", "./kinsmith survey --skip"))


if __name__ == "__main__":
    unittest.main()
