"""The instructions an agent gets must name only commands that exist, in a form that works."""

import contextlib
import io
import re
import shlex
import tempfile
import unittest
from pathlib import Path

from kinsmith import cli
from kinsmith.case import START, Case

FILES = sorted(START.rglob("*.md"))
STAND_INS = {"1": "need", "COMMAND": ""}


def commands():
    for path in FILES:
        text = path.read_text(encoding="utf-8")
        for block in re.findall(r"^ {4,}(\./kinsmith .+)$", text, re.M):
            yield path.name, block, True
        for inline in re.findall(r"`(\./kinsmith [^`]+)`", text):
            yield path.name, inline, False


def parses(words):
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as said:
        try:
            cli.parser().parse_args(words)
        except SystemExit:
            return said.getvalue().strip().splitlines()[-1]
    return ""


class Instructions(unittest.TestCase):
    def test_every_command_shown_in_full_works_as_written(self):
        shown = [(name, line) for name, line, full in commands() if full]
        self.assertGreater(len(shown), 12)
        for name, line in shown:
            with self.subTest(file=name, line=line):
                self.assertEqual(parses(shlex.split(line)[1:]), "")

    def test_every_command_mentioned_exists(self):
        unknown = ("There is no command", "invalid choice")  # a command, and a word after `add` or `need`
        for words, refusal in zip((["nwe"], ["need", "nwe"]), unknown):
            self.assertIn(refusal, parses(words))  # or the loop below proves nothing
        for name, line, _ in commands():
            with self.subTest(file=name, line=line):
                said = parses(shlex.split(line)[1:])
                self.assertFalse([refusal for refusal in unknown if refusal in said], said)

    def test_the_command_is_always_written_the_way_it_works_in_a_case(self):
        for path in FILES:
            bare = re.findall(r"(?:^ {4,}|[`\"])(kinsmith [a-z-]+)", path.read_text(encoding="utf-8"), re.M)
            self.assertEqual(bare, [], path.name)

    def test_every_file_a_skill_points_to_is_there(self):
        for path in FILES:
            for link in re.findall(r"\]\((?!https?:)([^)#]+)\)", path.read_text(encoding="utf-8")):
                self.assertTrue((path.parent / link).is_file(), f"{path.name}: {link}")

    def test_every_skill_file_an_agent_is_told_to_read_is_in_a_new_case(self):
        with tempfile.TemporaryDirectory() as temp:
            case = Case.create(Path(temp) / "mine", "Mine", "Ada Quillfeather").folder
            named = re.findall(r"`(\.agents/[^`]+)`", (case / "AGENTS.md").read_text(encoding="utf-8"))
            self.assertEqual(len(named), 4)
            for name in named:
                self.assertTrue((case / name).is_file(), name)
                self.assertTrue((case / name.replace(".agents", ".claude")).is_file(), name)

    def test_the_owner_hears_what_was_not_taken_as_a_death(self):
        """The commands say it to the agent. Only the agent can pass it on."""
        text = (START / "skills" / "grow-the-tree" / "SKILL.md").read_text(encoding="utf-8")
        said = next((part for part in text.split("\n\n") if "`not_taken`" in part), "")
        self.assertIn("Tell the owner", said)
        self.assertIn("Never fill in `--life deceased`", said)

    def test_the_owner_hears_confirmed_only_of_what_a_second_agent_passed(self):
        """A researcher rates a finding before anyone has checked it, and that word is not yet the tree's."""
        text = (START / "skills" / "grow-the-tree" / "SKILL.md").read_text(encoding="utf-8")
        said = next((line for line in text.splitlines() if line.startswith("- Say how sure")), "")
        self.assertIn("confirmed or probable only once a second agent has passed it", said)
        self.assertIn("not checked yet", said)

    def test_the_owner_is_told_about_the_allowance_and_the_pause(self):
        text = (START / "skills" / "grow-the-tree" / "SKILL.md").read_text(encoding="utf-8")
        said = next((part for part in text.split("\n\n") if "allowance" in part), "")
        self.assertIn("stops after about an hour", said)
        self.assertIn("| `pause` |", text)
        goal = next(line for line in text.splitlines() if "/goal " in line)
        self.assertIn("./kinsmith next --run-through", goal)

    def test_each_skill_says_what_it_is_for(self):
        for path in START.glob("skills/*/SKILL.md"):
            head = path.read_text(encoding="utf-8").split("---")[1]
            self.assertIn(f"name: {path.parent.name}\n", head)
            self.assertIn("Use ", head)

    def test_a_researcher_is_told_how_to_record_a_maiden_name(self):
        text = (START / "skills" / "family-research" / "SKILL.md").read_text(encoding="utf-8")
        line = next((x for x in text.splitlines() if "maiden name" in x), "")
        self.assertIn("`./kinsmith set P3 --name", line)
        self.assertIn("--alias", line)
        self.assertIn("old name is kept", line)
        self.assertIn("replaces the list", line)  # `set` does not add to the other names, it gives them anew

    def test_no_request_to_the_owner_begins_with_look_for(self):
        """The page and the list of needs both put "Look for" in front."""
        for path in FILES:
            self.assertNotIn('--what "Look', path.read_text(encoding="utf-8"), path.name)


if __name__ == "__main__":
    unittest.main()
