import unittest
from pathlib import Path

from kinsmith import coverage
from kinsmith import tree as T
from kinsmith.plan import only_probable, questions
from tests.family import tree

DATA = coverage.load(Path(__file__).parent / "records.json")


def by_id(t, **options):
    return {q["id"]: q for q in questions(t, **options)}


def rate(t, key, rating):
    next(c for c in t["claims"] if c["id"] == key)["rating"] = rating


class Plan(unittest.TestCase):
    def test_a_new_case_for_someone_who_has_died_asks_for_both_parents(self):
        t = T.empty("Mine", "Ada Quillfeather")
        self.assertEqual(questions(t), [])  # nothing is known yet, so they may be living
        t["people"][0]["life"] = "deceased"
        found = questions(t)
        self.assertEqual(
            [q["title"] for q in found],
            ["Who was the father of Ada Quillfeather?", "Who was the mother of Ada Quillfeather?"],
        )

    def test_the_link_that_most_lines_depend_on_comes_first(self):
        found = questions(tree())
        self.assertEqual(found[0]["id"], "P1-father")
        self.assertEqual((found[0]["lines"], found[0]["only_gap"]), (3, 1))

    def test_rivals_for_one_place_are_one_question(self):
        q = by_id(tree())["P2-father"]
        self.assertEqual(q["claims"], ["C3", "C4"])
        self.assertEqual(
            q["title"],
            "Who was the father of Bram Quillfeather: Tobias Quillfeather, miller or Tobias Quillfeather, carter?",
        )

    def test_a_question_locks_the_records_behind_its_copies(self):
        self.assertEqual(by_id(tree())["P1-mother"]["origins"], ["S1"])

    def test_a_confirmed_link_is_no_longer_asked(self):
        t = tree()
        rate(t, "C1", "confirmed")
        self.assertNotIn("P1-father", by_id(t))

    def test_a_place_is_asked_again_once_its_only_candidate_is_rejected(self):
        t = tree()
        rate(t, "C2", "rejected")
        self.assertEqual(by_id(t)["P1-mother"]["claims"], [])

    def test_a_probable_link_answers_a_question_only_where_it_answers_all_of_it(self):
        t = tree()
        rate(t, "C3", "probable")
        found = by_id(t)
        self.assertEqual([key for key, q in found.items() if only_probable(q, t)], ["P2-father"])
        next(c for c in t["claims"] if c["id"] == "C2")["with"] = "P1-father"  # one question for both parents
        rate(t, "C1", "probable")
        both = by_id(t)["P1-father"]
        self.assertEqual(both["covers"], ["P1-father", "P1-mother"])
        self.assertFalse(only_probable(both, t))

    def test_depth_limits_the_empty_places(self):
        self.assertNotIn("P4-father", by_id(tree(), depth=2))
        self.assertIn("P4-father", by_id(tree(), depth=3))

    def test_other_claims_are_asked_once_and_last(self):
        t = tree()
        t["claims"].append(
            {
                "id": "C5",
                "kind": "marriage",
                "person": "P2",
                "other": "P3",
                "rating": "uncertain",
                "review": None,
                "summary": "Bram married Odile",
                "reason": "",
                "evidence": [],
            }
        )
        self.assertEqual(questions(t)[-1]["id"], "C5")
        t["claims"][-1]["rating"] = "probable"
        self.assertNotIn("C5", by_id(t))

    def test_new_evidence_changes_the_basis(self):
        t = tree()
        before = by_id(t)["P1-father"]["basis"]
        t["claims"][0]["evidence"][0]["says"] += " of Mill Lane"
        self.assertNotEqual(before, by_id(t)["P1-father"]["basis"])


def add(t, **claim):
    row = {"id": f"C{len(t['claims']) + 1}", "rating": "uncertain", "review": None, "summary": "x", "reason": ""}
    t["claims"].append(dict(row, evidence=[], **claim))
    return row["id"]


def person(t, key):
    return next(p for p in t["people"] if p["id"] == key)


class Living(unittest.TestCase):
    def test_no_question_is_made_about_a_living_child(self):
        t = tree()
        person(t, "P1")["life"] = "living"
        self.assertEqual([q for q in by_id(t) if q.startswith("P1-")], [])
        self.assertIn("P2-father", by_id(t))

    def test_nor_about_whether_a_living_person_is_someones_parent(self):
        t = tree()
        person(t, "P3")["life"] = "living"
        self.assertNotIn("P1-mother", by_id(t))

    def test_nor_about_any_other_claim_that_names_one(self):
        t = tree()
        person(t, "P3")["life"] = "living"
        key = add(t, kind="marriage", person="P2", other="P3")
        self.assertNotIn(key, by_id(t))


class JudgedTogether(unittest.TestCase):
    def test_a_claim_with_a_question_is_judged_there_and_is_no_question_of_its_own(self):
        t = tree()
        key = add(t, kind="fact", person="P2", **{"with": "P2-father"})
        found = by_id(t)
        self.assertEqual(found["P2-father"]["claims"], ["C3", "C4", key])
        self.assertNotIn(key, found)
        self.assertEqual(found["P2-father"]["lines"], 2)

    def test_it_counts_in_an_empty_place_too(self):
        t = tree()
        key = add(t, kind="fact", person="P2", **{"with": "P2-mother"})
        found = by_id(t)["P2-mother"]
        self.assertEqual((found["claims"], found["lines"]), ([key], 1))
        self.assertEqual(found["title"], "Who was the mother of Bram Quillfeather?")

    def test_if_its_question_closed_before_anyone_judged_it_it_is_asked_by_itself(self):
        t = tree()
        key = add(t, kind="fact", person="P1", **{"with": "P1-father"})
        rate(t, "C1", "confirmed")
        self.assertIn(key, by_id(t))
        t["claims"][-1]["review"] = {"task": "P1-father", "reviewer": "lou", "date": "2026-12-29", "packet": "abc"}
        self.assertNotIn(key, by_id(t))


class Ranking(unittest.TestCase):
    def test_a_likelier_question_comes_before_an_equal_but_hopeless_one(self):
        t = tree()
        person(t, "P3")["born"] = "1862, Nether Sallow, England"
        found = questions(t, data=DATA)
        order = [q["id"] for q in found]
        self.assertLess(order.index("P3-father"), order.index("P2-mother"))
        scores = [((2 * q["only_gap"] + q["lines"]) * q["chance"]) for q in found]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_each_parent_question_carries_its_chance_and_checklist(self):
        t = tree()
        key = add(t, kind="marriage", person="P2", other="P3")
        found = by_id(t)
        self.assertEqual([r["key"] for r in found["P1-father"]["checklist"]], ["find-place"])
        self.assertEqual(found["P1-father"]["chance"], 0.2)
        self.assertEqual((found[key]["checklist"], found[key]["chance"]), ([], None))

    def test_a_search_that_used_up_every_row_drops_the_question_to_the_bottom(self):
        t = T.empty("Mine", "Ada Quillfeather")
        t["people"][0]["life"] = "deceased"
        log = [{"id": "R1", "task": "P1-father", "record": "find-place", "result": "absent", "read": "original"}]
        self.assertEqual([q["chance"] for q in questions(t, log)], [0.0, 0.0])

    def test_a_familys_say_so_locks_no_record(self):
        t = tree()
        t["claims"][0]["evidence"][0]["access"] = "testimony"
        self.assertEqual(by_id(t)["P1-father"]["origins"], [])

    def test_it_goes_on_past_the_fifth_generation(self):
        t = T.empty("Mine", "Ada Quillfeather")
        for n in range(2, 9):
            t["people"].append({"id": f"P{n}", "name": f"Quill {n}", "aliases": [], "life": "deceased"})
            add(t, kind="parent", person=f"P{n - 1}", other=f"P{n}", role="father")
        self.assertIn("P8-father", by_id(t))


if __name__ == "__main__":
    unittest.main()
