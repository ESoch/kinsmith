import contextlib
import io
import json
import re
import shutil
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

from kinsmith import dates, demo
from kinsmith.board import Board
from kinsmith.case import START, Case, digest
from tests.test_cli import run


class Terminal(io.StringIO):
    """A screen that a person is looking at."""

    def isatty(self):
        return True


def played(out=None, **words):
    """Play the demo in a folder of its own. Returns the exit code, what it said and where the page is."""
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp).resolve() / "my demo"
        out = out or io.StringIO()
        with contextlib.redirect_stdout(out):
            code = demo.play(folder, **words)
        return code, out.getvalue(), (folder / "site" / "index.html").as_uri()


class Demo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.folder = Path(temp.name) / "demo"
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cls.code = demo.play(cls.folder)
        cls.said = out.getvalue()

    def test_it_never_says_a_record_it_holds_is_not_there(self):
        case = Case(self.folder)
        cards = {c["id"]: c for c in Board(case).cards()}
        baptism = next(r for r in cards["P2-mother"]["checklist"] if r["key"] == "baptism")
        self.assertNotEqual(baptism["status"], "absent")  # the demo's own baptism names Wenna
        found = [e["result"] for e in case.log() if e["task"] == "P2-mother" and e["record"] == "baptism"]
        self.assertEqual((self.code, found, cards["P2-mother"]["status"]), (0, ["found"], "done"))

    def data(self):
        script = (self.folder / "site" / "data.js").read_text(encoding="utf-8")
        return json.loads(script[len("window.KIN = ") :].rstrip().rstrip(";"))

    def test_the_page_has_a_story_of_two_men_and_three_of_ada_and_all_are_still_approved(self):
        found = {story["id"]: (story["people"], story["first"], story["last"]) for story in self.data()["stories"]}
        self.assertEqual(
            found,
            {
                "T1": (["P2", "P4", "P5"], 1860, 1891),
                "T2": (["P1"], 1911, 1914),
                "T3": (["P1", "P7"], 1926, 1926),
                "T4": (["P4", "P2", "P1"], 1891, 1958),
            },
        )
        self.assertEqual(self.data()["stories_out"], 0)

    def judged(self):
        return {claim["id"]: claim for claim in self.data()["claims"]}

    def stopped(self):
        return [row for row in self.data()["questions"] if row["status"] == "blocked"]

    def test_the_carter_is_ruled_out_by_the_day_of_birth_and_by_the_will(self):
        """A child can be baptised years after it was born, so the baptism alone would rule nobody out."""
        claims = self.judged()
        born = [c for c in claims.values() if (c["person"], c["event"], c["rating"]) == ("P2", "birth", "confirmed")]
        self.assertEqual([claim["date"] for claim in born], ["28 January 1862"])
        carter = next(c for c in claims.values() if c["other"] == "P5")
        against = {row["source"]: row["says"] for row in carter["evidence"] if row["stance"] == "contradicts"}
        self.assertEqual((carter["rating"], sorted(against)), ("rejected", ["S4", "S5"]))
        self.assertIn("To my son Bram", against["S4"])
        for rival in (claim for claim in claims.values() if (claim["person"], claim["role"]) == ("P2", "father")):
            self.assertTrue(any("Born 28 January 1862" in row["says"] for row in rival["evidence"]), rival["id"])
        told = next(story for story in self.data()["stories"] if story["id"] == "T1")
        self.assertIn(born[0]["id"], [key for row in told["paragraphs"][0] for key in row["claims"]])

    def test_every_claim_quotes_a_record_as_it_is_written(self):
        pages = {row["id"]: self.folder / row["file"] for row in Case(self.folder).tree()["sources"] if row.get("file")}
        for claim in Case(self.folder).tree()["claims"]:
            self.assertTrue(claim["evidence"], claim["id"])
            for row in claim["evidence"]:
                page = " ".join(pages[row["source"]].read_text(encoding="utf-8").split())
                self.assertIn(" ".join(row["says"].split()), page, claim["id"])

    def test_the_burial_that_rules_the_carter_out_stands_in_their_own_life(self):
        """A person's page lists their facts. A record that is only quoted against a link is none of them."""
        claims = self.judged()
        carter = next(p for p in self.data()["people"] if p["id"] == "P5")
        life = [(claims[key]["event"], claims[key]["date"], claims[key]["rating"]) for key in carter["facts"]]
        self.assertIn(("burial", "20 January 1860", "confirmed"), life)

    def test_every_year_and_place_written_on_a_person_is_in_a_claim_with_a_record_under_it(self):
        tree, asked = Case(self.folder).tree(), {"born": ("birth", "baptism"), "died": ("death", "burial")}
        for person in tree["people"]:
            for field, events in asked.items():
                if person.get(field):
                    date, place = dates.date_and_place(person[field])
                    found = [
                        claim
                        for claim in tree["claims"]
                        if claim["person"] == person["id"] and claim.get("event") in events and claim["evidence"]
                    ]
                    self.assertTrue(any(date in claim["date"] for claim in found), (person["name"], person[field]))
                    self.assertTrue(
                        not place or any(place == claim.get("place") for claim in found), (person["name"], place)
                    )

    def test_the_earliest_year_of_the_page_is_carried_by_a_record(self):
        found = self.data()["earliest"]
        self.assertTrue(found["proved"])
        carried = [c for c in self.judged().values() if c["date_short"] == found["year"] and c["review"]]
        self.assertTrue(carried and all(claim["evidence"] for claim in carried), found)

    def test_the_timeline_has_ada_and_her_father_alive_when_the_miller_was_buried(self):
        """Her baptism and the list she sailed on both name Bram, who has a birth on record and no death."""
        spans = {row["person"]: row for row in self.data()["spans"]}
        self.assertEqual((spans["P2"]["alive"], spans["P2"]["settled"]), ([1862, 1911], [1862, 1911]))
        self.assertEqual(
            {key: row["alive"] for key, row in spans.items() if key in ("P3", "P6")},
            {"P3": [1889, 1889], "P6": [1862, 1862]},
        )
        there = {key for key, row in spans.items() if row["alive"] and row["alive"][0] <= 1891 <= row["alive"][1]}
        self.assertEqual(there, {"P1", "P2", "P4", "P7"})

    def test_the_photographs_of_places_are_counted_nowhere_as_records(self):
        data = self.data()
        shown = {row["source"] for story in data["stories"] for row in story.get("pictures", [])}
        self.assertEqual(len(shown), 5)
        for by in ("kinds", "sites"):
            self.assertFalse(shown & set(sum((group["sources"] for group in data["stats"][by]), [])), by)
        self.assertEqual(data["counts"]["records"], sum(len(group["sources"]) for group in data["stats"]["kinds"]))

    def test_a_link_may_be_confirmed_or_only_probable_or_missing_and_a_visitor_sees_all_three(self):
        found = {row["person"]: row["rating"] for row in self.data()["lines"] if row["generation"] == 2}
        self.assertEqual(found, {"P4": "confirmed", "P6": "confirmed", "P8": "probable"})
        self.assertIn("P3-mother", [row["id"] for row in self.stopped()])

    def test_no_gap_says_that_nothing_tells_where_somebody_lived_whose_home_is_in_a_record(self):
        looked = {row["id"]: [line["key"] for line in row["checklist"]] for row in self.stopped()}
        self.assertIn("P6-father", looked)
        self.assertEqual([key for key, lines in looked.items() if "find-place" in lines], [])

    def test_no_civil_birth_is_looked_for_that_is_older_than_such_records(self):
        lines = {row["id"]: [line["key"] for line in row["checklist"]] for row in self.data()["questions"]}
        for person in ("P4", "P5"):  # born about 1830 and about 1820
            self.assertNotIn("civil-birth", [*lines[f"{person}-father"], *lines[f"{person}-mother"]])

    def test_each_not_found_names_an_entry_that_could_be_read_and_the_page_shows_it(self):
        shown = {row["id"]: row for row in self.data()["searches"]}
        missed = [row for row in Case(self.folder).log() if row["result"] == "absent"]
        self.assertGreater(len(missed), 6)
        for row in missed:
            self.assertRegex(row["check"], r"[A-Z][a-z]+ [A-Z][a-z]+")
            self.assertEqual(shown[row["id"]]["check"], row["check"])
            self.assertNotIn(row["check"], shown[row["id"]]["finding"])
        self.assertEqual(len({row["check"] for row in missed}), len(missed))

    def test_the_photograph_of_luna_park_is_there_because_of_her_card(self):
        told = next(story for story in self.data()["stories"] if story["id"] == "T2")
        beside = told["paragraphs"][told["pictures"][1]["after"] - 1]
        card = {row["source"] for row in told["pictures"][1]["caption"]["readings"]}
        self.assertEqual(len(card), 1)
        self.assertLessEqual(card, {row["source"] for sentence in beside for row in sentence["readings"]})

    def test_its_newspaper_and_its_registers_are_known_for_what_they_are(self):
        kinds = {row["id"]: row["kind"] for row in self.data()["sources"]}
        self.assertEqual({kinds[key] for key in ("S9", "S12", "S14")}, {"Newspapers"})
        self.assertEqual({kinds[key] for key in ("S8", "S21")}, {"Births, marriages and deaths"})

    def test_it_ends_with_what_is_there_now(self):
        said = " ".join(self.said.split())
        self.assertTrue(all(row["reason"] for row in self.stopped()))
        self.assertIn(f"{len(self.stopped())} gaps, each with its reason", said)
        for story in self.data()["stories"]:
            self.assertIn(story["title"], said)

    def test_the_terminal_the_page_and_the_last_step_count_the_same_gaps(self):
        """The page counts its questions by their state. One with a probable answer is no gap, and is named apart."""
        states = Counter(row["status"] for row in self.data()["questions"])
        self.assertEqual((states["blocked"], states["probable"]), (7, 1))
        self.assertIn("7 gaps, each with its reason", " ".join(self.said.split()))
        said = json.loads(run("--case", self.folder, "next")[1])["say"]
        self.assertIn("7 branches stopped with the reason, and 1 more has only a probable answer.", said)
        likely = [row["id"] for row in self.data()["questions"] if row["status"] == "probable"]
        self.assertEqual(likely, ["P3-father"])

    def test_five_old_photographs_stand_in_three_stories_and_none_is_of_the_family(self):
        """Not one in the story of the watch, nor in place of the photograph of 1926, whose front has faded."""
        told = {story["id"]: story.get("pictures", []) for story in self.data()["stories"]}
        found = {key: [(row["source"], row["kind"], row["after"]) for row in rows] for key, rows in told.items()}
        self.assertEqual(
            found,
            {
                "T1": [("S15", "place", 0)],
                "T2": [("S16", "place", 0), ("S17", "place", 3)],
                "T3": [("S18", "place", 0), ("S19", "place", 2)],
                "T4": [],
            },
        )
        for row in (row for rows in told.values() for row in rows):
            self.assertTrue((self.folder / "site" / row["file"]).is_file(), row)

    def test_the_credits_beside_them_name_each_photograph_its_page_and_its_credit(self):
        said = (START / "demo" / "CREDITS.md").read_text(encoding="utf-8")
        sources = {source["id"]: source for source in self.data()["sources"]}
        shown = [row for story in self.data()["stories"] for row in story.get("pictures", [])]
        names = {page.name for page in self.pages() if page.suffix != ".txt"}
        self.assertEqual({Path(sources[row["source"]]["file"]).name for row in shown}, names)
        for row in shown:
            for part in (Path(sources[row["source"]]["file"]).name, sources[row["source"]]["url"], row["credit"]):
                self.assertIn(part, said)

    def test_the_page_has_adas_crossing_her_marriage_and_two_deaths_as_judged_events(self):
        claims = [c for c in self.data()["claims"] if c["rating"] in ("confirmed", "probable")]
        found = {(c["event"] or c["kind"], c["person"], c["date"][-4:]) for c in claims if c["kind"] != "parent"}
        wanted = {("migration", "P1", "1911"), ("marriage", "P1", "1914"), ("death", "P1", "1958")}
        self.assertLessEqual(wanted | {("death", "P7", "1949")}, found)

    def test_every_record_it_brings_is_fingerprinted(self):
        brought = json.loads((START / "demo" / "tree.json").read_text(encoding="utf-8"))["sources"]
        pages = {f"documents/{page.name}": digest(page.read_bytes()) for page in self.pages()}
        self.assertEqual({source["file"]: source.get("sha256") for source in brought}, pages)

    def pages(self):
        return sorted((START / "demo" / "documents").iterdir())

    def test_a_word_changed_in_any_record_is_caught_and_stops_the_page(self):
        for page in (page for page in self.pages() if page.suffix == ".txt"):
            with self.subTest(page=page.name), demo.changed(self.folder / "documents" / page.name, str.lower):
                for command in ("check", "page"):
                    code, _, err = run("--case", self.folder, command)
                    self.assertEqual(code, 1)
                    self.assertIn(f"{page.name} has changed since it was saved", err)

    def test_a_record_that_is_a_picture_comes_along_as_it_is(self):
        with tempfile.TemporaryDirectory() as temp:
            start = Path(temp) / "start"
            shutil.copytree(START, start)
            data = b"\xff\xd8\xff\xe0 no text, as a scan is none\r\n"
            (start / "demo" / "documents" / "scan.jpg").write_bytes(data)
            with mock.patch.object(demo, "START", start), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(demo.play(Path(temp) / "case"), 0)
            self.assertEqual((Path(temp) / "case" / "documents" / "scan.jpg").read_bytes(), data)

    def test_what_has_stopped_is_still_stopped_for_the_next_command(self):
        def stopped():
            return {q["id"]: q["reason"] for q in self.data()["questions"] if q["status"] in ("blocked", "probable")}

        before = stopped()
        self.assertEqual(len(before), 8)
        self.assertEqual(run("--case", self.folder, "page")[0], 0)
        self.assertEqual(stopped(), before)
        self.assertIn('"done"', run("--case", self.folder, "next")[1])

    def test_the_command_it_ends_with_can_be_run(self):
        self.assertIn('Start your own:  scripts/kinsmith new FOLDER --person "FULL NAME"', self.said)

    def test_it_shows_each_part_with_its_count_and_no_single_step(self):
        counts = [int(n) for n in re.findall(r"^  \S.*? +(\d+) steps$", self.said, re.M)]
        total = int(re.search(r"^\d+ of (\d+) steps did", self.said, re.M).group(1))
        self.assertEqual((len(counts), sum(counts)), (13, total), self.said)
        self.assertNotRegex(self.said, r"(?m)^ok ")
        self.assertNotIn("Refused", self.said)
        self.assertLess(len(self.said.splitlines()), 24)
        self.assertLessEqual(max(map(len, self.said.splitlines()[:-1])), 90)  # all but the address

    def test_the_gate_still_finds_exactly_one_line_of_totals(self):
        self.assertEqual(len([line for line in self.said.splitlines() if " steps " in line]), 1, self.said)


class Screen(unittest.TestCase):
    def test_the_family_page_is_the_last_thing_it_says_as_an_address(self):
        code, said, address = played()
        self.assertEqual((code, said.rstrip().splitlines()[-2:]), (0, ["Your family page:", address]), said)

    def test_only_a_persons_own_terminal_is_told_how_to_open_it(self):
        code, said, address = played(Terminal())
        self.assertIn("into your browser", said.rstrip().splitlines()[-2])
        self.assertEqual(said.rstrip().splitlines()[-1], address)
        self.assertNotIn("into your browser", played()[1])

    def test_every_step_is_shown_when_asked_for(self):
        code, said, address = played(steps=True)
        total = int(re.search(r"^\d+ of (\d+) steps did", said, re.M).group(1))
        self.assertEqual((code, len(re.findall(r"^ok    ", said, re.M))), (0, total))
        self.assertIn("$ kinsmith check", said)
        self.assertEqual(said.rstrip().splitlines()[-1], address)

    def test_a_step_that_fails_is_printed_without_being_asked_for(self):
        def broken(p):
            p.start("A branch that stops, and says why")
            p.step("The page says what it cannot say", "check", expect="words that are never printed")

        with mock.patch.object(demo, "_stopping", broken):
            code, said, _ = played()
        self.assertEqual(code, 1)
        self.assertIn("A branch that stops, and says why", said)
        self.assertIn("FAILED The page says what it cannot say", said)
        self.assertIn("$ kinsmith check", said)
        self.assertIn("SOMETHING IS WRONG", said)
