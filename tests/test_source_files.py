"""A source's file is something saved in documents/, and a withdrawn source is not reported as brought in."""

import json
import os
import shlex
import unittest

from tests.test_cli import run
from tests.test_gedcom import document, record
from tests.test_steps import Setup


class Commands(Setup):
    def kp(self, *args):
        return run("--case", str(self.case.folder), *args)

    def ok(self, *args):
        code, out, err = self.kp(*args)
        self.assertEqual(code, 0, err)
        return out

    def refused(self, *args):
        before = self.case.tree()
        code, out, err = self.kp(*args)
        self.assertNotEqual(code, 0, out)
        self.assertEqual(self.case.tree(), before)
        return err


class ImportedAgain(Commands):
    def setUp(self):
        super().setUp()
        self.file = self.case.folder.parent / "plain.ged"
        self.file.write_text(document(record("I1", "Ada /Quillfeather/", "1 BIRT", "2 DATE 1862")), encoding="utf-8")
        self.ok("import", str(self.file), "--as", "I1")

    def test_after_its_source_was_withdrawn_it_says_so_and_how_to_cite_the_file_again(self):
        self.ok("withdraw", "S1", "--note", "Somebody else's family")
        said = self.refused("import", str(self.file), "--as", "I1")
        for words in ("S1 was withdrawn", "Somebody else's family", "Nothing was added", "add reading"):
            self.assertIn(words, said)
        command = next(line for line in said.splitlines() if " add source " in line)
        self.ok(*shlex.split(command)[1:])
        source = self.case.tree()["sources"][0]
        self.assertEqual((source["id"], source["file"][:17]), ("S2", "documents/import-"))
        self.ok("check")

    def test_with_its_source_still_there_it_adds_nothing_as_before(self):
        found = json.loads(self.ok("import", str(self.file), "--as", "I1"))
        self.assertEqual((found["source"], found["claims"]), ("S1", 0))


class OwnFiles(Commands):
    def setUp(self):
        super().setUp()
        self.documents = self.case.folder / "documents"
        (self.documents / "letter.txt").write_text("Dear Ada", encoding="utf-8")

    def assert_refused(self, *names):
        for name in names:
            said = self.refused("add", "source", "A page", "--file", name)
            self.assertIn("documents/", said, name)
            self.assertNotIn("Traceback", said)

    def test_the_programs_own_files_are_not_sources(self):
        self.assert_refused("tree.json", "documents/../tree.json", "searches.jsonl", "documents/../kinsmith")

    @unittest.skipUnless(hasattr(os, "symlink") and os.name == "posix", "needs links")
    def test_a_link_does_not_lead_to_them(self):
        (self.documents / "tree").symlink_to(self.case.folder / "tree.json")
        (self.documents / "up").symlink_to(self.case.folder)
        os.link(self.case.folder / "tree.json", self.documents / "twin")
        self.assert_refused("documents/tree", "documents/up/tree.json", "documents/twin")

    @unittest.skipUnless(os.name == "posix", "needs links")
    def test_documents_itself_may_not_be_a_link_to_the_case(self):
        (self.documents / "letter.txt").unlink()
        self.documents.rmdir()
        self.documents.symlink_to(self.case.folder)
        self.assert_refused("documents/tree.json")

    def test_a_saved_file_is_accepted_also_in_a_folder_of_documents(self):
        (self.documents / "census").mkdir()
        (self.documents / "census" / "page.txt").write_text("1871", encoding="utf-8")
        for name in ("documents/letter.txt", "documents/census/page.txt"):
            self.ok("add", "source", "A page", "--file", name)
        self.ok("check")

    def test_correcting_a_source_holds_to_the_same(self):
        self.ok("add", "source", "A letter", "--file", "documents/letter.txt")
        self.assertIn("documents/", self.refused("correct", "S1", "--file", "documents/../tree.json"))

    def test_a_source_accepted_before_is_named_by_check_with_the_way_out(self):
        tree = self.case.tree()
        tree["sources"].append({"id": "S1", "citation": "A page", "file": "tree.json", "sha256": "0" * 64})
        self.case.write_tree(tree)
        code, out, err = self.kp("check")
        self.assertNotEqual(code, 0)
        self.assertIn("tree.json is not in documents/", out + err)
        self.assertIn("correct S1 --no-file", out + err)
        self.ok("correct", "S1", "--no-file")
        self.ok("check")
