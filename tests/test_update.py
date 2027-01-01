import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from kinsmith import __version__
from kinsmith import case as cases
from kinsmith.case import START, digest
from tests.test_cli import run

ROOT = Path(__file__).resolve().parents[1]
REVIEW = "skills/evidence-review/SKILL.md"
RECORD = ".kinsmith.json"
CODEX = ".codex/rules/kinsmith.rules"


def command_in(line, after):
    """The words a shell would make of the command printed after `after`."""
    return shlex.split(line.partition(after)[2])


def copy_of_kit(folder):
    """Another download of the program, somewhere else."""
    ignore = shutil.ignore_patterns("__pycache__")
    for name in ("kinsmith", "scripts"):
        shutil.copytree(ROOT / name, folder / name, ignore=ignore)
    return folder


class Cases(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name).resolve()
        self.case = self.temp / "case"
        self.ok("new", self.case, "--person", "Ada Quillfeather")

    def ok(self, *args):
        code, out, err = run(*args)
        self.assertEqual(code, 0, err)
        return out

    def kp(self, *args):
        return self.ok("--case", self.case, *args)

    def text(self, name):
        return (self.case / name).read_text(encoding="utf-8")

    def kit(self, name):
        if name == CODEX:  # written by the program, from its list of what the owner decides
            return cases.codex_rules()
        source = START / name.split("/", 1)[1] if name.startswith(".") else START / name
        return source.read_text(encoding="utf-8")

    def record(self):
        return json.loads(self.text(RECORD))

    def given_earlier(self, name, text="What an earlier kit said.\n"):
        """Make the case look as if an earlier kit had written this file."""
        (self.case / name).write_text(text, encoding="utf-8")
        record = self.record()
        record["files"][name] = {"given": digest(text.encode()), "offered": digest(text.encode())}
        (self.case / RECORD).write_text(json.dumps(record), encoding="utf-8")

    def notice(self):
        return json.loads(self.kp("next")).get("update")


class Recording(Cases):
    def test_a_new_case_records_the_version_and_a_fingerprint_of_each_instruction_file(self):
        record = self.record()
        self.assertEqual(record["made_by"], __version__)
        names = {"AGENTS.md", "CLAUDE.md", f".claude/{REVIEW}", f".agents/{REVIEW}"}
        self.assertLessEqual(names, set(record["files"]))
        for name, seen in record["files"].items():
            self.assertEqual(seen["given"], digest(self.text(name).encode()), name)
            self.assertEqual(self.text(name), self.kit(name), name)

    def test_next_says_nothing_while_the_case_is_current(self):
        self.assertIsNone(self.notice())

    def test_next_says_when_the_kit_has_newer_instructions(self):
        self.given_earlier("AGENTS.md")
        self.assertIn("./kinsmith update", self.notice())


class Updating(Cases):
    def test_an_old_case_is_updated(self):
        self.given_earlier("AGENTS.md")
        self.given_earlier(f".agents/{REVIEW}")
        said = self.kp("update")
        self.assertIn("AGENTS.md", said)
        self.assertEqual(self.text("AGENTS.md"), self.kit("AGENTS.md"))
        self.assertEqual(self.text(f".agents/{REVIEW}"), self.kit(f".agents/{REVIEW}"))
        self.assertIsNone(self.notice())
        if os.name == "posix":
            self.assertEqual((self.case / "AGENTS.md").stat().st_mode & 0o777, 0o600)

    def test_a_file_the_owner_edited_is_listed_and_kept(self):
        self.given_earlier("AGENTS.md")
        (self.case / "CLAUDE.md").write_text("My own words.\n", encoding="utf-8")
        for _ in range(2):
            said = self.kp("update")
            self.assertRegex(said, r"(?s)Left as you have them.*CLAUDE\.md")
            self.assertEqual(self.text("CLAUDE.md"), "My own words.\n")
        self.assertIsNone(self.notice())

    def test_a_folder_made_by_an_older_version_gets_the_rules_for_codex(self):
        shutil.rmtree(self.case / ".codex", ignore_errors=True)
        record = self.record()
        record["files"].pop(CODEX, None)
        (self.case / RECORD).write_text(json.dumps(record), encoding="utf-8")
        self.assertIsNotNone(self.notice())
        self.assertRegex(self.kp("update"), rf"(?s)Added:.*{re.escape(CODEX)}")
        self.assertIn('decision="prompt"', self.text(CODEX))
        self.assertIsNone(self.notice())

    def test_rules_for_codex_that_the_owner_edited_are_kept(self):
        (self.case / CODEX).parent.mkdir(parents=True, exist_ok=True)
        (self.case / CODEX).write_text("# My own rules.\n", encoding="utf-8")
        self.assertRegex(self.kp("update"), rf"(?s)Left as you have them.*{re.escape(CODEX)}")
        self.assertEqual(self.text(CODEX), "# My own rules.\n")

    def test_an_edited_file_is_named_again_when_the_kit_changes_again(self):
        self.given_earlier("CLAUDE.md")
        (self.case / "CLAUDE.md").write_text("My own words.\n", encoding="utf-8")
        self.assertIsNotNone(self.notice())
        self.kp("update")
        self.assertIsNone(self.notice())
        self.assertEqual(self.text("CLAUDE.md"), "My own words.\n")

    def test_the_tree_the_log_and_the_saved_files_are_unchanged(self):
        (self.case / "documents" / "page.txt").write_text("A page\n", encoding="utf-8")
        self.kp("set", "P1", "--born", "1889", "--life", "deceased")
        self.given_earlier("AGENTS.md")
        kept = ("tree.json", "searches.jsonl", "documents/page.txt", ".claude/settings.json")
        before = [(self.case / n).read_bytes() for n in kept]
        self.kp("update")
        self.assertEqual([(self.case / n).read_bytes() for n in kept], before)

    def test_the_command_is_pointed_at_this_program(self):
        command = self.case / "kinsmith"
        command.write_text('#!/bin/sh\nexec /nowhere/scripts/kinsmith "$@"\n', encoding="utf-8")
        self.assertIn("now runs this copy of the program", self.kp("update"))
        self.assertIn(str(ROOT / "scripts" / "kinsmith"), self.text("kinsmith"))
        ran = subprocess.run([str(command), "check"], capture_output=True, text=True)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        if os.name == "posix":
            self.assertEqual(command.stat().st_mode & 0o777, 0o700)

    def test_a_case_made_before_fingerprints_keeps_what_differs_and_gets_what_is_missing(self):
        (self.case / RECORD).unlink()
        (self.case / "AGENTS.md").write_text("Old or edited, nobody knows.\n", encoding="utf-8")
        (self.case / ".agents" / REVIEW).unlink()
        self.assertIsNotNone(self.notice())
        said = self.kp("update")
        self.assertRegex(said, r"(?s)AGENTS\.md.*before Kinsmith kept track")
        self.assertEqual(self.text("AGENTS.md"), "Old or edited, nobody knows.\n")
        self.assertEqual(self.text(f".agents/{REVIEW}"), self.kit(f".agents/{REVIEW}"))
        self.assertEqual(self.record()["files"]["CLAUDE.md"]["given"], digest(self.text("CLAUDE.md").encode()))
        self.assertIsNone(self.notice())
        (self.case / "AGENTS.md").rename(self.case / "AGENTS.mine.md")
        self.kp("update")
        self.assertEqual(self.text("AGENTS.md"), self.kit("AGENTS.md"))

    def test_a_file_the_kit_no_longer_has_goes_only_if_untouched(self):
        for name in ("gone", "edited"):
            path = self.case / ".agents" / "skills" / name / "SKILL.md"
            path.parent.mkdir()
            self.given_earlier(f".agents/skills/{name}/SKILL.md")
        (self.case / ".agents/skills/edited/SKILL.md").write_text("Mine now.\n", encoding="utf-8")
        self.kp("update")
        self.assertFalse((self.case / ".agents/skills/gone/SKILL.md").exists())
        self.assertEqual(self.text(".agents/skills/edited/SKILL.md"), "Mine now.\n")
        self.assertIsNone(self.notice())

    def test_a_record_cannot_be_used_to_remove_other_files(self):
        record = self.record()
        for name in ("tree.json", ".agents/skills/../../tree.json"):
            seen = digest(self.text("tree.json").encode())
            record["files"][name] = {"given": seen, "offered": seen}
        (self.case / RECORD).write_text(json.dumps(record), encoding="utf-8")
        self.kp("update")
        self.assertTrue((self.case / "tree.json").is_file())

    @unittest.skipUnless(os.name == "posix", "needs links")
    def test_nothing_is_written_through_a_link(self):
        outside = self.temp / "elsewhere"
        shutil.copytree(self.case / ".agents", outside)
        shutil.rmtree(self.case / ".agents")
        (self.case / ".agents").symlink_to(outside)
        (self.temp / "mine.md").write_text("Old.\n", encoding="utf-8")
        self.given_earlier("AGENTS.md", "Old.\n")
        (self.case / "AGENTS.md").unlink()
        (self.case / "AGENTS.md").symlink_to(self.temp / "mine.md")
        (outside / REVIEW).unlink()
        said = self.kp("update")
        self.assertEqual((self.temp / "mine.md").read_text(encoding="utf-8"), "Old.\n")
        self.assertFalse((outside / REVIEW).exists())
        self.assertRegex(said, r"(?s)Left as you have them.*AGENTS\.md")


@unittest.skipUnless(os.name == "posix", "needs a shell")
class ProgramGone(Cases):
    def test_the_command_says_in_one_line_what_to_do(self):
        tool = copy_of_kit(self.temp / "tool's copy")
        case = self.temp / "Gran's family"
        subprocess.run([str(tool / "scripts" / "kinsmith"), "new", str(case), "--person", "Ada"], check=True,
                       capture_output=True)  # fmt: skip
        shutil.rmtree(tool)
        ran = subprocess.run(["./kinsmith", "next"], cwd=case, capture_output=True, text=True)
        self.assertEqual(ran.returncode, 1)
        self.assertEqual(len(ran.stderr.strip().splitlines()), 1, ran.stderr)
        for words in ("no longer", str(tool)):
            self.assertIn(words, ran.stderr)
        repair = command_in(ran.stderr.strip(), "run: ")
        self.assertEqual(repair, ["scripts/kinsmith", "--case", str(case), "update"])
        done = subprocess.run(repair, cwd=copy_of_kit(self.temp / "new copy"), capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        again = subprocess.run(["./kinsmith", "check"], cwd=case, capture_output=True, text=True)
        self.assertEqual(again.returncode, 0, again.stderr)


class AnotherCopy(Cases):
    def test_an_update_says_which_copy_it_compared_with_and_how_to_use_a_newer_one(self):
        case = self.temp / "Gran's family"
        self.ok("new", case, "--person", "Ada Quillfeather")
        newer = copy_of_kit(self.temp / "newer copy")
        changed = newer / "kinsmith" / "start" / "AGENTS.md"
        changed.write_text(changed.read_text(encoding="utf-8") + "\nOne new rule.\n", encoding="utf-8")

        said = self.ok("--case", case, "update")
        self.assertIn(f"Compared with Kinsmith {__version__} in {ROOT}", said)
        line = next(line for line in said.splitlines() if line.startswith("Got a newer version?"))
        command = command_in(line, "run: ")
        self.assertEqual(command, ["scripts/kinsmith", "--case", str(case), "update"])

        ran = subprocess.run(command, cwd=newer, capture_output=True, text=True)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        self.assertIn(f"in {newer}", ran.stdout)
        self.assertIn("One new rule.", (case / "AGENTS.md").read_text(encoding="utf-8"))
        self.assertIn(str(newer / "scripts" / "kinsmith"), (case / "kinsmith").read_text(encoding="utf-8"))


class Documents(unittest.TestCase):
    def test_the_agents_page_and_the_security_page_say_how_to_move_to_a_newer_version(self):
        for name in ("docs/agents.md", "SECURITY.md"):
            lines = (ROOT / name).read_text(encoding="utf-8").splitlines()
            line = next((line for line in lines if "Got a newer version?" in line), "")
            self.assertRegex(line, r"`scripts/kinsmith --case \S+ update`", name)

    def test_the_agents_page_says_what_to_run_when_an_older_folder_names_the_old_place(self):
        page = (ROOT / "docs" / "agents.md").read_text(encoding="utf-8")
        section = page.split("\n## A newer version\n")[1].split("\n## ")[0]
        line = next((line for line in section.splitlines() if "`bin/kinsmith`" in line), "")
        self.assertIn("`scripts/kinsmith --case FOLDER update`", line)


class OddNames(Cases):
    """Every printed command that carries a path must survive a shell."""

    def setUp(self):
        super().setUp()
        self.case = self.temp / "Gran's family"
        self.ok("new", self.case, "--person", "Ada Quillfeather")
        self.kp("set", "P1", "--born", "1889, Nether Sallow, England", "--life", "deceased")
        self.kp("answer", "P1-father", "--name", "Bram Quillfeather", "--life", "deceased")

    def ask_for_a_page(self):
        need = ("--question", "P1-father", "--kind", "open", "--what", "The entry", "--why", "It may name him")
        self.kp("need", "add", *need, "--save-as", "documents/Gran's page.txt")

    def test_the_command_that_closes_a_need(self):
        self.ask_for_a_page()
        line = next(line for line in self.kp("needs").splitlines() if "When done:" in line)
        self.assertEqual(command_in(line, "When done: ")[-2:], ["--file", "documents/Gran's page.txt"])

    def test_the_same_command_in_next(self):
        from kinsmith import steps

        need = dict(id=1, kind="open", question="P1-father", what="x", why="y", url="", cost="")
        done = steps._need(dict(need, save_as="documents/Gran's page.txt"))["done"]
        self.assertEqual(shlex.split(done)[-2:], ["--file", "documents/Gran's page.txt"])

    @unittest.skipUnless(os.name == "posix", "needs file modes")
    def test_the_command_that_makes_a_case_private_again(self):
        self.case.chmod(0o755)
        self.addCleanup(self.case.chmod, 0o700)
        code, _, said = run("--case", self.case, "next")
        self.assertEqual(code, 1)
        self.assertEqual(command_in(said.strip(), "Run: "), ["chmod", "700", str(self.case)])


if __name__ == "__main__":
    unittest.main()
