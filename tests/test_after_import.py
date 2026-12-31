"""After a tree file comes in, only what it did not say is asked, and an answer loses nothing without saying so."""

import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from kinsmith import gedcom, index, interview, site
from tests.test_cli import run
from tests.test_gedcom import document, family, record
from tests.test_steps import Setup

ROOT = Path(__file__).parents[1]
BORN = "14 Feb 1986, Halifax"


class Imported(Setup):
    def bring(self, *records, start="I1"):
        path = self.case.folder.parent / "plain.ged"
        path.write_text(document(*records), encoding="utf-8")
        code, out, err = run("--case", str(self.case.folder), "import", str(path), "--as", start)
        self.assertEqual(code, 0, err)

    def ask(self):
        return interview.next_question(self.case.tree(), self.board.answers())

    def typed(self, command, **filled):
        words = shlex.split(command)[1:]
        code, out, err = run("--case", str(self.case.folder), *(filled.get(w, w) for w in words))
        self.assertEqual(code, 0, err)
        return json.loads(out)

    def person(self, key="P1"):
        return next(p for p in self.case.tree()["people"] if p["id"] == key)


class OneFile(Imported):
    def test_a_brief_does_not_repeat_the_whole_file_and_a_new_place_in_the_queue_is_no_step(self):
        lines = [record(f"I{n}", f"Bram{n} /Quill/", "1 BIRT", f"2 DATE {2000 - 30 * n}") for n in range(1, 13)]
        links = [family(f"F{n}", f"1 HUSB @I{n + 1}@", f"1 CHIL @I{n}@") for n in range(1, 12)]
        self.bring(*lines, *links)
        self.assertEqual(index.brief(self.case, "P5-father")["same_record"], [])  # the file is one record for them all
        self.assertGreater(len(index.brief(self.case, "S1")["claims"]), 10)

        def rows():
            with self.board.tx() as db:
                return db.execute("SELECT count(*) FROM history").fetchone()[0]

        self.board.cards()
        before = rows()
        code, _, err = run("--case", str(self.case.folder), "set", "P5", "--born", "3 May 1850, Leeds, England")
        self.assertEqual((code, rows() - before), (0, 0), err)


class FirstQuestion(Imported):
    def born(self):
        self.bring(record("I1", "Ada /Quillfeather/", "1 BIRT", "2 DATE 14 FEB 1986", "2 PLAC Halifax"))

    def test_a_birth_in_the_file_leaves_only_whether_they_are_living(self):
        self.born()
        asking = self.ask()
        self.assertEqual(asking["ask"], "Is Ada Quillfeather still living?")
        self.assertNotIn("--born", asking["answer"] + asking["living"] + asking["died"])
        self.typed(asking["living"])
        self.assertEqual((self.person()["life"], self.person()["born"]), ("living", "14 Feb 1986, Halifax"))

    def test_nobody_is_called_unknown(self):
        self.born()
        tree = self.case.tree()
        tree["people"][0]["name"] = "Unknown"
        self.case.write_tree(tree)
        self.assertEqual(self.ask()["ask"], "Is your starting person still living?")

    def test_a_birth_is_asked_for_when_only_whether_they_are_living_is_known(self):
        interview.answer(self.board, "tree-file", {}, unknown=True)
        self.board.set_person("P1", {"life": "living"})
        asking = self.ask()
        self.assertIn("when and where was Ada Quillfeather born?", asking["ask"])
        self.assertNotIn("living", asking["ask"])

    def test_someone_without_a_name_is_asked_about_by_who_they_are(self):
        self.bring(
            record("I1", "Ada /Quillfeather/", "1 BIRT", "2 DATE 1990", "1 DEAT Y"),
            record("I2", "Bram /Quill/", "1 DEAT Y"),
            record("I3", "Unknown", "1 SEX F"),
            record("I4", "Unknown", "1 SEX F", "1 DEAT Y"),
            family("F1", "1 HUSB @I2@", "1 WIFE @I4@", "1 CHIL @I1@"),
            family("F2", "1 WIFE @I3@", "1 CHIL @I2@"),
        )
        asked = []
        for _ in range(20):
            asking = self.ask()
            if not asking:
                break
            asked.append(asking["ask"])
            interview.answer(self.board, asking["topic"], {}, unknown=True)
        self.assertIn("Is Bram Quill's mother still living?", asked)
        self.assertTrue(
            any(a.startswith("Who is or was the father of Ada Quillfeather's mother?") for a in asked), asked
        )
        self.assertEqual([a for a in asked if "Unknown" in a or "Name not given" in a], [])


class Kept(Imported):
    def setUp(self):
        super().setUp()
        self.bring(record("I1", "Ada /Quillfeather/", "1 BIRT", "2 DATE 14 FEB 1986", "2 PLAC Halifax"))

    def answered(self, **said):
        return interview.answer(self.board, "P1", said)

    def test_a_rougher_date_leaves_the_exact_one(self):
        found = self.answered(born="about 1987, Halifax, England", life="living")
        self.assertEqual(self.person()["born"], "14 Feb 1986, Halifax, England")
        self.assertNotIn("changed", found)

    def test_saying_less_changes_nothing(self):
        for born in ("1986", "Halifax", "about 1986"):
            self.answered(born=born)
            self.assertEqual(self.person()["born"], "14 Feb 1986, Halifax", born)

    def test_a_date_against_it_replaces_it_and_says_so(self):
        found = self.answered(born="3 March 1990")
        self.assertEqual(self.person()["born"], "3 March 1990, Halifax")
        self.assertEqual(found["changed"], ["born was 14 Feb 1986, Halifax and is now 3 March 1990, Halifax"])

    def test_another_place_replaces_the_place_only(self):
        found = self.answered(born="about 1986, Leeds")
        self.assertEqual(self.person()["born"], "14 Feb 1986, Leeds")
        self.assertIn("Halifax", found["changed"][0])

    def test_a_parent_answered_again_keeps_what_was_more_exact(self):
        first = dict(name="Bram Quillfeather", born="2 May 1950, Ripon", life="living")
        interview.answer(self.board, "P1-father", first)
        interview.answer(self.board, "P1-father", dict(name="Bram Quillfeather", born="about 1950"))
        self.assertEqual(self.person("P2")["born"], "2 May 1950, Ripon")


class Leaves(Imported):
    def addresses(self, died):
        self.board.set_person("P1", {"died": died})
        code, out, err = run("--case", str(self.case.folder), "lookup", "P1")
        self.assertEqual(code, 0, err)
        return " ".join(re.findall(r"https://\S+", out))

    def test_a_date_of_death_in_words_is_not_put_in_an_address(self):
        self.bring(record("I1", "Ada /Quillfeather/", "1 BIRT", "2 DATE 1860", "1 DEAT Y"))
        for died, word in (
            ("don't know, before the war", "war"),
            ("during the war", "war"),
            ("1944, when she was young", "young"),
            ("not sure", "sure"),
        ):
            self.assertNotIn(word, self.addresses(died), died)

    def test_a_place_of_death_still_is(self):
        self.bring(record("I1", "Ada /Quillfeather/", "1 BIRT", "2 DATE 1860", "1 DEAT Y"))
        for died in ("Warminster", "1944, during the war, Warminster"):
            found = self.addresses(died)
            self.assertIn("Warminster", found, died)
            self.assertNotIn("during", found, died)

    def test_an_exported_surname_has_no_brackets(self):
        for name, written in (
            ("Marian (Thornbarrow)", "Marian /Thornbarrow/"),
            ("Marian [Thornbarrow]", "Marian /Thornbarrow/"),
            ("Marian Quill (née Thornbarrow)", "Marian /Quill/ (née Thornbarrow)"),
        ):
            self.case.write_tree(
                {**self.case.tree(), "people": [{"id": "P1", "name": name, "aliases": [], "life": "deceased"}]}
            )
            self.assertIn(f"1 NAME {written}\n", gedcom.dump(self.case.tree()), name)


class Page(unittest.TestCase):
    def test_no_sentence_adds_a_full_stop_to_a_name_that_has_one(self):
        for name in (name for name in site.PAGES if name.endswith(".js")):
            script = (site.ASSETS / name).read_text(encoding="utf-8")
            self.assertEqual(re.findall(r"(?:nameOf\([^)]*\)|\$\{child)\}\.", script), [], name)


@unittest.skipUnless(shutil.which("sh"), "needs a POSIX shell")
class Release(unittest.TestCase):
    """The places that are filled at release are not left empty."""

    NEEDED = (
        "README.md",
        "CHANGELOG.md",
        "SECURITY.md",
        "docs/agents.md",
        ".github/ISSUE_TEMPLATE/bug.yml",
        ".github/ISSUE_TEMPLATE/config.yml",
    )

    @staticmethod
    def pages():
        """Every page of ours that somebody may read, so that a new one cannot be forgotten."""
        found = [*ROOT.glob("*.md")]
        found += [p for name in ("docs", "evals", ".github", "kinsmith/start") for p in (ROOT / name).rglob("*")]
        return sorted(p.relative_to(ROOT).as_posix() for p in found if p.suffix in (".md", ".yml"))

    FORM = "Report it with https://github.com/ESoch/kinsmith/security/advisories/new\n"
    # Stands in for gh, so that no test asks GitHub. SEEN is what it shows of the repository, ON of the report form.
    GH = """#!/bin/sh
case $1 in
    repo) test -n "$SEEN" && echo "$SEEN" ;;
    api) test "$2" = repos/ESoch/kinsmith/private-vulnerability-reporting && test -n "$ON" && echo "$ON" ;;
esac
"""

    def check(self, seen="", on="", **text):
        """Run it where every page is filled, apart from those given: what they say, or None for not there."""
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            text.setdefault("SECURITY.md", self.FORM)
            (folder / "bin").mkdir()
            (folder / "bin" / "gh").write_text(self.GH, encoding="utf-8")
            (folder / "bin" / "gh").chmod(0o755)
            env = dict(os.environ, PATH=f"{folder / 'bin'}{os.pathsep}{os.environ['PATH']}", SEEN=seen, ON=on)
            for name in {*self.pages(), *self.NEEDED, "scripts/release.sh"}:
                (folder / name).parent.mkdir(parents=True, exist_ok=True)
                if text.get(name, "") is not None:
                    (folder / name).write_text(text.get(name, "Filled.\n"), encoding="utf-8")
            shutil.copy(ROOT / "scripts" / "release.sh", folder / "scripts")
            script = ["sh", str(folder / "scripts" / "release.sh")]
            return subprocess.run(script, capture_output=True, text=True, env=env)

    def test_it_passes_when_every_place_is_filled(self):
        done = self.check()
        self.assertEqual((done.returncode, done.stderr), (0, ""), done.stdout)

    def test_a_comment_left_in_any_page_fails_it_and_is_named(self):
        self.assertIn("docs/design.md", self.pages())
        for name in {*self.pages(), *self.NEEDED}:
            with self.subTest(name=name):
                done = self.check(**{name: "One line.\n<!-- fill -->\n"})
                self.assertEqual(done.returncode, 1)
                self.assertIn(f"{name}:2:", done.stdout)

    def test_so_do_words_that_are_only_true_before_a_release(self):
        for name, line in (
            ("README.md", "> Not released yet, and no licence has been chosen."),
            ("README.md", "> No licence has been chosen."),
            ("CHANGELOG.md", "## 0.1.0, not released yet"),
            ("CHANGELOG.md", "The first version for testers."),
        ):
            with self.subTest(line=line):
                done = self.check(**{name: line + "\n"})
                self.assertEqual(done.returncode, 1)
                self.assertIn(f"{name}:1:", done.stdout)

    def test_a_page_that_is_not_there_fails_it_too(self):
        for name in self.NEEDED:
            with self.subTest(name=name):
                done = self.check(**{name: None})
                self.assertEqual(done.returncode, 1)
                self.assertIn(f"{name} is missing", done.stdout)

    def test_a_public_repository_has_its_private_report_form_on(self):
        done = self.check("PUBLIC", "true")
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertIn("report form is on", done.stdout)

    def test_it_fails_when_the_form_is_off_or_github_does_not_say(self):
        for on in ("false", ""):
            with self.subTest(on=on):
                done = self.check("PUBLIC", on)
                self.assertEqual(done.returncode, 1, done.stdout)
                self.assertIn("FAILED", done.stdout)

    def test_while_the_repository_cannot_be_asked_it_says_what_to_check_by_hand(self):
        for seen in ("PRIVATE", ""):  # "" is no such repository, gh not signed in, or no gh
            with self.subTest(seen=seen):
                done = self.check(seen, "false")
                self.assertEqual(done.returncode, 0, done.stdout)
                self.assertIn("Check by hand", done.stdout)
                self.assertIn("Private vulnerability reporting", done.stdout)

    def test_the_gate_does_not_run_it_and_contributing_names_it(self):
        self.assertNotIn("release.sh", (ROOT / "scripts" / "gate.sh").read_text(encoding="utf-8"))
        self.assertIn("scripts/release.sh", (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8"))
