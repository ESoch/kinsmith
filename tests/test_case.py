import json
import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kinsmith import case as case_module
from kinsmith.case import START, Case, Refused, chain_problems, digest, new_entries
from tests.family import tree


def attempt(**changes):
    row = {
        "record": "baptism",
        "query": "Quillfeather 1889",
        "scope": "Baptisms 1888-1890",
        "locator": "pp. 3-6",
        "read": "original",
        "result": "found",
        "finding": "Ada, daughter of Bram",
        "check": "",
        "spellings": [],
        "alternative": "A second Bram",
        "limit": "p. 5 is torn",
        "next": "Reopen if a better scan appears",
        "people": ["P1"],
        "claims": ["C1"],
        "sources": ["S1"],
    }
    return dict(row, **changes)


def blank(**changes):
    """A row as the board writes it, before anyone has touched it."""
    empty = {k: [] if isinstance(v, list) else "" for k, v in attempt().items()}
    return dict(empty, record="civil-birth", scope="Births 1888-1890", people=["P1"], claims=["C1"], **changes)


def log(*rows):
    return new_entries([], list(rows), tree(), "P1-father", "f" * 64, "2026-01-02")


class Create(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name) / "mine"

    def test_starts_from_nothing(self):
        case = Case.create(self.folder, "Mine", "Ada Quillfeather")
        self.assertEqual(case.tree()["people"][0]["name"], "Ada Quillfeather")
        self.assertEqual(case.log(), [])

    def test_everything_is_private_to_the_owner(self):
        Case.create(self.folder, "Mine", "Ada Quillfeather")
        for path in [self.folder, *self.folder.rglob("*")]:
            self.assertEqual(stat.S_IMODE(path.stat().st_mode) & 0o077, 0, path)

    def test_git_ignores_the_whole_case(self):
        Case.create(self.folder, "Mine", "Ada Quillfeather")
        self.assertEqual((self.folder / ".gitignore").read_text(), "*\n")

    def test_agents_find_their_instructions(self):
        Case.create(self.folder, "Mine", "Ada Quillfeather")
        instructions = (self.folder / "AGENTS.md").read_text()
        self.assertIn("`./kinsmith next`", instructions)
        shipped = [p.relative_to(START / "skills") for p in (START / "skills").rglob("*") if p.is_file()]
        self.assertTrue(shipped)
        for home in (".claude", ".agents"):
            for name in shipped:
                self.assertTrue((self.folder / home / "skills" / name).is_file(), name)

    def test_a_case_has_its_own_command_which_works_from_anywhere(self):
        case = Case.create(self.folder / "O'Quill family", "Mine", "Ada Quillfeather").folder
        for start, command in ((case, "./kinsmith"), (case / "work", "../kinsmith"), ("/", str(case / "kinsmith"))):
            run = subprocess.run(
                [command, "search", "Ada"], cwd=start, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
            )
            self.assertEqual((run.returncode, b"Ada Quillfeather" in run.stdout), (0, True), run.stdout)

    def test_claude_code_need_not_ask_about_the_kits_own_command_and_nothing_else_is_allowed(self):
        case = Case.create(self.folder, "Mine", "Ada Quillfeather").folder
        settings = json.loads((case / ".claude" / "settings.json").read_text(encoding="utf-8"))
        self.assertEqual(list(settings), ["permissions"])
        self.assertEqual(sorted(settings["permissions"]), ["allow", "ask"])  # ask only narrows what allow gives
        self.assertEqual(settings["permissions"]["allow"], ["Bash(./kinsmith *)"])
        self.assertTrue(all(rule.startswith("Bash(./kinsmith ") for rule in settings["permissions"]["ask"]))

    def test_a_skill_arrives_with_everything_in_its_folder_and_kept_private(self):
        start = Path(self.temp.name) / "start"
        (start / "skills" / "dig" / "references").mkdir(parents=True)
        for name in ("AGENTS.md", "CLAUDE.md", "skills/dig/SKILL.md", "skills/dig/references/field-methods.md"):
            (start / name).write_text("Read this")
        (start / "skills" / "dig" / "references" / "field-methods.md").chmod(0o644)
        with mock.patch.object(case_module, "START", start):
            Case.create(self.folder, "Mine", "Ada Quillfeather")
        for home in (".claude", ".agents"):
            copied = self.folder / home / "skills" / "dig" / "references" / "field-methods.md"
            self.assertEqual(stat.S_IMODE(copied.stat().st_mode), 0o600)

    def test_never_writes_into_a_folder_that_holds_something(self):
        self.folder.mkdir()
        (self.folder / "letter.txt").write_text("keep me")
        with self.assertRaisesRegex(Refused, "not empty"):
            Case.create(self.folder, "Mine", "Ada Quillfeather")
        self.assertEqual([p.name for p in self.folder.iterdir()], ["letter.txt"])

    def test_opening_a_folder_that_is_not_a_case(self):
        self.folder.mkdir()
        with self.assertRaisesRegex(Refused, "kinsmith new"):
            Case(self.folder)

    def test_broken_json_says_which_file(self):
        case = Case.create(self.folder, "Mine", "Ada Quillfeather")
        (self.folder / "tree.json").write_text("{")
        with self.assertRaisesRegex(Refused, "tree.json"):
            case.tree()

    def test_shared_permissions_are_refused(self):
        Case.create(self.folder, "Mine", "Ada Quillfeather")
        os.chmod(self.folder / "tree.json", 0o644)  # editors do this. Harmless inside a private folder
        Case(self.folder).tree()
        os.chmod(self.folder, 0o755)
        with self.assertRaisesRegex(Refused, "other users"):
            Case(self.folder)

    def test_a_work_folder_cannot_point_outside_the_case(self):
        case = Case.create(self.folder, "Mine", "Ada Quillfeather")
        for name in ("../elsewhere", "/etc", "a/b", ""):
            with self.assertRaises(Refused):
                case.work(name)
        (self.folder / "work" / "link").symlink_to(self.temp.name)
        with self.assertRaises(Refused):
            case.work("link")


class Searches(unittest.TestCase):
    def test_the_first_search_is_r1(self):
        rows = new_entries([], [attempt()], tree(), "P1-father", "f" * 64, "2026-01-02")
        self.assertEqual(rows[0]["id"], "R1")
        self.assertEqual(chain_problems(rows), [])

    def test_numbers_and_chain_continue(self):
        first = new_entries([], [attempt()], tree(), "P1-father", "f" * 64, "2026-01-02")
        more = new_entries(first, [attempt(locator="pp. 7-9")], tree(), "P1-father", "e" * 64, "2026-01-03")
        self.assertEqual(more[0]["id"], "R2")
        self.assertEqual(chain_problems(first + more), [])

    def test_a_blank_field_is_named(self):
        with self.assertRaisesRegex(Refused, "search 1: limit"):
            new_entries([], [attempt(limit=" ")], tree(), "t", "f" * 64, "2026-01-02")

    def test_unknown_ids_are_refused(self):
        with self.assertRaisesRegex(Refused, "S42"):
            new_entries([], [attempt(sources=["S42"])], tree(), "t", "f" * 64, "2026-01-02")

    def test_a_search_with_no_registered_source_is_still_worth_logging(self):
        nothing = attempt(sources=[], claims=[], result="partial")
        rows = new_entries([], [nothing], tree(), "t", "f" * 64, "2026-01-02")
        self.assertEqual(rows[0]["sources"], [])

    def test_the_same_search_is_not_logged_twice(self):
        first = new_entries([], [attempt()], tree(), "t", "f" * 64, "2026-01-02")
        with self.assertRaisesRegex(Refused, "already logged as R1"):
            new_entries(first, [attempt(query="QUILLFEATHER 1889 ")], tree(), "t", "e" * 64, "2026-01-03")

    def test_an_edited_entry_breaks_the_chain(self):
        rows = new_entries([], [attempt(), attempt(locator="pp. 7-9")], tree(), "t", "f" * 64, "2026-01-02")
        rows[0]["finding"] = "Something else"
        self.assertIn("R1: changed after it was logged", chain_problems(rows))

    def test_a_removed_entry_breaks_the_chain(self):
        rows = new_entries([], [attempt(), attempt(locator="pp. 7-9")], tree(), "t", "f" * 64, "2026-01-02")
        self.assertTrue(chain_problems(rows[1:]))


class Rules(unittest.TestCase):
    def refused(self, message, **changes):
        with self.assertRaisesRegex(Refused, message):
            log(attempt(**changes))

    def test_read_and_result_come_from_a_fixed_list(self):
        self.refused("search 1: read must be one of original, copy, index, catalogue", read="online")
        self.refused("search 1: result must be one of found, absent, partial, unreadable, blocked", result="none")

    def test_nothing_is_absent_without_a_known_entry_that_could_be_seen(self):
        self.refused("search 1: absent needs a check.*set result to partial", result="absent")
        self.assertEqual(len(log(attempt(result="absent", check="Entry 2, Tarrow, was plain to read"))), 1)

    def test_absent_from_an_index_needs_two_spellings(self):
        seen = {"result": "absent", "read": "index", "check": "Tarrow, 1889, was there"}
        for spellings in ([], ["Quillfeather"], ["Quillfeather", "QUILLFEATHER"]):
            self.refused("search 1: absent from an index needs at least two spellings", spellings=spellings, **seen)
        self.assertEqual(len(log(attempt(spellings=["Quillfeather", "Quilfether"], **seen))), 1)

    def test_blocked_needs_the_other_copies_that_were_tried(self):
        self.refused("search 1: blocked needs a check.*other copies", result="blocked")
        self.assertEqual(len(log(attempt(result="blocked", check="No film, no index, no transcript"))), 1)

    def test_unreadable_needs_a_check_too(self):
        self.refused("search 1: unreadable needs a check.*other copies", result="unreadable")
        self.assertEqual(len(log(attempt(result="unreadable", check="The film of it is just as dark"))), 1)

    def test_a_check_that_says_nothing_is_refused(self):
        for result in ("absent", "unreadable", "blocked"):
            for check in ("-", "n/a", "N.A.", "none", "None.", "x", "no", "?", "nil"):
                with self.subTest(result=result, check=check):
                    self.refused(f"search 1: {result} needs a check", result=result, check=check)
            for check in ("Tarrow, entry 2", "\u738b\u660e", "No film and no index"):
                self.assertEqual(len(log(attempt(result=result, check=check))), 1)

    def test_one_letter_is_not_a_second_spelling(self):
        seen = {"result": "absent", "read": "index", "check": "Tarrow, 1889, was there"}
        self.refused("needs at least two spellings", spellings=["Quillfeather", "x"], **seen)

    def test_found_needs_a_source(self):
        self.refused("search 1: found needs at least one source.*kinsmith add source", sources=[])

    def test_spellings_are_a_list_of_words(self):
        self.refused("search 1: spellings must be a list", spellings="Quilfether")

    def test_untouched_rows_are_left_out_and_the_rest_stay_numbered_in_order(self):
        rows = log(blank(), attempt(), blank(), attempt(locator="pp. 7-9"))
        self.assertEqual([(r["id"], r["locator"]) for r in rows], [("R1", "pp. 3-6"), ("R2", "pp. 7-9")])
        self.assertEqual(chain_problems(rows), [])

    def test_at_least_one_row_must_be_filled_in(self):
        with self.assertRaisesRegex(Refused, "Fill in at least one search"):
            log(blank(), blank())

    def test_a_half_filled_row_is_named_by_its_place(self):
        with self.assertRaisesRegex(Refused, "search 2: query is empty"):
            log(attempt(), blank(finding="Looked"))


class Fingerprints(unittest.TestCase):
    def test_a_saved_document_that_changes_is_reported(self):
        with tempfile.TemporaryDirectory() as temp:
            case = Case.create(Path(temp) / "mine", "Mine", "Ada Quillfeather")
            page = case.folder / "documents" / "entry.txt"
            page.write_text("Ada, daughter of Bram")
            t = tree()
            t["sources"][0].update(file="documents/entry.txt", sha256=digest(page.read_bytes()))
            self.assertEqual(case.document_problems(t), [])
            page.write_text("Ada, daughter of Tobias")
            self.assertIn("S1: documents/entry.txt has changed since it was saved", case.document_problems(t)[0])


if __name__ == "__main__":
    unittest.main()
