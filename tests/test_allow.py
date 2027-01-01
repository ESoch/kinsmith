"""The owner, and nobody else, says a site may be read in their own browser. Off until then."""

import itertools
import json
import re
import shlex
import socket
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from kinsmith import archives
from kinsmith.case import COMMAND, Refused
from kinsmith.cli import parser
from tests.family import told
from tests.test_cli import run
from tests.test_steps import Setup

ROOT = Path(__file__).resolve().parents[1]
GUIDE = ROOT / "kinsmith" / "start" / "skills" / "family-research" / "references" / "signed-in-sites.md"
NOTICE = re.compile(r"terms and conditions is (your|the owner's) own responsibility")
LINE = (
    "The owner lets you read pages in their own browser on: {}. "
    "Read .agents/skills/family-research/references/signed-in-sites.md first."
)
TOLD = "This is not legal advice, and terms change. Reading the terms and keeping to them is your responsibility."


class Allowing(Setup):
    def run_(self, *args):
        return run("--case", str(self.case.folder), *args)

    def allow(self, *args):
        code, out, err = self.run_("allow", *args)
        self.assertEqual((code, err), (0, ""), args)
        return out

    def refused(self, *args):
        code, out, err = self.run_(*args)
        self.assertEqual((code, out), (1, ""), args)
        return err

    def allowed(self):
        return self.case.tree().get("allowed")

    def brief(self):
        return told(self, self.next()["steps"][0])

    def test_nothing_is_allowed_until_the_owner_says(self):
        self.ready()
        self.assertIsNone(self.allowed())
        self.assertNotIn("own browser on:", self.brief())

    def test_without_yes_it_says_what_is_known_and_changes_nothing(self):
        self.ready()
        before = (self.case.folder / "tree.json").read_bytes()
        out = self.allow("ancestry.com")
        row = next(r for r in archives.sites() if r["host"] == "ancestry.com")
        for said in (row["tip"], row["checked"], f"Its terms: {row['source']}", TOLD):
            self.assertIn(said, out)
        self.assertIn("The site may close your account if it objects.", out)
        offer = "To let your agent read pages there in your own browser, one at a time: "
        self.assertIn(f"{offer}{COMMAND} allow ancestry.com --yes", out)
        self.assertEqual((self.case.folder / "tree.json").read_bytes(), before)

    def test_terms_that_were_not_read_are_said_not_to_be(self):
        out = self.allow("findmypast.co.uk")
        self.assertIn("We hold no address for its terms", out)
        self.assertNotIn("Its terms:", out)

    def test_yes_keeps_the_site_and_the_day_and_no_takes_it_out(self):
        self.ready()
        today = date.today().isoformat()
        self.assertRegex(self.allow("ancestry.com", "--yes"), NOTICE)
        self.assertEqual(self.allowed(), [{"site": "ancestry.com", "date": today}])
        self.allow("https://www.Ancestry.com/", "--yes")
        self.allow("familysearch.org", "--yes")
        self.assertEqual([r["site"] for r in self.allowed()], ["ancestry.com", "familysearch.org"])
        self.assertEqual(self.run_("check")[0], 0)
        self.allow("ancestry.com", "--no")
        self.assertEqual([r["site"] for r in self.allowed()], ["familysearch.org"])
        self.allow("familysearch.org", "--no")
        self.assertIsNone(self.allowed())
        self.assertIn("was not allowed", self.allow("familysearch.org", "--no"))

    def test_yes_and_no_together_are_refused(self):
        code, _, err = self.run_("allow", "ancestry.com", "--yes", "--no")
        self.assertEqual(code, 2)
        self.assertIn("not allowed with", err)

    def test_the_lookup_prints_the_notice(self):
        self.ready()
        code, out, err = self.run_("lookup", "P1")
        self.assertEqual((code, err), (0, ""))
        self.assertIn(archives.NOTICE, out)

    def test_a_site_that_bars_agents_is_never_allowed(self):
        for extra in ((), ("--yes",)):
            self.assertIn(
                "Its terms do not allow AI agents. Open it yourself.", self.refused("allow", "myheritage.com", *extra)
            )
        self.assertIsNone(self.allowed())

    def test_a_site_that_is_not_on_the_list_is_refused(self):
        for site in ("records.example", "notancestry.com", "ancestry.com.example"):
            self.assertIn("is not on the list of sites", self.refused("allow", site, "--yes"))
        self.assertIsNone(self.allowed())

    def test_the_research_brief_names_what_is_allowed_and_only_that(self):
        self.ready()
        self.allow("ancestry.com", "--yes")
        self.assertIn(LINE.format("ancestry.com"), self.brief())
        self.allow("familysearch.org", "--yes")
        self.assertIn(LINE.format("ancestry.com, familysearch.org"), self.brief())
        t = self.case.tree()
        t["allowed"].append({"site": "myheritage.com", "date": "2026-01-02"})  # written by hand
        self.case.write_tree(t)
        self.assertIn(LINE.format("ancestry.com, familysearch.org"), self.brief())
        self.assertEqual(self.run_("only", "The box of letters")[0], 0)
        self.assertNotIn("own browser on:", self.brief())
        self.run_("only", "--clear")
        for site in ("ancestry.com", "familysearch.org", "myheritage.com"):
            self.allow(site, "--no")
        self.assertNotIn("own browser on:", self.brief())

    def test_saving_a_page_is_refused_all_the_same(self):
        self.allow("ancestry.com", "--yes")
        with mock.patch.object(socket, "getaddrinfo", side_effect=AssertionError("sent")):
            said = self.refused("save", "https://www.ancestry.com/search/", "--citation", "An index")
        self.assertIn("needs a sign-in or does not allow automated visits", said)

    def test_every_address_of_a_site_is_the_one_site(self):
        self.ready()
        out = self.allow("ancestry.co.uk")
        self.assertIn("ancestry.co.uk, ancestry.ca, ancestry.com.au, ancestry.de", out)
        self.assertIn("allow ancestry.com --yes", out)
        self.allow("https://www.ancestry.de/", "--yes")
        for address in ("findmypast.ie", "findmypast.com.au", "findmypast.com"):
            self.allow(address, "--yes")
        self.assertEqual([r["site"] for r in self.allowed()], ["ancestry.com", "findmypast.co.uk"])
        self.allow("ancestry.ca", "--no")
        self.assertEqual([r["site"] for r in self.allowed()], ["findmypast.co.uk"])

    def test_every_address_of_a_site_is_refused_by_save(self):
        with mock.patch.object(socket, "getaddrinfo", side_effect=AssertionError("sent")):
            for host in ("www.ancestry.co.uk", "ancestry.mx", "www.findmypast.ie", "findmypast.com.au"):
                said = self.refused("save", f"https://{host}/x", "--citation", "An index")
                self.assertIn("needs a sign-in or does not allow automated visits", said, host)

    def test_a_list_written_wrongly_is_something_to_fix(self):
        row = {"site": "ancestry.com", "date": "2026-01-02"}
        for wrong in ("ancestry.com", [7], [{"site": "", "date": "2026-01-02"}], [{"site": "a.com"}], [row, row]):
            t = self.case.tree()
            t["allowed"] = wrong
            (self.case.folder / "tree.json").write_text(json.dumps(t))
            with self.assertRaisesRegex(Refused, "allowed", msg=wrong):
                self.case.valid_tree()
        t["allowed"] = [dict(row, date="soon")]
        (self.case.folder / "tree.json").write_text(json.dumps(t))
        with self.assertRaisesRegex(Refused, "allowed"):
            self.case.valid_tree()


def matches(rule, command):
    """Claude Code's reading of a Bash rule: * is any text, and one trailing ' *' also matches the bare command."""
    pattern = rule[len("Bash(") : -1]
    bare = pattern.endswith(" *") and pattern.count("*") == 1 and command == pattern[:-2]
    return bare or re.fullmatch(".*".join(map(re.escape, pattern.split("*"))), command) is not None


class Asking(Setup):
    """Claude Code asks before an agent does what only the owner decides. It reads ask rules before allow rules."""

    def rules(self):
        return json.loads((self.case.folder / ".claude" / "settings.json").read_text())["permissions"]

    def asked(self, command):
        return any(matches(rule, command) for rule in self.rules()["ask"])

    def test_the_agent_may_run_the_program_and_must_ask_for_the_owners_choices(self):
        self.assertEqual(self.rules()["allow"], [f"Bash({COMMAND} *)"])
        for rule in ("allow *", "page --share *", "export *"):
            self.assertIn(f"Bash({COMMAND} {rule})", self.rules()["ask"])
        for command in (
            "allow ancestry.com --yes",
            "--case . allow ancestry.com --yes",
            "--case=/x y allow ancestry.com",
            "page --share out",
            "page --share=out",
            "page --with S1 --share out",
            "--case . page --share out",
            "export tree.ged",
            "--case . export tree.ged --living",
            "-- allow ancestry.com --yes",
            "-- page --share out",
            "-- export tree.ged",
        ):
            self.assertTrue(self.asked(f"{COMMAND} {command}"), command)

    def test_an_agent_cannot_write_another_program_under_the_allowed_name(self):
        # "./kinsmith" is allowed by name, in whatever folder the agent is. Edit rules cover every tool that writes.
        self.assertEqual(self.rules()["deny"], ["Edit(/**/kinsmith)"])

    def test_ordinary_work_does_not_stop_to_ask(self):
        for command in (
            "next",
            "page",
            "lookup P2 --for birth",
            "check",
            'need add --question P1-father --kind open --what "Look" --why "They allow copies to be ordered"',
            'add claim parent P1 P2 --role father --summary "The rules allow no other reading of export lists"',
        ):
            self.assertFalse(self.asked(f"{COMMAND} {command}"), command)

    def test_a_shortened_option_is_not_taken(self):
        for args in (
            ("--cas", str(self.case.folder), "check"),
            ("--case", str(self.case.folder), "page", "--sha", "x"),
        ):
            self.assertEqual(run(*args)[0], 2, args)
        self.assertFalse((self.case.folder / "x").exists())


def prefix_matches(pattern, words):
    """Codex's reading of a prefix rule: whole words, in order, from the start. A list is a choice of words."""
    return len(words) >= len(pattern) and all(
        word in (part if isinstance(part, list) else [part]) for part, word in zip(pattern, words)
    )


def every_order(options):
    """Any of these options, none or all, in every order."""
    for size in range(len(options) + 1):
        for chosen in itertools.permutations(options, size):
            yield [word for option in chosen for word in option]


def options_of(command):
    commands = next(action for action in parser()._actions if action.dest == "command")
    return [action for action in commands.choices[command]._actions if action.dest != "help"]


class AskingCodex(Setup):
    """Codex asks before the same commands. It reads the folder's own rules."""

    def rules(self):
        path = self.case.folder / ".codex" / "rules" / "kinsmith.rules"
        self.assertTrue(path.is_file(), "a new folder has no rules for Codex")
        found = re.findall(r'^prefix_rule\(pattern=(.+), decision="(\w+)"', path.read_text(encoding="utf-8"), re.M)
        return [(json.loads(pattern), decision) for pattern, decision in found]

    def asked(self, words):
        return any(decision == "prompt" and prefix_matches(pattern, words) for pattern, decision in self.rules())

    def assert_asked(self, args):
        parser().parse_args(args)  # an order the command line does accept
        for before in ([], ["--case", "."]):
            self.assertTrue(self.asked([COMMAND, *before, *args]), [*before, *args])

    def test_codex_asks_before_a_copy_for_relatives_in_every_order_of_options(self):
        options = [["--share", "out"], ["--with", "S1", "S2"], ["--pictures", "S3"]]
        named = {word for option in options for word in option if word.startswith("--")}
        self.assertEqual({o for action in options_of("page") for o in action.option_strings}, named)
        for args in every_order(options):
            if "--share" in args:
                self.assert_asked(["page", *args])

    def test_codex_asks_before_an_export_or_a_site_is_allowed(self):
        for args in every_order([["--living"], ["--version", "7.0"], ["--with", "S1"]]):
            self.assert_asked(["export", "tree.ged", *args])
        for args in (["ancestry.com"], ["ancestry.com", "--yes"], ["--yes", "ancestry.com"], ["--no", "ancestry.com"]):
            self.assert_asked(["allow", *args])

    def test_codex_asks_when_two_dashes_come_before_the_command(self):  # newer Pythons take them
        for words in (["allow", "ancestry.com"], ["export", "tree.ged"], ["page", "--share", "out"]):
            self.assertTrue(self.asked([COMMAND, "--", *words]), words)

    def test_codex_does_not_stop_to_ask_about_ordinary_work(self):
        for command in (
            "next",
            "page",
            "brief P1",
            "check",
            "update",
            "lookup P2 --for birth",
            "save https://example.org/a --citation 'A page'",
            "search export",
            "add claim parent P1 P2 --role father --with P1-father --summary 'page --share'",
        ):
            self.assertFalse(self.asked([COMMAND, *shlex.split(command)]), command)

    def test_an_owners_choice_is_refused_when_a_value_is_joined_to_its_option(self):
        """No rule that matches whole words can see into one, so Codex would not ask."""
        folder = str(self.case.folder)
        out = self.case.folder.parent / "joined"
        for args in (
            ("--case", folder, "page", f"--share={out}"),
            ("--case", folder, "page", "--with=S1", "--share", str(out)),
            ("--case", folder, "page", "--pictures=S1", "--share", str(out)),
            (f"--case={folder}", "page", "--share", str(out)),
            (f"--case={folder}", "export", str(out)),
            (f"--case={folder}", "allow", "ancestry.com", "--yes"),
        ):
            code, _, err = run(*args)
            self.assertEqual(code, 1, args)
            self.assertIn("two words", err)
        self.assertFalse(out.exists())
        self.assertNotIn("allowed", self.case.tree())
        self.assertEqual(run(f"--case={folder}", "check")[0], 0)


class Said(unittest.TestCase):
    """The notice, the owner's say and what stays out are written where people will read them."""

    def test_the_notice_is_in_all_four_places(self):
        self.assertRegex(GUIDE.read_text(encoding="utf-8"), NOTICE)
        self.assertRegex((ROOT / "README.md").read_text(encoding="utf-8"), NOTICE)
        self.assertRegex(archives.NOTICE, NOTICE)  # lookup and allow print this one

    def test_the_notice_is_at_the_top_of_the_guide(self):
        self.assertRegex("\n".join(GUIDE.read_text(encoding="utf-8").splitlines()[:6]), NOTICE)

    def test_the_guide_says_what_is_allowed_and_what_never_is(self):
        text = " ".join(GUIDE.read_text(encoding="utf-8").split())
        self.assertIn("## When the owner has allowed it", text)
        allowed = text.split("## When the owner has allowed it")[1].split(" ## ")[0]
        for said in (
            "a browser tool the owner already has",
            "a tab you opened",
            "never ask for a password",
            "One page at a time",
            "No scripts",
            "whole films",
            "Stop at the first challenge, warning or refusal",
            "living",
            "how the page was opened",
        ):
            self.assertIn(said, allowed)

    def test_both_pages_say_when_codex_does_not_ask(self):
        """It reads the folder's rules when it starts, and applies them only to a command written plainly."""
        for name, start in (("agents.md", "- The folder's rules"), ("design.md", "A new case asks")):
            lines = (ROOT / "docs" / name).read_text(encoding="utf-8").splitlines()
            line = next(line for line in lines if line.startswith(start))
            for words in ("next time", "redirection", "variable"):
                self.assertIn(words, line, name)

    def test_the_case_instructions_say_whose_decision_it_is(self):
        text = (ROOT / "kinsmith" / "start" / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("`./kinsmith allow` is the owner's decision", text)
        self.assertIn("never run it with `--yes` yourself unless they said so in this session", text)


if __name__ == "__main__":
    unittest.main()
