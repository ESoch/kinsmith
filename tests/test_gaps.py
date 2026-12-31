"""Promises that every other test let a broken program break. Each test here failed for at least one such fault."""

import json
import unittest

from kinsmith import coverage, gedcom, privacy
from tests import test_approval, test_coverage, test_fetch, test_mending, test_privacy, test_steps
from tests.family import told
from tests.test_cli import run
from tests.test_gedcom import claim, house, household, reading, records
from tests.test_privacy import family, person
from tests.test_source_files import Commands


class Living(Commands):
    """Nobody who may be living is named, whatever was typed about them and however their name is written."""

    def test_words_that_do_not_say_they_are_dead_leave_them_out_of_a_search(self):
        def added(name, born):
            return json.loads(self.ok("add", "person", name, "--born", born))["id"]

        two_years = added("Colin Quandary", "1890/1950")
        wed = added("Jory Vane", "1960"), added("Maud Vane", "1960")
        self.ok("add", "claim", "marriage", *wed, "--event", "death", "--date", "1990", "--summary", "They married")
        for key in (two_years, *wed):
            with self.subTest(key=key):
                self.assertIn("may be living", self.refused("lookup", key))

    def test_an_address_names_them_in_any_of_these_ways(self):
        for name, also, address in (
            ("Robert Quill", [], "bobquill"),
            ("Ольга Marrowby", [], "olgamarrowby"),
            ("Olga Петрова", [], "olgapetrova"),
            ("Zeffie Quillfeather", ["Josephine Marrowby"], "?q=zeffie+marrowby"),
        ):
            with self.subTest(address=address):
                living = [person("P1", name, "living", aliases=also)]
                self.assertIsNotNone(privacy.named(f"https://example.org/{address}", living))

    def test_a_text_names_them_in_any_of_these_ways(self):
        for name, text in (
            ("Пётр Иванов", "письмо Иванову"),  # the name with the ending that the sentence asks for
            ("Odile Quillfeather (private)", "Odile Quillfeather gave the notice"),  # both words are borne by the dead
        ):
            with self.subTest(text=text):
                tree = family()
                tree["people"].append(person("P6", name, "living"))
                self.assertEqual(privacy.Screen(tree).hidden.text(text), privacy.WITHHELD)


class Copy(test_privacy.Folder):
    def test_what_else_a_dead_person_was_called_does_not_name_the_living(self):
        tree = family()
        tree["people"][2]["aliases"] = ["Dilly", "Grandmother of Ilse"]
        self.case_with(tree)
        text = self.copy()
        self.assertIn("Dilly", text)
        self.assertNotIn("Ilse", text)


class Proof(test_approval.Case):
    """A link counts as proved only by a record and a review of what stands there now."""

    def test_an_agents_own_notes_are_no_record(self):
        card = self.board.take("kit", "P1-father")
        notes = f"work/{card['folder']}/research.md"
        code, out, err = run("--case", str(self.case.folder), "add", "source", "A register", "--file", notes)
        self.assertEqual((code, out), (1, ""))
        self.assertIn("is not in documents/", err)

    def test_taking_away_a_name_that_the_reviewer_saw_takes_the_approval_back(self):
        self.settle()
        self.assertIn("C1", self.board.set_person("P2", {"aliases": []})["taken_back"][0])
        self.assertEqual(self.rating("C1"), "uncertain")

    def test_a_place_that_only_starts_like_the_one_the_reviewer_saw_takes_the_approval_back(self):
        self.board.set_person("P2", {"born": "about 1862, Leeds, England"})
        self.settle()
        self.assertIn("C1", self.board.set_person("P2", {"born": "about 1862, Leek, England"})["taken_back"][0])

    def test_what_an_acceptance_takes_back_is_told_without_the_name_of_somebody_living(self):
        self.board.add("people", {"name": "Ilse Quillfeather", "aliases": [], "life": "living"})
        self.edit_tree("C2", summary="Odile is the mother of Ada, says Ilse Quillfeather")
        test_approval.SameRecord.both(self, father="uncertain")
        self.reviewed("P1-father", {"C1": "rejected"})
        (told,) = self.board.accept("P1-father")["taken_back"]
        self.assertIn(f"C2 (Odile is the mother of Ada, says {privacy.SOMEONE}) has to be reviewed again", told)

    def test_a_marriage_that_nobody_proved_is_no_family_in_the_export(self):
        tree = household()
        tree["people"].append(person("P7", "Jory Vane", "living"))
        row = claim("C8", "marriage", "P6", "P7", "uncertain", "Linnet married Jory")
        tree["claims"].append(dict(row, evidence=[reading("S1", "Linnet and Jory, both of this parish")]))
        written = records(gedcom.dump(tree))
        self.assertFalse([line for key in ("P6", "P7") for line in written[key] if "FAMS" in line])


class Review(test_steps.Setup):
    def test_the_reviewers_brief_lists_the_claims_that_were_handed_in_and_no_others(self):
        self.family()
        step = self.next()["steps"][0]
        self.assertEqual(self.research(step)["claims"], ["C1"])
        brief = told(self, self.next()["steps"][0])
        self.assertIn("\nWhat is being judged:\n- C1: Bram is the father of Ada\n\n", brief)


class Export(unittest.TestCase):
    def test_no_line_stands_more_than_one_level_below_the_line_before_it(self):
        for version in gedcom.VERSIONS:
            above = 0
            for line in gedcom.dump(house(), living=True, version=version).lstrip("\ufeff").splitlines():
                level = int(line.split()[0])
                self.assertLessEqual(level, above + 1, (version, line))
                above = level


class Kept(test_mending.Setup):
    """No work is lost."""

    def test_what_was_rightly_changed_by_hand_stays_when_something_else_is_put_back(self):
        self.ok("set", "P3", "--born", "1701")

        def edit(rows, t):
            t["claims"].append(dict(rows["C2"], id="C5", kind="fact", other=None, summary="Ada kept bees", evidence=[]))
            del rows["P3"]["born"]
            rows["C2"].update(summary="Odile, spinner, is the mother of Ada", rating="confirmed", reason="Sure")
            rows["P2"]["name"] = "Percival Ashgrove"

        self.by_hand(edit)
        self.ok("restore")
        mended = self.case.tree()
        people, claims = ({row["id"]: row for row in mended[group]} for group in ("people", "claims"))
        self.assertEqual((people["P2"]["name"], claims["C2"]["rating"]), ("Bram Quillfeather", "uncertain"))
        self.assertNotIn("born", people["P3"])
        self.assertEqual(claims["C2"]["summary"], "Odile, spinner, is the mother of Ada")
        self.assertEqual(claims["C5"]["summary"], "Ada kept bees")
        (self.case.folder / "tree.json").write_text("")  # and once more, before any other command has run
        self.ok("restore")
        self.assertEqual(self.case.tree(), mended)

    def test_what_restore_takes_back_is_told_without_the_name_of_somebody_living(self):
        self.ok("add", "person", "Ilse Quillfeather", "--life", "living")
        self.ok("correct", "C1", "--summary", "Bram is the father of Ada, says Ilse Quillfeather")
        self.settle("P1-father", {"C1": "confirmed"})
        self.by_hand(lambda rows, t: t["claims"].remove(rows["C1"]))
        self.ok("add", "claim", "parent", "P1", "P5", "--role", "father", "--summary", "Someone else")
        told = self.ok("restore")["taken_back"]
        self.assertIn(f"C1 (Bram is the father of Ada, says {privacy.SOMEONE})", " ".join(told))
        self.assertNotIn("Ilse", " ".join(told))

    def test_a_copy_that_was_deleted_by_hand_comes_back_though_its_original_was_withdrawn_since(self):
        def delete(rows, t):
            t["sources"].remove(rows["S2"])
            rows["C2"]["evidence"], rows["C4"]["evidence"] = [], []  # all that was read in it

        self.by_hand(delete)
        self.ok("withdraw", "S1", "--note", "The wrong register")
        self.ok("restore")
        self.assertIn("S2", [row["id"] for row in self.case.tree()["sources"]])
        claim = next(row for row in self.case.tree()["claims"] if row["id"] == "C4")
        self.assertEqual([reading["source"] for reading in claim["evidence"]], ["S2"])


class Stopping(unittest.TestCase):
    def test_a_record_that_began_in_the_last_year_it_could_name_them_is_still_to_be_tried(self):
        found = test_coverage.by_key(test_coverage.rows(test_coverage.family("1823, England")))
        self.assertEqual(found["census-child"]["years"], [1841, 1841])  # these began in 1841

    def test_a_search_in_one_country_leaves_the_other_open_though_its_scope_says_us(self):
        ada, data = test_coverage.family("1862, England", facts=[{"event": "birth", "place": "Ohio"}]), coverage.load()

        def row(*log):
            found = coverage.checklist(ada, list(log), [], "P1", "father", data)
            return next(r for r in found if len(r["countries"]) > 1)

        covered = {field: row()[field] for field in ("countries", "years")}
        done = test_coverage.search(row()["key"], covered=covered, scope="England, on a film they lent us")
        self.assertEqual(row(done)["status"], "partial")


class Asking(test_fetch.Setup):
    def test_a_page_is_left_alone_wherever_the_star_stands_in_the_rule(self):
        for rule, page in (("*", "/a"), ("*/private", "/private"), ("/*.gif$", "/a.gif/b.gif"), ("/a*b*c$", "/a-b-c")):
            with self.subTest(rule=rule):
                rules = test_fetch.robots(f"User-agent: *\nDisallow: {rule}")
                web = test_fetch.Web({"https://example.org/robots.txt": rules})
                self.refused(web, f"https://example.org{page}", says="robots.txt")
                self.assertEqual(web.asked, ["https://example.org/robots.txt"])


if __name__ == "__main__":
    unittest.main()
