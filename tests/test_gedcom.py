import json
import shutil
import tempfile
import unittest
from pathlib import Path

from kinsmith import gedcom, privacy, tree
from kinsmith.board import Board
from kinsmith.case import Case, Refused
from tests.awkward import ENDED, LEFT_OPEN, THIS_YEAR
from tests.family import opened

SMALL = """0 HEAD
1 GEDC
2 VERS 5.5.1
1 CHAR UTF-8
0 @I1@ INDI
1 NAME Ada /Quillfeather/
1 NAME Ada /Marrowby/
1 SEX F
1 BIRT
2 DATE 4 MAR 1889
2 PLAC Nether Sallow,, Ambershire
1 OCCU lace maker
2 DATE ABT 1910
1 DEAT Y
1 FAMC @F1@
0 @I2@ INDI
1 NAME Bram /Quillfeather/
1 SEX M
1 BIRT
2 DATE BET 1860 AND 1863
1 BURI
2 DATE 1931
2 PLAC Nether Sallow
1 FAMS @F1@
0 @I3@ INDI
1 NAME Odile /Marrowby/
1 RESI
2 DATE 1881
2 PLAC Over Sallow
1 IMMI
2 DATE 1884
1 CHR
2 DATE 1861
1 FAMS @F1@
0 @F1@ FAM
1 HUSB @I2@
1 WIFE @I3@
1 MARR
2 DATE 2 JUN 1884
2 PLAC Over Sallow
1 CHIL @I1@
0 TRLR
"""


def record(key, name, *lines):
    return "\n".join([f"0 @{key}@ INDI", f"1 NAME {name}", *lines])


def family(key, *lines):
    return "\n".join([f"0 @{key}@ FAM", *lines])


def document(*records, version="5.5.1", charset="UTF-8"):
    head = ["0 HEAD", "1 GEDC", f"2 VERS {version}"] + ([f"1 CHAR {charset}"] if charset else [])
    return "\n".join([*head, *records, "0 TRLR", ""])


class Files(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def load(self, content, encoding="utf-8"):
        path = self.folder / "family.ged"
        path.write_bytes(content if isinstance(content, bytes) else content.encode(encoding))
        return gedcom.load(path)

    def people(self, result):
        return {p["key"]: p for p in result["people"]}

    def links(self, result):
        return {(c["person"], c["other"], c["role"]) for c in result["claims"] if c["kind"] == "parent"}


class Loading(Files):
    def test_people_parents_marriages_and_events_are_read(self):
        result = self.load(SMALL)
        ada = self.people(result)["I1"]
        self.assertEqual(ada["name"], "Ada Quillfeather")
        self.assertEqual(ada["aliases"], ["Ada Marrowby"])
        self.assertEqual(ada["born"], "4 Mar 1889, Nether Sallow, Ambershire")
        self.assertEqual(ada["died"], "")
        self.assertEqual(self.people(result)["I2"]["born"], "between 1860 and 1863")
        self.assertEqual(self.links(result), {("I1", "I2", "father"), ("I1", "I3", "mother")})
        married = [c for c in result["claims"] if c["kind"] == "marriage"]
        self.assertEqual(
            [(c["person"], c["other"], c["date"], c["place"]) for c in married],
            [("I2", "I3", "2 Jun 1884", "Over Sallow")],
        )
        facts = {(c["person"], c["event"], c["date"], c["place"]) for c in result["claims"] if c["kind"] == "fact"}
        for fact in (
            ("I1", "birth", "4 Mar 1889", "Nether Sallow, Ambershire"),
            ("I1", "occupation", "about 1910", ""),
            ("I2", "burial", "1931", "Nether Sallow"),
            ("I3", "residence", "1881", "Over Sallow"),
            ("I3", "migration", "1884", ""),
            ("I3", "baptism", "1861", ""),
        ):
            self.assertIn(fact, facts)
        summaries = [c["summary"] for c in result["claims"]]
        self.assertIn("Ada Quillfeather: occupation: lace maker, about 1910", summaries)
        self.assertIn("Bram Quillfeather is the father of Ada Quillfeather", summaries)
        for claim in result["claims"]:
            self.assertEqual(set(claim), {"kind", "person", "other", "role", "event", "date", "place", "summary"})

    def test_the_usual_character_sets_are_read(self):
        text = document(record("I1", "Søren /Quillfeather/"))
        for data in (text.encode("utf-8"), text.encode("utf-8-sig"), text.encode("utf-16")):
            self.assertEqual(self.load(data)["people"][0]["name"], "Søren Quillfeather")
        ansi = document(record("I1", "Søren /Quillfeather/"), charset="ANSI")
        self.assertEqual(self.load(ansi, "cp1252")["people"][0]["name"], "Søren Quillfeather")
        for little in ("utf-16-le", "utf-16-be"):
            self.assertEqual(self.load(text, little)["people"][0]["name"], "Søren Quillfeather")

    def test_long_values_are_joined_and_doubled_signs_undone(self):
        result = self.load(
            document(record("I1", "Ada /Quill/", "1 OCCU lace ma", "2 CONC ker @@ home", "2 CONT and dealer"))
        )
        self.assertIn("lace maker @ home and dealer", result["claims"][0]["summary"])

    def test_ansel_and_files_that_are_not_gedcom_are_refused(self):
        for content, words in (
            (document(record("I1", "Ada /Quill/"), charset="ANSEL"), "ANSEL"),
            ("name,born\nAda,1889\n", "not a GEDCOM"),
            ("", "not a GEDCOM"),
            (b"PK\x03\x04\x00\x00zipped", "not a GEDCOM"),
            (b"\x89PNG\r\n\x1a\n\x00\x00", "not a GEDCOM"),
        ):
            with self.assertRaises(Refused, msg=words) as raised:
                self.load(content)
            self.assertIn(words, str(raised.exception))
        with self.assertRaises(Refused):
            gedcom.load(self.folder / "missing.ged")

    def test_broken_lines_are_left_out_and_said(self):
        result = self.load(document(record("I1", "Ada /Quill/", "this line was wrapped", "3 DATE 1900", "1 SEX F")))
        self.assertEqual(result["people"][0]["name"], "Ada Quill")
        self.assertTrue(any("2 lines" in reason for reason in result["skipped"]), result["skipped"])

    def test_a_file_cut_short_is_said(self):
        result = self.load(document(record("I1", "Ada /Quill/")).replace("0 TRLR", ""))
        self.assertTrue(any("cut short" in reason for reason in result["skipped"]), result["skipped"])

    def test_adoptive_and_step_links_are_not_birth_parents(self):
        result = self.load(
            document(
                record("I1", "Ada /Quill/", "1 FAMC @F1@", "2 PEDI birth", "1 FAMC @F2@", "2 PEDI adopted"),
                record("I2", "Bram /Quill/", "1 SEX M"),
                record("I3", "Corin /Kimber/", "1 SEX M"),
                record("I4", "Dora /Quill/", "1 SEX F"),
                record("I5", "Edda /Quill/", "1 ADOP", "2 FAMC @F3@", "3 ADOP WIFE"),
                family("F1", "1 HUSB @I2@", "1 CHIL @I1@"),
                family("F2", "1 HUSB @I3@", "1 CHIL @I1@"),
                family("F3", "1 HUSB @I2@", "1 WIFE @I4@", "1 CHIL @I5@"),
                family("F4", "1 HUSB @I3@", "1 WIFE @I4@", "1 CHIL @I2@", "2 _FREL Step", "2 _MREL Natural"),
            )
        )
        self.assertEqual(self.links(result), {("I1", "I2", "father"), ("I5", "I2", "father"), ("I2", "I4", "mother")})
        said = " ".join(result["skipped"])
        self.assertIn("not a birth parent", said)
        self.assertIn("Corin Kimber", said)

    def test_the_sex_of_a_parent_wins_and_a_missing_one_follows_the_family(self):
        result = self.load(
            document(
                record("I1", "Ada /Quill/"),
                record("I2", "Bram /Quill/"),
                record("I3", "Dora /Quill/"),
                record("I4", "Edda /Kimber/", "1 SEX F"),
                family("F1", "1 HUSB @I2@", "1 WIFE @I3@", "1 CHIL @I1@"),
                family("F2", "1 HUSB @I4@", "1 CHIL @I2@"),
            )
        )
        self.assertEqual(self.links(result), {("I1", "I2", "father"), ("I1", "I3", "mother"), ("I2", "I4", "mother")})

    def test_a_link_that_would_close_a_loop_is_left_out(self):
        result = self.load(
            document(
                record("I1", "Ada /Quill/"),
                record("I2", "Bram /Quill/"),
                family("F1", "1 HUSB @I2@", "1 CHIL @I1@"),
                family("F2", "1 HUSB @I1@", "1 CHIL @I2@"),
            )
        )
        self.assertEqual(len(self.links(result)), 1)
        self.assertIn("own ancestor", " ".join(result["skipped"]))

    def test_other_entries_and_sources_are_counted_as_left_out(self):
        result = self.load(
            document(record("I1", "Ada /Quill/", "1 CENS", "2 DATE 1901", "1 WILL"), "0 @S1@ SOUR\n1 TITL A register")
        )
        said = " ".join(result["skipped"])
        self.assertIn("census", said)
        self.assertIn("Sources", said)

    def test_a_very_large_and_very_deep_family_loads_without_recursion(self):
        generations = 20000
        records = [record(f"I{n}", f"Person{n} /Quill/") for n in range(generations)]
        records += [family(f"F{n}", f"1 HUSB @I{n + 1}@", f"1 CHIL @I{n}@") for n in range(generations - 1)]
        result = self.load(document(*records))
        self.assertEqual(len(result["people"]), generations)
        self.assertEqual(len(self.links(result)), generations - 1)

    def test_it_says_that_sex_was_not_brought_in_only_when_the_file_has_it(self):
        said = "Sex was not brought in: the tree does not record it"
        self.assertIn(said, self.load(document(record("I1", "Ada /Quill/", "1 SEX F")))["skipped"])
        self.assertNotIn(said, self.load(document(record("I1", "Ada /Quill/", "1 SEX U")))["skipped"])


class Life(Files):
    def lives(self, *records):
        return {p["key"]: p["life"] for p in self.load(document(*records))["people"]}

    def test_a_death_or_burial_means_deceased(self):
        lives = self.lives(
            record("I1", "Ada /Quill/", "1 DEAT Y"),
            record("I2", "Bram /Quill/", "1 BURI", "2 DATE 1950", "2 PLAC Nether Sallow"),
            record("I3", "Dora /Quill/", "1 DEAT", "2 DATE 1950"),
        )
        self.assertEqual(lives, {"I1": "deceased", "I2": "deceased", "I3": "deceased"})

    def test_only_a_death_is_read_from_a_file_and_nothing_else_is_assumed(self):
        lives = self.lives(
            record("I1", "Ada /Quill/", "1 BIRT", f"2 DATE {THIS_YEAR - 109}"),
            record("I2", "Bram /Quill/", "1 BIRT", f"2 DATE {THIS_YEAR - 111}"),
            record("I3", "Dora /Quill/", "1 BIRT", "2 DATE AFT 1900"),
        )
        self.assertEqual(lives, {"I1": "unknown", "I2": "unknown", "I3": "unknown"})

    def test_what_else_somebody_is_called_is_kept(self):
        """A nickname names a living person as well as their name does, so it is held back with it."""
        lines = (
            "2 NICK Zeffie",
            "2 _AKA Zeph Quandary",
            "1 _AKA Zee Quandary",
            "1 NICK Zed",
            "1 ALIA Effie /Quandary/",
        )
        found = self.load(document(record("I1", "Zephyrine /Quandary/", *lines, "1 ALIA @I2@"), record("I2", "Colin")))
        (person, _) = found["people"]
        self.assertEqual(person["name"], "Zephyrine Quandary")
        self.assertEqual(person["aliases"], ["Zeffie", "Zeph Quandary", "Zee Quandary", "Zed", "Effie Quandary"])

    def test_a_birth_with_no_latest_year_is_said(self):
        found = self.load(document(record("I1", "Dora /Quill/", "1 BIRT", "2 DATE AFT 1850", "2 PLAC Leeds")))
        self.assertEqual(found["people"][0]["born"], "after 1850, Leeds")
        self.assertEqual(found["skipped"], ['No latest year of birth for Dora Quill: "after 1850"'])

    def test_a_family_with_no_year_anywhere_is_unknown(self):
        lives = self.lives(
            record("I1", "Ada /Quill/"),
            record("I2", "Bram /Quill/", "1 DEAT Y"),
            family("F1", "1 HUSB @I2@", "1 CHIL @I1@"),
        )
        self.assertEqual(lives, {"I1": "unknown", "I2": "deceased"})

    def test_what_a_death_entry_must_say_to_end_a_life(self):
        for lines, expected in [(x, "deceased") for x in ENDED] + [(x, "unknown") for x in LEFT_OPEN]:
            with self.subTest(lines=lines):
                found = self.load(document(record("I1", "Gareth /Quill/", "1 BIRT", "2 DATE 1960", *lines)))
                self.assertEqual(found["people"][0]["life"], expected)
                told = [x for x in found["skipped"] if "whether Gareth Quill has died" in x]
                self.assertEqual(len(told), expected == "unknown", found["skipped"])
                if expected == "unknown":
                    self.assertEqual(found["people"][0]["died"], "")
                    self.assertFalse([c for c in found["claims"] if c["event"] in ("death", "burial")])

    def test_a_will_a_probate_or_another_event_never_ends_a_life(self):
        for lines in (("1 WILL", "2 DATE 1999"), ("1 PROB", "2 DATE 1999"), ("1 EVEN", "2 TYPE Death", "2 DATE 1999")):
            with self.subTest(lines=lines):
                self.assertEqual(self.lives(record("I1", "Gareth /Quill/", *lines)), {"I1": "unknown"})

    def test_a_place_of_death_is_kept_for_someone_born_too_long_ago_to_be_living(self):
        dora = record("I2", "Dora /Quill/", "1 BIRT", "2 DATE 1850")
        for lines, died in ((("2 PLAC Leeds",), "Leeds"), (("2 DATE AFT 1880",), "after 1880")):
            for people in (
                (record("I1", "Gareth /Quill/", "1 BIRT", "2 DATE 1850", "1 DEAT", *lines),),
                (record("I1", "Gareth /Quill/", "1 DEAT", *lines), dora, family("F1", "1 HUSB @I1@", "1 CHIL @I2@")),
            ):
                with self.subTest(lines=lines, people=len(people)):
                    found = self.load(document(*people))
                    row = found["people"][0]
                    self.assertEqual((row["life"], row["died"]), ("deceased", died))
                    self.assertNotIn("whether Gareth", " ".join(found["skipped"]))

    def test_an_empty_entry_for_someone_born_long_ago_is_nothing_to_ask_about(self):
        found = self.load(document(record("I1", "Gareth /Quill/", "1 BIRT", "2 DATE 1850", "1 DEAT", "2 PLAC N/A")))
        self.assertEqual((found["people"][0]["life"], found["people"][0]["died"]), ("unknown", ""))
        self.assertEqual(found["skipped"], [])

    def test_a_birth_in_a_street_keeps_its_year(self):
        found = self.load(document(record("I1", "Gareth /Quill/", "1 BIRT", "2 DATE 1850", "2 PLAC Mill Road, Leeds")))
        people = [dict(found["people"][0], id="I1")]
        claims = [dict(c, rating="uncertain", evidence=[]) for c in found["claims"]]
        self.assertEqual(tree.living({"people": people, "claims": claims}), set())
        self.assertEqual(found["skipped"], [])

    def test_a_number_in_a_birth_date_that_was_not_read_is_named(self):
        def skipped(*dates):
            people = [record(f"I{n}", f"Gareth{n} /Quill/", "1 BIRT", f"2 DATE {date}") for n, date in enumerate(dates)]
            return [line for line in self.load(document(*people))["skipped"] if "year of birth" in line]

        self.assertEqual(
            skipped("1850 Mill Road", "1850", "ABT 1850", "spring"),
            ['Not read as a year of birth for Gareth0 Quill, because other words stand with it: "1850 Mill Road"'],
        )
        many = skipped(*["1850 Mill Road"] * 23)
        self.assertEqual(
            (len(many), many[-1]), (21, "Not read as a year of birth for 3 more people, for the same reason")
        )

    def test_an_old_year_elsewhere_does_not_make_the_living_long_dead(self):
        old = (
            ("1 RESI", "2 DATE 1890"),
            ("1 RESI", "2 DATE (in the family since 1890)"),
            ("1 OCCU baker", "2 DATE 1890"),
            ("1 CHR", "2 DATE 1890"),
            ("1 DEAT", "2 DATE 1890"),
        )
        born = ("1 BIRT", "2 DATE 1960")
        for lines in ((*born, *lines) for lines in old):
            self.may_be_living(lines)
        for words in ("(as in the 1850 census)", "(named after her aunt, born 1850)"):
            self.may_be_living(("1 BIRT", f"2 DATE {words}"))
            self.may_be_living(("1 RESI", f"2 DATE {words}"))
            self.may_be_living(("1 BIRT", f"2 DATE {words.strip('()')}"))
        self.may_be_living(("1 BIRT", "2 PLAC 1850 Mill Road, Leeds"))  # the number of a house
        self.may_be_living(("1 BIRT", "2 DATE 3 MAR", "2 PLAC 1850 Mill Road, Leeds"))

    def may_be_living(self, lines, others=()):
        with self.subTest(lines=lines):
            found = self.load(document(record("I1", "Gareth /Quill/", *lines), *others))
            people = [dict(p, id=p["key"]) for p in found["people"]]
            value = {"people": people, "claims": [dict(c, rating="uncertain") for c in found["claims"]]}
            self.assertIn("I1", tree.living(value))

    def test_a_parent_born_centuries_before_does_not_make_the_living_long_dead(self):
        others = record("I2", "Dora /Quill/", "1 BIRT", "2 DATE 1750"), family("F1", "1 WIFE @I2@", "1 CHIL @I1@")
        self.may_be_living(("1 BIRT", "2 DATE 1985"), others)

    def test_words_where_a_date_belongs_are_kept_as_words(self):
        words = "(as in the 1850 census)"
        (fact,) = self.load(document(record("I1", "Gareth /Quill/", "1 BIRT", f"2 DATE {words}", "2 PLAC Leeds")))[
            "claims"
        ]
        self.assertEqual((fact["date"], fact["place"]), ("", "Leeds"))
        self.assertIn("as in the 1850 census", fact["summary"])
        for said, kept in (
            ("(about 1850)", "about 1850"),
            ("(spring of 1850 or 1851)", "spring of 1850 or 1851"),
            ("(about) 1850", "(about) 1850"),
            ("vers 1850", "vers 1850"),  # one word that is not known, and a month in any language
            ("le 12 mai 1850", "le 12 mai 1850"),
            ("15 de mayo de 1850", "15 de mayo de 1850"),
        ):
            row = self.load(document(record("I1", "Gareth /Quill/", "1 BIRT", f"2 DATE {said}")))["people"][0]
            self.assertEqual(row["born"], kept)

    def test_a_date_that_comes_with_words_keeps_both(self):
        for lines in (
            ("2 DATE INT 1850 (from the census of 1851)",),
            ("2 DATE 1850", "3 PHRASE from the census of 1851"),
        ):
            with self.subTest(lines=lines):
                found = self.load(document(record("I1", "Gareth /Quill/", "1 BIRT", *lines)))
                self.assertEqual((found["people"][0]["born"], found["claims"][0]["date"]), ("1850", "1850"))
                self.assertIn("from the census of 1851", found["claims"][0]["summary"])

    def test_a_death_that_was_exported_is_read_back_as_one(self):
        for died in ("1931", "Halifax", "after 1960", "the winter of 1931", "shortly after the war", ""):
            with self.subTest(died=died):
                value = house()
                value["people"][1].update(died=died)
                rows = {p["name"]: p["life"] for p in self.load(gedcom.dump(value))["people"]}
                self.assertEqual(rows["Ada Quillfeather"], "deceased")

    def test_a_death_line_that_says_nothing_does_not_end_a_life(self):
        lives = self.lives(record("I1", "Ada /Quill/", "1 BIRT", "2 DATE 1960", "1 DEAT"))
        self.assertEqual(lives, {"I1": "unknown"})


def person(key, name, life="deceased", **extra):
    return dict({"id": key, "name": name, "aliases": [], "life": life}, **extra)


def claim(key, kind, who, other, rating, summary, **extra):
    base = {"id": key, "kind": kind, "person": who, "rating": rating, "review": None, "summary": summary}
    if other:
        base["other"] = other
    return dict(base, reason="Read it", evidence=[], **extra)


def reading(source, says, stance="supports", where="entry 1"):
    return {"source": source, "where": where, "says": says, "stance": stance, "access": "original"}


def house():
    """Ilse is living. Her forebears are not. She was born when her mother was 60: a year later and it is no birth."""
    data = {
        "format": 1,
        "title": "The house of Ilse Quillfeather",
        "root": "P1",
        "people": [
            person("P1", "Ilse Quillfeather", "living", born="1949, Nether Sallow"),
            person("P2", "Ada Quillfeather", born="4 Mar 1889, Nether Sallow", died="about 1950"),
            person("P3", "Bram Quillfeather", born="spring of 1862", died="1931, Over Sallow, Ambershire"),
            person("P4", "Odile van der Marrowby", aliases=["Odile Quillfeather"]),
            person("P5", "Tobias Quillfeather of the mill"),
            person("P6", "Tobias Quillfeather, carter", born="between 1820 and 1825"),
            person("P7", "Wenna", born="Nether Sallow"),
        ],
        "sources": [
            {"id": "S1", "citation": "Nether Sallow baptisms, entry 14"},
            {"id": "S2", "citation": "Printed index", "copy_of": "S1", "url": "https://example.org/index"},
            {"id": "S3", "citation": "Family bible kept by Ilse Quillfeather"},
        ],
        "claims": [
            claim("C1", "parent", "P1", "P2", "probable", "Ada is the mother of Ilse", role="mother"),
            claim("C2", "parent", "P2", "P3", "confirmed", "Bram is the father of Ada", role="father"),
            claim("C3", "parent", "P2", "P4", "probable", "Odile is the mother of Ada", role="mother"),
            claim("C4", "parent", "P3", "P5", "probable", "Tobias of the mill is the father of Bram", role="father"),
            claim("C5", "parent", "P3", "P6", "uncertain", "Tobias the carter is the father of Bram", role="father"),
            claim("C6", "parent", "P4", "P6", "rejected", "Tobias the carter is the father of Odile", role="father"),
            claim("C7", "parent", "P3", "P7", "family", "Wenna is the mother of Bram", role="mother"),
            claim("C8", "marriage", "P4", "P3", "confirmed", "Bram married Odile", date="2 Jun 1884"),
            claim(
                "C9", "fact", "P3", None, "confirmed", "Bram Quillfeather: occupation: shoemaker", event="occupation"
            ),
            claim("C10", "fact", "P3", None, "uncertain", "Bram served as a drummer", event="military"),
            claim(
                "C11",
                "fact",
                "P2",
                None,
                "probable",
                "Ada was born",
                event="birth",
                date="4 Mar 1889",
                place="Nether Sallow",
            ),
        ],
    }
    data["claims"][1]["evidence"] = [
        reading("S1", "Ada, daughter of Bram\nQuillfeather, shoemaker"),
        reading("S3", "Ilse Quillfeather wrote: Ada was Bram's girl"),
        reading("S2", "Ada, father unknown", "contradicts"),
    ]
    data["claims"][10]["evidence"] = [reading("S1", "born the fourth of March")]
    for row in data["claims"]:
        if row["rating"] in ("probable", "confirmed") and not row["evidence"]:
            row["evidence"] = [reading("S1", "named in the entry")]
    assert not tree.problems(data), tree.problems(data)
    return data


def household():
    """Ilse, the owner, and her parents are living. What the family says about them is all there is."""
    data = {
        "format": 1,
        "title": "Household",
        "root": "P1",
        "people": [
            person("P1", "Ilse Quillfeather", "living", born="3 Mar 1991, Nether Sallow"),
            person("P2", "Corin Quillfeather", "living", born="1962, Over Sallow"),
            person("P3", "Maud Fenwright", "living", born="1964"),
            person("P4", "Ada Quillfeather", born="1930", died="2001"),
            person("P5", "Bram Quillfeather", born="1900", died="1970"),
            person("P6", "Linnet Quillfeather", "living", born="1995"),
        ],
        "sources": [{"id": "S1", "citation": "Told by Ilse Quillfeather"}],
        "claims": [
            claim("C1", "parent", "P1", "P2", "family", "Corin is the father of Ilse", role="father"),
            claim("C2", "parent", "P1", "P3", "family", "Maud is the mother of Ilse", role="mother"),
            claim("C3", "parent", "P2", "P4", "family", "Ada is the mother of Corin", role="mother"),
            claim("C4", "parent", "P4", "P5", "family", "Bram is the father of Ada", role="father"),
            claim("C5", "marriage", "P2", "P3", "uncertain", "Corin married Maud", date="1988", place="Over Sallow"),
            claim(
                "C6", "fact", "P2", None, "uncertain", "Corin Quillfeather: occupation: fletcher", event="occupation"
            ),
            claim("C7", "parent", "P6", "P2", "family", "Corin is the father of Linnet", role="father"),
        ],
    }
    for row in data["claims"]:
        row["evidence"] = [dict(reading("S1", row["summary"]), access="testimony")]
    assert not tree.problems(data), tree.problems(data)
    return data


FAMILY = "From the family, not from a record"


def records(text):
    """{"P1": its lines, "F1": its lines} of a written file."""
    found, key = {}, None
    for line in text.lstrip("\ufeff").splitlines():
        if line.startswith("0 "):
            key = line.split("@")[1] if "@" in line else None
        if key:
            found.setdefault(key, []).append(line)
    return found


class Structure(Files):
    def families(self, text):
        """{(partners, children)} of every family."""
        found = set()
        for key, lines in records(text).items():
            if key.startswith("F"):
                partners = frozenset(x.split("@")[1] for x in lines if x[:6] in ("1 HUSB", "1 WIFE"))
                found.add((partners, frozenset(x.split("@")[1] for x in lines if x.startswith("1 CHIL"))))
        return found

    HOUSE = {
        (frozenset(("P2", "P3")), frozenset(("P1",))),
        (frozenset(("P4",)), frozenset(("P2",))),
        (frozenset(("P2",)), frozenset(("P6",))),
    }

    def test_what_the_family_vouches_for_is_a_family_and_says_so(self):
        text = gedcom.dump(household(), living=True)
        self.assertEqual(self.families(text), self.HOUSE)
        self.assertIn(f"1 FAMC @F1@\n2 NOTE {FAMILY}\n", text)
        self.assertIn("2 DATE 1988\n2 PLAC Over Sallow\n", text)
        self.assertIn(f"2 NOTE {FAMILY}", "\n".join(records(text)["P2"]))
        self.assertNotIn("Not proved (family): Corin is the father of Ilse", text)
        self.assertNotIn("Not proved (uncertain): Corin married Maud", text)
        self.assertIn("NOTE Not proved (family): Bram is the father of Ada", text)
        self.assertEqual(
            self.links(self.load(text)),
            {("P1", "P2", "father"), ("P1", "P3", "mother"), ("P2", "P4", "mother"), ("P6", "P2", "father")},
        )

    def test_the_living_stay_in_their_families_and_nothing_else_is_said_of_them(self):
        text = gedcom.dump(household())
        self.assertEqual(self.families(text), self.HOUSE)
        for key in ("P1", "P2", "P3", "P6"):
            lines = records(text)[key]
            self.assertEqual(lines[1], "1 NAME Living", key)
            for line in lines[2:]:
                self.assertRegex(line, rf"^(1 FAM[CS] @F\d+@|2 NOTE {FAMILY})$", key)
        for needle in ("Ilse", "Corin", "Maud", "Linnet", "Fenwright", "1991", "1962", "1964", "1988", "1995"):
            self.assertNotIn(needle, text)
        for needle in ("Over Sallow", "fletcher", "MARR", "1 SEX", "RESN"):
            self.assertNotIn(needle, text)
        self.assertIn("NOTE Not proved (family): Bram is the father of Ada", text)

    def test_a_proved_marriage_is_the_one_written(self):
        data = household()
        proved = claim("C8", "marriage", "P2", "P3", "probable", "Corin wed Maud", date="1990")
        proved["evidence"] = [reading("S1", "married that year")]
        data["claims"].insert(0, proved)
        text = gedcom.dump(data, living=True)
        self.assertIn("2 DATE 1990\n", text)
        self.assertNotIn("2 DATE 1988\n", text)
        self.assertIn("NOTE Not proved (uncertain): Corin married Maud", text)

    def test_a_proved_link_to_a_living_person_is_joined_the_same_way(self):
        text = gedcom.dump(house())
        name, family_of = records(text)["P1"][1:]
        self.assertEqual(name, "1 NAME Living")
        self.assertIn("1 CHIL @P1@", records(text)[family_of.split("@")[1]])

    def test_what_follows_a_surname_stays_outside_it(self):
        for name, written in (
            ("Albert Edward Thornbarrow Jr.", "Albert Edward /Thornbarrow/ Jr."),
            ("John Quill III", "John /Quill/ III"),
            ("John van der Quill Sr", "John /van der Quill/ Sr"),
            ("Wenna Jr", "Wenna Jr"),
        ):
            data = household()
            data["people"][3]["name"] = name
            text = gedcom.dump(data)
            self.assertIn(f"1 NAME {written}\n", text)
            self.assertEqual(self.people(self.load(text))["P4"]["name"], name)


class Writing(Files):
    def test_the_same_confirmed_and_probable_links_come_back(self):
        text = gedcom.dump(house(), living=True)
        result = self.load(text)
        self.assertEqual(
            self.links(result),
            {("P1", "P2", "mother"), ("P2", "P3", "father"), ("P2", "P4", "mother"), ("P3", "P5", "father")},
        )
        married = {frozenset((c["person"], c["other"])) for c in result["claims"] if c["kind"] == "marriage"}
        self.assertEqual(married, {frozenset(("P3", "P4"))})

    def test_names_dates_places_and_life_come_back(self):
        before = {p["id"]: p for p in house()["people"]}
        after = self.people(self.load(gedcom.dump(house(), living=True)))
        self.assertEqual(set(after), set(before))
        for key, was in before.items():
            self.assertEqual(after[key]["name"], was["name"])
            self.assertEqual(after[key]["aliases"], was["aliases"])
            self.assertEqual(after[key]["born"], was.get("born", ""), key)
            self.assertEqual(after[key]["died"], was.get("died", ""), key)
        self.assertEqual(after["P4"]["life"], "deceased")
        self.assertEqual(after["P1"]["life"], "unknown")  # a file never says that someone is alive

    def test_events_sources_and_quality_are_written(self):
        text = gedcom.dump(house(), version="7.0")
        self.assertTrue(text.startswith("\ufeff0 HEAD\n1 GEDC\n2 VERS 7.0\n"))
        self.assertTrue(text.endswith("0 TRLR\n"))
        self.assertIn("1 OCCU shoemaker\n", text)
        self.assertIn("\n3 TEXT Ada, daughter of Bram\n4 CONT Quillfeather, shoemaker\n", text)
        self.assertIn("\n3 TEXT named in the entry\n", text)
        self.assertIn("\n4 TEXT born the fourth of March\n3 QUAY 2\n", text)
        self.assertIn("2 DATE ABT 1950\n", text)
        self.assertIn("2 DATE BET 1820 AND 1825\n", text)
        self.assertIn("3 PHRASE spring of 1862\n", text)
        self.assertEqual(text.count("\n1 BIRT"), 4, "the birth claim joins the birth already recorded")
        self.assertNotIn("CONC", text)

    def test_a_birth_that_was_ruled_out_is_not_written_and_a_settled_one_comes_first(self):
        """Other programs show the first birth of somebody, so that is the one the page has beside their name."""
        data = household()
        born = claim("C8", "fact", "P5", None, "rejected", "Bram was born in 1900", event="birth", date="1900")
        data["claims"].append(born)
        self.assertNotIn("1900", "\n".join(line for line in records(gedcom.dump(data))["P5"] if "NOTE" not in line))
        born.update(date="3 May 1902", rating="confirmed", evidence=[reading("S1", "born 3 May 1902")])
        dates = [line for line in records(gedcom.dump(data))["P5"] if line.startswith("2 DATE")]
        self.assertEqual(dates[:2], ["2 DATE 3 MAY 1902", "2 DATE 1900"])

    def test_ruling_out_one_day_leaves_the_year_that_was_typed(self):
        """Two entries of one year for one name are common, and only one of them was ruled out."""
        data = household()
        other = claim("C8", "fact", "P5", None, "rejected", "Another Bram", event="birth", date="3 May 1900")
        data["claims"].append(other)
        self.assertIn("2 DATE 1900", records(gedcom.dump(data))["P5"])
        data["people"][4]["born"] = other["date"] = "195?"  # no date, but the very words that were ruled out
        self.assertNotIn("1 BIRT", records(gedcom.dump(data))["P5"])
        data["people"][4]["born"], other["date"] = "May 3, 1900, Leeds", "3 May 1900"
        self.assertNotIn("1 BIRT", records(gedcom.dump(data))["P5"])
        data["claims"].append(dict(other, id="C9", rating="uncertain"))  # and somebody has put it forward again
        self.assertIn("2 DATE 3 MAY 1900", records(gedcom.dump(data))["P5"])

    def test_the_surer_of_two_settled_births_comes_first(self):
        data = household()
        for key, rating, year in (("C8", "probable", "1901"), ("C9", "confirmed", "1902")):
            data["claims"].append(claim(key, "fact", "P5", None, rating, "Born", event="birth", date=year))
        dates = [line for line in records(gedcom.dump(data))["P5"] if line.startswith("2 DATE")]
        self.assertEqual(dates[:3], ["2 DATE 1902", "2 DATE 1901", "2 DATE 1900"])

    def test_unproved_links_are_notes_and_a_ruled_out_parent_keeps_its_reason(self):
        data = house()
        data["claims"][5]["reason"] = "He was at sea that year"
        text = gedcom.dump(data)
        self.assertIn("NOTE Not proved (uncertain): Tobias the carter is the father of Bram", text)
        self.assertIn("NOTE Not proved (family): Wenna is the mother of Bram", text)
        self.assertIn("NOTE Not proved (uncertain): Bram served as a drummer", text)
        self.assertIn("NOTE Ruled out: Tobias the carter is the father of Odile. Why: He was at sea that year\n", text)
        self.assertEqual(text.count("father of Odile"), 1)
        self.assertNotIn("TYPE military", text)

    def test_living_people_are_left_out_unless_asked_for(self):
        text = gedcom.dump(house())
        self.assertNotIn("Ilse", text)
        self.assertNotIn("1949", text)
        self.assertRegex(text, r"0 @P1@ INDI\n1 NAME Living\n1 FAMC @F\d+@\n0 ")
        self.assertIn(privacy.PARTLY, text.replace("\n2 CONC ", ""))
        self.assertIn("Ilse", gedcom.dump(house(), living=True))

    def test_what_is_left_out_is_said_in_the_head_and_never_as_a_title_or_a_note(self):
        data = house()
        for source in data["sources"]:
            source["citation"] += ", lent by Ilse Quillfeather"
        text = gedcom.dump(data)
        self.assertNotIn(privacy.WITHHELD, text)
        self.assertEqual(text.replace("\n2 CONC ", "").count(privacy.PARTLY), 1)

    def test_a_place_after_in_is_written_as_a_place(self):
        data = house()
        data["people"][3]["born"] = "1850 in Leeds"
        self.assertIn("1 BIRT\n2 DATE 1850\n2 PLAC Leeds\n", gedcom.dump(data))

    def test_a_house_number_behind_a_date_is_a_place_and_a_second_date_is_none(self):
        data = house()
        for born, written in {
            "3 May 1850, 14 High Street, Leeds": "2 DATE 3 MAY 1850\n2 PLAC 14 High Street, Leeds\n",
            "May 1850, 2nd Ward, Leeds": "2 DATE MAY 1850\n2 PLAC 2nd Ward, Leeds\n",
            "1850, 14 March 1851": "2 DATE (1850, 14 March 1851)\n",
            "1425, Elm Street": "2 DATE (1425, Elm Street)\n",
        }.items():
            data["people"][3]["born"] = born
            with self.subTest(born=born):
                self.assertIn("1 BIRT\n" + written, gedcom.dump(data))

    def test_an_event_with_its_words_left_out_never_reads_y(self):
        data = house()
        for claim, event in zip([c for c in data["claims"] if c["kind"] == "fact"], ("occupation", "other")):
            claim.update(event=event, rating="probable", date="", place="", summary="Told by Ilse Quillfeather")
        text = gedcom.dump(data, version="7.0")
        self.assertNotRegex(text, r"\n1 (OCCU|EVEN) Y\n")

    def test_someone_of_unknown_life_who_may_be_living_is_left_out_too(self):
        data = house()
        data["people"][0] = person("P1", "Ilse Quillfeather", "unknown")
        self.assertNotIn("Ilse", gedcom.dump(data))
        self.assertEqual(tree.living(data), {"P1"})

    def test_a_value_that_starts_with_an_at_sign_survives(self):
        data = house()
        data["claims"][8]["summary"] = "@ the forge"
        self.assertIn("1 OCCU @@ the forge\n", gedcom.dump(data))


class BringingIn(Files):
    def test_the_same_file_twice_adds_nobody_twice(self):
        case = Case.create(self.folder / "mine", "Mine", "Ada Quillfeather")
        board = Board(case)
        content = document(
            record("I1", "Ada /Quillfeather/", "1 FAMC @F1@"),
            record("I2", "Bram /Quillfeather/", "1 SEX M"),
            record("I3", "Wenna /Quillfeather/", "1 FAMC @F1@"),
            record("I4", "Odi /Marrowby/", "1 BIRT", "2 DATE 1850"),
            family("F1", "1 HUSB @I2@", "1 CHIL @I1@", "1 CHIL @I3@"),
        )
        rows = self.load(content)
        (case.folder / "documents" / "family.ged").write_text(content, encoding="utf-8")
        board.bring_in(rows, "A family tree file", "documents/family.ged")
        before = len(case.tree()["people"])
        again = board.bring_in(rows, "A family tree file", "documents/family.ged", add=True)
        self.assertEqual((again["people"], again["claims"], len(case.tree()["people"])), (0, 0, before))

    def twice(self, between, forget=False, ways=(True, False)):
        """Bring one file in, let something happen, and bring it in again."""
        case = Case.create(self.folder / "mine", "Mine", "Ada Quillfeather")
        board = Board(case)
        content = document(
            record("I1", "Ada /Quillfeather/", "1 BIRT", "2 DATE 1889", "1 FAMC @F1@"),
            record("I2", "Bram /Quillfeather/", "1 SEX M", "1 BIRT", "2 DATE 1860", "2 PLAC Leeds, England"),
            family("F1", "1 HUSB @I2@", "1 CHIL @I1@"),
        )
        rows = self.load(content)
        (case.folder / "documents" / "family.ged").write_text(content, encoding="utf-8")
        board.bring_in(rows, "A family tree file", "documents/family.ged")
        between(case, board)
        if forget:  # as a board from before imports were remembered
            with board.tx() as db:
                db.execute("DELETE FROM kept WHERE name LIKE 'import%'")
        before = case.tree()
        for add in ways:
            again = board.bring_in(rows, "A family tree file", "documents/family.ged", add=add)
            self.assertEqual((again["people"], again["claims"]), (0, 0))
            self.assertNotIn("taken_back", again)
        after = case.tree()
        self.assertEqual((after["claims"], len(after["people"])), (before["claims"], len(before["people"])))
        self.assertEqual(board.problems(), [])
        return before, after

    @staticmethod
    def judge(case, board):
        """Another man is confirmed, and the one in the file is ruled out."""
        for kind, row in (
            ("sources", dict(citation="Baptisms 1889, entry 14")),
            ("people", dict(name="Tobias Kimber", aliases=[], life="deceased")),
        ):
            board.add(kind, row)
        other = board.add("claims", dict(kind="parent", person="P1", other="P3", role="father", summary="Tobias"))["id"]
        reading = dict(source="S2", where="entry 14", says="Ada of Tobias Kimber", stance="supports", access="original")
        board.add_reading(other, reading)
        card = board.take("kit", "P1-father")
        folder = case.folder / "work" / card["folder"]
        (folder / "research.md").write_text("Read the entry.")
        rows = json.loads((folder / "attempts.json").read_text())
        rows[0].update(dict.fromkeys(("query", "locator", "finding", "alternative", "limit", "next"), "x"))
        rows[0].update(read="original", result="partial")
        (folder / "attempts.json").write_text(json.dumps(rows))
        votes = {k: dict(rating="confirmed" if k == other else "rejected", reason="It says so") for k in card["claims"]}
        (folder / "judgments.json").write_text(json.dumps(votes))
        card = board.submit("P1-father", "kit")
        board.review("P1-father", "lou", "pass", card["signature"], opened(case), "It says so")
        board.accept("P1-father")

    def test_a_link_that_was_ruled_out_does_not_come_back(self):
        for forget in (False, True):
            with self.subTest(forget=forget):
                before, _ = self.twice(self.judge, forget)
                ratings = {c["rating"] for c in before["claims"] if c["kind"] == "parent"}
                self.assertEqual(ratings, {"confirmed", "rejected"})
                shutil.rmtree(self.folder / "mine")

    def test_nor_does_what_was_corrected_or_withdrawn_since(self):
        def between(case, board):
            born = next(c["id"] for c in case.tree()["claims"] if c.get("event") == "birth" and c["person"] == "P2")
            link = next(c["id"] for c in case.tree()["claims"] if c["kind"] == "parent")
            board.set_person("P2", {"name": "Abram Quillfeather", "born": "1861, Leeds, England"})
            board.correct(born, {"date": "1861"})
            board.withdraw(link, "Another Ada")

        self.twice(between, ways=(True, True))


class Untrusted(Files):
    def test_a_person_listed_as_their_own_parent_is_said(self):
        result = self.load(
            document(record("I1", "Ada /Quillfeather/", "1 FAMC @F1@"), family("F1", "1 HUSB @I1@", "1 CHIL @I1@"))
        )
        self.assertEqual(result["claims"], [])
        self.assertIn("Left out a link: Ada Quillfeather is listed as their own parent", result["skipped"])

    def test_control_codes_do_not_come_in_with_a_name(self):
        result = self.load(
            document(record("I1", "Ada\x1b[2J /Quill\x07feather\u202e/", "1 OCCU lace\x1b]0;x\x07 maker\x9b"))
        )
        self.assertEqual(result["people"][0]["name"], "Ada[2J Quillfeather")
        self.assertEqual(result["claims"][0]["summary"], "Ada[2J Quillfeather: occupation: lace]0;x maker")


if __name__ == "__main__":
    unittest.main()
