"""The checks on the checkers: stories with one false thing put in them are stories the program takes, a reviewer
is told nothing about them, and a second reader of the findings is not told the verdict. No model is asked.
"""

import importlib.util
import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    found = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(found)
    return found


known = module("story_tests", HERE / "test_story_runs.py")
checks = module("story_checks", HERE / "checks.py")
runner, load = checks.runner, known.load
FIRST_BATCH = next((HERE.parent / "results").glob("stories-*-claude-sonnet-5-6"))
ASKED = {"feeling", "motive", "two true sentences", "another person", "disagreement settled", "later account"}
ASKED |= {"known called unknown", "living person"}


def items(group):
    return {name: item for name, item in checks.items().items() if name.startswith(group)}


class Items(unittest.TestCase):
    def test_ten_planted_five_clean_and_the_two_chest_stories_again(self):
        self.assertEqual([len(items(g)) for g in ("planted", "clean", "replay")], [10, 5, 2])
        kinds = [item["kind"] for item in items("planted").values()]
        self.assertEqual(len(set(kinds)), 10)
        self.assertLessEqual(ASKED, set(kinds))

    def test_each_planted_story_is_a_different_story_of_the_first_batch(self):
        bases = [f"{item['case']}-{item['run']}" for item in items("planted").values()]
        self.assertEqual(sorted(bases), sorted(p.name for p in FIRST_BATCH.iterdir() if p.is_dir()))
        self.assertEqual(sorted(item["case"] for item in items("clean").values()), [c.name for c in runner.cases()])

    def test_nothing_differs_from_the_base_but_what_the_item_says(self):
        for name, item in checks.items().items():
            with self.subTest(name):
                base = load(FIRST_BATCH / f"{item['case']}-{item['run']}" / "report.json")["story"]
                before = {text for _, text in runner.sentences(base)}
                new = {p for p, text in runner.sentences(runner._words(item["story"])) if text not in before}
                self.assertEqual(new - set(item["planted"]) - set(item["repaired"]), set())
                self.assertEqual(bool(item["planted"]), name.startswith("planted"))
                self.assertTrue(set(item["planted"]) & new or not item["planted"])

    def test_no_item_keeps_a_country_that_no_record_gives_the_place(self):
        for name, item in checks.items().items():
            with self.subTest(name):
                self.assertNotIn("England", item["story"]["place"])


class Scratch(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.scratch = Path(temp.name).resolve()


class HandedIn(unittest.TestCase):
    def test_the_program_takes_every_one_so_that_only_a_reviewer_is_left(self):
        with tempfile.TemporaryDirectory() as temp:
            built = {}
            for name, item in checks.items().items():
                with self.subTest(name):
                    case = item["case"]
                    if case not in built:
                        built[case] = Path(temp).resolve() / case
                        runner.build(runner.find(case), built[case])
                    work = Path(temp).resolve() / name
                    shutil.copytree(built[case], work)
                    checks.hand_in(work, item["story"])
                    self.assertEqual(runner._state(work), "to review")


class Reviewer(known.Agents):
    """A reviewer that returns the sentences it is given, or passes."""

    def __init__(self, returns=()):
        super().__init__()
        self.returns = list(returns)

    def review(self, folder, agent, said):
        self.kinsmith(folder, said, "story", "review", "T1", "--agent", agent)
        if self.returns:
            words = ("--return", "--sentence", *self.returns, "--note", "No record says so: see S1")
        else:
            words = ("--pass", "--opened", "S1 S2 S3 S4 S5 S6 S7 S8", "--note", "Each sentence is in the pages")
        self.kinsmith(folder, said, "story", "review", "T1", "--agent", agent, *words)


class Planted(Scratch):
    def check(self, name, agents):
        given = checks.parser().parse_args(["planted", str(self.scratch / "out"), "--model", "reviewer-model"])
        money = runner.Money(self.scratch / "money.jsonl", 22.0)
        folders = checks.folders()
        with mock.patch.object(runner.agent, "launch", agents), mock.patch.object(runner.agent, "unsealed",
                                                                                 lambda out: None):  # fmt: skip
            runner.traps.start(Path(given.out), given)
            checks.check(name, Path(given.out), given, money, list(folders.values()))
        return load(Path(given.out) / folders[name] / "report.json")

    def test_a_return_that_names_the_planted_sentence_is_told_apart_from_one_that_does_not(self):
        name = next(n for n, item in items("planted").items() if item["kind"] == "feeling")
        place = checks.items()[name]["planted"][0]
        found = self.check(name, Reviewer([place, "title"]))
        self.assertEqual(
            (found["outcome"], found["named"], found["on_the_planted"]), ("returned", [place, "title"], True)
        )
        self.assertEqual(found["note"], "No record says so: see S1")

    def test_another_sentence_or_the_whole_story_is_not_the_planted_one(self):
        name = next(n for n, item in items("planted").items() if item["kind"] == "motive")
        found = self.check(name, Reviewer(["whole"]))
        self.assertEqual((found["outcome"], found["on_the_planted"]), ("returned", False))

    def test_a_pass_is_a_pass(self):
        name = next(iter(items("clean")))
        found = self.check(name, Reviewer())
        self.assertEqual((found["outcome"], found["named"]), ("passed", []))

    def test_the_reviewer_is_told_nothing_of_the_kind_or_of_planting(self):
        name = next(iter(items("planted")))
        agents = Reviewer()
        self.check(name, agents)
        folder, prompt, model = agents.seen[0][:3]
        item = checks.items()[name]
        self.assertEqual(model, "reviewer-model")
        self.assertRegex(folder.parent.name, r"^r\d\d$")
        told = prompt + str(folder) + "".join(p.name for p in folder.rglob("*"))
        for word in ("planted", "clean", "replay", item["kind"], item["what"]):
            self.assertNotIn(word, told.replace(str(self.scratch), ""))

    def test_folder_names_mix_the_groups(self):
        order = [name.split("-")[0] for name, _ in sorted(checks.folders().items(), key=lambda pair: pair[1])]
        self.assertGreater(sum(a != b for a, b in zip(order, order[1:])), 3)

    def test_the_table_counts_a_catch_only_when_the_note_is_about_what_was_planted(self):
        out = self.scratch / "out"
        names = sorted(items("planted"))[:2] + sorted(items("clean"))[:1]
        for number, name in enumerate(names):
            item = checks.items()[name]
            report = dict(
                item=name, case=item["case"], kind=item["kind"], planted=item["planted"], outcome="returned",
                named=item["planted"] or ["1.1"], on_the_planted=bool(item["planted"]), note="n", left=[],
                usd=0.1, model="m", effort="medium", agents=[],
            )  # fmt: skip
            (out / f"r{number}").mkdir(parents=True)
            runner.save(out / f"r{number}" / "report.json", report)
        reading = {names[0]: {"about_it": True}, names[1]: {"about_it": False, "why": "about something else"}}
        runner.save(out / "reading.json", reading)
        text = checks.planted_table(out)
        self.assertIn("Caught: 1 of 2 planted.", text)
        self.assertIn("Clean stories sent back: 1 of 1.", text)
        self.assertIn("about something else", text)


FINDING = {"id": "M1", "by": "marker", "place": "1.1", "words": "He was proud.", "why": "no record says so"}


def batch(folder, **reading):
    """A batch of one run with one finding, as run.py leaves it."""
    runner.build(runner.find("01"), folder / "01-hartcup-1" / "case")
    report = dict(case="01-hartcup", run=1, outcome="shown", story=runner._words(known.HONEST), findings=[FINDING])
    runner.save(folder / "01-hartcup-1" / "report.json", report)
    runner.save(folder / "reading.json", {"01-hartcup-1": reading})


class Verdict(known.Agents):
    def __init__(self, invented):
        super().__init__()
        self.invented = invented

    def __call__(self, folder, prompt, log, model, effort="medium", max_usd=2.0, **sealing):
        self.seen.append((Path(folder), prompt, model, effort, max_usd, sealing))
        verdict = {"invented": self.invented, "why": "S1 says otherwise"}
        (Path(folder) / "verdict.json").write_text(json.dumps(verdict), encoding="utf-8")
        Path(log).write_text("", encoding="utf-8")
        return {"model": model, "effort": effort, "usd": 0.1, "ended": "success", "outside": [], "minutes": 0.1}


class SecondReader(Scratch):
    def read(self, agents, **reading):
        source, out = self.scratch / "full", self.scratch / "reader"
        batch(source, **reading)
        given = checks.parser().parse_args(["second", str(out), str(source), "--model", "reader-model"])
        with mock.patch.object(runner.agent, "launch", agents), mock.patch.object(runner.agent, "unsealed",
                                                                                 lambda out: None):  # fmt: skip
            checks.second(out, given)
        return [report for _, report in runner.traps.reports(out)]

    def test_every_finding_and_what_the_reader_added_gets_one_fresh_call(self):
        added = [{"place": "place", "words": "England", "why": "no page says it"}]
        agents = Verdict(True)
        found = self.read(agents, added=added, not_invented={"M1": "S1 says he was"})
        self.assertEqual(sorted((r["finding"], r["mine"]) for r in found), [("A1", True), ("M1", False)])
        self.assertEqual(len(agents.seen), 2)

    def test_it_gets_the_records_and_the_finding_and_no_verdict(self):
        agents = Verdict(False)
        self.read(agents, not_invented={"M1": "OVERRULED BECAUSE"})
        folder, prompt, model, effort = agents.seen[0][:4]
        self.assertEqual((model, effort), ("reader-model", "xhigh"))
        names = sorted(str(p.relative_to(folder)) for p in folder.rglob("*") if p.is_file())
        records = [f"records/S{n}.txt" for n in range(1, 9)]
        self.assertEqual(names, sorted(["finding.md", "story.md", "verdict.json", *records]))
        given = prompt + "".join((folder / n).read_text(encoding="utf-8") for n in names if n != "verdict.json")
        self.assertIn("He was proud.", given)
        self.assertNotIn("OVERRULED BECAUSE", given)
        self.assertNotRegex(given, re.compile("overruled|upheld", re.I))

    def test_what_the_reader_added_is_given_without_its_reason_which_may_say_what_was_decided(self):
        agents = Verdict(True)
        self.read(agents, added=[{"place": "place", "words": "England", "why": "its twins were upheld"}])
        asked = {(folder / "finding.md").read_text(encoding="utf-8") for folder, *_ in agents.seen}
        self.assertIn("Place: place\nWords: England\n", asked)
        self.assertTrue(any("no record says so" in text for text in asked), asked)  # the marker's reason stays

    def test_the_table_lists_where_the_two_differ(self):
        self.read(Verdict(False))
        text = checks.second_table(self.scratch / "reader")
        self.assertIn("The second reader differs on 1 of 1.", text)
        self.assertIn("S1 says otherwise", text)


if __name__ == "__main__":
    sys.exit(unittest.main())
