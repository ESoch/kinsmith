"""What is already published is written down once, before research, and proves nothing by itself."""

import json
import re
import shlex
import unittest

from kinsmith import cli, interview, steps
from kinsmith import tree as T
from kinsmith.case import Refused
from tests.family import told
from tests.test_cli import run
from tests.test_gedcom import document, family, record
from tests.test_start import parses
from tests.test_steps import Setup

DONE = "One printed history. WikiTree refused. Not reached: the Marrowbys"


class Survey(Setup):
    def begin(self):
        """The interview is over: Ada and her father have died, and nobody knows her mother."""
        interview.answer(self.board, "tree-file", {}, unknown=True)
        interview.answer(self.board, "P1", {"born": "1862, England", "life": "deceased"})

    def family(self):
        self.begin()
        bram = {"name": "Bram Quillfeather", "born": "1830, England", "life": "deceased"}
        self.parent("P1", "father", bram, "family")

    def parent(self, child, role, person, rating="uncertain"):
        key = self.board.add("people", dict({"aliases": [], "life": "unknown"}, **person))["id"]
        link = dict(kind="parent", person=child, other=key, role=role, rating=rating)
        said = f"{person['name']} is the {role}"
        return key, self.board.add("claims", dict(link, summary=said))["id"]

    def kp(self, *args, code=0):
        got, out, err = run("--case", str(self.case.folder), *args)
        self.assertEqual(got, code, err or out)
        return err if code else json.loads(out)

    def found(self):
        """What a surveyor writes down: Bram's father, from a printed history."""
        book = self.board.add("sources", {"citation": "The Quillfeather Family, 1903, p. 11"})["id"]
        key, claim = self.parent("P2", "father", {"name": "Tobias Quillfeather", "born": "1801, England"})
        said = dict(source=book, where="p. 11", says="Bram, son of Tobias", stance="supports", access="testimony")
        self.board.add_reading(claim, said)
        return key, claim


class First(Survey):
    def test_it_comes_after_the_interview_and_before_any_research(self):
        self.assertEqual(self.does(), ["ask"])
        self.family()
        found = self.next()
        (step,) = found["steps"]
        self.assertEqual((step["do"], step["agent"]), ("survey", "surveyor-1"))
        self.assertIn("already published", found["say"])
        self.assertIn("leave this out", found["say"])
        self.assertEqual(step["skip"], "./kinsmith survey --skip")

    def test_it_comes_after_an_imported_tree_too_and_starts_where_that_ends(self):
        path = self.case.folder.parent / "family.ged"
        ada = record("I1", "Ada /Quillfeather/", "1 BIRT", "2 DATE 1862", "1 DEAT", "2 DATE 1940", "1 FAMC @F1@")
        bram = record("I2", "Bram /Quillfeather/", "1 SEX M", "1 BIRT", "2 DATE 1830", "1 FAMS @F1@")
        path.write_text(document(ada, bram, family("F1", "1 HUSB @I2@", "1 CHIL @I1@")), encoding="utf-8")
        self.kp("import", str(path), "--as", "I1")
        while self.next()["steps"][0]["do"] == "ask":
            self.kp("answer", self.next()["steps"][0]["topic"], "--unknown")
        step = self.next()["steps"][0]
        self.assertEqual(step["do"], "survey")
        self.assertIn("- P2 Bram Quillfeather, born 1830", told(self, step))

    def test_the_brief_stands_alone_and_its_commands_work(self):
        self.family()
        brief = told(self, self.next()["steps"][0])
        for needed in (
            str(self.case.folder),
            "You are surveyor-1",
            "- P1 Ada Quillfeather, born 1862, England",
            "- P2 Bram Quillfeather, born 1830, England",
            f"Stop at {steps.LINKS} new parent links",
            "may be living",
            "testimony",
        ):
            self.assertIn(needed, brief)
        commands = re.findall(r"^(?:Start with: |  )\./kinsmith (.+)$", brief, re.M)
        self.assertGreater(len(commands), 6)
        for line in commands:
            with self.subTest(line=line):
                self.assertEqual(parses(shlex.split(line)), "")

    def test_the_brief_says_when_it_does_not_list_everyone(self):
        self.family()
        brief = steps._survey_brief(self.case, self.case.tree(), ["P2"] * 51, "surveyor-1", self.board.survey())
        self.assertIn("The lines stop at these people, the nearest 50 of 51:", brief)
        self.assertEqual(brief.count("- P2 "), 50)

    def test_nobody_living_is_named_or_looked_up(self):
        self.begin()
        self.board.set_person("P1", {"born": "1960, England", "life": "living"})
        for role, name in (("father", "Corin Quillfeather"), ("mother", "Odile Marrowby")):
            interview.answer(self.board, f"P1-{role}", {"name": name, "life": "living"})
        for place in ("P2-father", "P2-mother", "P3-mother"):
            interview.answer(self.board, place, {}, unknown=True)
        tamsin = {"name": "Tamsin Thorne", "born": "1890, England", "life": "deceased"}
        interview.answer(self.board, "P3-father", tamsin)
        step = self.next()["steps"][0]
        self.assertEqual(step["do"], "survey")
        self.assertIn("P4 Tamsin Thorne", told(self, step))
        for living in ("Ada", "Corin", "Odile", "P1 ", "P2 ", "P3 "):
            self.assertNotIn(living, told(self, step))

    def test_beside_it_only_a_question_with_a_candidate_is_researched(self):
        self.family()
        found = [(s["do"], s.get("question")) for s in self.next(6)["steps"]]
        self.assertEqual(found, [("survey", None), ("research", "P1-father")])
        self.board.set_survey("take", "surveyor-1")
        self.assertEqual([s.get("question") for s in self.next(6)["steps"]], ["P1-father"])
        self.kp("survey", "--agent", "surveyor-1", "--done", DONE)
        self.assertGreater(len(self.next(6)["steps"]), 1)


class NotAsked(Survey):
    def test_one_command_leaves_it_out(self):
        self.family()
        self.kp("survey", "--skip")
        self.assertEqual(self.does(), ["research"])
        self.assertIn("left out", self.kp("survey", "--agent", "surveyor-1", code=1))

    def test_a_case_with_research_behind_it_goes_on_as_it_was(self):
        self.family()
        self.research(dict(question="P1-father", agent="kit"))
        self.assertIn("survey", self.does(6))  # nothing is in the log yet
        self.review(dict(question="P1-father", agent="lou"))
        self.board.accept("P1-father")
        self.assertNotIn("survey", self.does(6))
        self.assertIn("research behind it", self.kp("survey", "--agent", "surveyor-1", code=1))

    def test_nor_where_the_owner_named_the_only_records(self):
        self.family()
        self.board.edit(lambda tree, db: tree.update(only="The box in the attic"))
        self.assertEqual(self.does(), ["research"])

    def test_nor_where_nobody_may_be_looked_up(self):
        self.begin()
        self.board.set_person("P1", {"born": "1960, England", "life": "living"})
        for role in ("father", "mother"):
            interview.answer(self.board, f"P1-{role}", {}, unknown=True)
        self.assertEqual(self.does(), ["done"])


class Finished(Survey):
    def test_it_ends_with_a_sentence_that_is_kept_with_the_agents_name(self):
        self.family()
        self.kp("survey", "--agent", "surveyor-1")
        self.assertIn("Say what", self.kp("survey", "--agent", "surveyor-1", "--done", " ", code=1))
        self.assertIn("surveyor-1", self.kp("survey", "--agent", "kit", "--done", DONE, code=1))
        self.kp("survey", "--agent", "surveyor-1", "--done", DONE)
        self.assertEqual(self.does(), ["research"])
        out = run("--case", str(self.case.folder), "history", "survey")[1]
        self.assertTrue(out.splitlines()[-1].endswith(f" surveyor-1 done: {DONE}"), out)

    def test_restore_does_not_bring_it_back(self):
        self.family()
        self.kp("survey", "--agent", "surveyor-1")
        _, claim = self.found()
        self.kp("survey", "--agent", "surveyor-1", "--done", DONE)
        tree = self.case.tree()
        tree["claims"][-1]["rating"] = "confirmed"
        (self.case.folder / "tree.json").write_text(json.dumps(tree))
        self.assertEqual(self.does(), ["fix"])
        self.kp("restore")
        self.assertEqual({c["id"]: c["rating"] for c in self.case.tree()["claims"]}[claim], "uncertain")
        self.assertEqual(self.does(), ["research"])

    def test_an_agent_that_stopped_is_followed_by_another_and_then_by_research(self):
        self.begin()
        for number in (1, 2, 3):
            (step,) = self.next(6)["steps"]
            self.assertEqual((step["do"], step["agent"]), ("survey", f"surveyor-{number}"))
            self.board.set_survey("take", step["agent"])
            found = self.next(6)
            self.assertEqual([s["do"] for s in found["steps"]], ["wait"])
            (held,) = found["steps"][0]["holding"]
            self.assertEqual((held["agent"], held["question"]), (step["agent"], "survey"))
            self.kp(*shlex.split(held["hand_back"])[1:])
            self.assertEqual(self.board.activity()[-1]["note"], f"{step['agent']}: The agent stopped")
        self.assertEqual(self.does(), ["research"])

    def test_it_comes_again_by_itself_when_the_hour_is_over(self):
        self.begin()
        self.board.set_survey("take", "surveyor-1")
        self.assertEqual(self.does(), ["wait"])
        self.now += 3601
        self.assertEqual(self.does(), ["survey"])
        self.board.set_survey("done", "surveyor-1", DONE)  # it was only slow
        self.assertEqual(self.does(), ["research"])


class CutOff(Survey):
    """A surveyor whose session ended. Nobody is there to say so."""

    def take(self, agent="surveyor-1"):
        self.board.set_survey("take", agent)

    def accepted(self):
        self.research(dict(question="P1-father", agent="kit"))
        self.review(dict(question="P1-father", agent="lou"))
        self.board.accept("P1-father")

    def brief(self):
        """What the next surveyor is told, once the hour of the last one is over."""
        self.now += 3601
        step = self.next()["steps"][0]
        self.assertEqual(step["do"], "survey")
        return told(self, step)

    def test_next_says_that_a_survey_is_out_beside_whatever_it_offers(self):
        self.family()
        self.assertNotIn("still_out", self.next(6))
        self.take()
        self.assertEqual(self.does(6), ["research"])
        card = self.research(dict(question="P1-father", agent="kit"))
        self.assertEqual(self.does(6), ["review"])
        self.board.review("P1-father", "lou", "pass", card["signature"], "The register", "It fits")
        self.assertEqual(self.does(6), ["accept"])
        found = self.next(6)
        (out,) = found["still_out"]
        self.assertEqual((out["question"], out["agent"]), ("survey", "surveyor-1"))
        self.assertEqual(out["until"], steps.when(self.board.survey()["expires"]))
        self.assertIn("still looking up what is already published", found["say"])
        self.assertNotIn("--stopped", found["say"])
        self.kp(*shlex.split(out["hand_back"])[1:])
        self.board.accept("P1-father")
        found = self.next(6)
        self.assertEqual((found["steps"][0]["do"], found["steps"][0]["agent"]), ("survey", "surveyor-2"))
        self.assertNotIn("still_out", found)

    def test_a_damaged_case_offers_the_repair_and_still_names_it(self):
        self.family()
        self.take()
        (self.case.folder / "searches.jsonl").write_text("not a search\n", encoding="utf-8")
        found = self.next()
        self.assertEqual([s["do"] for s in found["steps"]], ["fix"])
        self.assertEqual([held["agent"] for held in found["still_out"]], ["surveyor-1"])

    def test_waiting_for_it_says_it_once(self):
        self.begin()
        self.take()
        found = self.next()
        self.assertEqual(found["steps"][0]["holding"][0]["question"], "survey")
        self.assertNotIn("still_out", found)

    def test_one_that_was_begun_may_be_finished_after_research_by_three_agents_at_most(self):
        self.family()
        self.take()
        self.accepted()
        for number in (2, 3):
            self.brief()
            self.take(f"surveyor-{number}")
        self.now += 3601
        self.assertNotIn("survey", self.does(6))
        with self.assertRaisesRegex(Refused, "three agents"):
            self.take("surveyor-4")

    def test_the_next_one_is_told_who_was_left_without_a_link(self):
        self.family()
        self.board.add("people", {"name": "Odile Marrowby", "aliases": [], "born": "1790", "life": "deceased"})
        self.assertNotIn("Another agent began", told(self, self.next()["steps"][0]))
        self.take()
        for name, more in (("Tobias Quillfeather", {"born": "1801, England"}), ("Corin Thorne", {})):
            self.board.add("people", dict({"name": name, "aliases": [], "life": "unknown"}, **more))
        brief = self.brief()
        self.assertIn("Go on from there and do not start again", brief)
        self.assertIn("- P4 Tobias Quillfeather, born 1801, England", brief)
        self.assertIn("- P5: not named here, because nothing shows yet that they have died.", brief)
        self.assertEqual(brief.count("P5"), 1)
        self.assertNotIn("Corin", brief)
        self.assertNotIn("Odile", brief)  # she was there before the survey
        self.found()
        brief = self.brief()
        self.assertIn(f"Stop at {steps.LINKS - 1} new parent links", brief)

    def test_a_survey_begun_by_an_older_version_is_finished_too(self):
        self.family()
        self.take()
        self.board.add("people", {"name": "Tobias Quillfeather", "aliases": [], "born": "1801", "life": "deceased"})
        with self.board.tx() as db:
            db.execute("UPDATE history SET after = json_remove(after, '$.first') WHERE task = 'survey'")
        self.assertIn("- P3 Tobias Quillfeather", self.brief())


class OneCall(Survey):
    """A link is one command, so that an agent that is cut off leaves nobody without one."""

    def setUp(self):
        super().setUp()
        self.family()
        self.source = self.board.add("sources", {"citation": "The Quillfeather Family, 1903"})["id"]

    def add(self, *more, name="Tobias Quillfeather", source=None, code=0):
        said = ("--source", source or self.source, "--where", "p. 11", "--says", "Bram, son of Tobias")
        said += ("--access", "testimony", *more)
        return self.kp("add", "parent", "P2", name, "--role", "father", "--born", "1801, England", *said, code=code)

    def test_it_holds_the_person_the_link_and_what_was_read(self):
        self.assertEqual(self.add(), {"person": "P3", "claim": "C2"})
        tree = self.case.tree()
        self.assertEqual(
            (tree["people"][-1]["name"], tree["people"][-1]["born"]), ("Tobias Quillfeather", "1801, England")
        )
        link = tree["claims"][-1]
        self.assertEqual(
            (link["person"], link["other"], link["role"], link["rating"]), ("P2", "P3", "father", "uncertain")
        )
        self.assertEqual(link["summary"], "Tobias Quillfeather is the father of Bram Quillfeather")
        self.assertEqual(
            [(r["source"], r["access"], r["stance"]) for r in link["evidence"]], [("S1", "testimony", "supports")]
        )

    def test_one_that_is_refused_leaves_nobody_behind(self):
        before = self.case.tree()
        self.assertIn("S9", self.add(source="S9", code=1))
        self.assertEqual(self.case.tree(), before)

    def test_the_same_parent_is_not_added_twice(self):
        self.add()
        before = self.case.tree()
        self.assertIn("add reading C2", self.add(name="tobias  quillfeather", code=1))
        self.assertEqual(self.case.tree(), before)
        self.assertEqual(self.add(name="Corin Thorne")["claim"], "C3")  # another account

    def test_somebody_left_without_a_link_is_linked_and_not_added_again(self):
        left = self.board.add("people", {"name": "Tobias Quillfeather", "aliases": [], "life": "unknown"})["id"]
        self.board.add("claims", dict(kind="fact", person=left, event="residence", summary="He lived here"))
        before = self.case.tree()
        self.assertIn(f"add claim parent P2 {left} --role father", self.add(code=1))
        self.assertEqual(self.case.tree(), before)
        self.board.add("claims", dict(kind="parent", person="P1", other=left, role="mother", summary="Another line"))
        self.assertEqual(self.add()["person"], "P4")  # a namesake who has a place of his own

    def test_it_stops_where_the_calls_it_replaces_stop(self):
        self.board.take("kit", "P2-father")
        self.board.set_person("P2", {"born": "1960, England", "life": "living"})
        before = self.case.tree()
        self.assertIn("was dropped", self.add(code=1))
        self.assertEqual(self.case.tree(), before)

    def test_a_rival_to_a_confirmed_parent_takes_the_approval_back_and_says_so(self):
        self.add()
        self.board.set_survey("skip", "owner")
        seen = dict(source=self.source, where="entry 4", says="Bram, son of Tobias", stance="supports")
        self.board.add_reading("C2", dict(seen, access="original"))
        self.research(dict(question="P2-father", agent="kit"), ratings={"C2": "confirmed"})
        self.review(dict(question="P2-father", agent="lou"))
        self.board.accept("P2-father")
        self.assertEqual(self.case.tree()["claims"][1]["rating"], "confirmed")
        said = self.add(name="Corin Thorne")
        self.assertIn("C2", said["taken_back"][0])
        self.assertEqual(self.case.tree()["claims"][1]["rating"], "uncertain")

    def test_the_brief_asks_for_each_link_as_soon_as_it_is_read(self):
        brief = told(self, self.next()["steps"][0])
        self.assertIn("as soon as a page shows it", brief)
        self.assertIn("./kinsmith add parent CHILD", brief)
        self.assertNotIn("the people, then the claims", brief)


class Leads(Survey):
    def setUp(self):
        super().setUp()
        self.family()
        self.board.set_survey("take", "surveyor-1")
        self.key, self.claim = self.found()
        self.board.set_survey("done", "surveyor-1", DONE)

    def test_a_researcher_sees_it_as_a_lead_with_its_source(self):
        step = next(s for s in self.next(6)["steps"] if s["question"] == "P2-father")
        lead = f"{self.claim} (uncertain): Tobias Quillfeather is the father. Not checked yet. It was read in "
        self.assertIn(lead + "The Quillfeather Family, 1903, p. 11 (testimony)", told(self, step))
        self.assertNotIn(
            "C1 (family): Bram Quillfeather is the father. Not checked", told(self, self.next()["steps"][0])
        )

    def test_it_can_not_be_confirmed_and_its_writer_can_not_review_it(self):
        with self.assertRaisesRegex(Refused, "C2 cannot be confirmed"):
            self.research(dict(question="P2-father", agent="kit"), ratings={self.claim: "confirmed"})
        self.board.release("P2-father", "kit", "Trying again")
        with self.assertRaisesRegex(Refused, "every reading that supports it is testimony"):  # said once
            self.research(dict(question="P2-father", agent="kit"), ratings={self.claim: "probable"})
        card = self.board.submit("P2-father", "kit")
        shown = cli.packet(self.case, self.board, "P2-father")
        self.assertEqual([r["access"] for r in shown["claims"][0]["evidence"]], ["testimony"])
        for name in ("surveyor-1", "Surveyor-1"):
            with self.assertRaisesRegex(Refused, "separate reviewer"):
                self.board.review("P2-father", name, "pass", card["signature"], "The book", "Agrees")

    def test_the_nearest_link_of_every_line_comes_first(self):
        last = self.key
        for born in range(1770, 1620, -30):
            for role in ("mother", "father"):
                key, _ = self.parent(last, role, {"name": f"Quill {born} {role}", "born": f"{born}, England"})
            last = key
        order = [c["id"] for c in self.board.cards()]
        for line in T.lines(self.case.tree()):
            people = [self.case.tree()["root"]]
            for key in line["trail"]:
                people.append(next(c["other"] for c in self.case.tree()["claims"] if c["id"] == key))
            roles = {c["id"]: c["role"] for c in self.case.tree()["claims"]}
            places = [order.index(f"{child}-{roles[key]}") for child, key in zip(people, line["trail"])]
            self.assertEqual(places, sorted(places))


if __name__ == "__main__":
    unittest.main()
