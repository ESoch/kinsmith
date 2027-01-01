"""Kinsmith installed as a plugin, from its repository, in Claude Code or Codex."""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kinsmith import __version__
from kinsmith.cli import parser
from tests.test_cli import run

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "family-tree" / "SKILL.md"
QUESTION = "What is your full name? If it has changed, the one you were born with too."
REPOSITORY = "https://github.com/ESoch/kinsmith"
CLAUDE_INSTALL = "claude plugin install kinsmith --marketplace ESoch/kinsmith"
CODEX_INSTALL = ("codex plugin marketplace add ESoch/kinsmith", "codex plugin add kinsmith@kinsmith")


def manifest(name):
    return json.loads((ROOT / ".claude-plugin" / name).read_text(encoding="utf-8"))


class Layout(unittest.TestCase):
    def test_the_program_is_not_in_a_bin_folder_which_claudes_chat_refuses(self):
        self.assertFalse((ROOT / "bin").exists())
        self.assertTrue((ROOT / "scripts" / "kinsmith").is_file())


class Manifests(unittest.TestCase):
    """Claude Code's two files, which Codex reads too."""

    def test_the_plugin_says_the_programs_version_and_whose_it_is(self):
        plugin = manifest("plugin.json")
        self.assertEqual((plugin["name"], plugin["version"]), ("kinsmith", __version__))
        self.assertEqual(plugin["author"]["name"], "ESoch")
        self.assertEqual((plugin["license"], plugin["repository"]), ("AGPL-3.0-only", REPOSITORY))

    def test_the_repository_is_its_own_marketplace(self):
        market = manifest("marketplace.json")
        self.assertEqual((market["name"], market["owner"]["name"]), ("kinsmith", "ESoch"))
        self.assertEqual([(p["name"], p["source"]) for p in market["plugins"]], [("kinsmith", "./")])

    def test_no_hooks_and_no_mail_address(self):
        said = json.dumps([manifest("plugin.json"), manifest("marketplace.json")])
        self.assertNotRegex(said, r"@|\"hooks\"|\"email\"")
        self.assertFalse((ROOT / "hooks").exists())


class Skill(unittest.TestCase):
    """The one place that says how to start."""

    def text(self):
        self.assertTrue(SKILL.is_file(), "the plugin has no skill")
        return SKILL.read_text(encoding="utf-8")

    def test_its_description_brings_it_up_for_family_history_and_is_short(self):
        head = self.text().split("---")[1]
        self.assertIn("name: family-tree\n", head)
        said = re.search(r"^description: (.+)$", head, re.M)[1]
        for words in ("start my family tree", "who were my ancestors", "go on with my tree", "only"):
            self.assertIn(words, said)
        self.assertLess(len(said), 200)

    def test_it_says_what_to_do_in_each_kind_of_folder(self):
        text = " ".join(self.text().split())
        for words in (QUESTION, "`tree.json`", "`AGENTS.md`", 'new . --person "FULL NAME"', "new ~/my-family"):
            self.assertIn(words, text)

    def test_the_program_it_names_is_where_it_says_and_takes_its_commands(self):
        self.assertIn("`scripts/kinsmith`, two folders up from this file", self.text())
        self.assertIn("${CLAUDE_PLUGIN_ROOT}/scripts/kinsmith", self.text())
        self.assertTrue((SKILL.parents[2] / "scripts" / "kinsmith").is_file())
        parser().parse_args(["new", ".", "--person", "Ada Quill"])

    def test_the_repository_points_to_it_instead_of_saying_it_again(self):
        text = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("`skills/family-tree/SKILL.md`", text)
        self.assertNotIn("full name", text)
        self.assertNotIn("my-family", text)


class Folders(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name).resolve()


class EmptyFolder(Folders):
    def new(self, *files):
        folder = self.temp / f"empty-{len(list(self.temp.iterdir()))}"
        folder.mkdir()
        for name in files:
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            (folder / name).write_text("x", encoding="utf-8")
        return folder, run("new", folder, "--person", "Ada Quill")

    def test_a_family_is_made_in_a_folder_that_only_looks_empty(self):
        folder, (code, _, err) = self.new(".DS_Store")
        self.assertEqual(code, 0, err)
        self.assertTrue((folder / "tree.json").is_file())

    def test_what_claude_code_writes_when_told_not_to_ask_again_does_not_stop_it(self):
        allowed = ".claude/settings.local.json"  # written before the command it allows is run
        folder, (code, _, err) = self.new(allowed)
        self.assertEqual(code, 0, err)
        self.assertTrue((folder / allowed).is_file())
        self.assertEqual(self.new(".claude/skills/mine.md")[1][0], 1)

    def test_anything_else_in_the_folder_still_stops_it(self):
        folder, (code, _, err) = self.new(".DS_Store", ".hidden")
        self.assertEqual(code, 1)
        self.assertIn("is not empty", err)
        self.assertFalse((folder / "tree.json").exists())

    @unittest.skipUnless(os.name == "posix", "needs links and file modes")
    def test_a_link_or_a_folder_by_a_name_that_does_not_count_stops_it(self):
        for name in (".DS_Store", ".claude/settings.local.json"):
            for kind in ("link", "folder"):
                folder = self.temp / f"{kind}-{name.replace('/', '-')}"
                (folder / name).parent.mkdir(parents=True)
                theirs = self.temp / f"theirs-{folder.name}"
                theirs.write_text("x", encoding="utf-8")
                theirs.chmod(0o644)
                (folder / name).symlink_to(theirs) if kind == "link" else (folder / name).mkdir()
                with self.subTest(name=name, kind=kind):
                    code, _, err = run("new", folder, "--person", "Ada Quill")
                    self.assertEqual((code, theirs.stat().st_mode & 0o777), (1, 0o644))
                    self.assertIn("is not empty", err)

    def new_where_it_may_not_make(self, refused):
        """As in Codex's sandbox, which refuses .agents and .codex and then asks to run the command again."""
        folder, mkdir = self.temp / refused[1:], Path.mkdir
        folder.mkdir()

        def refuse(path, *args, **kwargs):
            if path.name == refused:
                raise PermissionError(1, "Operation not permitted", str(path))
            return mkdir(path, *args, **kwargs)

        with mock.patch.object(Path, "mkdir", refuse):
            return folder, run("new", folder, "--person", "Ada Quill")

    def test_a_folder_it_may_not_make_leaves_nothing_behind(self):
        for refused in (".codex", ".agents"):
            with self.subTest(refused):
                folder, (code, _, _) = self.new_where_it_may_not_make(refused)
                self.assertEqual((code, [p.name for p in folder.iterdir()]), (1, []))
                self.assertEqual(run("new", folder, "--person", "Ada Quill")[0], 0)


@unittest.skipUnless(os.name == "posix", "needs a shell")
class Installed(Folders):
    """Both apps copy the whole repository to a folder named after its version, and later delete it."""

    def setUp(self):
        super().setUp()
        self.versions = self.temp / "Gran's home" / "plugins" / "cache" / "kinsmith" / "kinsmith"
        self.family = self.temp / "Gran's family"

    def release(self, version):
        home = self.versions / version
        for name in ("kinsmith", "scripts"):
            shutil.copytree(ROOT / name, home / name, ignore=shutil.ignore_patterns("__pycache__"))
        (home / "kinsmith" / "__init__.py").write_text(f'__version__ = "{version}"\n', encoding="utf-8")
        return home

    def start(self, home):
        program = [sys.executable, str(home / "scripts" / "kinsmith")]
        subprocess.run([*program, "new", str(self.family), "--person", "Ada Quill"], check=True, capture_output=True)

    def kinsmith(self, *args):
        return subprocess.run(["./kinsmith", *args], cwd=self.family, capture_output=True, text=True)

    def said(self, *args):
        ran = self.kinsmith(*args)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        return ran.stdout

    def test_a_family_works_after_the_next_version_replaces_the_one_that_made_it(self):
        old = self.release("0.1.0")
        self.start(old)
        new = self.release("0.2.0")
        rules = new / "kinsmith" / "start" / "AGENTS.md"
        rules.write_text(rules.read_text(encoding="utf-8") + "\nOne new rule.\n", encoding="utf-8")
        shutil.rmtree(old)
        self.assertIn("./kinsmith update", json.loads(self.said("next"))["update"])
        self.said("update")
        self.assertIn("One new rule.", (self.family / "AGENTS.md").read_text(encoding="utf-8"))
        self.assertNotIn("update", json.loads(self.said("next")))

    def test_the_newest_version_is_the_highest_number_not_the_highest_text(self):
        self.start(self.release("0.9.0"))
        self.release("0.10.0")
        (self.versions / "0.11.0").mkdir()  # what is left of one that was removed
        self.assertEqual(self.said("--version").strip(), "0.10.0")

    def test_with_no_version_left_one_line_says_how_to_install_it_again(self):
        self.start(self.release("0.1.0"))
        shutil.rmtree(self.versions)
        ran = self.kinsmith("next")
        self.assertEqual(ran.returncode, 1)
        self.assertEqual(len(ran.stderr.strip().splitlines()), 1, ran.stderr)
        for command in (CLAUDE_INSTALL, " && ".join(CODEX_INSTALL)):  # each works with the marketplace gone
            self.assertIn(command, ran.stderr)
        self.release("0.3.0")
        self.said("check")

    def test_the_page_for_agents_installs_the_same_way(self):
        page = (ROOT / "docs" / "agents.md").read_text(encoding="utf-8")
        row = next(line for line in page.splitlines() if line.startswith("| Install |"))
        for command in (CLAUDE_INSTALL, *CODEX_INSTALL):
            self.assertIn(f"`{command}`", row)
        self.assertNotIn("claude plugin marketplace add", row)

    def test_an_update_from_a_plugin_says_to_update_the_plugin(self):
        self.start(self.release("0.1.0"))
        said = self.said("update")
        self.assertIn("Got a newer version? Update the plugin, then run: ./kinsmith update", said)


if __name__ == "__main__":
    unittest.main()
