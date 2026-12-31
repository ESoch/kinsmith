import json
import platform
import tempfile
import unittest
from pathlib import Path

from kinsmith import __version__
from tests.test_cli import run

MARKS = ("zzmarker", "1777")


class Report(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name).resolve()
        self.case = self.temp / "zzmarker-case"
        self.ok("new", self.case, "--person", "Zzmarker Quillfeather", "--title", "The Zzmarker family")

    def ok(self, *args):
        code, out, err = run(*args)
        self.assertEqual(code, 0, err)
        return out

    def kp(self, *args):
        return self.ok("--case", self.case, *args)

    def fill(self):
        """A case with something private in every place a person can write."""
        (self.case / "documents" / "zzmarker.txt").write_text("Zzmarker 1777\n", encoding="utf-8")
        self.kp("set", "P1", "--born", "3 May 1777, Zzmarker Town", "--life", "deceased", "--alias", "Zzmarker Q")
        self.kp("add", "person", "Zzmarker Father", "--life", "deceased")
        self.kp("add", "claim", "parent", "P1", "P2", "--role", "father", "--summary", "Zzmarker was his child")
        where = ("--file", "documents/zzmarker.txt", "--url", "https://zzmarker.example/1777")
        self.kp("add", "source", "Zzmarker register, 1777", *where)
        reading = ("--where", "Zzmarker page", "--says", "Zzmarker, son of Zzmarker", "--access", "original")
        self.kp("add", "reading", "C1", "S1", *reading)
        self.kp("take", "P2-father", "--agent", "zzmarker-agent")
        need = ("--question", "P1-father", "--kind", "open", "--what", "Zzmarker book", "--why", "Zzmarker 1777")
        self.kp("need", "add", *need, "--url", "https://zzmarker.example/need")

    def edit(self, change):
        path = self.case / "tree.json"
        tree = json.loads(path.read_text(encoding="utf-8"))
        change(tree)
        path.write_text(json.dumps(tree), encoding="utf-8")

    def report(self):
        said = self.ok("--case", self.case, "report")
        for secret in (*MARKS, str(self.temp), str(Path.home()), "http", "/Users", "/private", "/var/", "/tmp"):
            self.assertNotIn(secret.casefold(), said.casefold())
        return said

    def test_a_problem_is_counted_once_however_it_is_put_right(self):
        self.fill()
        (self.case / "documents" / "zzmarker.txt").write_text("Zzmarker 1778\n", encoding="utf-8")
        self.assertIn("checks: 1 problem: a saved file changed after it was saved (1)", self.report())
        (self.case / "documents" / "zzmarker.txt").write_text("Zzmarker 1777\n", encoding="utf-8")
        self.edit(lambda tree: tree["claims"][0].update(rating="confirmed", reason="Zzmarker"))
        self.assertIn("checks: 1 problem: a rating raised without a signed review (1)", self.report())

    def test_versions_and_counts_and_no_names(self):
        self.fill()
        said = self.report().splitlines()
        for line in (
            f"kinsmith: {__version__}",
            f"python: {platform.python_version()}",
            "file format: 1",
            "people: 2",
            "sources: 1",
            "claims: 1 (uncertain 1)",
            "searches: 0",
            "checks: OK",
        ):
            self.assertIn(line, said)
        self.assertTrue(any(line.startswith(f"system: {platform.system()} ") for line in said), said)
        questions = next(line for line in said if line.startswith("questions: "))
        self.assertRegex(questions, r"^questions: \d+ \(.*active 1.*\)$")

    def test_a_failing_check_is_named_by_its_kind_only(self):
        self.fill()
        self.edit(lambda tree: tree["claims"][0].update(rating="confirmed", reason="Zzmarker 1777"))
        (self.case / "documents" / "zzmarker.txt").unlink()
        said = self.report()
        self.assertIn("a rating raised without a signed review (1)", said)
        self.assertIn("a saved file is missing (1)", said)
        self.assertIn("claims: 1 (confirmed 1)", said)

    def test_a_tree_broken_by_hand_gives_nothing_away(self):
        self.fill()

        def spoil(tree):
            tree["claims"][0].update(id="Zzmarker-1777", rating="Zzmarker sure")
            tree["people"][0].update(id="Zzmarker", life="Zzmarker 1777")
            tree["format"] = "Zzmarker"

        self.edit(spoil)
        said = self.report()
        self.assertIn("claims: 1 (other 1)", said)
        self.assertIn("file format: not recognised", said)
        self.assertIn("tree.json breaks a rule", said)

    def test_a_file_that_cannot_be_read_still_gives_the_versions(self):
        (self.case / "tree.json").write_text("Zzmarker 1777 {", encoding="utf-8")
        said = self.report()
        self.assertIn(f"kinsmith: {__version__}", said)
        self.assertIn("a file in the case cannot be read", said)

    def test_it_runs_outside_a_case(self):
        said = self.ok("--case", self.temp / "zzmarker-nowhere", "report")
        self.assertIn(f"kinsmith: {__version__}", said)
        self.assertIn("case: none could be opened", said)

    def test_it_changes_neither_the_tree_nor_the_log(self):
        self.fill()
        before = [(self.case / n).read_bytes() for n in ("tree.json", "searches.jsonl")]
        self.report()
        self.assertEqual([(self.case / n).read_bytes() for n in ("tree.json", "searches.jsonl")], before)


if __name__ == "__main__":
    unittest.main()
