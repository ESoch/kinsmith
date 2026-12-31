"""The exported file: 5.5.1 unless 7.0 is asked for, as the 5.5.1 text has it, saying who researched it."""

import re
import unittest

from kinsmith import gedcom
from tests.test_cli import run
from tests.test_gedcom import Files, claim, house, reading, records

LONG = "Ada, daughter of Bram @ the forge " * 30 + "x" * 300 + "@@" * 200 + " " * 300 + "end"


def awkward():
    """`house()` with what is hard to write: long and many lines, at signs, a date in words and facts with no date."""
    data = house()
    who = data["people"][1]["id"]
    for key, event, summary, extra in (
        ("C90", "residence", "Lived above the chandler's", {}),
        ("C91", "burial", "Buried there", {}),
        ("C92", "other", "Kept bees", {}),
        ("C93", "baptism", "Baptised", {"date": "spring of 1862"}),
    ):
        row = claim(key, "fact", who, "", "probable", summary, event=event, **extra)
        row["evidence"] = [reading("S1", LONG + "\n  second line" if key == "C90" else summary)]
        data["claims"].append(row)
    return data


def lines(text):
    return text.lstrip("\ufeff").rstrip("\n").split("\n")


def head(text):
    return lines(text)[: next(n for n, line in enumerate(lines(text)) if n and line.startswith("0 "))]


class Version551(Files):
    def setUp(self):
        super().setUp()
        self.text = gedcom.dump(awkward(), living=True)

    def test_it_is_the_default_and_has_the_header_that_551_requires(self):
        top = head(self.text)
        for line in ("1 SOUR kinsmith", "1 SUBM @U1@", "1 GEDC", "2 VERS 5.5.1", "2 FORM LINEAGE-LINKED"):
            self.assertIn(line, top)
        self.assertIn("1 CHAR UTF-8", top)
        self.assertIn("\n0 @U1@ SUBM\n1 NAME Kinsmith\n", self.text)
        self.assertTrue(self.text.endswith("\n0 TRLR\n"))

    def test_every_line_fits_in_255_characters_and_follows_the_grammar(self):
        level = 0
        for line in lines(self.text):
            self.assertLessEqual(len(line) + 1, 255, line[:80])
            found = re.fullmatch(r"(0|[1-9]\d?) (@[A-Za-z0-9]{1,20}@ )?[A-Z_]+[0-9]?( .*)?", line)
            self.assertTrue(found, line)
            self.assertLessEqual(int(found[1]), level + 1, line)
            level = int(found[1])

    def test_long_words_are_joined_again_exactly_and_no_piece_starts_or_ends_with_a_space(self):
        pieces = [line.split(" ", 2) for line in lines(self.text)]
        self.assertIn("CONC", {piece[1] for piece in pieces})
        roots = gedcom._parse(self.text.lstrip("\ufeff"), [])
        said = [node.value for root in roots for node in under(root) if node.tag == "TEXT"]
        self.assertIn(LONG + "\n  second line", said)
        words = LONG.replace(" " * 300, " ")
        short = gedcom.Writer("5.5.1")
        short.add(1, "NOTE", words)
        for line in short.lines[1:]:
            value = line.split(" ", 2)[2]
            self.assertEqual(value, value.strip(), line)

    def test_every_at_sign_in_words_is_doubled(self):
        for line in lines(self.text):
            value = re.sub(r"^\d+ (@[A-Za-z0-9]+@ )?[A-Z_0-9]+ ?", "", line)
            if not re.fullmatch(r"@[A-Z]\d+@", value):
                self.assertEqual(len(value.replace("@@", "")), len(value.replace("@", "")), line)

    def test_it_uses_nothing_that_only_70_has(self):
        self.assertIn("2 DATE (spring of 1862)\n", self.text)
        self.assertNotIn("PHRASE", self.text)
        self.assertIn("2 TYPE aka\n", self.text)
        self.assertNotIn("TYPE AKA", self.text)
        self.assertNotIn("BURI Y", self.text)
        self.assertIn("1 RESI\n2 NOTE Lived above the chandler's\n", self.text)

    def test_a_note_carries_its_sources_as_words_since_551_gives_a_note_no_citation(self):
        noted = False
        for line in lines(self.text):
            level = int(line.split()[0])
            if level < 2:
                noted = line.startswith("1 NOTE")
            self.assertFalse(noted and " SOUR @" in line, line)
        roots = gedcom._parse(self.text.lstrip("\ufeff"), [])
        notes = [node.value for root in roots for node in under(root) if node.tag == "NOTE" and root.tag == "INDI"]
        self.assertTrue(
            any(note.startswith("Records that do not support") and "\nSource: " in note for note in notes), notes
        )


def parents_from_one_entry():
    """Ada's birth date is only the family's word. One entry names both her parents."""
    data = house()
    data["claims"] = [c for c in data["claims"] if c["id"] in ("C2", "C3")]
    data["people"][1]["born"] = "about 1889"
    for row, says in zip(data["claims"], ("father: Bram", "mother: Odile")):
        row["evidence"] = [reading("S1", says)]
    return data


def block(text, start):
    """The line `start` and the lines below it, down to the next one of its level."""
    all_lines = lines(text)
    first = all_lines.index(start)
    level = int(start.split()[0])
    after = (n for n in range(first + 1, len(all_lines)) if int(all_lines[n].split()[0]) <= level)
    return all_lines[first : next(after, len(all_lines))]


class ParentCitations(Files):
    CITED = [
        "1 SOUR @S1@",
        "2 PAGE entry 1",
        "2 DATA",
        "3 TEXT father: Bram",
        "3 TEXT mother: Odile",
        "2 NOTE Cited for the link to the father (confirmed) and mother (probable), not for any date",
        "2 QUAY 2",
    ]

    def test_the_sources_of_a_parent_link_are_not_put_under_the_birth_date(self):
        for version in gedcom.VERSIONS:
            ada = "\n".join(records(gedcom.dump(parents_from_one_entry(), version=version))["P2"])
            self.assertEqual(block(ada, "1 BIRT"), ["1 BIRT", "2 DATE ABT 1889"], version)
            self.assertEqual(ada.count("SOUR @S1@"), 1, version)
            self.assertEqual(block(ada, "1 SOUR @S1@"), self.CITED, version)

    def test_a_source_that_bears_out_the_birth_keeps_its_rating_there(self):
        data = parents_from_one_entry()
        for key in ("C90", "C91"):  # the same said twice is cited once
            born = claim(key, "fact", "P2", None, "confirmed", "Ada was born", event="birth", date="about 1889")
            born["evidence"] = [reading("S1", "born that year", where="entry 2")]
            data["claims"].append(born)
        for version in gedcom.VERSIONS:
            ada = "\n".join(records(gedcom.dump(data, version=version))["P2"])
            birth = block(ada, "1 BIRT")
            self.assertEqual(birth[2:4], ["2 SOUR @S1@", "3 PAGE entry 2"], version)
            self.assertEqual(birth[-1], "3 QUAY 3", version)
            self.assertEqual(birth.count("4 TEXT born that year"), 1, version)
            self.assertNotIn("NOTE", " ".join(birth), version)
            self.assertEqual(block(ada, "1 SOUR @S1@"), self.CITED, version)

    def test_our_own_file_read_back_gives_the_links_and_what_was_cited(self):
        for version in gedcom.VERSIONS:
            back = self.load(gedcom.dump(parents_from_one_entry(), living=True, version=version))
            links = {(c["person"], c["other"], c["role"]) for c in back["claims"] if c["kind"] == "parent"}
            self.assertEqual(links, {("P2", "P3", "father"), ("P2", "P4", "mother")}, version)
            ada = next(p for p in back["people"] if p["key"] == "P2")
            self.assertEqual(ada["cited"], ["Nether Sallow baptisms, entry 14; entry 1"], version)


class Screened(Files):
    def test_the_words_a_note_now_carries_are_the_screened_ones(self):
        data = house()
        who = data["people"][1]["id"]
        row = claim("C90", "fact", who, "", "uncertain", "Kept bees", event="other")
        row["evidence"] = [reading("S1", "Kept bees, says Ilse Quillfeather " * 12)]
        data["claims"].append(row)
        self.assertIn("Ilse Quillfeather", joined(gedcom.dump(data, living=True)))
        self.assertNotIn("Ilse", joined(gedcom.dump(data)))


def joined(text):
    return re.sub(r"\n\d+ CONC ", "", text)


class Both(Files):
    def test_one_note_says_that_ai_agents_researched_it_and_what_a_rating_means(self):
        for version in gedcom.VERSIONS:
            top = head(gedcom.dump(house(), version=version))
            self.assertEqual(sum(line.startswith("1 NOTE ") for line in top), 1, version)
            said = gedcom._parse("\n".join(top), [])[0].text("NOTE")
            for word in ("AI agents", "confirmed", "probable", "family", "not proved", "second agent", "QUAY"):
                self.assertIn(word, said, version)

    def test_70_is_written_when_asked_for_and_both_come_back_the_same(self):
        seven, old = (gedcom.dump(awkward(), living=True, version=v) for v in ("7.0", "5.5.1"))
        self.assertIn("2 VERS 7.0\n", seven)
        self.assertNotIn("CONC", seven)
        self.assertNotIn("1 CHAR", seven)
        self.assertNotIn("SUBM", seven)
        back = [self.load(text) for text in (seven, old)]
        # 7.0 gives a note its citations, so what comes back as cited differs; the people do not
        people = [[{k: v for k, v in p.items() if k != "cited"} for p in b["people"]] for b in back]
        self.assertEqual(people[0], people[1])
        links = [{(c["kind"], c["person"], c.get("other"), c.get("role")) for c in b["claims"]} for b in back]
        self.assertEqual(links[0], links[1])


def under(node):
    yield node
    for child in node.children:
        yield from under(child)


class Command(Files):
    def test_the_version_is_551_unless_70_is_asked_for(self):
        case = str(self.folder / "mine")
        self.assertEqual(run("new", case, "--person", "Ada Quillfeather")[0], 0)
        for name, more, version in (("a.ged", (), "5.5.1"), ("b.ged", ("--version", "7.0"), "7.0")):
            code, out, err = run("--case", case, "export", str(self.folder / name), *more)
            self.assertEqual(code, 0, err)
            self.assertIn(f"2 VERS {version}\n", (self.folder / name).read_text(encoding="utf-8"))
        self.assertNotEqual(run("--case", case, "export", str(self.folder / "c.ged"), "--version", "6")[0], 0)


if __name__ == "__main__":
    unittest.main()
