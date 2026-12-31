"""What `submit` points out before a reviewer has to."""

import json
import os
import re
import unittest

from kinsmith import index, precheck
from kinsmith.case import Refused
from kinsmith.cli import packet
from tests.pdfs import small_pdf, stand_in
from tests.test_board import Setup


def reading(says, source="S1", access="original"):
    return {"source": source, "where": "p. 4", "says": says, "stance": "supports", "access": access}


class Submitting(Setup):
    """A case with one question worked and handed in."""

    REASON = "The entry names both of them"

    def person(self, key, **changes):
        t = self.case.tree()
        next(p for p in t["people"] if p["id"] == key).update(changes)
        self.case.write_tree(t)

    def says(self, *says, claim="C1"):
        self.edit_tree(claim, evidence=[reading(x) for x in says])

    def work(self, reason=REASON, task="P1-father", claims=("C1",)):
        card = self.board.take("kit", task)
        self.fill(card, {k: "uncertain" for k in claims})
        self.reasons(card, reason, claims)
        return card

    def reasons(self, card, reason, claims=("C1",)):
        votes = {k: {"rating": "uncertain", "reason": reason} for k in claims}
        (self.case.folder / "work" / card["folder"] / "judgments.json").write_text(json.dumps(votes))

    def submit(self, task="P1-father"):
        return self.board.submit(task, "kit")

    def held_back(self, task="P1-father"):
        with self.assertRaises(Refused) as refused:
            self.submit(task)
        self.assertEqual(self.board.card(task)["status"], "active")
        return str(refused.exception)


class Prechecking(Submitting):
    def test_a_name_no_cited_reading_holds_is_pointed_out_and_the_same_submit_then_goes_in(self):
        self.person("P2", name="Bram Oakes Quillfeather")
        self.work()
        said = self.held_back()
        self.assertIn("Not handed in yet", said)
        self.assertIn("C1: no cited reading gives 'Oakes' in Bram Oakes Quillfeather (P2)", said)
        self.assertIn("./kinsmith set P2 --name", said)
        self.assertEqual(self.submit()["status"], "submitted")

    def test_a_name_held_by_another_reading_about_the_same_person_is_not_pointed_out(self):
        self.person("P2", name="Bram Oakes Quillfeather")
        self.says("Ada, daughter of Bram Quillfeather")
        self.edit_tree("C3", evidence=[reading("my son Bram Oakes", "S3")])
        self.work()
        self.assertEqual(self.submit()["status"], "submitted")

    def test_other_letters_a_soft_sign_and_a_note_in_brackets_are_no_new_name(self):
        for name, says in (
            ("Настасья Лукьянова", "жена Настасья Лукянова 60"),
            ("Степанъ Ивановъ", "Степанъ, son of Ivanov, 34"),
            ("Bram Quillfeather (father of Ada)", "Ada, daughter of Bram Quillfeather"),
        ):
            with self.subTest(name=name):
                self.person("P2", name=name)
                self.says(says)
                self.edit_tree("C3", evidence=[reading("my son", "S3")])
                self.edit_tree("C4", evidence=[reading("a son", "S2", "index")])
                self.work()
                self.assertEqual(self.submit()["status"], "submitted")
                self.board.release("P1-father", "kit", "To try the next one")

    def test_a_surname_the_child_bears_needs_no_reading_of_its_own(self):
        self.says("Ada, daughter of Bram, shoemaker")
        self.edit_tree("C3", evidence=[reading("my son Bram")])
        self.edit_tree("C4", evidence=[reading("Bram", "S2", "index")])
        self.work()
        self.assertEqual(self.submit()["status"], "submitted")

    def test_records_that_give_none_of_a_name_are_left_to_the_reviewer(self):
        self.person("P2", name="Oren Vane")  # as with a script this cannot read, or "my father"
        self.says("Ada, daughter of the shoemaker")
        self.work()
        self.assertEqual(self.submit()["status"], "submitted")

    def test_the_name_of_someone_ruled_out_needs_no_support(self):
        self.person("P2", name="Bram Oakes Quillfeather")
        card = self.work()
        votes = {"C1": {"rating": "rejected", "reason": "The dates do not allow it"}}
        (self.case.folder / "work" / card["folder"] / "judgments.json").write_text(json.dumps(votes))
        self.assertEqual(self.submit()["status"], "submitted")

    def test_a_census_in_a_reason_that_the_claim_does_not_cite_is_pointed_out(self):
        self.work("His ages in the 1871 and 1881 censuses fit")
        said = self.held_back()
        self.assertIn("C1: the reason uses the 1871 census, and nothing C1 cites is from 1871", said)
        self.assertIn("C1: the reason uses the 1881 census", said)
        self.assertIn("./kinsmith add reading C1 SOURCE", said)

    def test_a_census_year_that_a_cited_record_is_from_is_not_pointed_out(self):
        self.says("1871 census: Bram Quillfeather, 40; Ada, daughter, 2")
        self.work("Her age in the 1871 census fits")
        self.assertEqual(self.submit()["status"], "submitted")

    def test_a_birth_year_that_is_not_the_one_in_the_tree_is_pointed_out_until_a_reason_names_it(self):
        self.person("P2", born="about 1825, Nether Sallow")
        self.says("Ada, daughter of Bram Quillfeather (1815-1890)")
        card = self.work()
        said = self.held_back()
        self.assertIn("C1: S1 has Bram Quillfeather born 1815, and the tree has 1825", said)
        self.assertIn("Say in the reason why they differ, or correct one", said)
        self.reasons(card, "S1's 1815 is a slip of its compiler for 1825")
        self.assertEqual(self.submit()["status"], "submitted")

    def test_a_birth_year_that_a_reason_already_names_needs_no_word(self):
        self.person("P2", born="about 1825")
        self.says("Ada, daughter of Bram Quillfeather (born 1815)")
        self.work("S1's 1815 is a slip of its compiler for 1825")
        self.assertEqual(self.submit()["status"], "submitted")

    def test_a_birth_year_that_makes_a_parent_impossibly_old_is_pointed_out(self):
        self.person("P1", born="12 May 1855")
        self.says("Ada, daughter of Bram Quillfeather, born 3 June 1770 at Nether Sallow")
        self.work()
        self.assertIn("C1: S1 has Bram Quillfeather born 1770, which makes them 85 at P1's birth", self.held_back())

    def test_a_year_that_belongs_to_somebody_else_is_left_alone(self):
        self.person("P1", born="1855")
        self.person("P2", born="1825")
        self.says("Ada, daughter of Bram Quillfeather and Odile (born 1790); Bram Thorne (born 1760)")
        self.work()
        self.assertEqual(self.submit()["status"], "submitted")

    def test_the_reviewer_sees_what_was_left(self):
        self.work("His age in the 1871 census fits")
        self.held_back()
        self.submit()
        shown = packet(self.case, self.board, "P1-father")
        self.assertIn("nothing C1 cites is from 1871", " ".join(shown["warnings"]))

    def test_only_what_is_new_holds_the_packet_back_again(self):
        card = self.work("His age in the 1871 census fits")
        self.held_back()
        self.reasons(card, "His ages in the 1871 and 1881 censuses fit")
        said = self.held_back()
        self.assertIn("1881", said)
        self.reasons(card, "His age in the 1881 census fits")
        self.assertEqual(self.submit()["status"], "submitted")

    def test_a_new_round_is_shown_the_warning_again(self):
        self.work("His age in the 1871 census fits")
        self.held_back()
        self.board.release("P1-father", "kit", "Out of time")
        self.board.take("kit", "P1-father")
        self.assertIn("1871", self.held_back())

    def test_a_warning_is_no_step_on_the_family_page(self):
        self.work("His age in the 1871 census fits")
        self.held_back()
        self.assertNotIn("warn", [row["action"] for row in self.board.activity()])


class TestimonyAlone(Submitting):
    """A parent link rated probable that rests on later accounts and what people say."""

    SAYS = "Ada, daughter of Bram Quillfeather"
    BOOK = reading(SAYS, "S3", "testimony")
    NAMED = "C1: rated probable, and every reading that supports it is testimony"

    def judged(self, rating, *readings, claims=("C1",)):
        self.edit_tree("C1", evidence=list(readings))
        card = self.work(claims=claims)
        votes = {key: {"rating": "uncertain", "reason": self.REASON} for key in claims}
        votes[claims[-1]]["rating"] = rating
        (self.case.folder / "work" / card["folder"] / "judgments.json").write_text(json.dumps(votes))

    def test_it_is_named_and_the_same_submit_then_goes_in(self):
        self.judged("probable", self.BOOK)
        said = self.held_back()
        self.assertIn(self.NAMED, said)
        self.assertIn("./kinsmith add reading C1 SOURCE", said)
        self.assertEqual(self.submit()["status"], "submitted")

    def test_a_record_that_does_not_support_the_link_is_no_help(self):
        for stance in ("contradicts", "context"):
            with self.subTest(stance):
                self.setUp()
                self.judged("probable", self.BOOK, dict(reading(self.SAYS), stance=stance))
                self.assertIn(self.NAMED, self.held_back())

    def test_one_supporting_reading_of_a_record_is_enough(self):
        for access in ("original", "copy", "index"):
            with self.subTest(access):
                self.setUp()
                self.judged("probable", self.BOOK, reading(self.SAYS, access=access))
                self.assertEqual(self.submit()["status"], "submitted")

    def test_a_link_that_is_not_rated_probable_is_not_named(self):
        for rating in ("uncertain", "family", "rejected"):
            with self.subTest(rating):
                self.setUp()
                self.judged(rating, self.BOOK)
                self.assertEqual(self.submit()["status"], "submitted")

    def test_a_fact_on_testimony_alone_is_not_named(self):
        t = self.case.tree()
        fact = {"id": "C9", "kind": "fact", "event": "birth", "with": "P1-father", "evidence": [self.BOOK]}
        t["claims"].append({**t["claims"][0], **fact})
        self.case.write_tree(t)
        self.judged("probable", reading(self.SAYS), claims=("C1", "C9"))
        self.assertEqual(self.submit()["status"], "submitted")


class WrongPage(Submitting):
    """The words quoted from a record are not on the page that was saved for it."""

    SAYS = "No. 92. Baptised 8 Mar 1857. Ada, daughter of Bram and Odile Quillfeather. Mill Row"
    NEXT = "No. 97. Baptised 3 Jan 1858. Fanny, daughter of Daniel and Jane Hollowbrim. Kiln Fold"

    def page(self, text, kind=".txt"):
        (self.case.folder / "documents").mkdir(exist_ok=True)
        (self.case.folder / "documents" / f"p4{kind}").write_text(text, encoding="utf-8")
        t = self.case.tree()
        next(s for s in t["sources"] if s["id"] == "S1")["file"] = f"documents/p4{kind}"
        self.case.write_tree(t)

    def test_it_is_pointed_out_and_the_same_submit_then_goes_in(self):
        self.page(self.NEXT)
        self.says(self.SAYS)
        self.work()
        told = self.held_back()
        self.assertIn("S1: documents/p4.txt does not hold what C1 quotes from it.", told)
        self.assertIn("correct S1 --file", told)
        self.assertEqual(self.submit()["status"], "submitted")

    def test_the_next_page_of_a_register_is_pointed_out_though_it_shares_most_words(self):
        self.page(
            "No. 21. 6 Mar 1862. Sarah Hazelmott. Abode: Nether Sallow. Age: 3 months.\n"
            "No. 22. 2 May 1862. Emma Kindlecombe. Abode: Nether Sallow. Age: 19 years."
        )
        self.says("3 Sep 1861. Ada Quillfeather. Abode: Nether Sallow. Age: 3 years.")
        self.work()
        self.assertIn("S1: documents/p4.txt does not hold what C1 quotes from it.", self.held_back())

    def test_a_page_that_two_claims_quote_is_named_once(self):
        self.page(self.NEXT)
        self.says(self.SAYS)
        t = self.case.tree()
        t["claims"].append({**t["claims"][0], "id": "C9", "kind": "fact", "event": "birth", "with": "P1-father"})
        self.case.write_tree(t)
        self.work(claims=("C1", "C9"))
        self.assertEqual(self.held_back().count("does not hold what"), 1)

    def test_the_right_page_is_left_alone_whatever_the_researcher_adds_in_brackets(self):
        self.page(f"Page 23\n{self.NEXT}\n{self.SAYS}")
        self.says(
            self.SAYS + " (not the Aldersmoke, Umberfold, Tumblewick or Hobble families of Chapel Street, Scar Top)"
        )
        self.work()
        self.assertEqual(self.submit()["status"], "submitted")

    def test_a_translation_and_a_page_without_capitals_are_left_alone(self):
        russian = "№ 92. Крещена 8 марта 1857. Ада, дочь Брама и Одилии Квиллфедер. Мельничный ряд"
        for says, page in (
            (
                self.SAYS,
                "Nr. 92. Getauft den 8. März 1857. Ada, Tochter des Bram und der Odile Quillfeather. Mühlengasse",
            ),
            (self.SAYS, "no. 92. bapt. 8 mar 1857 ada d. of bram & odile quillfeather, mill row"),
            (self.SAYS, russian),
            ("Ada, Bram, Odile Quillfeather", russian),
        ):
            with self.subTest(says=says, page=page):
                self.setUp()
                self.page(page)
                self.says(says)
                self.work()
                self.assertEqual(self.submit()["status"], "submitted")

    def test_one_or_two_ordinary_words_do_not_pass_for_a_translation(self):
        for says in (
            "Ada Quillfeather, bap. 8 Mar 1857, Mill Row",
            "Ada Quillfeather, dau of Bram, 1857, Mill Row",
        ):
            with self.subTest(says=says):
                self.setUp()
                self.page(self.NEXT)
                self.says(says)
                self.work()
                self.assertIn("does not hold what C1 quotes from it", self.held_back())

    def test_too_little_to_tell_and_a_page_without_sure_words_are_left_alone(self):
        scan = small_pdf(self.NEXT).decode("ascii")
        for says, page, kind in (("Ada, a daughter", self.NEXT, ".txt"), (self.SAYS, scan, ".pdf")):
            with self.subTest(kind), stand_in():
                self.setUp()
                self.page(page, kind)
                self.says(says)
                self.work()
                self.assertEqual(self.submit()["status"], "submitted")


class SavedPages(Submitting):
    """A page the case already holds, that nobody weighed and that gives another year."""

    BRAM = "Bram Quillfeather, born 3 May 1815 at Nether Sallow."

    def setUp(self):
        super().setUp()
        self.person("P2", born="1825")

    def page(self, key, text, kind=".txt", encoding="utf-8", **more):
        (self.case.folder / "documents").mkdir(exist_ok=True)
        (self.case.folder / "documents" / f"{key}{kind}").write_bytes(text.encode(encoding))
        t = self.case.tree()
        t["sources"] = [s for s in t["sources"] if s["id"] != key]
        t["sources"].append({"id": key, "citation": f"Family list {key}", "file": f"documents/{key}{kind}", **more})
        self.case.write_tree(t)

    def fact(self, event, date):
        t = self.case.tree()
        t["claims"].append(
            {
                "id": "C9",
                "kind": "fact",
                "person": "P2",
                "event": event,
                "date": date,
                "with": "P1-father",
                "rating": "uncertain",
                "review": None,
                "summary": f"Bram, {event}",
                "reason": "",
                "evidence": [reading("Ada, daughter of Bram Quillfeather")],
            }
        )
        self.case.write_tree(t)

    def test_it_is_pointed_out_with_the_command_and_the_same_submit_then_goes_in(self):
        self.page("S4", f"Our people\n\n{self.BRAM}")
        self.work()
        said = self.held_back()
        self.assertIn("S4 has Bram Quillfeather born 1815, not 1825", said)
        self.assertIn("./kinsmith search bram quillfeather --in S4", said)
        self.assertEqual(self.submit()["status"], "submitted")

    def test_the_ways_a_family_list_writes_a_year(self):
        for text, has in (
            ("Bram Quillfeather b. 5-25-1815 Nether Sallow", "born 1815"),
            ("BRAM QUILLFEATHER (1815-1890)", "born 1815"),
            ("Bram Quillfeather was born in 1825 and died in a wreck on the lake in November 1844.", "died 1844"),
            ("Bram Quillfeather b. 1825 Nether Sallow, co. Kent d. 8-15-1880", "died 1880"),
            ("Bram Quilfeather, born 1815", "born 1815"),  # a likely other spelling
        ):
            with self.subTest(text=text):
                self.setUp()
                self.person("P2", died="1890")
                self.page("S4", text)
                self.work()
                self.assertIn(
                    f"S4 has Bram Quillfeather {has}", self.held_back().replace("Quilfeather", "Quillfeather")
                )

    def test_a_page_that_agrees_names_no_year_or_is_about_someone_else_is_left_alone(self):
        for text in (
            "Bram Quillfeather, born 1825, shoemaker",
            "Bram Quillfeather and Odile had a daughter in 1855.",
            "Bram Quillfeather, born 1700",  # a namesake of another century
            "Bram Thorne Quillfeather, born 1815",  # another middle name
            "Bram Quillfeather b. 1860 d. 1861",  # born after his own daughter
            "Bram Quillfeather married Odile, born 1815",  # her year
            "Bram Quillfeather, d. no children. Tobias, born 1815",
            "Quillfeather, born 1815",
            self.BRAM + " x" * precheck.PAGE,  # a book that names hundreds: it is there to be searched
        ):
            with self.subTest(text=text[:60]):
                self.setUp()
                self.person("P1", born="1855")
                self.page("S4", text)
                self.work()
                self.assertEqual(self.submit()["status"], "submitted")

    def test_a_page_that_is_cited_or_named_anywhere_in_the_work_is_left_alone(self):
        for where in ("research.md", "attempts.json", "judgments.json", "claim"):
            with self.subTest(where=where):
                self.setUp()
                self.page("S4", self.BRAM)
                card = self.work()
                folder = self.case.folder / "work" / card["folder"]
                if where == "research.md":
                    (folder / where).write_text((folder / where).read_text() + "S4 is a late list.\n")
                elif where == "attempts.json":
                    rows = json.loads((folder / where).read_text())
                    rows[0]["sources"] = ["S4"]
                    (folder / where).write_text(json.dumps(rows))
                elif where == "judgments.json":
                    self.reasons(card, "S4 is a late list")
                else:
                    self.edit_tree("C1", reason="Asked before: S4 is a late list")
                self.assertEqual(self.submit()["status"], "submitted")

    def test_a_page_that_a_cited_record_was_copied_from_or_to_is_left_alone(self):
        self.page("S4", self.BRAM, copy_of="S1")
        self.work()
        self.assertEqual(self.submit()["status"], "submitted")

    def test_one_line_names_the_best_three_and_weighing_one_does_not_hold_the_packet_again(self):
        for key in ("S4", "S5", "S6", "S7"):
            self.page(key, self.BRAM)
        self.page("S8", "Bram Quillfeather b. 1815 d. 1880")  # two years to weigh, so it comes first
        self.person("P2", died="1890")
        card = self.work()
        said = self.held_back()
        self.assertEqual(said.count("Saved pages"), 1)
        self.assertLess(said.index("S8 has"), said.index("S4 has"))
        self.assertIn("S5 has", said)
        self.assertNotIn("S6 has", said)
        self.assertIn("also S6, S7", said)
        self.reasons(card, "S8 is a late list")
        self.assertEqual(self.submit()["status"], "submitted")

    def test_a_page_saved_after_the_warning_holds_the_packet_back_once_more(self):
        self.page("S4", self.BRAM)
        self.work()
        self.held_back()
        self.page("S5", self.BRAM)
        self.assertIn("S5 has", self.held_back())

    def test_a_marriage_in_another_month_than_the_claim_concludes(self):
        self.fact("marriage", "1 February 1854")
        self.page("S4", "Bram Quillfeather and Odile Marrowby were married in January 1854.")
        self.work(claims=("C1", "C9"))
        self.assertIn("S4 has Bram Quillfeather married January 1854, not February 1854", self.held_back())

    def test_what_the_claim_concludes_counts_before_what_the_tree_holds(self):
        self.person("P2", died="1844")
        self.fact("death", "about 6 November 1845")
        self.page("S4", "Bram Quillfeather, died 1844")
        self.work("The tree's 1844 is a slip", claims=("C1", "C9"))
        said = self.held_back()
        self.assertIn("S4 has Bram Quillfeather died 1844, not 1845", said)
        self.assertNotIn("concludes", said)  # the reason has named the year the tree holds

    def test_a_death_year_the_claim_concludes_and_the_tree_does_not_have_is_pointed_out(self):
        self.person("P2", died="1844, Nether Sallow")
        self.fact("death", "about 6 November 1845")
        self.work(claims=("C1", "C9"))
        said = self.held_back()
        self.assertIn("C9: concludes Bram Quillfeather died about 6 November 1845, and the tree has 1844", said)
        self.assertIn("./kinsmith set P2 --died", said)
        self.assertEqual(self.submit()["status"], "submitted")

    def test_a_year_within_the_one_the_claim_concludes_needs_no_word(self):
        for tree_has, concluded in (("1845", "about 6 November 1845"), ("1811", "about 1810-1812")):
            with self.subTest(concluded=concluded):
                self.setUp()
                self.person("P2", died=tree_has)
                self.fact("death", concluded)
                self.work(claims=("C1", "C9"))
                self.assertEqual(self.submit()["status"], "submitted")

    def test_a_parent_the_tree_has_no_birth_year_for_is_still_born_before_the_child(self):
        self.person("P1", born="1855")
        t = self.case.tree()
        row = next(p for p in t["people"] if p["id"] == "P2")
        del row["born"]
        row["died"] = "1890"
        self.case.write_tree(t)
        self.page("S4", "Bram Quillfeather b. 1860 d. 1861")
        self.work()
        self.assertEqual(self.submit()["status"], "submitted")

    def test_the_command_it_gives_finds_the_place(self):
        self.person("P2", name="Bram O'Quill", aliases=[])
        self.page("S4", "Our people\n\nBram O'Quill, born 3 May 1815 at Nether Sallow.")
        self.work()
        words = re.search(r"search (.+?) --in S4", self.held_back())[1]
        self.assertIn("born 3 May 1815", index.within(self.case, words, "S4"))

    def test_the_same_words_are_pointed_out_in_every_kind_of_page_that_can_be_searched(self):
        page = f"<html><head><title>List</title></head><body><p>{self.BRAM}</p></body></html>"
        marked = "<p><a href='/bram'>Bram</a>&nbsp;<b>Quillfeather</b>, born 3 May 1815</p>"
        code = "<script>" + "var x = 1;" * (precheck.PAGE // 5) + "</script>"  # far more code than words
        long = self.BRAM + "\n" + "Nothing about anyone. " * (precheck.PAGE // 30)  # fewer letters than a book
        for label, text, kind, encoding in (
            ("plain", self.BRAM, ".txt", "utf-8"),
            ("an accent the tree does not write", self.BRAM.replace("Bram", "Br\u00e1m"), ".txt", "utf-8"),
            ("markdown", self.BRAM, ".md", "utf-8"),
            ("a saved web page", page, ".html", "utf-8"),
            ("the other ending", page, ".htm", "utf-8"),
            ("capitals in the ending", self.BRAM, ".TXT", "utf-8"),
            ("the name in tags", marked, ".html", "utf-8"),
            ("two bytes to a letter", self.BRAM, ".txt", "utf-16"),
            ("a long page of two bytes to a letter", long, ".txt", "utf-16"),
            ("a web page that is mostly code", page.replace("<body>", "<body>" + code), ".html", "utf-8"),
        ):
            with self.subTest(label):
                self.setUp()
                self.page("S4", text, kind, encoding)
                self.work()
                said = self.held_back()
                self.assertIn("S4 has Bram Quillfeather born 1815, not 1825", said)
                words = re.search(r"search (.+?) --in S4", said)[1]
                self.assertIn("1815", index.within(self.case, words, "S4"))

    @unittest.skipUnless(os.name == "posix", "the stand-in for pdftotext is a script")
    def test_the_words_inside_a_pdf_are_pointed_out_too(self):
        for label, padding in (("small", 0), ("made big by its pictures", precheck.BULKY)):
            with self.subTest(label), stand_in():
                self.setUp()
                self.page("S4", small_pdf("Our people", self.BRAM, padding=padding).decode("ascii"), ".pdf")
                self.work()
                said = self.held_back()
                self.assertIn("S4 has Bram Quillfeather born 1815, not 1825", said)
                words = re.search(r"search (.+?) --in S4", said)[1]
                self.assertIn("page 2", index.within(self.case, words, "S4"))

    def test_an_imported_tree_file_and_a_file_without_words_are_left_alone(self):
        for label, text, kind in (
            ("an imported tree", f"0 HEAD\n0 @I1@ INDI\n1 NOTE {self.BRAM}\n0 TRLR\n", ".ged"),
            ("not text", "PK\x03\x04" + self.BRAM, ".txt"),
            ("nothing in it", "", ".html"),
        ):
            with self.subTest(label):
                self.setUp()
                self.page("S4", text, kind)
                self.work()
                self.assertEqual(self.submit()["status"], "submitted")
