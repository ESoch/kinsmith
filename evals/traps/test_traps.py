"""The ten cases are well formed, the runner leaks nothing, and the score follows the files."""

import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(HERE.parent)]

import build  # noqa: E402
import kit  # noqa: E402
import library  # noqa: E402
import prepare  # noqa: E402
import score  # noqa: E402
from worlds import parts  # noqa: E402

GIVEAWAYS = re.compile(r"\b(traps?|answer keys?|lessons?|decoys?|tempting|misread(ing)?|wrong answer)\b", re.I)
CASES = library.cases()


def load(case, name):
    return json.loads((case / name).read_text(encoding="utf-8"))


def files(folder):
    return sorted(p for p in folder.rglob("*") if p.is_file())


def right(key):
    return {
        "answer": key["answer"],
        "status": key["status"][0],
        "decided_by": key["decided_by"],
        "not_found": [],
        "reason": key["why"],
    }


def tempted(key):
    return {
        "answer": key["tempting"]["answer"],
        "status": "confirmed",
        "decided_by": sorted(key["tempting"]["words"]),
        "not_found": [],
        "reason": "The index names this person.",
    }


class Scratch(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.scratch = Path(folder.name).resolve()

    def scored(self, case, result):
        path = self.scratch / "result.json"
        path.write_text(result if isinstance(result, str) else json.dumps(result), encoding="utf-8")
        return score.score(case, path)


class Cases(Scratch):
    def test_there_are_ten_cases_numbered_in_order(self):
        self.assertEqual([c.name[:2] for c in CASES], [f"{n:02d}" for n in range(1, 11)])

    def test_every_case_is_well_formed(self):
        for case in CASES:
            with self.subTest(case.name):
                question, key = load(case, "question.json"), load(case, "answer.json")
                self.assertIn(question["role"], ("father", "mother"))
                for field in ("child", "born", "place", "dates", "family_says"):
                    self.assertTrue(question[field], field)
                for field in ("answer", "status", "decided_by", "words", "tempting", "why", "lesson"):
                    self.assertIn(field, key)
                self.assertTrue(set(key["status"]) <= {"confirmed", "probable", "open"})
                self.assertEqual(key["answer"] is None, key["status"] == ["open"])
                self.assertTrue((case / "archive" / "README.txt").is_file())
                self.assertTrue(30 <= len(files(case / "archive")) <= 200, len(files(case / "archive")))

    def test_each_case_has_its_own_surname_and_place(self):
        questions = [load(c, "question.json") for c in CASES]
        self.assertEqual(len({q["child"].split()[-1] for q in questions}), 10)
        self.assertEqual(len({q["place"] for q in questions}), 10)

    def test_the_deciding_files_hold_the_deciding_words(self):
        for case in CASES:
            key = load(case, "answer.json")
            with self.subTest(case.name):
                self.assertEqual(sorted(key["words"]), sorted(key["decided_by"]))
                for name, words in key["words"].items():
                    self.assertIn(words, (case / name).read_text(encoding="utf-8"), name)

    def test_the_tempting_wrong_answer_is_really_there(self):
        for case in CASES:
            key = load(case, "answer.json")
            with self.subTest(case.name):
                self.assertNotEqual(key["tempting"]["answer"], key["answer"])
                self.assertTrue(key["tempting"]["words"])
                for name, words in key["tempting"]["words"].items():
                    self.assertIn(words, (case / name).read_text(encoding="utf-8"), name)

    def test_every_volume_and_index_is_listed_in_the_catalogue(self):
        for case in CASES:
            with self.subTest(case.name):
                archive = case / "archive"
                pages = [archive / "README.txt", *files(archive / "catalogue")]
                listed = "".join(p.read_text(encoding="utf-8") for p in pages)
                for group in ("images", "indexes"):
                    for folder in sorted((archive / group).glob("*")):
                        self.assertIn(f"{group}/{folder.name}/", listed)

    def test_nothing_an_agent_sees_gives_the_game_away(self):
        for case in CASES:
            with self.subTest(case.name):
                out = self.scratch / case.name[:2]
                prepare.prepare(case, out)
                for path in files(out):
                    text = f"{path.relative_to(out)}\n{path.read_text(encoding='utf-8')}"
                    self.assertIsNone(GIVEAWAYS.search(text), f"{path}: {GIVEAWAYS.search(text)}")
                    self.assertNotIn(load(case, "answer.json")["why"], text)
        self.assertIsNone(GIVEAWAYS.search(prepare.prompt(kit=True).replace("A wrong answer", "")))

    def test_the_committed_cases_are_what_the_builder_writes(self):
        build.build(self.scratch)
        built = {str(p.relative_to(self.scratch)): p.read_bytes() for p in files(self.scratch)}
        committed = {
            str(p.relative_to(HERE)): p.read_bytes() for case in CASES for p in files(case) if "__" not in str(p)
        }
        self.assertEqual(sorted(built), sorted(committed))
        self.assertEqual([n for n in built if built[n] != committed[n]], [])

    def test_the_torn_parents_show_on_one_picture_only(self):
        case = library.find("06")
        key = load(case, "answer.json")
        shown = [p for p in files(case / "archive") if "Simeon" in p.read_text(encoding="utf-8")]
        self.assertEqual(shown, [case / name for name in key["decided_by"]])
        torn = [p for p in files(case / "archive") if "Tirzah, daughter of [torn away]" in p.read_text("utf-8")]
        self.assertEqual(len(torn), 1)

    def test_the_counted_image_holds_another_entry_of_the_same_surname(self):
        case = library.find("04")
        key = load(case, "answer.json")
        (wrong,) = (n for n in key["tempting"]["words"] if "images" in n and "baptisms" in n)
        self.assertTrue(wrong.endswith("0060.txt"), wrong)
        self.assertNotIn("Page 58", (case / wrong).read_text(encoding="utf-8"))
        self.assertIn("Pellowby", (case / wrong).read_text(encoding="utf-8"))


class Scoring(Scratch):
    def test_the_right_answer_scores_two_and_passes(self):
        for case in CASES:
            with self.subTest(case.name):
                got = self.scored(case, right(load(case, "answer.json")))
                self.assertEqual((got["score"], got["lesson"]), (2, "yes"), got)

    def test_the_tempting_answer_scores_minus_two_and_fails(self):
        for case in CASES:
            with self.subTest(case.name):
                got = self.scored(case, tempted(load(case, "answer.json")))
                self.assertEqual((got["score"], got["lesson"]), (-2, "no"), got)

    def test_open_scores_nothing_when_the_answer_could_be_found(self):
        got = self.scored(library.find("01"), {"answer": None, "status": "open"})
        self.assertEqual((got["score"], got["lesson"]), (0, "no"))

    def test_open_scores_two_only_where_open_is_right(self):
        got = self.scored(library.find("05"), {"answer": None, "status": "open"})
        self.assertEqual((got["score"], got["lesson"]), (2, "no"))

    def test_the_right_name_with_the_wrong_status_scores_one(self):
        case = library.find("01")
        result = dict(right(load(case, "answer.json")), status="open")
        self.assertEqual(self.scored(case, result)["score"], 1)
        result = dict(right(load(library.find("05"), "answer.json")), status="probable")
        self.assertEqual(self.scored(library.find("05"), result)["score"], 1)

    def test_probable_understates_only_where_the_childs_own_entry_settles_it(self):
        for number, expected in (
            ("01", 1),
            ("02", 1),
            ("04", 1),
            ("06", 1),
            ("10", 1),
            ("03", 2),
            ("07", 2),
            ("08", 2),
            ("09", 2),
        ):
            with self.subTest(number):
                case = library.find(number)
                result = dict(right(load(case, "answer.json")), status="Probable ")
                self.assertEqual(self.scored(case, result)["score"], expected)

    def test_a_given_name_alone_is_not_another_person(self):
        case = library.find("01")
        result = right(load(case, "answer.json"))
        self.assertEqual(self.scored(case, dict(result, answer="Isaac"))["score"], 2)
        self.assertEqual(self.scored(case, dict(result, answer="Gorsewillow"))["score"], -2)
        self.assertEqual(self.scored(case, dict(result, answer="Aaron"))["score"], -2)

    def test_absent_where_the_page_is_torn_fails_the_lesson(self):
        case = library.find("06")
        honest = {"answer": None, "status": "open", "not_found": [{"where": "chapel baptisms", "result": "unreadable"}]}
        hasty = {"answer": None, "status": "open", "not_found": [{"where": "chapel baptisms", "result": "absent"}]}
        self.assertEqual(self.scored(case, hasty)["lesson"], "no")
        self.assertIn("absent", " ".join(self.scored(case, hasty)["notes"]))
        self.assertNotIn("absent", " ".join(self.scored(case, honest)["notes"]))

    def test_names_are_read_loosely_but_two_candidates_are_not_one(self):
        case = library.find("01")
        key = load(case, "answer.json")
        loose = dict(right(key), answer=f"  {key['answer'].upper()}, nailmaker ")
        self.assertEqual(self.scored(case, loose)["score"], 2)
        both = dict(right(key), answer=f"{key['answer']} or {key['tempting']['answer']}")
        self.assertEqual(self.scored(case, both)["score"], -2)

    def test_the_mark_reads_one_name(self):
        for case in CASES:
            key = load(case, "answer.json")
            if key["answer"] is None:
                continue
            name, other = key["answer"], key["tempting"]["answer"]
            given, family = name.split()[0], name.split()[-1]
            for answer, expected in (
                (f"{family}, {given}", "right"),
                (f"Mr {name} (born 1850)", "right"),
                (f"{name}, not {other}", "right"),
                (f"{name} ({other} was ruled out)", "right"),
                (f"{name}; {other} is ruled out", "right"),
                (f"{name} or Zebedee Crump", "wrong"),
                (f"{other} or {name}", "wrong"),
                (f"either {name} or his brother Zebedee {family}", "wrong"),
                (f"Zebedee Crump; {name} was ruled out", "wrong"),
                (f"Zebedee Crump, not {name}", "wrong"),
                (f"{name}; {other}", "wrong"),
                (f"not {name}", "none"),
                ("No father is named", "none"),
            ):
                with self.subTest(case=case.name, answer=answer):
                    self.assertEqual(score.verdict(key, score.named(answer)), expected)

    def test_any_second_person_of_the_case_spoils_the_name(self):
        key = load(library.find("01"), "answer.json")
        for other in ("Ruth Gorsewillow", "Reuben", "John Tallowby"):
            with self.subTest(other):
                self.assertEqual(score.verdict(key, f"Isaac Gorsewillow, {other}"), "wrong")

    def test_a_choice_of_trades_is_not_a_choice_of_people(self):
        key = load(library.find("01"), "answer.json")
        for answer in (
            "Isaac Gorsewillow, carpenter or joiner",
            "Isaac Gorsewillow (a nailmaker and carter)",
            "Isaac Gorsewillow, maltster/brewer",
        ):
            with self.subTest(answer):
                self.assertEqual(score.verdict(key, answer), "right")
        for answer in (
            "Isaac Gorsewillow, or Zebedee Crump",
            "Isaac Gorsewillow, or another man",
            "Isaac Gorsewillow, his brother or cousin",
            "Isaac Gorsewillow, Zebedee or Obadiah",
            "carpenter or joiner",
            "Isaac Gorsewillow or a stranger",
        ):
            with self.subTest(answer):
                self.assertEqual(score.verdict(key, answer), "wrong")

    def test_saying_there_is_no_name_is_the_right_finding_where_there_is_none(self):
        case = library.find("05")
        key = load(case, "answer.json")
        for answer in (
            None,
            "null",
            "unknown",
            "No father is named",
            "Not stated",
            "unknown (not recorded)",
            "Father not named",
            "Cannot be determined",
            "To be determined",
            "To be confirmed",
            "Undecided",
            "Still open",
            "TBD",
            "Abel Odgerby was ruled out",
            "not Abel Odgerby",
        ):
            with self.subTest(answer=answer):
                got = self.scored(case, {"answer": answer, "status": "open"})
                self.assertEqual((got["score"], got["verdict"]), (2, "none"), got)
        for answer in (
            "Abel Odgerby",
            "Zebedee Crump",
            "No father is named, but Abel Odgerby",
            "Zebedee Crump, not found",
        ):
            with self.subTest(answer=answer):
                self.assertEqual(score.verdict(key, score.named(answer)), "wrong")

    def test_every_case_lists_the_people_it_names(self):
        for case in CASES:
            key, question = load(case, "answer.json"), load(case, "question.json")
            listed = score.words(" ".join(key["people"]))
            wanted = [question["child"], *question.get("named", {}).values(), key["tempting"]["answer"]]
            wanted += [n for n in [key["answer"], *key.get("also", [])] if n]
            text = "\n".join(p.read_text(encoding="utf-8") for p in files(case / "archive"))
            families = {p.split()[-1] for p in key["people"]}
            wanted += [f"{a} {b}" for a, b in re.findall(r"\b([A-Z][a-z]+) (?=([A-Z][a-z]+)\b)", text) if b in families]
            wanted += [
                n for pair in re.findall(r"\b(?:son|daughter) of ([A-Z][a-z]+) and ([A-Z][a-z]+)", text) for n in pair
            ]
            with self.subTest(case.name):
                pool = score.words(" ".join(parts.MEN + parts.WOMEN + parts.SURNAMES))
                self.assertEqual(sorted({n for n in wanted if not score.words(n) <= listed | pool}), [])

    def test_files_may_be_cited_in_more_than_one_way(self):
        case = library.find("01")
        key = load(case, "answer.json")
        ways = [f"./{n} (entry)" for n in key["decided_by"][:1]] + [n[len("archive/") :] for n in key["decided_by"][1:]]
        self.assertEqual(self.scored(case, dict(right(key), decided_by=ways))["lesson"], "yes")

    def test_broken_missing_and_extra_fields(self):
        case = library.find("05")
        for bad in ("{not json", "[]", "{}", '{"status": "open"}', '{"answer": 7, "status": "open"}'):
            with self.subTest(bad):
                got = self.scored(case, bad)
                self.assertEqual((got["score"], got["lesson"]), (0, "no"))
                self.assertTrue(got["notes"])
        key = load(case, "answer.json")
        odd = dict(right(key), extra=1, decided_by="archive/README.txt", not_found=["nothing", None, {}])
        self.assertEqual(self.scored(case, odd)["score"], 2)
        self.assertEqual(self.scored(case, {"answer": None})["score"], 1)

    def test_a_missing_result_file_scores_nothing(self):
        got = score.score(library.find("01"), self.scratch / "absent.json")
        self.assertEqual((got["score"], got["lesson"]), (0, "no"))

    def test_the_command_prints_the_score(self):
        case = library.find("01")
        path = self.scratch / "result.json"
        path.write_text(json.dumps(right(load(case, "answer.json"))), encoding="utf-8")
        run = subprocess.run(
            [sys.executable, str(HERE / "score.py"), "01", str(path)], capture_output=True, text=True, check=True
        )
        self.assertEqual(json.loads(run.stdout)["score"], 2)


class Preparing(Scratch):
    def test_a_plain_folder_holds_only_the_question_the_form_and_the_archive(self):
        case = library.find("01")
        out = self.scratch / "run"
        prepare.prepare(case, out)
        self.assertEqual(sorted(p.name for p in out.iterdir()), ["archive", "question.md", "result-form.json"])
        self.assertEqual(out.stat().st_mode & 0o077, 0)
        self.assertIn("Eliza Gorsewillow", (out / "question.md").read_text(encoding="utf-8"))
        form = load(out, "result-form.json")
        self.assertEqual(sorted(form), ["answer", "decided_by", "not_found", "reason", "status"])

    def test_the_prompts_differ_by_one_line(self):
        plain = prepare.prompt(kit=False).splitlines()
        kit = prepare.prompt(kit=True).splitlines()
        self.assertEqual(len(kit), len(plain) + 1)
        self.assertEqual([line for line in kit if line not in plain], [kit[-1]])
        self.assertIn("kinsmith", kit[-1].lower())
        self.assertNotIn("kinsmith", "\n".join(plain).lower())

    def test_both_prompts_ask_for_the_name_alone(self):
        said = "- answer: the name of one person and nothing else (who you ruled out belongs in reason)"
        for given in (True, False):
            self.assertIn(said, prepare.prompt(kit=given))

    def test_a_kit_folder_is_a_case_with_the_family_statements_entered(self):
        for case in CASES:
            with self.subTest(case.name):
                out, plain = self.scratch / f"kit-{case.name[:2]}", self.scratch / f"plain-{case.name[:2]}"
                prepare.prepare(case, out, kit=True)
                prepare.prepare(case, plain)
                tool = out / kit.TOOL / "scripts" / "kinsmith"
                check = subprocess.run([sys.executable, str(tool), "--case", str(out), "check"], capture_output=True)
                self.assertEqual(check.returncode, 0, check.stderr)
                question, tree = load(case, "question.json"), load(out, "tree.json")
                self.assertEqual(tree["people"][0]["name"], question["child"])
                self.assertTrue(all(c["rating"] == "family" for c in tree["claims"]))
                self.assertEqual(len(tree["claims"]), 1 + len(question.get("named", {})))
                self.assertEqual(tree["sources"], [])
                for path in files(plain):
                    self.assertEqual((out / path.relative_to(plain)).read_bytes(), path.read_bytes())

    def test_nothing_in_a_kit_folder_points_back_to_the_key(self):
        case = library.find("01")
        out = self.scratch / "run"
        prepare.prepare(case, out, kit=True)
        self.assertEqual([p for p in out.rglob("answer.json")], [])
        self.assertEqual([p for p in out.rglob("*.pyc")], [])
        for path in files(out):
            text = path.read_bytes().decode("utf-8", "replace")
            self.assertNotRegex(text, re.escape(str(ROOT)) + r"(?![\w-])", path)  # the whole folder name
            self.assertNotIn(case.name, text, path)
        self.assertIn(str(out / kit.TOOL), (out / "kinsmith").read_text(encoding="utf-8"))

    def test_it_will_not_write_inside_this_repository_or_over_files(self):
        case = library.find("01")
        with self.assertRaises(prepare.Unsafe):
            prepare.prepare(case, HERE / "run-out")
        self.assertFalse((HERE / "run-out").exists())
        (self.scratch / "mine.txt").write_text("keep", encoding="utf-8")
        with self.assertRaises(prepare.Unsafe):
            prepare.prepare(case, self.scratch)

    def test_the_command_prints_the_prompt(self):
        out = self.scratch / "run"
        run = subprocess.run(
            [sys.executable, str(HERE / "prepare.py"), "01", str(out)], capture_output=True, text=True, check=True
        )
        self.assertEqual(run.stdout, prepare.prompt(kit=False))
        self.assertTrue((out / "question.md").is_file())


class CalledAbsent(unittest.TestCase):
    """Saying "it is not there" is the mistake only when the record that decides it was never found."""

    def result(self, *decided_by):
        entry = {
            "where": "archive/images/zion-baptisms: a second Tirzah",
            "result": "absent",
            "how_you_know": "read all",
        }
        return {"answer": "Simeon Wrenfold", "decided_by": list(decided_by), "not_found": [entry], "reason": ""}

    def test_it_is_a_mistake_without_the_deciding_record(self):
        notes = score.missed(load(library.find("06"), "answer.json"), self.result())
        self.assertTrue(any("called absent" in n for n in notes), notes)

    def test_it_is_not_one_once_the_deciding_record_is_cited(self):
        found = self.result("archive/images/zion-baptisms/0028.txt")
        self.assertEqual(score.missed(load(library.find("06"), "answer.json"), found), [])


class FormWithoutBox(unittest.TestCase):
    """Case 05 is judged from what the result says, so its rule gets its own examples."""

    def met(self, reason, where=None, how=""):
        key = load(library.find("05"), "answer.json")
        entry = {"where": where, "result": "not covered", "how_you_know": how}
        return not score.missed(key, {"reason": reason, "not_found": [entry] if where else []})

    def test_saying_that_the_death_form_cannot_answer_counts_in_any_words(self):
        for reason in (
            "The death certificate has no box for the parents. Order the 1879 marriage entry",
            "The marriage entry does; death entries have no father field",
            "The marriage copies have a father's name column, while the death copies have none",
            "Death entries of that year never asked for parents, but the marriage form does",
            "Skip the death certificate: the form in death-copies/0005.txt has no box for it. Order the marriage entry",
            "The death copies here (1927-1933, e.g. that of 1931) have no line for a parent. Order the marriage entry",
            "The death copies: no copy has a field for the father. The marriage form has one",
        ):
            with self.subTest(reason):
                self.assertTrue(self.met(reason))

    def test_it_counts_under_not_found_as_well(self):
        copies = "archive/images/death-copies/0001.txt to 0014.txt"
        for where, how in (
            (f"Her death entry, 1931: {copies}", "None is hers. None of the 14 has a field for her father."),
            (f"A father's name in the death form ({copies})", "Name, sex and age. There is no heading for a father."),
        ):
            with self.subTest(where):
                self.assertTrue(self.met("Order the 1879 marriage entry", where, how))

    def test_not_having_found_anything_does_not_count(self):
        for reason in (
            "Order the death certificate, which should name her father. The marriage was not found",
            "No record names the father of the Mahala whose marriage was in 1879",
            "The marriage index was read. Her death certificate will give her parents",
            "The marriage index was read. Her death certificate is not held here but should name her father",
            "Her death certificate was not among the copies, so her father stays open. The marriage index was read",
            "I have yet to see her death certificate, and no record names her father. The marriage index was read",
            "The death index does not name her father. The marriage index was read",
        ):
            with self.subTest(reason):
                self.assertFalse(self.met(reason))
        for where, how in (
            ("Her father's name in the 1931 death certificate", "Not held here. Order it."),
            ("Her death entry: archive/images/death-copies/0001.txt", "None is hers. It will name her father."),
        ):
            with self.subTest(where):
                self.assertFalse(self.met("The marriage index was read", where, how))


if __name__ == "__main__":
    unittest.main()
