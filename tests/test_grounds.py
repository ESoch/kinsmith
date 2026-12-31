"""Whether a sentence says more than what stands under it."""

import json
import unittest

from kinsmith import grounds
from kinsmith.case import START

FACTS = (
    ("C6", "P4", "residence", "between 1870 and 1875", "Upper Millrace", "Tobias lived at Upper Millrace", "S6"),
    ("C7", "P2", "marriage", "about 1885", "", "Bram married about 1885", "S7"),
    ("C8", "P2", "residence", "1881", "Nether Sallow", "Bram, 19, lodged with a cooper", "S8"),
)
SAID = {
    "S6": ("Rate book of Upper Millrace, 1870-1875", "Tobias Quillfeather, a mill and 160 acres"),
    "S7": ("Letter of Odile Marrowby, undated", "We were wed about 1885, in the month of June"),
    "S8": ("Census of Nether Sallow, 1881, p. 44", "Bram Quillfeather, lodger, 19, shoemaker's man"),
}


def family():
    """The demo's family as its first five records have it: what those say, and nothing that a later one adds."""
    found = json.loads((START / "demo" / "tree.json").read_text(encoding="utf-8"))
    for group, last in (("people", 6), ("sources", 5), ("claims", 5)):
        found[group] = [row for row in found[group] if int(row["id"][1:]) <= last]
    kept = {source["id"] for source in found["sources"]}
    for claim in found["claims"]:
        claim["evidence"] = [reading for reading in claim["evidence"] if reading["source"] in kept]
    return found


def tree():
    """That family, with three facts more."""
    found = family()
    found["sources"] += [{"id": key, "citation": citation} for key, (citation, _) in SAID.items()]
    for key, person, event, date, place, summary, source in FACTS:
        reading = dict(source=source, where="entry 2", says=SAID[source][1], stance="supports", access="original")
        claim = dict(id=key, kind="fact", person=person, event=event, date=date, place=place, summary=summary)
        found["claims"].append(dict(claim, rating="confirmed", review=None, reason="Read", evidence=[reading]))
    return found


def rests(*keys, **said):
    """What a sentence rests on: claims by their ID, and sources with the words read in them."""
    return {"claims": list(keys), "readings": [{"source": key, "says": words} for key, words in said.items()]}


class Setup(unittest.TestCase):
    def refused(self, text, sentence):
        return grounds.refused(text, grounds.under(tree(), sentence))

    def holds(self, text, sentence):
        self.assertEqual(self.refused(text, sentence), [], text)

    def refuses(self, word, text, sentence):
        found = self.refused(text, sentence)
        self.assertTrue(any(line.startswith(f"'{word}'") for line in found), f"{text}: {found}")
        self.assertEqual(len(found), 1, found)


class Years(Setup):
    def test_a_year_has_to_stand_in_the_words_or_the_name_of_a_record_under_it(self):
        self.holds("The will was proved in 1891.", rests("C3"))
        self.holds("Bram lodged with a cooper in 1881.", rests("C8"))
        self.refuses("1892", "The will was proved in 1892.", rests("C3"))
        self.refuses("1889", "Bram was baptised in 1889.", rests("C3"))  # another record's year

    def test_a_year_is_never_more_exact_than_the_record(self):
        self.holds("They married about 1885.", rests("C7"))
        self.refuses("1885", "They married in 1885.", rests("C7"))
        self.holds("Between 1870 and 1875 he lived at Upper Millrace.", rests("C6"))
        self.refuses("1875", "He left Upper Millrace in 1875.", rests("C6"))
        self.holds("He was at the mill in the 1890s.", rests("C3"))  # less exact than 1891
        self.refuses("1870s", "He was at the mill in the 1870s.", rests("C3"))

    def test_the_page_of_a_book_and_the_day_it_was_looked_at_are_no_years(self):
        found = tree()
        found["sources"][3]["citation"] = "Wills, p. 1850 (https://example.org/will : 3 May 2024)"
        for year in ("1850", "2024"):
            self.assertEqual(len(grounds.refused(f"It was {year}.", grounds.under(found, rests("C3")))), 1, year)

    def test_the_years_a_whole_register_covers_date_nothing(self):
        found = tree()
        found["sources"][2]["citation"] = "Nether Sallow baptisms, 1850-1899"
        self.assertEqual(len(grounds.refused("He was baptised in 1850.", grounds.under(found, rests("C5")))), 1)


class Numbers(Setup):
    def test_a_number_in_words_or_figures_has_to_be_held_in_either(self):
        self.holds("He left Bram ten pounds.", rests(S4="my watch and ten pounds"))
        self.holds("He left Bram 10 pounds.", rests(S4="my watch and ten pounds"))
        self.holds("He had a hundred and sixty acres.", rests("C6"))
        self.refuses("twenty", "He left Bram twenty pounds.", rests(S4="my watch and ten pounds"))
        self.refuses("four", "They had four children.", rests("C3"))
        self.refuses("seventeen", "Bram was seventeen.", rests("C8"))

    def test_the_number_of_an_entry_or_a_page_holds_no_other_number(self):
        self.refuses("fourteen", "He had fourteen children.", rests("C1"))
        self.holds("Entry 14 names her father.", rests("C1"))

    def test_a_part_of_the_number_of_an_entry_is_not_that_entry(self):
        self.assertEqual(
            self.refused("Entry 1 names her father.", rests("C1")), ["'1': nothing under it has that number"]
        )

    def test_the_number_a_library_gave_a_record_stands_as_it_is_or_not_at_all(self):
        found = tree()
        found["sources"][2]["citation"] = "Nether Sallow baptisms. County Library, LC-DIG-det-4a27498 and RG11/2345"
        under = grounds.under(found, rests("C5"))
        self.assertEqual(grounds.refused("County Library, LC-DIG-det-4a27498, RG11/2345.", under), [])
        for wrong in ("LC-DIG-det-4a27499", "LC-DIG-det-4a2749", "RG11/234"):
            self.assertTrue(grounds.refused(f"County Library, {wrong}.", under), wrong)

    def test_years_between_two_dates_can_be_counted(self):
        self.holds("Two years after the burial Bram was baptised.", rests("C3", "C4"))
        self.holds("He was about 29 years old when the will was proved.", rests("C3"))
        self.holds("He was aged twenty-eight.", rests("C3"))  # his birthday may have been still to come
        self.refuses("thirty-five", "He was aged thirty-five.", rests("C3"))
        self.refuses("29", "He left 29 sheep.", rests("C3"))  # that counts no years

    def test_a_number_that_was_only_counted_is_told_with_the_two_years(self):
        def counted(text, sentence):
            return grounds.counted(text, grounds.under(tree(), sentence))

        for text, said in (
            ("Tobias was aged 29 when his son was baptised.", "29"),  # Tobias was about 32
            ("He married at twenty-nine.", "twenty-nine"),
        ):
            (line,) = counted(text, rests("C3"))
            self.assertRegex(line, f"^'{said}': no record gives this number. It was counted from 1862 and 1891")
        (line,) = counted("Bram was 19 for two years.", rests("C3", "C4", "C8"))  # the census itself gives 19
        self.assertRegex(line, "^'two': .* from 1860 and 1862")
        for text in ("Two men called Tobias had a mill.", "The will was proved in 1891.", "He left 29 sheep."):
            self.assertEqual(counted(text, rests("C3", "C4")), [], text)

    def test_what_is_cited_can_be_counted(self):
        two = rests(S3="Bram, son of Tobias Quillfeather and Wenna", S5="Tobias Quillfeather, carter, aged 40")
        self.holds("Two men called Tobias Quillfeather lived there.", two)
        self.refuses("Three", "Three men called Tobias Quillfeather lived there.", two)
        self.holds("Two records name his father.", rests("C3"))
        self.refuses("two", "He had two brothers.", rests("C3"))

    def test_one_and_first_are_ordinary_words(self):
        self.holds("No one else fits, and the first of them was a carter.", rests("C4"))


class Days(Setup):
    BOTH = rests(S3="9 February. Bram, son of Tobias", S1="3 March. Ada, daughter of Bram")

    def test_a_month_has_to_be_held_however_it_is_written(self):
        self.holds("They married in June.", rests("C7"))
        self.holds("Bram was baptised on 9 February.", rests(S3="Feb. 9th. Bram, son of Tobias"))
        self.holds("Bram was baptised in February 1862.", rests(S3="9/2/1862 Bram, son of Tobias"))
        self.holds("Bram was baptised on 9 February.", rests(S3="le 9 février, Bram, fils de Tobias"))
        self.refuses("July", "They married in July.", rests("C7"))

    def test_the_day_of_one_date_is_not_joined_to_the_month_of_another(self):
        self.holds("Bram was baptised on 9 February and Ada on March 3.", self.BOTH)
        self.refuses("3 February", "Bram was baptised on 3 February.", self.BOTH)

    def test_the_day_in_the_name_of_a_record_is_held_and_the_day_it_was_looked_at_is_not(self):
        """A newspaper and the list of a ship are known by their day."""
        found = tree()
        found["sources"][3]["citation"] = "Sallow Gazette, 22 July 1891, p. 5 (https://example.org/g : 3 May 2024)"
        ground = grounds.under(found, rests("C3"))
        self.assertEqual(grounds.refused("On 22 July the Gazette named him.", ground), [])
        self.assertEqual(grounds.refused("On July 22, 1891, the Gazette named him.", ground), [])
        for text in ("He had 22 sheep.", "It was 5 July.", "It was 3 May."):
            self.assertEqual(len(grounds.refused(text, ground)), 1, text)

    def test_words_that_only_look_like_a_month(self):
        self.holds("May it be said that he may march?", rests("C3"))
        self.refuses("May", "They married in May.", rests("C7"))


class Quotations(Setup):
    def test_quoted_words_have_to_be_the_records_own(self):
        for text in (
            "He calls him \u201cmy son Bram, shoemaker\u201d.",
            'He calls him "My son Bram".',
            "He calls him 'my son Bram ... in Nether Sallow'.",
        ):
            self.holds(text, rests("C3"))
        self.refuses("my dear son Bram", "He calls him \u201cmy dear son Bram\u201d.", rests("C3"))

    def test_the_words_of_a_researcher_are_no_quotation(self):
        self.refuses("the father of Bram", "He was \u201cthe father of Bram\u201d.", rests("C3"))

    def test_an_apostrophe_opens_no_quotation(self):
        self.holds("The Quillfeathers' mill was Tobias's and his sons' home.", rests("C3"))


class Names(Setup):
    def unnamed(self, text, sentence, ordinary=()):
        return grounds.unnamed(text, grounds.under(tree(), sentence), set(ordinary))

    def test_a_name_that_nothing_holds_is_pointed_at(self):
        self.assertEqual(self.unnamed("He moved to Upper Millrace with Bram.", rests("C3")), ["Upper", "Millrace"])
        self.assertEqual(self.unnamed("Martha Quillfeather kept the mill.", rests("C3")), ["Martha"])
        self.assertEqual(self.unnamed("Martha kept the mill.", rests("C3")), ["Martha"])

    def test_names_that_are_held_are_not(self):
        for text in (
            "Tobias's son Bram was a shoemaker in Nether Sallow.",
            "The Quillfeathers were at the mill.",
            "Bram Quillfeather's father made a Will.",
        ):
            self.assertEqual(self.unnamed(text, rests("C3")), [], text)

    def test_a_name_in_other_letters_is_the_same_name(self):
        said = rests(S3="Абрам, сын Степана")
        self.assertEqual(self.unnamed("The father of Abram was Stepan, not Ivan.", said), ["Ivan"])

    def test_ordinary_words_that_begin_a_sentence_are_no_names(self):
        for text in (
            "Nobody else fits.",
            "Two years later he was dead.",
            "Whether he knew is not said.",
            "It was June. \u201cAda, daughter of Bram\u201d is all it says.",
        ):
            self.assertEqual(self.unnamed(text, rests("C1")), [], text)

    def test_a_word_written_small_elsewhere_is_no_name(self):
        self.assertEqual(self.unnamed("Shoemakers were poor.", rests("C5"), ["shoemakers"]), [])


class Remarks(unittest.TestCase):
    """An agent may add to a reading what the record does not say, in square brackets."""

    SAID = rests(S3="Bram, son of Tobias. Sam[ue]ll his brother [no relationship is stated]")

    def test_a_remark_is_nothing_to_quote(self):
        ground = grounds.under(tree(), self.SAID)
        self.assertEqual(len(grounds.refused("It says \u201cno relationship is stated\u201d.", ground)), 1)
        for words in ("Bram, son of Tobias", "Sam[ue]ll his brother"):
            self.assertEqual(grounds.refused(f"It says \u201c{words}\u201d.", ground), [], words)

    def test_the_words_stand_without_it(self):
        for said, words in (
            ("Bram [so spelled], 34 [no kin stated]", "Bram, 34"),
            ("Sam[ue]ll and Mary", "Sam[ue]ll and Mary"),
            ("[illegible]", ""),
        ):
            self.assertEqual(grounds.spoken(said), words)


class Added(unittest.TestCase):
    def added(self, text, sentence):
        return grounds.added(text, grounds.under(tree(), sentence))

    def test_a_childs_rank_and_a_condition_nobody_recorded_are_pointed_at(self):
        for word, text in (
            ("youngest", "Bram was the youngest child."),
            ("eldest", "Bram, the eldest, stayed at the mill."),
            ("illness", "He died after a long illness."),
            ("poor", "The family was poor."),
            ("wealthy", "He was a wealthy miller."),
            ("descendants", "Bram's descendants have the watch."),
            ("today", "The mill stands today."),
        ):
            self.assertEqual(self.added(text, rests("C3")), [word], text)

    def test_what_the_record_says_is_not(self):
        self.assertEqual(self.added("He was the eldest and died poor.", rests(S3="the eldest son, a poor man")), [])


class Kinship(unittest.TestCase):
    CENSUS = rests("C8")  # "Bram Quillfeather, lodger, 19, shoemaker's man"

    def kinship(self, text, sentence):
        return grounds.kinship(text, grounds.under(tree(), sentence))

    def test_a_word_of_kinship_without_a_link_under_it_is_pointed_at(self):
        for word, text in (
            ("great-grandfather", "In 1881 our great-grandfather Bram lodged with a cooper."),
            ("great-great-uncle", "Bram, a great-great-uncle, was a lodger."),
            ("sons", "One of the sons was a lodger."),
            ("wife", "He lodged there without his wife."),
        ):
            self.assertEqual(self.kinship(text, self.CENSUS), [word], text)

    def test_a_link_carries_it(self):
        self.assertEqual(self.kinship("His father Tobias had a mill, and Bram was a son.", rests("C3", "C6")), [])
        self.assertEqual(self.kinship("His father had a mill.", rests("C6")), ["father"])

    def test_a_marriage_carries_a_wife_and_no_father(self):
        found = tree()
        found["claims"][6].update(kind="marriage", other="P3")
        ground = grounds.under(found, rests("C7"))
        self.assertEqual(grounds.kinship("Our grandfather Bram and his wife were wed.", ground), ["grandfather"])

    def test_what_the_record_itself_says_needs_no_link(self):
        self.assertEqual(self.kinship("It names a son, Bram.", rests(S3="Bram, son of Tobias")), [])
        self.assertEqual(self.kinship("It says \u201cmy father\u201d.", self.CENSUS), [])  # a quotation is looked up
        self.assertEqual(self.kinship("A person at the parsonage saw Bramson.", self.CENSUS), [])


class Sentences(unittest.TestCase):
    def test_each_sentence_stands_by_itself(self):
        for text in (
            "He was baptised at St. Mary's by Mr. J. Quill.",
            "It says \u201cBram, son of Tobias. Abode: the mill\u201d and no more.",
            "Was he the miller?",
            "He signed as \u201cTobias Q.\u201d",
        ):
            self.assertEqual(grounds.not_one(text), "", text)
        for text in ("He was a miller. He had a son.", "He was a miller", "", "He was a\nmiller."):
            self.assertTrue(grounds.not_one(text), text)


if __name__ == "__main__":
    unittest.main()
