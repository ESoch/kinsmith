"""A search counts for a question only if it looked for the person as they are now known."""

import json

from kinsmith import coverage, index, interview
from kinsmith import tree as T
from tests.family import told
from tests.test_cli import run
from tests.test_steps import DATA, Setup

OLD, NEW = "Mary Quillfeather", "Mary Marrow"


class Searched(Setup):
    def owner(self, key, **said):
        return interview.answer(self.board, key, said, unknown=not said)

    def parents(self, **mother):
        self.owner("tree-file")
        self.owner("P1", born="1889, England", life="deceased")
        self.owner("P1-father")
        self.owner("P1-mother", **(mother or dict(name=OLD, born="1862, England", died="1931")))

    def exhaust(self, key="P2-father", result="absent"):
        """Search this question until it stops."""
        for n in range(20):
            if self.board.card(key)["status"] != "ready":
                return
            self.research({"agent": f"researcher-{key}-{n}", "question": key}, result=result)
            self.review({"agent": f"reviewer-{key}-{n}", "question": key})
            self.board.accept(key)
        self.fail("the question never stopped")

    def statuses(self, key="P2-father"):
        return {r["status"] for r in self.board.card(key)["checklist"]}

    def rename(self, name):
        self.board.set_person("P2", {"name": name})  # as ./kinsmith set does, on the tests' own list of records


class Renamed(Searched):
    def setUp(self):
        super().setUp()
        self.parents()
        self.exhaust()
        self.assertEqual((self.board.card("P2-father")["status"], self.statuses()), ("blocked", {"absent"}))

    def test_another_surname_opens_every_row_again(self):
        self.owner("P1-mother", name=NEW)
        self.assertEqual((self.board.card("P2-father")["status"], self.statuses()), ("ready", {"untried"}))
        self.assertIn("P2-father", [s.get("question") for s in self.next(6)["steps"]])

    def test_another_given_name_does_too(self):
        self.rename("Margaret Quillfeather")
        self.assertEqual(self.statuses(), {"untried"})

    def test_a_small_correction_keeps_the_searches(self):
        for name in ("Mary Quillféather", "MARY QUILLFEATHER", "Mary Ann Quillfeather", "Mary A. Quillfeather"):
            self.rename(name)
            self.assertEqual((self.board.card("P2-father")["status"], self.statuses()), ("blocked", {"absent"}), name)

    def test_the_brief_says_what_was_searched_and_under_which_name(self):
        self.owner("P1-mother", name=NEW)
        brief = told(self, next(s for s in self.next(6)["steps"] if s.get("question") == "P2-father"))
        self.assertIn("Already searched: ", brief)
        shown = index.brief(self.case, "P2-father")["searches"]
        self.assertEqual({e["searched_as"] for e in shown}, {OLD})

    def test_the_stop_reason_names_both_names(self):
        self.owner("P1-mother", name=NEW)
        self.exhaust()
        why = self.board.card("P2-father")["reason"]
        self.assertIn(f"under the name {OLD} do not count for {NEW}.", why)
        self.assertNotIn("do not count", self.board.card("P1-father")["reason"])

    def test_the_same_page_can_be_read_again_for_the_new_name(self):
        first = self.case.log()[0]
        self.owner("P1-mother", name=NEW)
        card = self.board.take("researcher-again", "P2-father")
        folder = self.case.folder / "work" / card["folder"]
        rows = json.loads((folder / "attempts.json").read_text())[:1]
        rows[0].update({k: first[k] for k in ("query", "scope", "locator", "read", "result", "finding", "check")})
        rows[0].update(alternative="None", limit="None", next="x")
        (folder / "attempts.json").write_text(json.dumps(rows))
        (folder / "judgments.json").write_text("{}")
        (folder / "research.md").write_text("Read again.\n")
        self.board.submit("P2-father", "researcher-again")


class RenamedDuringAResearch(Searched):
    def test_what_was_searched_counts_for_the_name_the_researcher_was_given(self):
        self.parents()
        step = {"agent": "researcher", "question": "P2-father"}
        card = self.board.take("researcher", "P2-father")
        self.rename(NEW)
        folder = self.case.folder / "work" / card["folder"]
        rows = json.loads((folder / "attempts.json").read_text())
        for n, row in enumerate(rows):
            row.update(query=f"q{n}", locator="p1", read="original", result="absent", finding="Read", check="Plain")
            row.update(alternative="None", limit="None", next="x")
        (folder / "attempts.json").write_text(json.dumps(rows))
        (folder / "judgments.json").write_text("{}")
        (folder / "research.md").write_text("Read the pages listed.\n")
        self.board.submit("P2-father", "researcher")
        self.review(dict(step, agent="reviewer"))
        self.board.accept("P2-father")
        self.assertEqual({e["named"] for e in self.case.log()}, {OLD})
        self.assertEqual(self.statuses(), {"untried"})

    def test_a_round_sent_back_is_not_copied_into_the_next_under_a_new_name(self):
        self.parents()
        first = {"agent": "researcher", "question": "P2-father"}
        self.research(first)
        signature = self.board.card("P2-father")["signature"]
        self.board.review("P2-father", "reviewer", "return", signature, "The page", "Look again")
        self.rename(NEW)
        card = self.board.take("researcher-2", "P2-father")
        rows = json.loads((self.case.folder / "work" / card["folder"] / "attempts.json").read_text())
        self.assertEqual({row["query"] for row in rows}, {""})


class GivenUp(Searched):
    def test_a_branch_given_up_with_rows_half_read_opens_for_a_new_name_too(self):
        self.parents()
        self.exhaust(result="partial")
        card = self.board.card("P2-father")
        self.assertEqual((card["status"], self.statuses()), ("blocked", {"partial"}))
        self.rename(NEW)
        self.assertEqual((self.board.card("P2-father")["status"], self.statuses()), ("ready", {"untried"}))
        self.exhaust(result="partial")
        self.assertEqual(self.board.card("P2-father")["status"], "blocked")


class Replaced(Searched):
    def test_a_number_is_never_given_to_a_second_person(self):
        self.parents(name=OLD, born="1862, England", died="1931")
        self.exhaust()
        self.owner("P1-mother")
        found = self.owner("P1-mother", name="Tabitha Marrow", born="1862, England", died="1931")
        self.assertEqual((found["person"]["id"], found["claim"]["id"]), ("P3", "C2"))
        self.assertEqual(self.statuses("P3-father"), {"untried"})
        self.assertEqual(T.problems(self.case.tree()), [])

    def test_an_import_does_not_take_the_number_either(self):
        self.parents()
        self.owner("P1-mother")
        path = self.case.folder.parent / "more.ged"
        lines = ["0 HEAD", "1 GEDC", "2 VERS 5.5.1", "1 CHAR UTF-8", "0 @I1@ INDI", "1 NAME Ada /Quillfeather/"]
        lines += ["0 @I2@ INDI", "1 NAME Tabitha /Marrow/", "1 DEAT Y", "0 TRLR", ""]
        path.write_text("\n".join(lines), encoding="utf-8")
        code, out, err = run("--case", str(self.case.folder), "import", str(path), "--add")
        self.assertEqual(code, 0, err)
        self.assertEqual([p["id"] for p in self.case.tree()["people"]], ["P1", "P3"])


class OlderLogs(Searched):
    """Entries written before the name was noted still open, and count unless the name has changed since."""

    def rows(self, was=None, **said):
        t = T.empty("Mine", "Ada Quillfeather")
        t["people"][0].update(born="1862, England", life="deceased", **({"was": was} if was else {}))
        entry = dict(id="R1", task="P1-father", record="baptism", result="absent", read="original", claims=[])
        entry.update(scope="England, 1855-1875", query="baptisms", spellings=[])
        entry.update(said)
        rows = coverage.checklist(t, [entry], [], "P1", "father", DATA)
        return {r["key"]: r["status"] for r in rows}["baptism"]

    def test_an_entry_without_the_name_counts(self):
        self.assertNotEqual(self.rows(), "untried")

    def test_after_a_change_of_name_it_must_show_the_new_one(self):
        self.assertEqual(self.rows(was=["Ada Marrow"]), "untried")
        self.assertNotEqual(self.rows(was=["Ada Marrow"], spellings=["Quillfeather", "Ada"]), "untried")
        self.assertNotEqual(self.rows(was=["Ada Marrow"], query="Ada Quillfeather baptism"), "untried")


if __name__ == "__main__":
    import unittest

    unittest.main()
