"""What may leave the case: the copy for relatives, the GEDCOM export, a brief, a search and an address."""

import http.client
import json
import re
import shutil
import tempfile
import time
import unicodedata
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import quote, quote_plus

from kinsmith import fetch, gedcom, interview, privacy, site, steps
from kinsmith.board import Board
from kinsmith.case import Case, Refused, new_entries
from tests import test_steps
from tests.family import told
from tests.test_case import attempt
from tests.test_cli import run
from tests.test_fetch import Web

# Every text names or dates someone living: Ilse (born 3 March 1961) or Elizabeth Anne.
AWKWARD = (
    "Bram is survived by daughters Ilse of 12 Elm Street",
    "A neighbour, Liz Quillfeather, signed",
    "Ask I. Quillfeather about it",
    "his daughter, a nurse born 3/3/1961, at 12 Elm Street",
    "christened 03.03.1961",
    "registered 1961-03-03",
    "born March 3rd, 1961",
    "born the 3rd of March 1961",
    "born 3 III 1961",
    "born 3/3/61",
)
NEEDLES = ("Ilse", "Elm Street", "Liz ", "I. Quillfeather", "1961", "3/3/61")


def person(key, name, life="deceased", **more):
    return dict({"id": key, "name": name, "aliases": [], "life": life}, **more)


def reading(source, says, access="original"):
    return {"source": source, "where": "p. 4", "says": says, "stance": "supports", "access": access}


def link(key, child, parent, role, *readings, **more):
    row = {"id": key, "kind": "parent", "person": child, "other": parent, "role": role, "rating": "uncertain"}
    return dict(
        row, review=None, summary=f"{parent} is the {role} of {child}", reason="", evidence=list(readings), **more
    )


def fact(key, who, summary, *readings, **more):
    row = {"id": key, "kind": "fact", "person": who, "rating": "uncertain", "review": None, "summary": summary}
    return dict(row, reason="", evidence=list(readings), **more)


def family():
    """Ada and her forebears are long dead. Ilse and Elizabeth are living."""
    return {
        "format": 1,
        "title": "Invented family",
        "root": "P1",
        "people": [
            person("P1", "Ada Quillfeather", born="4 March 1889, Nether Sallow", died="1950"),
            person("P2", "Bram Quillfeather", born="1860", died="1931"),
            person("P3", "Odile Marrowby", born="1862", died="1930"),
            person("P4", "Ilse Quillfeather", "living", born="3 March 1961, Leeds"),
            person("P5", "Elizabeth Anne Quillfeather", "living"),
        ],
        "sources": [{"id": "S1", "citation": "Nether Sallow baptisms, 1850-1899"}],
        "claims": [
            link("C1", "P1", "P2", "father", reading("S1", "Ada, daughter of Bram Quillfeather, shoemaker")),
            link("C2", "P1", "P3", "mother", reading("S1", "mother Odile")),
        ],
    }


class Folder(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name).resolve()
        self.folders = 0

    def case_with(self, value):
        self.case = Case.create(self.temp / "mine", "Mine", "Ada Quillfeather")
        self.case.write_tree(value)
        self.board = Board(self.case)
        return self.case

    def copy(self, let=()):
        """Every file of a fresh copy for relatives, run together."""
        self.folders += 1
        folder = self.temp / f"copy-{self.folders}"
        screen = privacy.Screen(self.case.valid_tree(), let=let)
        site.share(self.case, self.board, folder, screen)
        return (folder / "data.js").read_text(encoding="utf-8")

    def export(self, let=()):
        tree = self.case.valid_tree()
        text = gedcom.dump(tree, screen=privacy.Screen(tree, let=let))
        return re.sub(r"\n\d+ CONC ", "", text)  # a name cut over two lines is still a name


class OneFilter(Folder):
    def family(self):
        value = family()
        value["people"].append(person("P6", "Mother of Ilse Quillfeather", born="1835"))
        value["claims"].append(link("C3", "P2", "P6", "mother", reading("S1", "son of the widow")))
        value["claims"] += [
            fact(f"C{10 + n}", "P2", text, reading("S1", text), **{"with": "P1-father"}, event="other")
            for n, text in enumerate(AWKWARD)
        ]
        self.case_with(value)
        interview.answer(self.board, "tree-file", {}, unknown=True)
        interview.answer(self.board, "P1", {"born": "4 March 1889, Nether Sallow"})

    def briefs(self):
        found = steps.next_steps(self.case, self.board, 6)["steps"]
        return "\n".join(step["brief"] + told(self, step) for step in found if "brief" in step)

    def test_the_copy_the_export_and_the_briefs_hide_the_same_texts(self):
        self.family()
        sinks = {"copy": self.copy(let=["S1"]), "export": self.export(let=["S1"]), "briefs": self.briefs()}
        for name, text in sinks.items():
            self.assertIn("shoemaker" if name != "briefs" else "Bram Quillfeather", text, name)
            # the copy and the export leave the words out and say so once; a brief marks each place
            self.assertIn(privacy.WITHHELD if name == "briefs" else privacy.PARTLY, text, name)
            for needle in NEEDLES:
                with self.subTest(sink=name, needle=needle):
                    self.assertNotIn(needle, text)

    def test_a_living_date_is_found_however_it_is_written(self):
        hidden = privacy.Screen(family()).hidden
        for text in AWKWARD[3:] + ("in March 1961", "3.3.1961", "Mar. 3 1961", "1961/03/03"):
            with self.subTest(text=text):
                self.assertEqual(hidden.text(text), privacy.WITHHELD)
        for text in ("4/3/1961", "3 March 1861", "page 3/3, entry 1961", "March 1860"):
            with self.subTest(text=text):
                self.assertEqual(hidden.text(text), text)

    def test_what_the_owner_said_and_earlier_searches_are_filtered_in_a_brief(self):
        self.family()
        need = self.board.add_need("ask", "P1-father", "Ask Ilse Quillfeather's cousin", "They knew him")
        self.board.need_done(need["id"], note="Ilse says ask at 12 Elm Street")
        briefs = self.briefs()
        self.assertIn("The owner answered", briefs)
        self.assertNotIn("Ilse", briefs)


class InABrief(Folder):
    """Somebody living beside somebody dead who bore the same first name, in every text an agent is given."""

    SITE = "https://records.example"
    # The living person as the tree writes them and as a text does, and the dead one
    FAMILIES = (
        ("Ilse Quillfeather", "Ilse Quillfeather", "Ilse Marrowby"),
        ("Yuri Shchegloperov", "Юрий Щеглоперов", "Yuri Marrowby"),
        ("Юрий Щеглоперов", "Yuri Shchegloperov", "Юрий Павлов"),
    )

    @classmethod
    def ways(cls, name):
        """Addresses that name somebody."""
        first, last = map(quote, name.split())
        twice = quote(quote(f"given={name.split()[0]}&surname={name.split()[1]}", safe=""), safe="")
        return (
            f"{cls.SITE}/?given={first}&surname={last}",
            f"{cls.SITE}/?surname={last}&given={first}",
            f"{cls.SITE}/?given={first}&born=1990&surname={last}",
            f"{cls.SITE}/?given={first}&amp;surname={last}",
            f"{cls.SITE}/?q={first}+{last}",
            f"{cls.SITE}/?q={first}%20{last}",
            f"{cls.SITE}/?q={quote(quote(name))}",
            f"{cls.SITE}/?next={twice}",
            f"{cls.SITE}/people/{last}/{first}",
            f"{cls.SITE}/{last}/tree/{first}",
            f"{cls.SITE}/people/{quote(name.replace(' ', '').lower())}",
        )

    def tree(self, living, dead):
        value = family()
        for forebear in value["people"][:2]:  # the surname alone says nothing either: the dead bear it too
            forebear["name"] = f"{forebear['name'].split()[0]} {living.split()[1]}"
        value["people"][3]["name"] = living
        value["people"].append(person("P6", dead, born="1835", died="1901"))
        return value

    def asked(self, survey="skip"):
        """The interview is over, and research is next unless a survey is wanted."""
        interview.answer(self.board, "tree-file", {}, unknown=True)
        interview.answer(self.board, "P1", {"born": "4 March 1889, Nether Sallow"})
        if survey and self.board.survey()["status"] == "ready":
            self.board.set_survey(survey, "owner")

    def test_no_address_shows_who_is_living(self):
        for living, written, dead in self.FAMILIES:
            hidden = privacy.for_brief(self.tree(living, dead))
            for address in self.ways(written):
                with self.subTest(living=ascii(living), address=address):
                    self.assertEqual(hidden.text(f"The tree at {address}, read in May"), privacy.WITHHELD)
        hidden = privacy.for_brief(self.tree("Zélie Quillfeather", "Zélie Marrowby"))
        for address in ("/?q=Z%E9lie%20Quillfeather", "/?given=Z&surname=Quillfeather"):  # an old encoding, an initial
            self.assertEqual(hidden.text(address), privacy.WITHHELD, address)

    def test_an_address_of_the_dead_is_shown(self):
        for living, _, dead in self.FAMILIES:
            hidden = privacy.for_brief(self.tree(living, dead))
            for name in (dead, f"Bram {living.split()[1]}", "Odile Marrowby"):
                for address in self.ways(name):
                    with self.subTest(living=ascii(living), address=address):
                        self.assertEqual(hidden.text(address), address)
        text = f"Ilse Marrowby kept the letters of Bram Quillfeather, {self.SITE}/?i=1&surname=Quillfeather"
        self.assertEqual(privacy.for_brief(self.tree("Ilse Quillfeather", "Ilse Marrowby")).text(text), text)

    def test_a_dead_man_whose_living_grandson_bears_his_whole_name_is_still_the_one_to_research(self):
        value = self.tree("Ada Quillfeather", "Ilse Marrowby")
        links = self.ways("Ada Quillfeather")
        value["people"][0]["cited"] = list(links[:5])
        value["claims"][0]["summary"] = f"Bram is the father of Ada Quillfeather, {links[0]}"
        self.case_with(value)
        self.asked()
        (step,) = steps.next_steps(self.case, self.board)["steps"]
        for said in (
            "Question P1-father: Was Bram Quillfeather the father of Ada Quillfeather?",
            "- P1 Ada Quillfeather, ",
            f"- C1 (uncertain): {value['claims'][0]['summary']}",
            *(f"- P1: {link}" for link in links[:5]),
        ):
            self.assertIn(said, told(self, step))
        self.assertNotIn(privacy.WITHHELD, told(self, step))
        for key in ("P1-father", "P1", "C1"):
            out = run("--case", str(self.case.folder), "brief", key)[1]
            self.assertIn("Ada Quillfeather", json.loads(out)["about"]["label"])
            self.assertNotIn(privacy.WITHHELD, out)

    def test_what_brief_prints_names_nobody_living_whatever_is_asked_for(self):
        for said in ("Ilse Quillfeather told us", self.ways("Ilse Quillfeather")[0]):
            value = self.tree("Ilse Quillfeather", "Ilse Marrowby")
            value["sources"] = [{"id": "S1", "citation": said, "url": said}, {"id": "S2", "citation": "A register"}]
            read = dict(reading("S1", said), where=said)
            value["claims"] = [
                link("C1", "P1", "P2", "father", read),
                link("C2", "P1", "P3", "mother", read, reading("S2", "Odile, her mother")),
                fact("C3", "P1", said, read, event="other", place=said),
            ]
            value["claims"][0].update(summary=said, reason=said)
            self.case_with(value)
            row = dict(attempt(), claims=["C1"], sources=["S1"], query=said, finding=said, locator=said)
            self.case.write_log(new_entries([], [row], value, "P1-father", "f" * 64, "2026-01-02"))
            for key in ("P1-father", "P1-mother", "C3", "P1", "C1", "S1", "R1", "P4"):
                with self.subTest(said=said, key=key):
                    code, out, err = run("--case", str(self.case.folder), "brief", key)
                    self.assertEqual((code, err), (0, ""))
                    self.assertNotRegex(out, "Ilse|surname=Quillfeather")
                    self.assertTrue(json.loads(out)["claims"] or key == "P4")
            self.assertIn("Odile, her mother", run("--case", str(self.case.folder), "brief", "C2")[1])
            shutil.rmtree(self.case.folder)

    def test_what_the_reviewer_wrote_and_what_the_owner_is_asked_for_name_nobody_living(self):
        said = self.ways("Ilse Quillfeather")[0]
        self.case_with(self.tree("Ilse Quillfeather", "Ilse Marrowby"))
        self.asked()
        card = test_steps.Setup.research(self, steps.next_steps(self.case, self.board)["steps"][0])
        asked = f"Cite entry 14, which names Bram. Leave out what Ilse Quillfeather wrote, at {said}, and give the year"
        self.board.review("P1-father", "lou", "return", card["signature"], "Opened p. 4", asked)
        self.board.add_need("ask", "P1-father", said, "It may say")
        letter = self.board.add_need("ask", "P1-father", "The letter", "It may say")
        (self.case.folder / "documents" / "Ilse Quillfeather.txt").write_text("Dear Bram\n")
        self.board.need_done(letter["id"], file="documents/Ilse Quillfeather.txt")
        brief = told(self, steps.next_steps(self.case, self.board)["steps"][0])
        name = privacy.SOMEONE  # nothing but the name goes, or nobody can do what the reviewer asked
        address = f"{self.SITE}/?given={name}"
        left = f"lou: Cite entry 14, which names Bram. Leave out what {name} wrote, at {address}, and give the year"
        for line in (
            f"Correct this first:\n- {left}",
            f"still open:\n- {privacy.WITHHELD}",
            f"The owner answered: The letter Saved as {privacy.WITHHELD}.",
        ):
            self.assertIn(line, brief)
        taken = run("--case", str(self.case.folder), "take", "P1-father", "--agent", "kit")[1]
        self.assertEqual(json.loads(taken)["sent_back"], left)
        self.assertNotRegex(brief + taken, "Ilse|surname=Quillfeather")

    def test_the_only_records_to_read_do_not_name_somebody_added_since(self):
        value = dict(self.tree("Ilse Quillfeather", "Ilse Marrowby"), only="The letters of Ilse Quillfeather")
        self.case_with(value)
        self.asked()
        brief = told(self, steps.next_steps(self.case, self.board)["steps"][0])
        self.assertIn(f"These are the only records: {privacy.WITHHELD}. Do not search anywhere else", brief)
        self.assertNotIn("Ilse", brief)

    def test_the_survey_is_told_of_nobody_living(self):
        for said in ("Ilse Quillfeather's farm", self.ways("Ilse Quillfeather")[0]):
            value = self.tree("Ilse Quillfeather", "Ilse Marrowby")
            value["people"][1]["born"] = f"1860, {said}"
            self.case_with(value)
            self.asked(survey=None)
            (step,) = steps.next_steps(self.case, self.board)["steps"]
            self.assertEqual(step["do"], "survey")
            self.assertIn("- P2 Bram Quillfeather, ", told(self, step))
            self.assertNotRegex(told(self, step), "Ilse|surname=Quillfeather")
            shutil.rmtree(self.case.folder)


class ALongerName(Folder):
    """Somebody dead whose whole name holds that of somebody living: Bram Corin, and his grandson Corin."""

    asked = InABrief.asked
    DEAD, LIVING = "Bram Corin Quillfeather", "Corin Quillfeather"
    PAIRS = (
        (DEAD, LIVING),
        (DEAD, DEAD),  # the grandson bears all three
        (f"{DEAD}, miller", LIVING),
        (f"{DEAD}, Jr.", LIVING),
        ("Bram C. Quillfeather", LIVING),
        ("Johann Quillfeather", "Ann Quillfeather"),  # her name is in the letters of his
        ("Юрий Борис Щеглоперов", "Boris Shchegloperov"),
        ("Yuri Boris Shchegloperov", "Борис Щеглоперов"),
    )

    def pair(self, dead=DEAD, living=LIVING):
        value = family()
        value["people"][0]["name"], value["people"][3]["name"] = dead, living
        value["claims"][0]["summary"] = f"Bram Quillfeather is the father of {dead}"
        value["claims"][1]["summary"] = f"Odile Marrowby is the mother of {dead}"
        return value

    def test_wherever_the_dead_are_named_whole_the_name_stands(self):
        for dead, living in self.PAIRS:
            hidden = privacy.for_brief(self.pair(dead, living))
            with self.subTest(dead=ascii(dead), living=ascii(living)):
                for title in (dead, f"Who was the father of {dead}?", f"Was {dead} the father of Ada Quillfeather?"):
                    self.assertEqual(hidden.name(title), title)
                for text in (
                    f"Bram Quillfeather is the father of {dead}",
                    f"The will of {dead}",
                    f"{dead}\u2019s will, and {dead}'s farm",
                    f"See https://records.example/?q={quote(dead)}",
                ):
                    self.assertEqual(hidden.text(text), text)
        hidden = privacy.for_brief(self.pair())
        for text in (self.DEAD.upper(), self.DEAD.replace(" ", "\n")):  # as records and long lines have it
            self.assertEqual(hidden.text(text), text)
        for dead, text in (
            (f"{self.DEAD}, miller", f"The will of {self.DEAD}"),
            (self.DEAD, f"https://records.example/?q={quote_plus(self.DEAD)}&born=1889"),
            (f"Zélie {self.LIVING}", unicodedata.normalize("NFD", f"Zélie {self.LIVING}")),
        ):
            self.assertEqual(privacy.for_brief(self.pair(dead)).text(text), text)

    def test_the_living_name_is_held_back_wherever_it_stands_by_itself(self):
        hidden = privacy.for_brief(self.pair())
        for text in (
            self.LIVING,
            "Quillfeather, Corin",
            "C. Quillfeather",
            f"{self.DEAD}, grandfather of {self.LIVING}",
            f"{self.LIVING} buried {self.DEAD}",
            f"Bram, {self.LIVING}",
            f"Bram and {self.LIVING}",
            f"Bram / {self.LIVING}",
            f"{self.DEAD} III of Leeds",  # the third is not the first
            f"{self.DEAD}, Jr.",
            f"{self.DEAD}-Marsh",
            "Obram Corin Quillfeather",
            "Bram C. Quillfeather",  # not as the tree has it, unless it is recorded as another spelling
            "https://records.example/?given=Bram+Corin&surname=Quillfeather",
            f"https://records.example/{quote(self.DEAD)}/{quote(self.LIVING)}",
        ):
            with self.subTest(text=text):
                self.assertEqual(hidden.text(text), privacy.WITHHELD)
        longer = privacy.for_brief(self.pair(living=f"Odile {self.DEAD}"))
        self.assertEqual(longer.text(f"Odile {self.DEAD}, a nurse"), privacy.WITHHELD, "his name stands inside hers")

    def test_a_name_that_says_who_is_living_is_still_withheld(self):
        for dead in (
            f"Mother of {self.LIVING}",
            f"{self.LIVING}'s mother",
            f"Mrs {self.LIVING}",
            f"Widow {self.LIVING}",
            f"Bram and {self.LIVING}",
            f"Bram & {self.LIVING}",
            f"Bram - {self.LIVING}",
            f"{self.LIVING}'s nurse",
            f"Bram Quillfeather, {self.LIVING}",
            f"{self.DEAD} ({self.LIVING})",
            f"Bram, father of {self.LIVING}",
            f"Bram (or {self.LIVING})",
        ):
            with self.subTest(dead=dead):
                hidden = privacy.for_brief(self.pair(dead))
                self.assertEqual(hidden.name(dead), privacy.UNNAMED)
                self.assertEqual(hidden.text(f"The will of {dead}"), privacy.WITHHELD)

    def test_another_spelling_of_the_dead_counts_like_the_name(self):
        value = self.pair()
        value["people"][0]["aliases"] = ["Bram C. Quillfeather", f"Husband of {self.LIVING}"]
        hidden = privacy.for_brief(value)
        self.assertEqual(hidden.text("Bram C. Quillfeather, a miller"), "Bram C. Quillfeather, a miller")
        self.assertEqual(privacy.reworded(value, hidden)["people"][0]["aliases"], ["Bram C. Quillfeather"])

    def test_the_copy_for_relatives_is_as_strict_as_before(self):
        self.assertEqual(privacy.Screen(self.pair()).hidden.name(self.DEAD), privacy.UNNAMED)

    def test_only_the_words_that_name_the_living_are_cut_from_what_a_reviewer_reads(self):
        hidden, someone = privacy.for_brief(self.pair()), privacy.SOMEONE
        for text, left in (
            (self.LIVING, someone),
            (f"{self.LIVING} buried {self.DEAD}", f"{someone} buried {self.DEAD}"),
            (f"{self.DEAD}, then Corin\nQuillfeather.", f"{self.DEAD}, then {someone}."),
            ("Quillfeather, C. signed it", f"{someone} signed it"),
            ("Elizabeth Anne Quillfeather, Corin Marsh", f"{someone}, Corin Marsh"),  # her first name was enough
            ("Bram Anne Quillfeather", f"Bram {someone}"),
            ("Elizabeth\nElizabeth, a nurse", f"{someone}, a nurse"),
            ("born 3/3/1961, at Leeds", f"born {someone}, at Leeds"),
            ("/?given=%43orin&surname=Quillfeather&page=3", f"/?given={someone}&page=3"),
            (f"{self.DEAD.upper()}, miller", f"{self.DEAD.upper()}, miller"),
            ("", ""),
        ):
            with self.subTest(text=text):
                self.assertEqual(hidden.part(text), left)
        hidden = privacy.for_brief(self.pair("Odile Vane", living=self.DEAD))  # others who are dead bore "Bram" too
        self.assertEqual(hidden.part(f"Ask {self.DEAD} for it"), f"Ask {someone} for it")
        value = self.pair(living="Someone Living")
        self.assertEqual(privacy.for_brief(value).part("Someone Living told us"), privacy.WITHHELD, "and it ends")

    def test_a_cut_takes_nothing_from_the_name_of_somebody_dead_beside_it(self):
        value, someone = self.pair(), privacy.SOMEONE
        for key, name in (("P7", "Odile Quillfeather"), ("P8", "Corin Marsh"), ("P9", f"{self.LIVING} Marsh")):
            value["people"].append(person(key, name, "deceased"))
        hidden = privacy.for_brief(value)
        for text, left in (
            (f"Odile Quillfeather, {self.LIVING}, {self.DEAD}", f"Odile Quillfeather, {someone}, {self.DEAD}"),
            (f"Odile Quillfeather\n{self.LIVING}\nCorin Marsh", f"Odile Quillfeather\n{someone}\nCorin Marsh"),
            ("Odile Quillfeather, Corin her son", f"Odile Quillfeather, {someone} her son"),
            (f"{self.LIVING} Marsh, aunt of {self.LIVING}", f"{self.LIVING} Marsh, aunt of {someone}"),
            ("Quillfeather, Corin Marsh", f"{someone}, Corin Marsh"),
            ("Odile Quillfeather, Corin Marsh", "Odile Quillfeather, Corin Marsh"),  # two of the dead, side by side
            ("Odile Quillfeather \n Corin Marsh", "Odile Quillfeather \n Corin Marsh"),
            (f"Corin, {self.DEAD}, Quillfeather", f"Corin, {self.DEAD}, Quillfeather"),
        ):
            with self.subTest(text=text):
                self.assertEqual(hidden.part(text), left)

    def test_every_brief_says_whom_to_research(self):
        self.case_with(self.pair())
        self.asked(survey=None)
        survey = told(self, steps.next_steps(self.case, self.board)["steps"][0])
        self.board.set_survey("skip", "owner")
        found = steps.next_steps(self.case, self.board)
        brief = told(self, found["steps"][0])
        self.assertIn(f"Was Bram Quillfeather the father of {self.DEAD}?", found["say"])
        self.assertIn(f"Question P1-father: Was Bram Quillfeather the father of {self.DEAD}?", brief)
        self.assertIn(f"- P1 {self.DEAD}, born", brief)
        self.assertIn(f"- C1 (uncertain): Bram Quillfeather is the father of {self.DEAD}", brief)
        shown = [json.loads(self.at("brief", key))["about"]["label"] for key in ("P1", "C1", "P1-father")]
        self.assertTrue(all(self.DEAD in label for label in shown), shown)
        for text in (survey, brief, *(self.at("brief", key) for key in ("P1", "C1", "P1-father"))):
            self.assertNotRegex(text, f"{privacy.UNNAMED}|{privacy.WITHHELD}")

    def at(self, *args):
        code, out, err = run("--case", str(self.case.folder), *args)
        self.assertEqual((code, err), (0, ""), out)
        return out

    def handed_in(self):
        """A question whose record, reason, notes and search all name the dead man and the living one."""
        both, value = f"{self.DEAD}, says his grandson {self.LIVING}", self.pair()
        value["sources"][0].update(citation=f"The will of {both}", file=f"documents/{self.LIVING}.txt")
        value["claims"][0].update(summary=f"Bram is the father of {both}", evidence=[reading("S1", f"I, {both}, 1950")])
        self.case_with(value)
        (self.case.folder / "documents" / f"{self.LIVING}.txt").write_text(
            "The will of a miller. He leaves his mill to a cousin.\n"
        )
        self.asked()
        card = self.board.take("kit", "P1-father")
        folder = self.case.folder / "work" / card["folder"]
        rows = json.loads((folder / "attempts.json").read_text())[:1]
        rows[0].update(query=self.DEAD, locator="p. 1", finding=f"It names {both}", alternative="None", limit="None")
        rows[0].update(next="x", read="original", result="found", check="Plain", sources=["S1"])
        (folder / "attempts.json").write_text(json.dumps(rows))
        votes = {key: {"rating": "uncertain", "reason": f"By the will of {both}"} for key in card["claims"]}
        votes["C1"]["rating"] = "probable"
        (folder / "judgments.json").write_text(json.dumps(votes))
        (folder / "research.md").write_text(f"Read the will.\nIt is that of {both}.\nHe was a miller.\n")
        with self.assertRaises(
            Refused
        ) as held:  # the page saved does not hold those words: the warning goes in with the packet
            self.board.submit("P1-father", "kit")
        self.board.submit("P1-father", "kit")
        return str(held.exception)

    def test_what_submit_holds_back_leaves_the_living_name_out_of_a_file_name(self):
        said = self.handed_in()
        self.assertIn(f"S1: documents/{privacy.SOMEONE}.txt does not hold what C1 quotes from it.", said)
        self.assertIn("tree.json", said)  # where the file's own name is to be found
        self.assertNotIn("Corin", said.replace(self.DEAD, ""))

    def test_a_packet_leaves_out_the_living_name_and_nothing_else(self):
        self.handed_in()
        packet, more = (json.loads(self.at("packet", "P1-father", *part)) for part in ((), ("--conclusions",)))
        both = f"{self.DEAD}, says his grandson {privacy.SOMEONE}"
        (first,) = packet["claims"]
        self.assertEqual(packet["question"], f"Was Bram Quillfeather the father of {self.DEAD}?")
        self.assertEqual(first["summary"], f"Bram is the father of {both}")
        self.assertEqual(first["person"], f"P1 {self.DEAD}, born 4 March 1889, Nether Sallow, died 1950")
        self.assertEqual(first["evidence"][0]["says"], f"I, {both}, 1950")
        self.assertEqual(first["evidence"][0]["source"], f"S1 The will of {both}")
        self.assertEqual(packet["fingerprint"], self.board.card("P1-father")["signature"])
        self.assertEqual(more["judgments"]["C1"]["reason"], f"By the will of {both}")
        self.assertEqual(more["notes"], f"Read the will.\nIt is that of {both}.\nHe was a miller.\n")
        self.assertEqual(more["searches"][0]["query"], self.DEAD)
        self.assertEqual(more["searches"][0]["finding"], f"It names {both}")
        warned = f"S1: documents/{privacy.SOMEONE}.txt does not hold what C1 quotes from it."
        self.assertIn(warned, " ".join(packet["warnings"]))
        self.assertIn("tree.json", packet["left_out"])  # the file's own name is cut, and has to be found
        whole = json.dumps([packet, more]).replace(self.DEAD, "")
        self.assertNotRegex(whole, "Corin|1961")

    def test_a_packet_that_names_nobody_living_is_shown_as_it_is(self):
        value = family()
        self.case_with(value)
        self.asked()
        test_steps.Setup.research(self, steps.next_steps(self.case, self.board)["steps"][0])
        packet = json.loads(self.at("packet", "P1-father"))
        self.assertNotIn("left_out", packet)
        self.assertEqual(packet["records"], value["sources"])
        self.assertEqual(packet["claims"][0]["evidence"][0]["says"], value["claims"][0]["evidence"][0]["says"])
        self.assertNotIn(privacy.SOMEONE, json.dumps(packet))

    def test_a_plan_names_nobody_living(self):
        value = dict(self.pair(), only=f"The letters of {self.LIVING}")
        value["claims"].append(fact("C3", "P1", f"{self.LIVING} was at {self.DEAD}'s mill", event="other"))
        self.case_with(value)
        self.asked()
        self.board.take("kit", "P1-father")
        self.board.release("P1-father", "kit", f"{self.LIVING} has the will of {self.DEAD}")
        plan = self.at("plan", "P1-father")
        self.assertIn(f"P1-father: Was Bram Quillfeather the father of {self.DEAD}?\nReady. ", plan)
        self.assertIn(f"{privacy.SOMEONE} has the will of {self.DEAD}", plan)
        for text in (plan, self.at("plan", "C3")):
            self.assertNotIn(self.LIVING, text.replace(self.DEAD, ""))

    def test_what_is_taken_back_is_told_without_the_living_name(self):
        self.handed_in()
        self.board.review("P1-father", "lou", "pass", self.board.card("P1-father")["signature"], "S1", "Agrees")
        self.board.accept("P1-father")
        told = json.loads(self.at("correct", "S1", "--citation", "The will"))["taken_back"]
        self.assertIn(f"C1 (Bram is the father of {self.DEAD}, says his grandson {privacy.SOMEONE})", told[0])
        self.assertNotIn(self.LIVING, " ".join(told).replace(self.DEAD, ""))


class AllOfAName(Folder):
    """ "The Ashgroves" are those named Ashgrove: hidden where the surname is."""

    def told(self, text, *people):
        """What a brief and the copy for relatives make of a text."""
        value = family()
        value["people"] += [person(f"P{n}", *who) for n, who in enumerate(people, 6)]
        return [hidden.text(text) for hidden in (privacy.for_brief(value), privacy.Screen(value).hidden)]

    def test_a_living_persons_surname_is_hidden_in_the_plural_and_the_possessive(self):
        names = ("Zephyrine Ashgrove", "Jory Fox", "Jory Jones", "Jory Finch", "Jory Holtz")
        names += ("Living Marsh", "Vane")  # of these two, only the surname is known
        living = [(name, "living") for name in names]
        for said in (
            "the Ashgroves",
            "the Ashgroves' mill",
            "Ashgrove's mill",
            "ASHGROVES",
            "the Foxes",
            "the Joneses",
            "the Finches",
            "the Holtzes",
            "the Marshes",
            "the Vanes",
        ):
            with self.subTest(said=said):
                self.assertEqual(self.told(f"miller at Whitby for {said}", *living), [privacy.WITHHELD] * 2)

    def test_where_somebody_dead_bears_it_nothing_is_hidden(self):
        for living, dead, text in (
            ("Zephyrine Ashgrove", "Jory Ashgrove", "miller for the Ashgroves"),
            ("Zephyrine Robert", "Jory Roberts", "Jory Roberts, miller"),  # another surname, and he is dead
            ("Living Robert", "Jory Roberts", "Jory Roberts, miller"),
        ):
            with self.subTest(living=living):
                self.assertEqual(self.told(text, (living, "living"), (dead, "deceased")), [text] * 2)

    def test_only_a_surname_has_a_plural(self):
        text = "Mr Williams, the miller"
        self.assertEqual(self.told(text, ("William Ashgrove", "living")), [text] * 2)

    def test_the_copy_for_relatives_leaves_it_out(self):
        value = family()
        value["people"].append(person("P6", "Zephyrine Ashgrove", "living"))
        value["claims"][0]["summary"] = "Bram, miller at Whitby for the Ashgroves, is the father of Ada"
        self.case_with(value)
        self.assertNotIn("Ashgrove", self.copy())


class ShortWords(unittest.TestCase):
    """ "b. 1860" says when Silas was born. It is not Barbara, who is living."""

    LIVING = (
        ("Barbara Quillfeather", "Colin Quillfeather", "David Quillfeather", "Mark Quillfeather", "Nora Quillfeather"),
        ("Zephyrine B. Quillfeather", "Zephyrine C. Quillfeather", "Zephyrine D. Quillfeather", "Jory M. Quillfeather"),
    )
    OF_THE_DEAD = (
        "Silas Quillfeather, b. 1860 at Leeds, d. 1930",
        "Silas Quillfeather, d. 1930",
        "Silas Quillfeather, m. 1885",
        "Silas Quillfeather, c. 1860",
        "Silas Quillfeather, bap. 1860, bur. 1930",
        "Silas Quillfeather, bur. 1930",
        "Silas Quillfeather, b 1860",
        "Silas Quillfeather d 1930",
        "Silas Quillfeather,\nb.1860",
        "Silas Quillfeather (d. 1930)",
        "Quillfeather, b. 1860",
        "Silas Quillfeather, b. 3 March 1860",
        "Silas Quillfeather, b. 3 March",
        "Silas Quillfeather, m. June 3rd, 1885",
        "Silas Quillfeather, b. 3/3/1860",
        "Silas Quillfeather, b. 3 III 1860",
        "Silas Quillfeather, b. about 1860",
        "Silas Quillfeather, b. c. 1860",
        "Silas Quillfeather, b. [1860]",
        "Silas Quillfeather, d. aged 70",
        "Silas Quillfeather, d. young",
        "Silas Quillfeather, b. & d. 1860",
        "Silas Quillfeather, m. to Odile Marrowby",
        "Silas Quillfeather, b. in Leeds",
        "Silas Quillfeather, b. Leeds, 1860",
        "Silas Quillfeather, m. Odile Marrowby 1885",
        "S. T. QUILLFEATHER, B. 1860, D. 1930",
        "SILAS QUILLFEATHER, D. 1930",
        "Silas Quillfeather, D. 1930",
    )
    OF_THE_LIVING = (
        "Quillfeather, B.",
        "Quillfeather, B. of Leeds",
        "Quillfeather, b. of Leeds",
        "Quillfeather, B. 1961",
        "QUILLFEATHER, B. 1961",
        "quillfeather, b. 1961",
        "Mother of Quillfeather, B. 1961",
        "Quillfeather, B. 1875 Elm Street",
        "Quillfeather, B. and D.",
        "Silas Quillfeather, B. Quillfeather 1930",
        "Odile Marrowby, b. Quillfeather",
        "B. Quillfeather 1930",
    )

    def trees(self):
        for names in self.LIVING:
            value = family()
            value["people"][3]["name"] = names[0]
            value["people"] += [person("P20", "Silas Quillfeather"), person("P21", "Mother of Barbara Quillfeather")]
            value["people"] += [person(f"P{n}", name, "living") for n, name in enumerate(names[1:], 22)]
            yield names[0], value

    def test_a_short_word_before_a_date_or_a_place_names_nobody(self):
        for living, value in self.trees():
            brief, copy = privacy.for_brief(value), privacy.Screen(value).hidden
            for text in self.OF_THE_DEAD:
                with self.subTest(living=living, text=text):
                    self.assertEqual([brief.text(text), brief.part(text), copy.text(text)], [text] * 3)

    def test_an_initial_is_still_one_where_nothing_says_that_it_is_not(self):
        for living, value in self.trees():
            brief, copy = privacy.for_brief(value), privacy.Screen(value).hidden
            for text in self.OF_THE_LIVING:
                with self.subTest(living=living, text=text):
                    self.assertEqual([brief.text(text), copy.text(text)], [privacy.WITHHELD] * 2)
                    self.assertIn(privacy.SOMEONE, brief.part(text))
        address = "https://records.example/?surname=Quillfeather&given=b&year=1860"  # it says that this is a name
        for text in (address, "Quillfeather b Leeds"):
            self.assertEqual(brief.text(text), privacy.WITHHELD)
        for name, shown in (("Quillfeather D", privacy.UNNAMED), ("Silas Quillfeather, d. 1930",) * 2):
            self.assertEqual(brief.name(name), shown)  # somebody dead who is recorded so
        value["people"][3]["name"] = "Barbara van Quillfeather"
        value["people"] += [person("P30", "van Marrowby"), person("P31", "Mrs Silas Quillfeather")]
        for text in ("van Quillfeather, B. 1961", "Mrs Quillfeather, B. 1961"):  # neither is a first name
            self.assertEqual(privacy.for_brief(value).text(text), privacy.WITHHELD)

    def test_it_is_the_same_in_the_other_alphabet(self):
        value = family()
        value["people"][3]["name"] = "Борис Щеглоперов"
        value["people"].append(person("P20", "Сила Щеглоперов"))
        hidden, people = privacy.for_brief(value), privacy.living_people(value)
        for text, shown in (("Shchegloperov, b. 1860", True), ("Shchegloperov, B. 1961", False)):
            with self.subTest(text=text):
                self.assertEqual((hidden.text(text) == text, privacy.named(text, people) is None), (shown, shown))

    def test_a_reviewer_can_tell_a_birth_from_a_death_beside_somebody_living(self):
        for living, value in self.trees():
            with self.subTest(living=living):
                said = "Silas Quillfeather, b. 1860, m. 1885, told by {0}; Odile Quillfeather, d. 1930, by {0}"
                left = privacy.for_brief(value).part(said.format(living.split()[0]))
                self.assertEqual(left, said.format(privacy.SOMEONE))

    def test_a_date_of_somebody_living_is_still_hidden(self):
        for _, value in self.trees():
            value["people"][3]["born"] = "3 March 1961"
            for text in (
                "Quillfeather, b. 3 March 1961",
                "Quillfeather, b. March 1961",
                "Silas Quillfeather, B. 3/3/1961",
            ):
                with self.subTest(text=text):
                    self.assertEqual(privacy.for_brief(value).text(text), privacy.WITHHELD)
            left = privacy.for_brief(value).part("Quillfeather, b. 3 March 1961, a nurse")
            self.assertEqual(left, f"Quillfeather, b. {privacy.SOMEONE}, a nurse")
            left = privacy.for_brief(value).part("Silas Quillfeather, B. 3/3/1961, a nurse")
            self.assertEqual(left, f"Silas Quillfeather, {privacy.SOMEONE}, a nurse")

    def test_what_is_sent_may_say_when_somebody_dead_was_born(self):
        for living, value in self.trees():
            people = privacy.living_people(value)
            for text in (
                "Silas Quillfeather b. 1860",
                "Quillfeather, b. 1860",
                "Quillfeather b 1860",
                "Quillfeather, m. 3 March 1885",
                "quillfeather b 1860",
                "https://records.example/silas-quillfeather-b-1860.html",
                "https://records.example/?q=Silas+Quillfeather%2C+b.+1860",
            ):
                with self.subTest(living=living, text=text):
                    self.assertIsNone(privacy.named(text, people))
            for text in (
                "Quillfeather B",
                "Quillfeather, B. 1961",
                "quillfeather b 1961",
                "Quillfeather b 1961",  # what goes out is not told by its small letter alone
                "Quillfeather, d. 1930",
                "quillfeather b 1875 elm street",
                "Quillfeather b 1875 Elm Street",
                "Quillfeather b Leeds",
                "Quillfeather b. Leeds",
                "B Quillfeather 1860",
                "https://records.example/Quillfeather/b/1860",
                "https://records.example/?surname=Quillfeather&given=b+1860",
                "https://records.example/quillfeather-b-1961",
                "https://records.example/?surname=Quillfeather&given=b&year=1860",
            ):
                with self.subTest(living=living, text=text):
                    self.assertIsNotNone(privacy.named(text, people))
        for name in ("Zephyrine", "Nora"):  # z begins no such word, and n none in English
            for initial in (name[0], name[0].lower()):
                living = [person("P4", f"{name} Quillfeather", "living")]
                self.assertIsNotNone(privacy.named(f"Quillfeather {initial} 1860", living))

    def test_only_a_letter_that_begins_such_a_word_stands_for_one(self):
        value = family()
        value["people"] += [person("P20", "Silas Quillfeather"), person("P21", "Сила Щеглоперов")]
        for n, name in enumerate(("Zephyrine", "Nora", "Fenna", "Greta", "Роман"), 22):
            surname = "Щеглоперов" if name == "Роман" else "Quillfeather"
            value["people"].append(person(f"P{n}", f"{name} {surname}", "living"))
        for hidden in (privacy.for_brief(value), privacy.Screen(value).hidden):
            for text in (
                "Silas Quillfeather, n. 1860 à Lyon",  # born, in French, Italian or Spanish
                "Silas Quillfeather, f. 1860, g. 1885",  # born and married, in Norwegian
                "Silas Quillfeather, g. 1885",
                "Сила Щеглоперов, р. 1860",  # born, in Russian
            ):
                with self.subTest(text=text):
                    self.assertEqual(hidden.text(text), text)
            for text in ("Quillfeather, z. 1949", "Quillfeather, z. Whitby", "Silas Quillfeather, Z. 1949"):
                with self.subTest(text=text):
                    self.assertEqual(hidden.text(text), privacy.WITHHELD)


class Outgoing(Folder):
    NAMING = ("Ilse Quillfeather 1960 Leeds", "Quillfeather, Ilse", "I. Quillfeather born 1961", "Liz Quillfeather")
    NAMING += ("Quillfeather I", "Quillfeather I. 1961")

    def setUp(self):
        super().setUp()
        self.case_with(family())
        patch = mock.patch.object(http.client, "HTTPSConnection")
        self.network = patch.start()
        self.addCleanup(patch.stop)
        answer = self.network.return_value.getresponse.return_value
        answer.status, answer.read.return_value = 200, b'{"results": [], "pagination": {"of": 0}}'

    def at(self, *args):
        return run("--case", str(self.case.folder), *args)

    def test_a_search_that_names_a_living_person_is_refused_sent_or_not(self):
        for query in self.NAMING:
            for send in ((), ("--send",)):
                with self.subTest(query=query, send=send):
                    code, out, err = self.at("archive-search", "loc", query, *send)
                    self.assertEqual((code, out), (1, ""), query)
                    self.assertIn("may be living", err)
        self.network.assert_not_called()

    def test_a_small_initial_behind_the_surname_is_refused_too(self):
        value = self.case.tree()
        value["people"].append(person("P6", "Zephyrine Ashgrove", "living", born="1949"))
        self.case.write_tree(value)
        for args in (
            ("archive-search", "internet-archive", "Ashgrove z 1949", "--send"),
            ("archive-search", "internet-archive", "Ashgrove z. Whitby", "--send"),
            ("add", "source", "A page", "--url", "https://x.example/Ashgrove-z-1949"),
        ):
            with self.subTest(args=args):
                code, out, err = self.at(*args)
                self.assertEqual((code, out), (1, ""))
                self.assertIn("may be living", err)
        self.network.assert_not_called()

    def test_no_option_of_a_newspaper_search_lets_a_living_name_through(self):
        how = ("--from", "1874", "--to", "1882", "--state", "missouri", "--limit", "3")
        for query in (*self.NAMING, '"Ilse Quillfeather"'):
            for send in ((), ("--send",)):
                with self.subTest(query=query, send=send):
                    code, out, err = self.at("archive-search", "loc", query, *how, *send)
                    self.assertEqual((code, out), (1, ""), query)
                    self.assertIn("may be living", err)
        code, out, err = self.at("archive-search", "loc", "county court", "--state", "Ilse Quillfeather", "--send")
        self.assertEqual((code, out), (1, ""))
        self.network.assert_not_called()

    def test_a_search_for_the_dead_is_planned_and_sent(self):
        code, out, err = self.at("archive-search", "loc", "Bram Quillfeather 1880", "--send")
        self.assertEqual((code, err), (0, ""))
        self.assertIn('"total": 0', out)

    def test_without_a_case_a_search_is_planned_but_not_sent(self):
        nowhere = str(self.temp / "empty")
        code, out, err = run("--case", nowhere, "archive-search", "loc", "county court", "--send")
        self.assertIn("cannot check", out + err)
        self.assertIn('"sent": false', out)
        self.assertIn("www.loc.gov", out)
        self.network.assert_not_called()

    def test_an_address_that_names_a_living_person_is_not_kept(self):
        url = "https://example.org/people/ilse-quillfeather"
        for command in (
            ("add", "source", "A page", "--url", url),
            ("need", "add", "--question", "P1-father", "--kind", "open", "--what", "Page", "--why", "It may say")
            + ("--url", url),
        ):
            with self.subTest(command=command[:2]):
                code, out, err = self.at(*command)
                self.assertEqual(code, 1, out)
                self.assertIn("may be living", err)
        self.assertEqual(len(self.case.tree()["sources"]), 1)
        self.assertEqual(self.board.needs(), [])

    def test_a_refusal_about_a_shared_name_says_the_owner_can_open_it(self):
        value = self.case.tree()
        value["people"].append(person("P6", "Ilse Quillfeather", born="1840", died="1899"))
        self.case.write_tree(value)
        url = "https://example.org/s?q=Ilse+Quillfeather&died=1899"
        need = ("need", "add", "--question", "P1-father", "--kind", "open", "--what", "Page", "--why", "It may say")
        said = [
            self.at("archive-search", "loc", "Ilse Quillfeather 1899")[2],
            self.at("save", url, "--citation", "A page")[2],
            self.at(*need, "--url", url)[2],
            self.at("add", "source", "A page", "--url", url)[2],
        ]
        for err in said:
            with self.subTest(err=err):
                self.assertIn("Ilse Quillfeather, who may be living", err)
                self.assertIn("If it is about P6, the owner can open it in their own browser", err)
                self.assertIn("./kinsmith lookup P6", err)
                self.assertLess(err.index("own browser"), err.index("--life deceased"))
        self.network.assert_not_called()
        for query in ("Bram Quillfeather and Ilse Quillfeather", "Bram Quillfeather, son Ilse Quillfeather 1961"):
            self.assertIn("If it is about P6", self.at("archive-search", "loc", query)[2])
        value["people"].pop()
        self.case.write_tree(value)
        err = self.at("archive-search", "loc", "Bram Quillfeather and Ilse Quillfeather")[2]
        self.assertNotIn("If it is about", err)  # Bram is dead, but it is not his name that is refused

    def test_save_refuses_an_initial_and_a_short_name(self):
        for url in (
            "https://example.org/s?q=I.+Quillfeather&born=1961",
            "https://example.org/s?q=Liz+Quillfeather",
            "https://example.org/lizquillfeather",
            "https://example.org/s?surname=Quillfeather%2C+I.",
            "https://example.org/quillfeather-i-1961",
            "https://example.org/s?surname=Quillfeather&given=I",
        ):
            with self.subTest(url=url):
                web = Web()
                with self.assertRaisesRegex(Refused, "may be living"):
                    fetch.save(self.case, self.board, url, "A search", opener=web)
                self.assertEqual(web.asked, [])

    def test_a_parameter_name_is_not_an_initial(self):
        tree = self.case.tree()
        tree["people"].append(person("P6", "Søren Quillfeather", "living"))
        self.assertIsNone(privacy.named("https://example.org/?s=Quillfeather+1880", privacy.living_people(tree)))

    def test_a_surname_followed_by_an_ordinary_word_is_not_a_name(self):
        tree = self.case.tree()
        for key, name in (("P6", "William"), ("P7", "Anne"), ("P8", "Søren")):
            tree["people"].append(person(key, f"{name} Quillfeather", "living"))
        people = privacy.living_people(tree)
        for query in (
            "Quillfeather will 1850",
            "Quillfeather a miller of Sallow",
            "Tobias Quillfeather art",
            "Quillfeather's Mill",
            "Quillfeather\u2019s Mill",
        ):
            with self.subTest(query=query):
                self.assertIsNone(privacy.named(query, people))
        for query in (
            "Will Quillfeather",
            "Quillfeather, Billy",
            "Quillfeather, A.",
            "Quillfeather A",
            "Quillfeather A 1961",
            "quillfeather a 1961",
            "Quillfeather A Leeds",
            "/quillfeather-a-leeds",
            "Quillfeather S",
        ):
            with self.subTest(query=query):
                self.assertIsNotNone(privacy.named(query, people))


class EarlierNames(Folder):
    def renamed(self):
        value = family()
        value["title"] = "The family of Wenna Quillfeather"
        value["people"][3] = person("P4", "Wenna Quillfeather", "living", aliases=["Bets Moonbury"])
        value["people"].append(person("P6", "Mother of Wenna and Bram", born="1835"))
        value["claims"].append(
            link("C3", "P2", "P6", "mother", reading("S1", "Wenna's forebear, as Mrs Moonbury said"))
        )
        del value["people"][4]  # no other living person whose names could hide these
        self.case_with(value)

    def assert_gone(self):
        for let in ((), ("S1",)):
            for text in (self.copy(let), self.export(let)):
                self.assertNotIn("Wenna", text)
                self.assertNotIn("Moonbury", text)

    def test_a_name_changed_with_set_stays_hidden(self):
        self.renamed()
        self.board.set_person("P4", {"name": "Cosima Quillfeather", "aliases": ["Elspeth"]})
        self.assertEqual(self.case.tree()["people"][3]["was"], ["Wenna Quillfeather", "Bets Moonbury"])
        self.assert_gone()

    def test_a_name_changed_in_the_interview_stays_hidden(self):
        self.renamed()
        interview.answer(self.board, "P4", {"name": "Cosima Quillfeather", "life": "living"})
        self.assertIn("Wenna Quillfeather", self.case.tree()["people"][3]["was"])
        self.board.set_person("P4", {"aliases": []})
        self.assert_gone()

    def test_an_earlier_name_is_never_shown_and_never_sent(self):
        self.renamed()
        self.board.set_person("P4", {"name": "Cosima Quillfeather", "aliases": []})
        self.assertNotIn('"was"', (site.build(self.case, self.board).parent / "data.js").read_text(encoding="utf-8"))
        with self.assertRaisesRegex(Refused, "Cosima Quillfeather, who may be living"):
            fetch.save(self.case, self.board, "https://example.org/bets-moonbury", "A page", opener=Web())


NOTICE = "Also leaves a brother, Stephen Oakshott of 12 Elm Grove, and his daughters Bryony and Tamsin"
TELLER = "Told by Margaret Voss, 4 Mill Lane, Leeds, 0113 496 0000"
RECENT = ("Bryony", "Elm Grove", "Margaret", "Mill Lane", "0113", "1985")


def recent_family():
    value = family()
    value["people"] += [
        person("P6", "Arthur Oakshott", born="1935", died="2010"),
        person("P7", "Walter Oakshott", born="1905", died="1970"),
    ]
    value["sources"] += [
        {"id": "S2", "citation": "Sallow Gazette, death notices, read 2026"},
        {"id": "S3", "citation": TELLER},
        {"id": "S4", "citation": "Family notes"},
    ]
    value["claims"][0]["evidence"] += [
        reading("S3", "Margaret Voss says Ada made lace", "testimony"),
        reading("S4", "when her daughter was born in 1985"),
    ]
    value["claims"] += [
        link("C3", "P6", "P7", "father", reading("S2", NOTICE)),
        fact("C4", "P6", "Arthur left a brother Stephen and nieces Bryony and Tamsin", reading("S2", NOTICE)),
    ]
    value["claims"][2]["reason"] = "The notice names Bryony"
    value["claims"][3].update(event="death", date="2010")
    return value


class RuledOutDeath(Folder):
    def test_a_year_that_was_ruled_out_does_not_make_a_death_an_old_one(self):
        value = family()
        value["people"].append(person("P6", "Arthur Oakshott", died="1890"))
        value["sources"].append({"id": "S2", "citation": "Sallow churchyard, entry 4"})
        death = fact("C8", "P6", "The brother Stephen laid the stone", reading("S2", "laid by Stephen"), event="death")
        other = fact("C9", "P6", "Another Arthur", reading("S1", "Arthur, 1890"), event="death", date="1890")
        value["claims"].append(death)
        self.case_with(value)
        self.assertIn("Stephen", self.export())
        value["claims"].append(dict(other, rating="rejected", reason="He was a child"))
        self.case.write_tree(value)
        self.assertNotIn("Stephen", self.export())

    def test_a_recent_year_that_was_ruled_out_does_not_open_what_it_held_back(self):
        """Somebody born in 1900 and buried in no known year may have died in 1995 after all, among the living."""
        value = family()
        value["people"].append(person("P6", "Arthur Oakshott", born="1900", died="1995"))
        value["sources"].append({"id": "S2", "citation": "Sallow churchyard, entry 4"})
        death = fact("C8", "P6", "The brother Stephen laid the stone", reading("S2", "laid by Stephen"), event="death")
        other = fact("C9", "P6", "Another Arthur", reading("S1", "Arthur, 1995"), event="death", date="1995")
        value["claims"] += [death, dict(other, rating="rejected", reason="He was a child")]
        self.case_with(value)
        self.assertNotIn("Stephen", self.export())


class HeldUnderAProvedLink(Folder):
    def test_a_confirmed_link_has_no_sentence_about_what_was_held_under_its_source(self):
        value = recent_family()
        for claim in (value["claims"][0], value["claims"][2]):  # the first also rests on something told
            claim.update(rating="confirmed", reason="Two records agree")
        self.case_with(value)
        for version in gedcom.VERSIONS:
            tree = self.case.valid_tree()
            text = gedcom.dump(tree, screen=privacy.Screen(tree), version=version)
            text = re.sub(r"\n\d CONC ", "", text)  # 5.5.1 cuts a long line anywhere
            self.assertNotIn("Held back", text, version)
            self.assertIn(privacy.PARTLY, text, version)
            for needle in RECENT + (NOTICE,):
                self.assertNotIn(needle, text, version)


class RecentRecords(Folder):
    def setUp(self):
        super().setUp()
        self.case_with(recent_family())

    def test_recent_and_told_words_are_held_back(self):
        for name, text in (("copy", self.copy()), ("export", self.export())):
            self.assertEqual(text.count(privacy.PARTLY), 1, name)
            self.assertNotIn("Held back", text, name)
            self.assertIn("Ada, daughter of Bram Quillfeather, shoemaker", text, name)
            self.assertIn("read 2026", text, "a year in the citation alone does not count")
            for needle in RECENT + (NOTICE,):
                with self.subTest(sink=name, needle=needle):
                    self.assertNotIn(needle, text)

    def test_the_link_its_rating_and_the_records_stay(self):
        text = self.copy()
        data = __import__("json").loads(text[len("window.KIN = ") : -2])
        claim = next(c for c in data["claims"] if c["id"] == "C3")
        self.assertEqual((claim["rating"], claim["person"], claim["other"]), ("uncertain", "P6", "P7"))
        self.assertEqual(claim["evidence"][0]["says"], "")
        self.assertEqual(claim["summary"], "P7 is the father of P6")
        self.assertEqual({s["id"] for s in data["sources"]}, {"S1", "S2", "S3", "S4"})
        self.assertEqual(next(s["citation"] for s in data["sources"] if s["id"] == "S3"), "")

    def test_the_owner_can_let_one_source_through(self):
        for name, text in (("copy", self.copy(["S2"])), ("export", self.export(["S2"]))):
            self.assertIn("Bryony and Tamsin", text, name)
            self.assertNotIn("Margaret", text, name)
        for name, text in (("copy", self.copy(["S3"])), ("export", self.export(["S3"]))):
            self.assertIn("Margaret Voss says Ada made lace", text, name)
            self.assertIn("0113 496 0000", text, name)
            self.assertNotIn("Bryony", text, name)

    def test_the_commands_say_what_was_held_and_how_to_let_it_through(self):
        case = str(self.case.folder)
        for n, command in enumerate((("page", "--share"), ("export",))):
            with self.subTest(command=command[0]):
                code, out, err = run("--case", case, *command, str(self.temp / f"a{n}"))
                self.assertEqual((code, err), (0, ""))
                self.assertRegex(out, r"Held back \d+ passages from S2, S3, S4")
                self.assertIn("--with S2", out)
                code, out, err = run("--case", case, *command, str(self.temp / f"b{n}"), "--with", "S2", "S3", "S4")
                self.assertEqual((code, err), (0, ""))
                self.assertIn("Held back 0 passages", out)
                code, out, err = run("--case", case, *command, str(self.temp / f"c{n}"), "--with", "S9")
                self.assertEqual(code, 1)
                self.assertIn("No source S9", err)

    def test_with_needs_a_copy_to_share(self):
        code, out, err = run("--case", str(self.case.folder), "page", "--with", "S2")
        self.assertEqual(code, 1)
        self.assertIn("--share", err)


NOTICE_2005 = "Ripon Gazette, 9 June 2005, p. 12, death notice"
LEAVES = "Leaves a brother, Stephen Oakshott of 12 Elm Grove, and his daughter Tamsin"
# The way the two biggest sites end a citation: one with the day it was looked at, one with its own publisher
FAMILYSEARCH = "FamilySearch (https://www.familysearch.org/ark:/61903/1:1:QVQQ-QQQQ : {}), Edith Oakshott"
ANCESTRY = "[database on-line]. Lehi, UT, USA: Ancestry.com Operations Inc, {}."
VISITED = "Fri Mar 08 10:20:30 UTC 2024"


def born_1912(citation):
    """Edith was born over 110 years ago. What is said about her link to her father comes from one source."""
    value = family()
    value["people"] += [
        person("P6", "Edith Oakshott", born="1912", died="2005"),
        person("P7", "Walter Oakshott", born="1885", died="1950"),
    ]
    value["sources"].append({"id": "S2", "citation": citation})
    value["claims"].append(link("C3", "P6", "P7", "father", reading("S2", LEAVES)))
    value["claims"][2]["reason"] = "The notice names Stephen at Elm Grove"
    return value


class DatedByTheCitation(Folder):
    """A link about someone born long ago may rest on a record that is not old at all."""

    def shown(self, citation, let=()):
        self.case_with(born_1912(citation))
        found = self.copy(let), self.export(let)
        self.case.folder.rename(self.temp / f"used-{self.folders}")
        return found

    def test_a_recent_notice_is_held_in_the_copy_and_the_export(self):
        for citation in (
            NOTICE_2005,
            "Death notice, Ripon Gazette, 9 June 2005, British Newspaper Archive database",
            "Order of service for Edith Oakshott, 2005, viewed 3 May 2026",
        ):
            for name, text in zip(("copy", "export"), self.shown(citation)):
                with self.subTest(citation=citation, sink=name):
                    self.assertNotIn("Elm Grove", text)
                    self.assertNotIn("Tamsin", text)
                    self.assertIn(privacy.PARTLY, text)

    def test_the_owner_can_let_it_through(self):
        copy, export = self.shown(NOTICE_2005, ["S2"])
        self.assertIn("12 Elm Grove", export)
        self.assertIn("12 Elm Grove", copy)
        self.assertIn("The notice names Stephen", copy)  # the export writes a reason only for a link ruled out

    def test_a_year_that_only_says_when_somebody_looked_or_published_does_not_count(self):
        for citation in (
            "Parish of Nether Sallow, baptisms 1862, entry 4, viewed 3 May 2026",
            "Parish register, 1862 (accessed May 2026)",
            "Parish register, 1862, retrieved 2026-05-03",
            "Parish register, 1862, last updated on 3rd May, 2025; consulted 3/5/2026",
            "England and Wales Death Index, 1916-2007",
            '"England and Wales Death Registration Index 1837-2007", database',
            "1861 England Census [database on-line]. Provo, UT, USA: Ancestry.com Operations, Inc., 2005",
        ):
            for name, text in zip(("copy", "export"), self.shown(citation)):
                with self.subTest(citation=citation, sink=name):
                    self.assertIn("12 Elm Grove", text)

    def test_a_list_of_recent_records_only_holds_recent_records(self):
        for citation in (
            f'"England, Newspaper Obituaries, 1980-2014," database with images, {FAMILYSEARCH.format("3 May 2024")}',
            f'"United States, GenealogyBank Obituaries, 1980-2014", database, {FAMILYSEARCH.format(VISITED)}',
            f"Ancestry.com. U.S., Obituary Collection, 1930-Current {ANCESTRY.format(2006)}",
            f"UK and Ireland, Obituary Index, 2004-Current {ANCESTRY.format(2014)}",
            f"U.S., Social Security Death Index, 1935-2014 {ANCESTRY.format(2014)}",
            f"Newspapers.com Obituary Index, 1940s-current {ANCESTRY.format(2019)}",
            "Ripon Obituaries Index, 1990-2010, entry 14",
            "Obituary Index, 1930-Current [database online]",
            "Obituary index, 1980 - 2014",
            "Obituary database, 1980 through 2014",
            "Obituary database, 1991\u20132012",
            "Obituary index, 1837-1915 and 1980-2014",
            # The years somebody lived are not the years a database covers
            "Find a Grave, database (https://www.findagrave.com/memorial/12345 : accessed 3 May 2024), memorial page "
            "for Edith Oakshott (1912\u20132005), Memorial ID 12345",
            # With no word for an index, a list that runs to today is as recent as today
            "Obituary Collection, 1850-Current, Ancestry, accessed 3 May 2024",
        ):
            for name, text in zip(("copy", "export"), self.shown(citation)):
                with self.subTest(citation=citation, sink=name):
                    self.assertNotIn("Elm Grove", text)
                    self.assertIn(privacy.PARTLY, text)

    def test_a_long_list_that_gives_no_year_is_named_as_one_to_read(self):
        for citation, named in (
            (f"Newspapers.com Obituary Index, 1800s-current {ANCESTRY.format(2019)}", True),
            (f"U.S., Find a Grave Index, 1600s-Current {ANCESTRY.format(2012)}", True),
            (f"England & Wales, Civil Registration Death Index, 1916-2007 {ANCESTRY.format(2007)}", True),
            (f'"England and Wales Death Registration Index 1837-2007", database, {FAMILYSEARCH.format(VISITED)}', True),
            ("Obituary database, 1850\u2014present", True),
            ("Obituaries since 1850, database", True),
            (f"Ripon Obituaries {ANCESTRY.format(2005)}", True),
            ("Death Index, 1837-2007, entry 1432", True),  # a number, and no year
            # No year was ever there to take out
            (
                '"Find a Grave," database and images (https://example.org/memorial/123 : accessed 3 May 2024), '
                "memorial for Edith Wray",
                True,
            ),
            ("Ripon Obituary Index, entry 14", True),
            ("Ripon Obituary Index, entry 14, 9 June 1890", False),
            ("Death Index, 1837-2007, March quarter 1890", False),
            (f"1861 England Census {ANCESTRY.format(2005)}", False),
            (f'"Births and Christenings, 1538-1975", database, {FAMILYSEARCH.format("3 May 2024")}, 1842', False),
            ("Parish register, entry 14", False),
        ):
            self.case_with(born_1912(citation))
            for n, command in enumerate((("page", "--share"), ("export",))):
                with self.subTest(citation=citation, command=command[0]):
                    kept = self.temp / f"{self.folders}-{n}"
                    out = run("--case", str(self.case.folder), *command, str(kept))[1]
                    self.assertIn("Held back 0 passages", out)
                    self.assertEqual("Read S2 before you send this" in out, named, out)
            self.case.folder.rename(self.temp / f"kept-{self.folders}")
            self.folders += 1

    def test_what_was_read_or_says_its_own_year_or_was_held_is_not_named(self):
        value = born_1912("Death Index, 1837-2007")
        self.case_with(value)
        case = str(self.case.folder)
        self.assertNotIn("Read S2", run("--case", case, "export", str(self.temp / "a"), "--with", "S2")[1])
        value["claims"][2]["evidence"][0]["where"] = "March quarter 1890, volume 9a"
        self.case.write_tree(value)
        self.assertNotIn("Read S2", run("--case", case, "export", str(self.temp / "b"))[1])

    def test_both_what_was_held_and_what_to_read_are_said(self):
        value = born_1912(NOTICE_2005)
        value["sources"].append({"id": "S3", "citation": "Obituary Index, 1800s-current"})
        value["claims"][0]["evidence"].append(reading("S3", "her niece Bryony"))
        self.case_with(value)
        out = run("--case", str(self.case.folder), "export", str(self.temp / "a"))[1]
        self.assertIn("Held back 2 passages from S2", out)
        self.assertIn("export NEW-FILE --with S2\n", out)
        self.assertIn("Read S3 before you send this. Its citation names an index", out)
        value["sources"].append({"id": "S10", "citation": "Death Index, 1837-2007"})
        value["claims"][1]["evidence"].append(reading("S10", "her niece Bryony"))
        self.case.write_tree(value)
        out = run("--case", str(self.case.folder), "export", str(self.temp / "b"))[1]
        self.assertIn("Read S3 and S10 before you send this. Their citations name an index", out)

    def test_a_crafted_citation_is_read_at_once(self):
        start = time.monotonic()
        for text in (
            "accessed " + "jan." * 60 + "x",
            "https://example.org/a : " + "10:" * 80 + "x",
            "https://a" + ":" * 9000,
        ):
            privacy._dating(text)
        self.assertLess(time.monotonic() - start, 1)

    def test_with_no_year_anywhere_it_cannot_be_known(self):
        for text in self.shown("Ripon Gazette, death notice"):
            self.assertIn("12 Elm Grove", text)
        limit = (Path(__file__).resolve().parents[1] / "SECURITY.md").read_text(encoding="utf-8")
        self.assertIn("A record with no year", limit)

    def test_both_commands_always_say_how_many_were_held(self):
        for citation, said in ((NOTICE_2005, "Held back 2 passages"), ("Parish, 1862", "Held back 0 passages")):
            self.case_with(born_1912(citation))
            for n, command in enumerate((("page", "--share"), ("export",))):
                with self.subTest(command=command[0], said=said):
                    out = run(
                        "--case", str(self.case.folder), *command, str(self.temp / f"{said[-10:]}{n}{len(citation)}")
                    )[1]
                    self.assertIn(said, out)
            self.case.folder.rename(self.temp / f"used-{len(citation)}")


class Advice(Folder):
    """The command printed for held words has to lead somewhere."""

    def follow(self, value):
        self.case_with(value)
        given, seen = [], []
        for turn in range(8):
            args = ("--with", *given) if given else ()
            code, out, err = run("--case", str(self.case.folder), "export", str(self.temp / f"{turn}.ged"), *args)
            self.assertEqual((code, err), (0, ""))
            seen.append(out)
            found = re.search(r"export NEW-FILE --with (.+)", out)
            if not found:
                return seen
            self.assertGreater(set(found[1].split()), set(given), f"the advice goes in a circle: {seen}")
            given = found[1].split()
        self.fail(f"the advice never ends: {seen}")

    def test_following_it_reaches_the_end(self):
        value = born_1912(NOTICE_2005)
        value["sources"].append({"id": "S3", "citation": "Sallow Gazette, 2006"})
        value["claims"][2]["evidence"].append(reading("S3", "her sister Bryony"))
        seen = self.follow(value)
        self.assertIn("Held back 0 passages", seen[-1])
        self.assertIn("Bryony", (self.temp / f"{len(seen) - 1}.ged").read_text(encoding="utf-8"))

    def test_sources_needed_together_are_named_together(self):
        value = born_1912("Parish, 1862")
        value["sources"].append({"id": "S3", "citation": "Parish, 1863"})
        value["claims"][2]["evidence"].append(reading("S3", "her sister Bryony"))
        value["claims"][2]["reason"] = "Both were still saying so in 2005"
        seen = self.follow(value)
        self.assertIn("Read S2 and S3, and if they name nobody living", seen[0])
        self.assertIn("export NEW-FILE --with S2 S3", seen[0])
        self.assertIn("Held back 0 passages", seen[-1])


class TreeFile(Folder):
    """A family tree file names the living too, so nothing offers it, or cites it, as if it were a record."""

    TITLE = "Family tree file ours.ged, handed over by the owner"

    def setUp(self):
        super().setUp()
        value = born_1912(NOTICE_2005)
        value["sources"].insert(0, {"id": "S3", "citation": self.TITLE, "file": "documents/import-1a2b3c4d.ged"})
        told = "Walter Oakshott is the father of Edith Oakshott"
        value["claims"][2]["evidence"].insert(0, dict(reading("S3", told, "testimony"), where="the family tree file"))
        self.case_with(value)
        (self.case.folder / "documents" / "import-1a2b3c4d.ged").write_text("0 HEAD\n0 TRLR\n")

    def said(self, *more):
        self.folders += 1
        ways = (("page", "--share", self.temp / f"c{self.folders}"), ("export", self.temp / f"{self.folders}.ged"))
        for way in ways:
            code, out, err = run("--case", str(self.case.folder), *way, *more)
            self.assertEqual((code, err), (0, ""))
            yield out

    def test_it_is_not_among_the_sources_to_let_through(self):
        for out in self.said():
            self.assertRegex(out, r"Read S2, and if it names nobody living .* --with S2\n")
            self.assertIn("S3 is your family tree file. It names living people too", out)
        for out in self.said("--with", "S2"):  # and when it is all that is left, there is no more advice to follow
            self.assertIn("S3 is your family tree file. It names living people too", out)
            self.assertNotIn("--with", out)

    def cited(self, **how):
        """The records of an export, without its lines of continuation, and the rating of each source it cites."""
        tree = self.case.valid_tree()
        next(c for c in tree["claims"] if c["id"] == "C3").update(rating="confirmed", reason="Both say so")
        text = re.sub(r"\n\d+ CONC ", "", gedcom.dump(tree, **how))
        found = re.findall(r"\n1 SOUR @(S\d+)@(?:\n[2-9] .*)*\n2 QUAY (\d)", text)
        return text, dict(found)

    def test_held_back_it_has_a_neutral_title_and_is_no_good_evidence(self):
        for version in gedcom.VERSIONS:
            with self.subTest(version):
                text, quay = self.cited(version=version)
                self.assertIn("\n0 @S3@ SOUR\n1 TITL A family tree file, held back\n", text)
                self.assertNotIn("ours.ged", text)
                self.assertEqual((quay["S3"], quay["S2"]), ("1", "3"))

    def test_let_through_it_has_its_own_title_and_is_still_no_good_evidence(self):
        tree = self.case.valid_tree()
        for how in ({"living": True}, {"screen": privacy.Screen(tree, let=["S3"])}):
            text, quay = self.cited(**how)
            self.assertIn(f"\n1 TITL {self.TITLE}\n", text)
            self.assertEqual((quay["S3"], quay["S2"]), ("1", "3"))


class Placeholders(Folder):
    """What a file writes where it has no name is not a name."""

    ORDINARY = (
        "Albert was living at Halifax as a private person; father unknown",
        "The baby was stillborn. An infant son of the house, name not given",
        "Entry 4 of the unknown-parish register (N.N. in the margin?)",
    )
    NAMES = ("Living Oakshott", "Unknown", "Private", "Infant Son Oakshott", "Baby", "Stillborn", "N.N.", "?")

    def tree_with(self, *names):
        value = family()
        value["people"].append(person("P6", "Jonas Oakshott", born="1850", died="1900"))
        value["people"] += [person(f"P{n}", name, "living") for n, name in enumerate(names, 7)]
        return value

    def test_they_hide_nothing(self):
        value = self.tree_with(*self.NAMES, "Living person", "Name not given", "Unknown Oakshott", "? Oakshott")
        for hidden in (privacy.for_brief(value), privacy.Screen(value).hidden):
            for text in (*self.ORDINARY, "Jonas Oakshott of Oakshott farm"):
                with self.subTest(text=text):
                    self.assertEqual(hidden.text(text), text)

    def test_nor_do_they_refuse_an_address(self):
        value = self.tree_with(*self.NAMES, "Unknown Thornbarrow")
        for address in (
            "https://example.org/unknown-parish/living/private/baptisms",
            "https://example.org/search?q=stillborn+infant+baby",
            "Thornbarrow Halifax",
        ):
            with self.subTest(address=address):
                privacy.refuse_living(value, address)

    def test_a_surname_nobody_dead_bears_is_still_hidden(self):
        value = self.tree_with("Living Thornbarrow", "Baby Jane Marlowe", "Mary Unknown")
        hidden = privacy.Screen(value).hidden
        for text in ("Stephen Thornbarrow signed", "Jane was there", "with Mary"):
            self.assertEqual(hidden.text(text), privacy.WITHHELD, text)
        self.assertEqual(hidden.text("father unknown, baby living"), "father unknown, baby living")
        with self.assertRaisesRegex(Refused, "Baby Jane Marlowe"):
            privacy.refuse_living(value, "Jane Marlowe Halifax")


class OtherAlphabets(Folder):
    """A living person written in Cyrillic or Greek is the same person written in Latin letters."""

    PAIRS = (
        (
            "Юрий Щеглоперов",
            ("Yuri Shchegloperov", "YURY SCHEGLOPEROV", "Iurii Chtcheglopérov"),
        ),
        (
            "Юрий Щеглоперов",
            ("Jurij Schtscheglopjerow", "Shchegloperov, Yuri", "Y. Shchegloperov"),
        ),
        (
            "Жанна Хохлова",
            ("Zhanna Khokhlova", "Janna Hohlova", "Shanna Chochlowa"),
        ),
        (
            "Γιώργος Φτεροπένας",
            ("Giorgos Fteropenas", "Yiorgos Phteropenas", "Yorgos Fteropenas"),
        ),
        (
            "Ελένη Χρυσοφτέρη",
            ("Eleni Chrysofteri", "Eleni Hrisofteri"),
        ),
    )

    @staticmethod
    def hidden(name):
        return privacy.Hidden([{"name": name, "aliases": []}], [])

    def test_either_alphabet_finds_the_other(self):
        for other, latin in self.PAIRS:
            for spelled in latin:
                for living, written in ((other, spelled), (spelled.replace(",", ""), other)):
                    with self.subTest(living=ascii(living), written=ascii(written)):
                        self.assertEqual(
                            self.hidden(living).text(f"A grandchild, {written}, of Leeds"), privacy.WITHHELD
                        )

    def test_an_initial_in_the_other_alphabet(self):
        # Somebody dead has the surname, so only the initial beside it can tell who is meant
        hidden = privacy.Hidden([{"name": "Yuri Shchegloperov", "aliases": []}], ["Boris Shchegloperov"])
        for text in ("Ю. Щеглоперов", "Щеглоперов Ю."):
            with self.subTest(text=ascii(text)):
                self.assertEqual(hidden.text(text), privacy.WITHHELD)
        self.assertEqual(hidden.text("Б. Щеглоперов"), "Б. Щеглоперов")

    def test_another_name_is_left_alone(self):
        hidden = self.hidden("Юрий Щеглоперов")
        for text in ("Boris Shcheglov of Leeds", "Борис Щеглов"):
            with self.subTest(text=ascii(text)):
                self.assertEqual(hidden.text(text), text)
        self.assertEqual(self.hidden("Ivan Dale").text("Iwan of Leeds"), "Iwan of Leeds", "Latin is compared as before")

    def test_an_address_in_the_other_alphabet_is_not_sent(self):
        for living, url in (
            (
                "Юрий Щеглоперов",
                "https://example.org/s?q=Yuri+Shchegloperov",
            ),
            (
                "Юрий Щеглоперов",
                "https://example.org/people/yurishchegloperov",
            ),
            (
                "Yuri Shchegloperov",
                "https://example.org/s?q=%D0%AE.+%D0%A9%D0%B5%D0%B3%D0%BB%D0%BE%D0%BF%D0%B5%D1%80%D0%BE%D0%B2",
            ),
            (
                "Zhanna Khokhlova",
                "https://example.org/s?q=%D0%96%D0%B0%D0%BD%D0%BD%D0%B0+%D0%A5%D0%BE%D1%85%D0%BB%D0%BE%D0%B2%D0%B0",
            ),
        ):
            with self.subTest(living=ascii(living), url=url):
                self.assertTrue(privacy.named(url, [{"name": living, "aliases": []}]))

    def test_of_somebody_in_the_other_alphabet(self):
        self.assertEqual(self.hidden("Юрий Щеглоперов").name("Widow of Yuri"), privacy.UNNAMED)

    def test_a_surname_held_in_both_alphabets_is_still_only_a_surname(self):
        held = [{"name": "Щеглоперов Юрий", "aliases": ["Yuri Shchegloperov"]}]
        self.assertIsNone(privacy.named("https://example.org/s?q=Shchegloperov", held))

    def test_the_copy_and_the_export_leave_it_out(self):
        value = family()
        value["people"].append(person("P6", self.PAIRS[2][0], born="1990", life="living"))
        said = "Zhanna Khokhlova of Leeds"
        value["claims"].append(fact("C9", "P2", said, reading("S1", said), event="other"))
        self.case_with(value)
        for text in (self.copy(let=["S1"]), self.export(let=["S1"])):
            self.assertNotIn("Khokhlova", text)

    # A living person, somebody dead who bore the same first name, and somebody dead who bore the whole of it
    NAMESAKES = (
        ("Anna Smith", "Анна Коваль", "Анна Смит"),
        ("Анна Коваль", "Anna Smith", "Anna Koval"),
        ("Eleni Smith", "Ελένη Χρυσοφτέρη", "Ελένη Σμιτ"),
        ("Ελένη Χρυσοφτέρη", "Eleni Smith", "Eleni Chrysofteri"),
        ("Anna Smith", "Anna Koval", "Anna Smith"),
        ("Анна Коваль", "Анна Смит", "Анна Коваль"),
    )

    def test_a_brief_keeps_a_name_that_a_dead_person_also_bore(self):
        for living, *dead in self.NAMESAKES:
            for name in dead:
                with self.subTest(living=ascii(living), dead=ascii(name)):
                    value = family()
                    value["people"] = [person("P1", living, "living"), person("P2", name, born="1912", died="1990")]
                    value["claims"] = []
                    hidden = privacy.for_brief(value)
                    self.assertEqual(hidden.name(f"Who was the father of {name}?"), f"Who was the father of {name}?")
                    self.assertEqual(hidden.text(f"{name}, a widow"), f"{name}, a widow")
                    self.assertEqual(hidden.name(name), name)

    def test_a_brief_still_hides_the_living_beside_a_namesake(self):
        for living, dead, _ in self.NAMESAKES:
            with self.subTest(living=ascii(living), dead=ascii(dead)):
                value = family()
                value["people"] = [person("P1", living, "living"), person("P2", dead, born="1912", died="1990")]
                value["claims"] = []
                hidden = privacy.for_brief(value)
                for text in (f"{living}, a granddaughter", f"{living.split()[1]}, {living[0]}."):
                    self.assertEqual(hidden.text(text), privacy.WITHHELD)

    def test_a_surname_that_the_dead_share_is_kept_in_the_copy_and_a_whole_name_is_not(self):
        hidden = privacy.Hidden([{"name": "Ilse Koval", "aliases": []}], ["Петр Коваль"])
        self.assertEqual(hidden.text("Коваль, a miller"), "Коваль, a miller")
        self.assertEqual(hidden.text("Илсе Коваль, a miller"), privacy.WITHHELD)
        hidden = privacy.Hidden([{"name": "Anna Koval", "aliases": []}], ["Анна Коваль"])
        self.assertEqual(hidden.text("Анна Коваль, a miller"), privacy.WITHHELD, "relatives are told no such name")

    def test_the_limit_is_written_down(self):
        said = (Path(__file__).parent.parent / "SECURITY.md").read_text(encoding="utf-8")
        self.assertIn("Cyrillic", said)
        self.assertIn("Greek", said)


class SavedPages(Folder):
    def test_the_page_never_links_to_a_saved_web_page(self):
        value = family()
        value["sources"][0]["file"] = "documents/page.html"
        value["sources"].append({"id": "S2", "citation": "A drawing", "file": "documents/plan.svg"})
        self.case_with(value)
        for name in ("page.html", "page.txt", "plan.svg"):
            (self.case.folder / "documents" / name).write_text("<script>alert(1)</script>", encoding="utf-8")
        shown = [s["file"] for s in site.data(self.case, self.board)["sources"]]
        self.assertEqual(shown, ["documents/page.txt", ""])


if __name__ == "__main__":
    unittest.main()
