import contextlib
import io
import json
import os
import re
import shlex
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kinsmith import coverage, fetch, update
from kinsmith.cli import main, parser
from tests.family import command

ROOT = Path(__file__).resolve().parents[1]
REAL_RECORDS = coverage.DEFAULT  # before a test puts the small list in its place


def run(*args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = main([str(a) for a in args])
        except SystemExit as stop:
            code = stop.code
    return code, out.getvalue(), err.getvalue()


class CommandLine(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name).resolve()
        self.folder = self.temp / "my family"

    def new(self):
        self.assertEqual(run("new", str(self.folder), "--person", "Ada Quillfeather")[0], 0)
        self.assertEqual(self.at("set", "P1", "--life", "deceased")[0], 0)  # nothing is researched until this is known

    def at(self, *args):
        return run("--case", str(self.folder), *args)

    def test_what_cannot_be_kept_is_refused_in_one_line(self):
        self.new()
        before = (self.folder / "tree.json").read_bytes()
        source = ("add", "source", "A register")
        claim = ("add", "claim", "parent", "P1", "--role", "father", "--summary", "s")
        for args in (
            ("add", "person", "Bram \udc80"),
            ("add", "person", "Bram", "--alias", "\udcff"),
            (*source, "--file", "documents/a\x00b"),
            claim,
            (*claim[:4], "", *claim[4:]),
        ):
            with self.subTest(args=ascii(args)):
                code, out, err = self.at(*args)
                self.assertEqual((code, out), (1, ""))
                self.assertEqual(len(err.strip().splitlines()), 1, err)
                self.assertTrue(err.startswith("Refused: "), err)
        self.assertEqual((self.folder / "tree.json").read_bytes(), before)

    def test_from_an_empty_folder_to_a_first_plan(self):
        self.new()
        self.assertEqual(self.at("check")[0], 0)
        self.assertIn("P1-father", self.at("questions")[1])
        self.assertEqual(self.at("page")[0], 0)

    def test_the_first_ancestor_can_be_added_researched_and_accepted(self):
        self.new()
        self.at("add", "person", "Bram Quillfeather", "--life", "deceased")
        self.at("add", "source", "Nether Sallow baptisms, 1889, entry 14")
        self.at("add", "claim", "parent", "P1", "P2", "--role", "father", "--summary", "Bram is the father of Ada")
        code, out, err = self.at(
            "add", "reading", "C1", "S1", "--where", "entry 14", "--says", "Ada, of Bram", "--access", "original"
        )
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(self.at("set", "P2", "--born", "1862", "--alias", "Abram Quillfeather")[0], 0)
        card = json.loads(self.at("take", "P1-father", "--agent", "kit")[1])
        self.assertRegex(card["until"], r"^\d{4}-\d\d-\d\d \d\d:\d\d$")
        folder = self.folder / "work" / card["folder"]
        (folder / "research.md").write_text("# Ada\nThe entry names Bram.\n")
        rows = json.loads((folder / "attempts.json").read_text())
        rows[0].update({k: "x" for k in ("query", "locator", "finding", "alternative", "limit", "next")})
        rows[0].update(read="original", result="found", sources=["S1"])
        (folder / "attempts.json").write_text(json.dumps(rows))
        (folder / "judgments.json").write_text(json.dumps({"C1": {"rating": "confirmed", "reason": "Named"}}))
        self.assertEqual(self.at("submit", "P1-father", "--agent", "kit")[0], 0)
        self.assertIn("1 waiting for review", self.at("check")[1])
        packet = json.loads(self.at("packet", "P1-father")[1])
        self.assertEqual(packet["records"], [{"id": "S1", "citation": "Nether Sallow baptisms, 1889, entry 14"}])
        self.assertEqual(
            packet["people"],
            [
                {"id": "P1", "name": "Ada Quillfeather"},
                {"id": "P2", "name": "Bram Quillfeather", "aliases": ["Abram Quillfeather"], "born": "1862"},
            ],
        )
        shown = packet["claims"][0]
        self.assertEqual((shown["person"], shown["other"]), ("P1 Ada Quillfeather", "P2 Bram Quillfeather, born 1862"))
        self.assertEqual(shown["evidence"][0]["source"], "S1 Nether Sallow baptisms, 1889, entry 14")
        self.assertNotIn("judgments", packet)
        self.assertIn("Named", self.at("packet", "P1-father", "--conclusions")[1])
        code, out, err = self.at(
            "review",
            "P1-father",
            "--agent",
            "lou",
            "--pass",
            "--fingerprint",
            packet["fingerprint"],
            "--opened",
            "S1",
            "S99",
            "--note",
            "Agrees",
        )
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(json.loads(out)["status"], "passed")
        self.assertIn("1 passed, waiting to be accepted", self.at("check")[1])
        self.assertEqual(self.at("accept", "P1-father")[0], 0)
        self.assertIn("1 search logged", self.at("check")[1])

    def test_a_refusal_is_one_plain_message(self):
        self.new()
        code, out, err = self.at("accept", "P1-father")
        self.assertEqual((code, out), (1, ""))
        self.assertTrue(err.startswith("Refused: P1-father"), err)

    def test_the_case_is_found_from_inside_it(self):
        self.new()
        before = os.getcwd()
        self.addCleanup(os.chdir, before)
        os.chdir(self.folder / "documents")
        self.assertEqual(run("check")[0], 0)

    def test_outside_a_case_it_says_how_to_start(self):
        before = os.getcwd()
        self.addCleanup(os.chdir, before)
        os.chdir(self.temp)
        self.assertIn("kinsmith new", run("check")[2])

    def test_a_failed_check_has_a_failing_exit_code(self):
        self.new()
        (self.folder / "tree.json").write_text("{}")
        code, out, err = self.at("check")
        self.assertEqual(code, 1)
        self.assertIn("format 1", err)

    def test_an_archive_search_is_not_sent_unless_asked(self):
        code, out, err = run("archive-search", "loc", "county court")
        self.assertEqual(json.loads(out)["sent"], False)

    def test_the_demo_passes_every_step(self):
        code, out, err = run("demo", str(self.temp / "demo"))
        self.assertEqual((code, err), (0, ""), out)
        self.assertNotIn("FAILED", out)


class SaidToAPerson(unittest.TestCase):
    """What someone sees who is finding their way: short, and with the way out at the end."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name).resolve()
        self.folder = self.temp / "Gran's family"

    def new(self):
        code, out, err = run("new", str(self.folder), "--person", "Ada Quillfeather")
        self.assertEqual((code, err), (0, ""))
        return out

    def test_new_says_where_to_go_what_to_start_and_what_to_say(self):
        _, next_, agent, say = self.new().splitlines()
        self.assertEqual(shlex.split(next_.partition("Next:")[2]), ["cd", str(self.folder)])
        self.assertEqual((agent, say), ("       claude   (or: codex)", "Say:   Let's start my family tree."))

    def test_no_command_says_which_are_for_whom_and_succeeds(self):
        said = "For you: new, demo, page, export, needs, allow, update, report.\n"
        said += "Your agent uses the rest: scripts/kinsmith --help\n"
        with mock.patch.object(sys, "argv", ["scripts/kinsmith"]):
            self.assertEqual(run(), (0, said, ""))

    def test_help_lists_the_commands_for_people_first_and_each_has_its_line(self):
        with mock.patch.dict(os.environ, {"PYTHON_COLORS": "0"}):
            code, out, err = run("--help")
        self.assertIn("Build a sourced family tree with the AI agent you already use.", out)
        mine, _, rest = out.partition("\nFor you:\n")[2].partition("\nYour agent uses the rest:\n")
        mine, rest = (re.findall(r"^  ([a-z-]+) +\w", part, re.M) for part in (mine, rest))
        self.assertEqual(mine, "new demo page export needs allow update report".split(), out)
        every = next(a for a in parser()._actions if a.dest == "command").choices
        self.assertEqual(sorted(mine + rest), sorted(every))
        self.assertLessEqual(max(map(len, out.splitlines())), 80, out)

    def test_a_mistyped_command_gets_one_line_with_the_nearest_one(self):
        with mock.patch.object(sys, "argv", ["scripts/kinsmith"]):
            said = "There is no command nwe. Did you mean new? All commands: scripts/kinsmith --help\n"
            self.assertEqual(run("nwe", "x"), (2, "", said))
            said = "There is no command xyzzy. All commands: scripts/kinsmith --help\n"
            self.assertEqual(run("--case", str(self.temp), "xyzzy"), (2, "", said))

    def test_the_wrong_folder_says_where_to_go(self):
        said = (
            f"Refused: {self.temp} is not a family's folder. Go to the one you made, or make one from Kinsmith's "
            'folder: scripts/kinsmith new FOLDER --person "FULL NAME"\n'
        )
        self.assertEqual(run("--case", str(self.temp), "check"), (1, "", said))

    def test_one_is_not_counted_as_many(self):
        self.new()
        code, out, err = run("--case", str(self.folder), "check")
        self.assertIn("OK: 1 person, 0 claims,", out)

    def test_a_name_that_is_not_there_is_said_back_as_it_was_typed(self):
        self.new()
        code, out, err = run("--case", str(self.folder), "brief", "Nobody Here")
        self.assertEqual(err, "Refused: Nothing in this case is called Nobody Here\n")

    def test_the_program_is_called_kinsmith_wherever_a_person_reads_it(self):
        self.new()
        (self.folder / "AGENTS.md").write_text("Mine now.\n", encoding="utf-8")
        case = ("--case", str(self.folder))
        said = [update.NEWER, coverage.FIND_PLACE["lacks"], run("--help")[1], run("update", "--help")[1]]
        said += [run(*case, "update")[1], run(*case, "report")[1]]
        self.assertIn("rename yours", said[-2])
        self.assertIn("edited or missing", said[-1])
        for text in said:
            for folder in (ROOT, self.folder.parent):  # where these stand is not ours to name
                text = text.replace(str(folder), "")
            self.assertNotRegex(text, r"\b[Kk]it\b")


@unittest.skipUnless(shutil.which("sh"), "needs a POSIX shell")
class AsTyped(unittest.TestCase):
    """A hint names the program the way it was just typed, so that it can be copied and run."""

    def typed(self, command, where):
        env = {name: value for name, value in os.environ.items() if name != "KINSMITH_TYPED"}
        return subprocess.run(command, cwd=where, env=env, capture_output=True, text=True)

    def assert_hints_name(self, program, command, where):
        bare = self.typed(command, where).stdout.splitlines()[-1]
        typo = self.typed([*command, "nwe"], where).stderr.strip()
        self.assertEqual(bare, f"Your agent uses the rest: {program} --help")
        self.assertTrue(typo.endswith(f"All commands: {program} --help"), typo)
        copied = shlex.split(bare.partition("rest: ")[2])
        copied = [sys.executable, *copied] if command[0] == sys.executable else copied
        self.assertIn("For you:", self.typed(copied, where).stdout)

    def test_from_the_clone(self):
        self.assert_hints_name("scripts/kinsmith", [sys.executable, "scripts/kinsmith"], ROOT)

    def test_from_a_familys_folder(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp).resolve() / "Gran's family"
            self.assertEqual(run("new", str(folder), "--person", "Ada Quillfeather")[0], 0)
            self.assert_hints_name("./kinsmith", ["./kinsmith"], folder)

    def test_run_as_a_module(self):
        said = self.typed([sys.executable, "-m", "kinsmith"], ROOT).stdout.splitlines()[-1]
        self.assertEqual(said, "Your agent uses the rest: python3 -m kinsmith --help")


class Case(unittest.TestCase):
    """A case on the small list of records that the tests use."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name).resolve()
        self.folder = self.temp / "mine"
        patch = mock.patch.object(coverage, "DEFAULT", Path(__file__).parent / "records.json")
        patch.start()
        self.addCleanup(patch.stop)
        self.assertEqual(run("new", str(self.folder), "--person", "Ada Quillfeather")[0], 0)

    def at(self, *args):
        return run("--case", str(self.folder), *args)

    def ok(self, *args):
        code, out, err = self.at(*args)
        self.assertEqual((code, err), (0, ""), out)
        return out

    def read(self, *args):
        return json.loads(self.ok(*args))

    def printed(self, command, **filled):
        """Run a command exactly as it was printed, with the owner's answers in its blanks."""
        words = shlex.split(command)[1:]
        blanks = {"FULL NAME": "name", "ABOUT WHEN, TOWN, COUNTRY": "born", "YEAR": "died", "LIFE": "life"}
        words = [filled.get(blanks.get(w, ""), w) for w in words]
        while "YEAR" in words or "ABOUT WHEN, TOWN, COUNTRY" in words:  # nothing to put there
            at = words.index("YEAR" if "YEAR" in words else "ABOUT WHEN, TOWN, COUNTRY")
            del words[at - 1 : at + 1]
        return self.ok(*words)


class Walk(Case):
    def printed_brief(self, step):
        return self.ok(*command(step))

    def test_from_an_empty_case_to_research_using_only_printed_commands(self):
        asked = self.read("next")["steps"][0]
        self.assertEqual((asked["do"], asked["topic"]), ("ask", "P1"))
        self.printed(asked["answer"], born="1889, Nether Sallow, England", life="deceased")
        asked = self.read("next")["steps"][0]
        self.assertEqual(asked["topic"], "tree-file")
        self.printed(asked["unknown"])
        step = self.read("next")["steps"][0]
        self.assertEqual(step["do"], "survey")
        lines = [x.strip() for x in self.printed_brief(step).splitlines()]
        self.ok(*shlex.split(next(x for x in lines if x.startswith("Start with: "))[len("Start with: ") :])[1:])
        self.ok(*shlex.split(lines[-1])[1:])
        step = self.read("next")["steps"][0]
        self.assertEqual((step["do"], step["question"]), ("research", "P1-father"))
        take = next(x for x in self.printed_brief(step).splitlines() if x.startswith("Start with: "))
        self.ok(*shlex.split(take[len("Start with: ") :])[1:])

    def test_an_answer_adds_a_person(self):
        out = self.read("answer", "P1-mother", "--name", "Odile Marrowby", "--alias", "Odile Q", "--life", "deceased")
        self.assertEqual((out["person"]["name"], out["claim"]["rating"]), ("Odile Marrowby", "family"))


class Plan(Case):
    def setUp(self):
        super().setUp()
        self.ok("set", "P1", "--born", "1862, Nether Sallow, England", "--life", "deceased")

    def test_questions_say_how_many_lines_run_through_each(self):
        self.assertRegex(self.ok("questions"), r"P1-father +Who was the father of Ada Quillfeather\? \[1 line\]")

    def test_a_plan_is_in_plain_words(self):
        out = self.ok("plan", "P1-father")
        title = "Who was the father of Ada Quillfeather?"
        for needed in (title, "Still to try", "Civil birth record", "not searched yet"):
            self.assertIn(needed, out)
        self.assertNotIn("{", out)
        self.assertIn("No question P9-father", self.at("plan", "P9-father")[2])

    def test_next_hands_out_several_steps(self):
        self.ok("answer", "tree-file", "--unknown")
        for role, name in (("father", "Bram Quillfeather"), ("mother", "Odile Marrowby")):
            self.ok("add", "person", name, "--born", "1835, England", "--life", "deceased")
            person = "P2" if role == "father" else "P3"
            self.ok("add", "claim", "parent", "P1", person, "--role", role, "--summary", f"{name} is the {role}")
        self.ok("answer", "P2-father", "--unknown")
        self.ok("survey", "--skip")
        found = self.read("next", "--parallel", "3")["steps"]
        self.assertEqual(len(found), 3)
        self.assertEqual(len({s["question"].split("-")[0] for s in found}), 3)

    def test_both_parents_can_be_judged_together(self):
        for name in ("Bram Quillfeather", "Odile Marrowby"):
            self.ok("add", "person", name)
        self.ok("add", "claim", "parent", "P1", "P2", "--role", "father", "--summary", "Bram")
        self.ok("add", "claim", "parent", "P1", "P3", "--role", "mother", "--summary", "Odile")
        self.assertEqual(self.read("join", "C2", "P1-father")["with"], "P1-father")
        self.assertIn("Who were the parents of Ada Quillfeather?", self.ok("questions"))

    def test_next_says_in_plain_text_when_it_stops_for_the_owner(self):
        self.ok("answer", "tree-file", "--unknown")
        for question in ("P1-father", "P1-mother"):
            self.ok("need", "add", "--question", question, "--kind", "open", "--what", "A page", "--why", "Sign-in")
        self.ok("survey", "--skip")
        self.assertIn('"do": "person"', self.ok("next"))
        self.ok("need", "skip", "1")
        self.ok("need", "skip", "2")
        self.ok("set", "P1", "--life", "living")
        for topic in ("P1-father", "P1-mother"):
            self.ok("answer", topic, "--unknown")
        self.assertIn('"do": "done"', self.ok("next"))

    def test_needs_are_listed_in_plain_words_and_can_be_closed(self):
        self.assertIn("Nothing needs you", self.ok("needs"))
        self.ok(
            "need", "add", "--question", "P1-father", "--kind", "order", "--what", "The birth certificate",
            "--why", "It names the father",
            "--url", "https://example.org/order", "--cost", "12 pounds", "--save-as", "documents/birth.txt",
        )  # fmt: skip
        out = self.ok("needs")
        asked = ("The birth certificate", "It names the father", "12 pounds", "documents/birth.txt")
        for needed in (*asked, "need done 1"):
            self.assertIn(needed, out)
        self.assertIn("waiting", self.ok("questions"))
        (self.folder / "documents" / "birth.txt").write_text("Father: Bram")
        self.ok("add", "source", "Certificate")
        self.ok("need", "done", "1", "--file", "documents/birth.txt", "--source", "S1")
        ask = ("need", "add", "--question", "P1-mother", "--kind", "ask")
        self.ok(*ask, "--what", "Her maiden name", "--why", "To find her baptism")
        self.ok("need", "skip", "2")
        self.assertIn("Nothing needs you", self.ok("needs"))

    def test_facts_and_saved_files(self):
        (self.folder / "documents" / "a.txt").write_text("born at the mill")
        source = self.read("add", "source", "A letter", "--file", "documents/a.txt", "--opened", "2026-12-29")
        self.assertEqual(len(source["sha256"]), 64)
        claim = self.read(
            "add", "claim", "fact", "P1", "--event", "residence", "--date", "1871", "--place", "Nether Sallow, England",
            "--summary", "Ada lived at the mill", "--with", "P1-father",
        )  # fmt: skip
        self.assertEqual((claim["event"], claim["with"], claim["date"]), ("residence", "P1-father", "1871"))
        self.ok("check")
        (self.folder / "documents" / "a.txt").write_text("born somewhere else")
        self.assertIn("has changed since it was saved", self.at("check")[2])

    def test_a_case_that_holds_a_list_of_places_still_works(self):
        path = self.folder / "tree.json"
        tree, before = json.loads(path.read_text(encoding="utf-8")), self.temp / "before.ged"
        self.ok("export", str(before))
        places = [{"id": "L1", "name": "Nether Sallow", "at": [52.1, -1.5]}]  # `add place` wrote these once
        path.write_text(json.dumps(dict(tree, places=places)), encoding="utf-8")
        self.ok("check")
        self.ok("export", str(self.temp / "after.ged"))
        self.assertEqual((self.temp / "after.ged").read_bytes(), before.read_bytes())
        self.ok("add", "source", "A letter")
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["places"], places)


TREE_FILE = """0 HEAD
1 GEDC
2 VERS 5.5.1
1 CHAR UTF-8
0 @I1@ INDI
1 NAME Ada /Quillfeather/
1 BIRT
2 DATE 1889
2 PLAC Nether Sallow, England
1 DEAT Y
1 FAMC @F1@
0 @I2@ INDI
1 NAME Bram /Quillfeather/
1 DEAT
2 DATE 1930
1 FAMS @F1@
0 @F1@ FAM
1 HUSB @I2@
1 CHIL @I1@
0 TRLR
"""


class Parts(Case):
    def test_a_tree_file_comes_in_and_goes_out(self):
        given = self.temp / "t.ged"
        given.write_text(TREE_FILE)
        self.read("import", str(given), "--as", "I1")
        tree = json.loads((self.folder / "tree.json").read_text())
        self.assertEqual([p["name"] for p in tree["people"]], ["Ada Quillfeather", "Bram Quillfeather"])
        links = [(c["rating"], c["review"]) for c in tree["claims"] if c["kind"] == "parent"]
        self.assertEqual(links, [("uncertain", None)])  # a file is not proof, so its links start unproved
        self.assertEqual((self.folder / tree["sources"][0]["file"]).read_text(), TREE_FILE)
        self.ok("check")
        self.ok("export", str(self.temp / "out.ged"))
        self.assertIn("Bram /Quillfeather/", (self.temp / "out.ged").read_text())
        self.assertIn("already there", self.at("export", str(self.temp / "out.ged"))[2])

    def test_a_file_that_is_not_a_tree_is_refused_and_not_kept(self):
        (self.temp / "t.ged").write_text("a letter")
        code, out, err = self.at("import", str(self.temp / "t.ged"))
        self.assertEqual((code, list((self.folder / "documents").glob("*.ged"))), (1, []), err)

    def test_a_name_gets_its_likely_misreadings(self):
        self.assertTrue(json.loads(run("spellings", "Quillfeather")[1]))

    def test_save_passes_on_what_it_was_given(self):
        seen = []
        with mock.patch.object(
            fetch, "save", lambda case, board, url, citation, copy_of=None: seen.append((url, copy_of))
        ):
            self.ok("save", "https://example.org/", "--citation", "A page", "--copy-of", "S1")
        self.assertEqual(seen, [("https://example.org/", "S1")])

    def test_the_site_and_the_copy_for_relatives_are_built(self):
        self.assertIn(str(Path("site") / "index.html"), self.ok("page"))
        self.ok("page", "--share", str(self.temp / "share"))
        self.assertTrue((self.temp / "share" / "index.html").is_file())

    def test_accepting_brings_a_site_that_exists_up_to_date(self):
        self.ok("set", "P1", "--life", "deceased")
        self.accept_one()
        self.assertFalse((self.folder / "site").exists())
        self.ok("page")
        before = (self.folder / "site" / "data.js").read_text()
        self.accept_one("P1-mother")
        self.assertNotEqual((self.folder / "site" / "data.js").read_text(), before)

    def test_work_is_sent_back_without_saying_what_was_opened_and_never_passed_so(self):
        """A reviewer who can open no source is told to use --return."""
        self.ok("set", "P1", "--life", "deceased")
        said = ("review", "P1-father", "--agent", "lou", "--fingerprint", self.hand_in(), "--note", "The page is gone")
        code, _, err = self.at(*said, "--pass")
        self.assertNotEqual(code, 0)
        self.assertIn("--opened", err)
        self.assertEqual(self.read(*said, "--return")["status"], "ready")
        self.assertIn("The page is gone", self.ok("history", "P1-father"))

    def hand_in(self, question="P1-father"):
        card = self.read("take", question, "--agent", "kit")
        folder = self.folder / "work" / card["folder"]
        rows = json.loads((folder / "attempts.json").read_text())
        rows[0].update({k: question for k in ("query", "locator", "finding", "alternative", "limit", "next")})
        rows[0].update(read="original", result="partial")
        (folder / "attempts.json").write_text(json.dumps(rows))
        (folder / "research.md").write_text("Looked.")
        self.ok("submit", question, "--agent", "kit")
        return self.read("packet", question)["fingerprint"]

    def accept_one(self, question="P1-father"):
        seal = self.hand_in(question)
        self.ok("review", question, "--agent", "lou", "--pass", "--fingerprint", seal, "--opened", "p", "--note", "n")
        self.ok("accept", question)


class Places(Case):
    """A town without its country is named when it is given, with what would put it right."""

    def test_an_answer_names_a_town_whose_country_is_not_told(self):
        said = self.read("answer", "P1", "--born", "about 1932, Hexham", "--life", "deceased")["not_taken"]
        self.assertEqual(len(said), 1, said)
        self.assertIn('P1: no country with its own list of records was read in "Hexham"', said[0])
        self.assertIn("./kinsmith set P1 --born 'about 1932, Hexham, COUNTRY'", said[0])
        self.assertNotIn("Others in the tree", said[0])
        self.assertNotIn("not_taken", self.read("set", "P1", "--born", "about 1932, Hexham, England"))

    def test_the_same_town_elsewhere_in_the_tree_suggests_a_country_and_fills_in_nothing(self):
        self.ok("set", "P1", "--born", "1862, Malton, Yorkshire, England", "--life", "deceased")
        row = self.read("add", "person", "Bram Quillfeather", "--born", "1832, Malton", "--life", "deceased")
        self.assertIn("Others in the tree put Malton in England", row["not_taken"][0])
        self.assertEqual(row["born"], "1832, Malton")
        row = self.read("add", "person", "Odile Marrowby", "--born", "somewhere near Malton", "--life", "deceased")
        self.assertIn("Others in the tree put Malton in England", row["not_taken"][0])

    def test_a_fact_with_such_a_place_is_put_right_with_correct(self):
        fact = ("add", "claim", "fact", "P1", "--event", "residence", "--place", "Hexham", "--summary", "s")
        said = self.read(*fact)["not_taken"]
        self.assertIn("./kinsmith correct C1 --place 'Hexham, COUNTRY'", said[0])

    def test_a_town_that_the_same_person_already_places_is_not_asked_about(self):
        self.ok("set", "P1", "--born", "1948, Malton, Yorkshire, England", "--life", "deceased")
        self.assertNotIn("not_taken", self.ok("set", "P1", "--died", "1999, Malton"))
        said = ("--event", "burial", "--place", "Elm Grove cemetery, Malton", "--summary", "s")
        self.assertNotIn("not_taken", self.ok("add", "claim", "fact", "P1", *said))

    def test_a_death_that_is_only_said_is_no_place(self):
        for words in ("yes", "Y", "Y, unknown"):
            self.assertNotIn("no country", self.ok("set", "P1", "--died", words), words)

    def test_a_living_person_is_not_asked_about(self):
        self.assertNotIn("not_taken", self.read("answer", "P1", "--born", "1990, Hexham", "--life", "living"))

    def test_an_import_says_it_under_skipped(self):
        born = "1 BIRT\n2 DATE 1860\n2 PLAC "
        (self.temp / "in.ged").write_text(
            "0 HEAD\n0 @I1@ INDI\n1 NAME Ada /Quillfeather/\n1 SEX F\n1 FAMC @F1@\n"
            f"0 @I2@ INDI\n1 NAME Bram /Quillfeather/\n1 SEX M\n{born}Malton\n1 FAMS @F1@\n"
            "0 @F1@ FAM\n1 HUSB @I2@\n1 CHIL @I1@\n0 TRLR\n"
        )
        out = self.read("import", str(self.temp / "in.ged"))
        self.assertNotIn("not_taken", out)
        places = [line for line in out["skipped"] if "Malton" in line]
        self.assertEqual(len(places), 1, out["skipped"])
        self.assertIn("./kinsmith set P2 --born '1860, Malton, COUNTRY'", places[0])

    def test_a_rough_year_stays_rough_in_what_is_suggested(self):
        said = self.read("answer", "P1", "--born", "roughly 1930 I think", "--life", "deceased")["not_taken"]
        self.assertIn('--born "roughly 1930, TOWN, COUNTRY"', said[0])

    def test_roughly_and_somewhere_near_are_read(self):
        born = "roughly 1930, somewhere near Leeds"
        said = self.read("answer", "P1", "--born", born, "--life", "deceased")["not_taken"]
        self.assertEqual(len(said), 1, said)  # the place alone: the year was read
        self.assertIn('was read in "somewhere near Leeds"', said[0])


class Countries(Case):
    """A country that is known is never called missing, whether or not it has a list of records."""

    MISSING = "no country with its own list of records was read in"

    def setUp(self):
        super().setUp()
        patch = mock.patch.object(coverage, "DEFAULT", REAL_RECORDS)
        patch.start()
        self.addCleanup(patch.stop)
        self.added = 0

    def born(self, place):
        """What is said when somebody new is added who was born there."""
        self.added += 1
        born = f"about 1930, {place}"
        args = ("add", "person", f"Person {self.added} Quillfeather", "--born", born, "--life", "deceased")
        return self.read(*args).get("not_taken", [])

    def afresh(self):
        """A case in which nothing has been told yet."""
        self.added += 1
        self.folder = self.temp / f"case{self.added}"
        self.assertEqual(run("new", str(self.folder), "--person", "Ada Quillfeather")[0], 0)

    def test_a_country_with_no_list_of_its_own_is_said_to_have_none_with_no_command(self):
        for place, country in (
            ("Graz, Austria", "Austria"),
            ("Seville, Spain", "Spain"),
            ("Lahore, India", "India"),
            ("Linz, Österreich", "Austria"),
            ("Linz, Austria, Austria", "Austria"),
            ("near Vienna, Austria", "Austria"),
            ("Graz, Austria, Europe", "Austria"),
            ("Brod, Austria-Hungary", "Austria-Hungary"),
            ("Tarnow, Galicia", "Galicia"),
            ("Tbilisi, Soviet Georgia", "Georgia"),
            ("Jersey", "Jersey"),
            ("Pyongyang, Korea", "Korea"),
            ("Seoul, South Korea", "South Korea"),
            ("Pyongyang, North Korea", "North Korea"),
        ):
            with self.subTest(place=place):
                self.afresh()
                self.assertEqual(self.born(place), [f"{country} has no list of its own, so general advice is used."])

    def test_a_place_in_a_country_with_a_list_says_nothing(self):
        for place in ("Leeds, Yorkshire", "Atlanta, Georgia, USA", "Newark, New Jersey", "Paris", "Paris, Texas"):
            with self.subTest(place=place):
                self.assertEqual(self.born(place), [])

    def test_georgia_read_as_the_state_is_said_with_how_to_write_the_country(self):
        for place in ("Georgia", "Tbilisi, Georgia", "Tbilisi Georgia", "near Gori, Georgia"):
            with self.subTest(place=place):
                self.afresh()
                line = f'"{place}" was taken as the US state of Georgia. For the country, write "Republic of Georgia".'
                self.assertEqual(self.born(place), [line])
                out = self.read("set", "P2", "--born", "about 1930, Tbilisi, Republic of Georgia")
                self.assertEqual(out["not_taken"], ["Georgia has no list of its own, so general advice is used."])

    def test_georgia_is_said_once_for_a_town_and_not_for_one_the_tree_puts_in_the_states(self):
        self.born("Atlanta, Georgia, USA")
        self.assertEqual(self.born("Atlanta, Georgia"), [])
        (line,) = self.born("Tbilisi, Georgia")
        self.assertIn('"Tbilisi, Georgia" was taken as', line)
        self.assertEqual(self.born("Tbilisi, Georgia"), [])
        (line,) = self.born("Macon, Georgia")
        self.assertIn('"Macon, Georgia" was taken as', line)

    def test_an_import_says_one_line_about_georgia(self):
        out = self.imported("Macon, Georgia", "Athens, Georgia", "Macon, Georgia")
        (line,) = out["not_taken"]
        self.assertIn('"Macon, Georgia" was taken as', line)

    def test_a_country_with_no_list_is_told_once_in_a_case(self):
        austria = ["Austria has no list of its own, so general advice is used."]
        self.assertEqual(self.born("Graz, Austria"), austria)
        for place in ("Graz, Austria", "Linz, Österreich"):
            self.assertEqual(self.born(place), [], place)
        self.assertNotIn("not_taken", self.ok("set", "P2", "--life", "deceased"))
        self.assertEqual(self.born("Seville, Spain"), ["Spain has no list of its own, so general advice is used."])
        self.assertNotIn("not_taken", self.imported("Graz, Austria"))

    def test_a_country_first_named_for_somebody_living_is_told_for_the_first_who_has_died(self):
        self.ok("set", "P1", "--born", "1990, Graz, Austria", "--life", "living")
        self.assertEqual(self.born("Graz, Austria"), ["Austria has no list of its own, so general advice is used."])

    def test_a_town_whose_name_only_holds_a_country_is_still_asked_about(self):
        for place in ("Leeds", "Jersey City", "Lebanon, Tenn."):
            with self.subTest(place=place):
                (line,) = self.born(place)
                self.assertIn(f'{self.MISSING} "{place}"', line)

    def obey(self, line, country):
        command = line[line.index("./kinsmith ") :]
        out = self.read(*shlex.split(command.replace("COUNTRY", country))[1:])
        self.assertNotIn(self.MISSING, " ".join(out.get("not_taken", [])), command)

    def obey_each(self, out, country):
        (line,) = [x for x in out["not_taken"] if self.MISSING in x]
        self.obey(line, country)

    def test_obeying_the_command_ends_it_whatever_is_filled_in(self):
        fact = ("add", "claim", "fact", "P1", "--event", "residence", "--summary", "s", "--place")
        for n, country in enumerate(("England", "Austria", "Österreich", "Republic of Freedonia")):
            with self.subTest(country=country):
                for field in ("born", "died"):
                    self.obey_each(self.read("set", "P1", f"--{field}", f"190{n}, Hexham{n}{field}"), country)
                self.obey_each(self.read(*fact, f"Malton{'x' * (n + 1)}"), country)

    def test_a_place_that_was_not_given_again_is_not_said_again(self):
        self.read("set", "P1", "--born", "1900, Hexham", "--life", "unknown")
        self.assertNotIn("not_taken", self.ok("set", "P1", "--life", "deceased"))

    def test_somebody_who_turns_out_to_have_died_is_asked_about_then(self):
        self.read("set", "P1", "--born", "1900, Hexham", "--life", "living")
        (line,) = self.read("set", "P1", "--life", "deceased")["not_taken"]
        self.assertIn(f'{self.MISSING} "Hexham"', line)

    def test_the_tree_suggests_a_country_that_has_no_list(self):
        self.born("Graz, Austria")
        (line,) = self.born("Graz")
        self.assertIn("Others in the tree put Graz in Austria.", line)
        self.obey(line, "Austria")

    def imported(self, *born):
        """An import of people born in those places, one person for each."""
        lines = ["0 HEAD", "0 @I1@ INDI", "1 NAME Ada /Quillfeather/", "1 SEX F"]
        for n, places in enumerate(born, 2):
            birth, *death = places if isinstance(places, tuple) else (places,)
            lines += [f"0 @I{n}@ INDI", f"1 NAME Bram{n} /Quillfeather/", "1 BIRT", "2 DATE 1860", f"2 PLAC {birth}"]
            lines += [x for place in death for x in ("1 DEAT", "2 DATE 1900", f"2 PLAC {place}")]
        (self.temp / "in.ged").write_text("\n".join([*lines, "0 TRLR", ""]), encoding="utf-8")
        return self.read("import", str(self.temp / "in.ged"), "--add")

    def test_an_import_says_each_town_once_with_the_number_of_people(self):
        out = self.imported(*["Leeds"] * 28, ("Leeds", "leeds"), "12 Mill Lane, Leeds", "Hull")
        leeds, hull = [x for x in out["skipped"] if self.MISSING in x]
        self.assertIn(f"{self.MISSING} Leeds (30 people)", leeds)
        self.assertIn(f'{self.MISSING} "Hull"', hull)
        self.obey(leeds, "England")

    def test_an_import_says_each_country_with_no_list_once(self):
        out = self.imported(*["Graz, Austria"] * 30, ("Linz, Austria", "Wien, Österreich"), "Seville, Spain")
        self.assertEqual(
            out["not_taken"],
            [f"{c} has no list of its own, so general advice is used." for c in ("Austria", "Spain")],
        )
        self.assertNotIn("Austria", " ".join(out["skipped"]))


class Said(Case):
    """Less for an agent to read."""

    def setUp(self):
        super().setUp()
        self.ok("set", "P1", "--born", "1862, England", "--life", "deceased")

    def test_neither_plan_nor_questions_prints_a_chance(self):
        self.assertNotIn("%", self.ok("plan", "P1-father"))
        self.assertNotIn("%", self.ok("questions"))

    def test_there_is_no_interview_command_because_next_asks(self):
        self.assertIn("There is no command interview", self.at("interview")[2])
        step = self.read("next")["steps"][0]
        self.assertEqual({"do", "topic", "ask", "answer", "unknown"} - set(step), set())

    def test_there_is_no_share_command(self):
        said = self.at("share", "P1-father", "sam", "--agent", "kit")[2]
        self.assertIn("There is no command share", said)
        self.assertIn("page --share FOLDER", said)
        self.assertNotIn("Did you mean", said)

    def test_history_is_one_short_line_for_each_step_somebody_took(self):
        self.ok("take", "P1-father", "--agent", "kit")
        self.ok("release", "P1-father", "--agent", "kit", "--note", "Stopped at\npage 4")
        lines = self.ok("history", "P1-father").splitlines()
        self.assertEqual(len(lines), 2, lines)
        self.assertRegex(lines[0], r"^\d{4}-\d\d-\d\d \d\d:\d\d kit take$")
        self.assertRegex(lines[1], r"^\d{4}-\d\d-\d\d \d\d:\d\d kit release: Stopped at page 4$")

    def test_an_old_case_with_a_share_in_its_history_still_opens(self):
        self.ok("take", "P1-father", "--agent", "kit")
        with contextlib.closing(sqlite3.connect(self.folder / "board.sqlite")) as db, db:
            db.execute(
                "INSERT INTO history (task, action, agent, at, after) "
                "SELECT task, 'share', agent, at, after FROM history ORDER BY seq DESC LIMIT 1"
            )
        self.ok("check")
        self.assertIn(" kit share", self.ok("history", "P1-father"))

    def test_the_conclusions_leave_out_the_searches_nobody_touched_and_say_how_many(self):
        card = self.read("take", "P1-father", "--agent", "kit")
        work = self.folder / "work" / card["folder"]
        rows = json.loads((work / "attempts.json").read_text())
        rows[0].update(query="q", locator="page 1", finding="Read", alternative="None", limit="None", next="x")
        rows[0].update(read="original", result="partial")
        (work / "attempts.json").write_text(json.dumps(rows))
        (work / "research.md").write_text("Looked.\n")
        self.ok("submit", "P1-father", "--agent", "kit")
        out = self.read("packet", "P1-father", "--conclusions")
        self.assertEqual([r["query"] for r in out["searches"]], ["q"])
        self.assertEqual(out["left_untouched"], len(rows) - 1)
        self.assertGreater(len(rows), 1)

    def test_export_says_how_many_links_are_only_notes(self):
        ONE_NOTE = "1 link is written as a note, not as a family link, because nobody has proved it."
        self.assertNotIn("as notes", self.ok("export", str(self.temp / "none.ged")))
        for person, (name, role) in enumerate((("Bram Quillfeather", "father"), ("Odile Marrowby", "mother")), 2):
            self.ok("add", "person", name, "--born", "1830, England", "--life", "deceased")
            self.ok("add", "claim", "parent", "P1", f"P{person}", "--role", role, "--summary", name)
            out = self.ok("export", str(self.temp / f"{role}.ged"))
            said = ONE_NOTE if role == "father" else "2 links are written as notes, not as family links"
            self.assertIn(said, out)


if __name__ == "__main__":
    unittest.main()
