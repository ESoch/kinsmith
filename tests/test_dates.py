"""The latest year that words about a date can mean.

What is honest is written down here by hand, apart from the program: how much later than the figures each word allows.
The program may read less than this and never more: a year it gives is never earlier than the honest one, and where
the words set no limit it gives none.
"""

import itertools
import random
import re
import unittest
from datetime import date

from kinsmith import dates
from kinsmith import tree as T
from tests.awkward import FIGURE_MISSING

EXACT, ROUGH, NO_LIMIT = 0, 5, None  # how many years after the figures the words still allow
OLD = date.today().year - T.OLDEST

IN_FRONT = (
    ("", EXACT),
    ("born", EXACT),
    ("b.", EXACT),
    ("in", EXACT),
    ("the", EXACT),
    ("early", EXACT),
    ("mid", EXACT),
    ("late", EXACT),
    ("before", EXACT),
    ("bef", EXACT),
    ("by", EXACT),
    ("spring", EXACT),
    ("sometime in", EXACT),
    ("about", ROUGH),
    ("abt", ROUGH),
    ("around", ROUGH),
    ("approx", ROUGH),
    ("circa", ROUGH),
    ("ca.", ROUGH),
    ("c.", ROUGH),
    ("roughly", ROUGH),
    ("probably", ROUGH),
    ("perhaps", ROUGH),
    ("possibly", ROUGH),
    ("maybe", ROUGH),
    ("est", ROUGH),
    ("cal", ROUGH),
    ("vers", ROUGH),
    ("um", ROUGH),
    ("after", NO_LIMIT),
    ("aft", NO_LIMIT),
    ("since", NO_LIMIT),
    ("sometime after", NO_LIMIT),
    ("some time after", NO_LIMIT),
    ("born after", NO_LIMIT),
    ("probably after", NO_LIMIT),
    ("in or after", NO_LIMIT),
    ("on or after", NO_LIMIT),
    ("not before", NO_LIMIT),
    ("no earlier than", NO_LIMIT),
    ("later than", NO_LIMIT),
    ("at least", NO_LIMIT),
    ("post", NO_LIMIT),
    (">", NO_LIMIT),
    (">=", NO_LIMIT),
    ("nach", NO_LIMIT),
    ("apres", NO_LIMIT),
)
BEHIND = (
    ("", EXACT),
    (", Ohio", EXACT),
    (", Cleveland, Ohio", EXACT),
    (" in Leeds", EXACT),
    (" at the latest", EXACT),
    ("?", ROUGH),
    (" or thereabouts", ROUGH),
    (" or so", ROUGH),
    ("ish", ROUGH),
    (" or later", NO_LIMIT),
    (" or after", NO_LIMIT),
    (" and after", NO_LIMIT),
    (" onwards", NO_LIMIT),
    (" at the earliest", NO_LIMIT),
    (" if not later", NO_LIMIT),
    (" to date", NO_LIMIT),
    ("+", NO_LIMIT),
    ("-", NO_LIMIT),
    (", or was it 1999", NO_LIMIT),
    (", though some say 1999", NO_LIMIT),
    (" (aged 3 months)", EXACT),
)


def forms(year):
    """(the figures as they are written, the last year they can mean) for one year."""
    hundred, short = divmod(year, 100)
    found = [
        (f"{year}", year),
        (f"12 May {year}", year),
        (f"May {year}", year),
        (f"May 12, {year}", year),
        (f"{year}-05-12", year),
        (f"12/05/{year}", year),
        (f"12.05.{year}", year),
        (f"Q2 {year}", year),
        (f"3/15 May {year}", year),
        (f"May 3/15, {year}", year),
        (f"{year}-{year + 30}", year + 30),
        (f"{year} to {year + 30}", year + 30),
        (f"{year} or {year + 30}", year + 30),
        (f"between {year} and {year + 30}", year + 30),
        (f"{year}/{(year + 1) % 100:02d}", year + 1),
    ]
    if year % 10 == 0:  # the 1900s are a hundred years to most people, the 1910s are ten
        end = year + (99 if short == 0 else 9)
        found += [(f"{year}s", end), (f"{year}'s", end)]
    if year % 10 < 9:  # 1916-7 is 1916 and 1917 to many, whatever a machine means by it
        found.append((f"{year}-{year % 10 + 1}", year + 1))
    if short < 60:  # 1900-50, 1910-20
        found += [(f"{year}-{short + 40:02d}", year + 40), (f"{year}/{short + 40:02d}", year + 40)]
    return found


def honest(figures, *allowed):
    """The latest year: none when any word takes the limit away, else the figures and the most that any word adds."""
    return None if NO_LIMIT in allowed else figures + max(allowed)


def cases(years=(1900, 1905, 1910, 1916, 1950, 1999, 2000)):
    """Every word in front with every way of writing each year and everything behind it, and words in front in twos."""
    for year in years:
        for (front, before), (form, figures), (back, after) in itertools.product(IN_FRONT, forms(year), BEHIND):
            yield f"{front} {form}{back}".strip(), honest(figures, before, after)
    pick = random.Random(1900)
    for _ in range(3000):
        (one, first), (two, second) = pick.sample(IN_FRONT, 2)
        form, figures = pick.choice(forms(pick.randrange(1900, 2001)))
        back, after = pick.choice(BEHIND)
        yield f"{one} {two} {form}{back}".strip(), honest(figures, first, second, after)


FOUR_FIGURES = re.compile(r"(?<!\d)(?:1\d{3}|20\d\d)(?!\d)")  # a year, as anybody would write one
GAPS = ("?", "", "-", "x", "_", "??", "0?")  # what stands where the last figure of the year is not known


def missing(years=(1850, 1900, 1950, 1958, 2000)):
    """The same words with a figure of every year missing, or of the first year only. None of them is a year."""
    for year in years:
        for (front, _), (form, _), (back, _) in itertools.product(IN_FRONT, forms(year), BEHIND[:5]):
            for gap in GAPS:
                short = (lambda found, gap=gap: found[0][: 4 - max(len(gap), 1)] + gap) if gap else (lambda f: f[0][:3])
                yield f"{front} {FOUR_FIGURES.sub(short, form)}{back}".strip()
                if len(FOUR_FIGURES.findall(form)) > 1:
                    yield f"{front} {FOUR_FIGURES.sub(short, form, count=1)}{back}".strip()


def person(**said):
    return {"id": "P1", "name": "Colin Quandary", "aliases": [], "life": "unknown", **said}


def fact(event, words):
    return dict(id="C1", kind="fact", person="P1", rating="uncertain", event=event, date=words, evidence=[])


class OneDate(unittest.TestCase):
    """Whether two ways of writing a date mean one: only then does ruling out the one rule out the other."""

    def test_the_same_date_in_other_words(self):
        for one, *others in (
            (
                "3 May 1862",
                "May 3, 1862",
                "1862-05-03",
                "3rd of May 1862",
                "3 mai 1862",
                "born 3 May 1862",
                "03 May 1862.",
            ),
            ("15 March 1897", "3/15 March 1897", "15 March 1897, aged 3", "March 3/15, 1897"),
            ("about 1862", "c1862", "abt. 1862", "circa 1862", "1862?"),
            ("May 1862", "Mai 1862", "1862-05"),
            ("between 1860 and 1862", "1860-1862", "1860-62"),
        ):
            for other in others:
                with self.subTest(one, other=other):
                    self.assertEqual(dates.meaning(one), dates.meaning(other))

    def test_a_date_that_says_more_or_less_is_another(self):
        for group in (
            ("1862", "January 1862", "1 January 1862", "Q1 1862", "about 1862", "before 1862", "1860s"),
            ("May 1862", "1 May 1862", "April 1862", "May 1863"),
            ("between January 1860 and 1862", "between 1860 and 1862"),
            ("5 frimaire an vii", "6 frimaire an vii", "an vii"),
            ("195?", "196?"),
        ):
            for n, one in enumerate(group):
                for other in group[n + 1 :]:
                    with self.subTest(one, other=other):
                        self.assertNotEqual(dates.meaning(one), dates.meaning(other))


class Generated(unittest.TestCase):
    def test_no_year_is_earlier_than_the_honest_one(self):
        read = 0
        for words, latest in cases():
            got = dates.year(words)
            read += got is not None
            if got is not None and (latest is None or got < latest):
                with self.subTest(words=words):
                    self.assertEqual(got, latest)
        self.assertGreater(read, 2000)  # it does read a good many of them

    def test_nobody_looks_long_dead_who_may_not_be(self):
        """The same words as a birth, as a fact of birth and as the date of a record, in a tree with nobody else."""
        for words, latest in cases(years=(1900, 1910, OLD - 4, OLD)):
            if latest is not None and not T.recent(latest):
                continue
            trees = (
                {"people": [person(born=words)], "claims": []},
                {"people": [person()], "claims": [fact("birth", words)]},
                {"people": [person()], "claims": [fact("residence", words)]},
            )
            for tree in trees:
                if "P1" not in T.living(tree):
                    with self.subTest(words=words, claims=len(tree["claims"])):
                        self.assertIn("P1", T.living(tree))

    def test_a_year_that_is_read_stands_in_the_words_with_four_figures(self):
        """Whatever is read, no year of it is earlier than the earliest year written out in full, but for "about"."""
        words = itertools.chain((text for text, _ in cases()), missing(), FIGURE_MISSING, ("999", "2100", "12 May 999"))
        for text in dict.fromkeys(words):  # years that differ only in the missing figure give the same words
            found = dates.read(dates.split(text)[0])
            written = [int(year) for year in FOUR_FIGURES.findall(text)]
            given = [year for year in (found or ())[:3] if year is not None]
            if found and (not written or min(given) < min(written) - ROUGH):
                with self.subTest(words=text):
                    self.assertEqual(given, written)

    def test_a_year_with_a_figure_missing_is_no_year(self):
        """Not as a birth, not as the date of a marriage or of any other record, alone or beside a whole year."""
        count = 0
        for text in dict.fromkeys(itertools.chain(missing(), FIGURE_MISSING)):
            count += 1
            trees = (
                {"people": [person(born=text)], "claims": []},
                {"people": [person()], "claims": [fact("birth", text)]},
                {"people": [person()], "claims": [fact("residence", text)]},
                {"people": [person(), person(id="P2")], "claims": [dict(fact("", text), kind="marriage", other="P2")]},
            )
            read = dates.year(text), dates.year(text, census=True), dates.seen(text), dates.first_year(text)
            alive = [sorted(T.living(tree)) for tree in trees]
            if any(read) or alive != [["P1"], ["P1"], ["P1"], ["P1", "P2"]]:
                with self.subTest(words=text):
                    self.assertEqual((read, alive), ((None,) * 4, [["P1"], ["P1"], ["P1"], ["P1", "P2"]]))
        self.assertGreater(count, 10000)


class MayBeLiving(unittest.TestCase):
    """The forms that now give a year. Somebody is long dead by one only where the latest year in it says so."""

    def living(self, born):
        return "P1" in T.living({"people": [person(born=born)], "claims": []})

    def test_a_late_date_in_these_forms_keeps_them_private(self):
        late = OLD + 1  # the first year that does not show anybody to be dead
        for words in (
            f"3/15 May {late}",
            f"{late} (aged 3 months)",
            f"1850 or {late} (aged 3 months)",
            f"May 3/15, {late}",
            "25 December 1915/7 January 1916",
        ):
            with self.subTest(words=words):
                self.assertTrue(self.living(words))

    def test_two_months_joined_by_and_fall_in_the_year_behind_them(self):
        for words in ("July and August 1926", "Jul and Aug 1926", "juillet et aout 1926"):
            with self.subTest(words):
                found = dates.read(words)
                self.assertEqual((found and (found.first, found.last), dates.short(words)), ((1926, 1926), "1926"))
        self.assertIsNone(dates.read("July and 1926"))

    def test_an_old_one_is_read(self):
        for words in ("3/15 March 1897", "5 Frimaire an VII", "1890 (aged 3 months)"):
            with self.subTest(words=words):
                self.assertFalse(self.living(words))
                self.assertIsNotNone(dates.at_latest(words))

    def test_a_french_date_is_no_more_a_death_than_other_french_words(self):
        self.assertIsNone(dates.ends("5 Frimaire an VII"))
        self.assertEqual(str(dates.ends("3/15 March 1897")), "1897-03-15")
        self.assertIsNotNone(dates.ends("1890 (aged 3 months)"))


class Written(unittest.TestCase):
    """The grammar, form by form: (the earliest year, the latest year). None is no limit on that side."""

    def test_what_each_form_means(self):
        for words, years in (
            ("1850", (1850, 1850)),
            ("3 Mar 1850", (1850, 1850)),
            ("3rd of March 1850", (1850, 1850)),
            ("March 3, 1850", (1850, 1850)),
            ("Mar 1850", (1850, 1850)),
            ("1850-03-03", (1850, 1850)),
            ("03/03/1850", (1850, 1850)),
            ("12.05.1850", (1850, 1850)),
            ("12-May-1850", (1850, 1850)),
            ("06/1850", (1850, 1850)),
            ("spring 1850", (1850, 1850)),
            ("Q2 1871", (1871, 1871)),
            ("1871 Q2", (1871, 1871)),
            ("1731/2", (1731, 1732)),
            ("3/15 March 1897", (1897, 1897)),  # Old and New Style
            ("25 March/6 April 1897", (1897, 1897)),
            ("March 3/15, 1897", (1897, 1897)),
            ("1890 (aged 3 months)", (1890, 1890)),
            ("1890, aged 2 years and 3 months", (1890, 1890)),
            ("1890 aged 10 days", (1890, 1890)),
            ("5 Frimaire an VII", (1798, 1798)),
            ("12 Germinal an 7", (1799, 1799)),
            ("5 Nivôse an VII", (1798, 1799)),  # the month runs over the new year
            ("an VII", (1798, 1799)),
            ("l'an VII", (1798, 1799)),
            ("le 5 frimaire de l'an VII de la République", (1798, 1798)),
            ("vers l'an VII", (1793, 1804)),
            ("11 Feb 1731/32", (1731, 1732)),
            ("1 Jan 1850 (Julian)", (1850, 1850)),
            ("died 1902", (1902, 1902)),
            ("bur. 14 Mar 1887", (1887, 1887)),
            ("born 1850", (1850, 1850)),
            ("the 1850s", (1850, 1859)),
            ("1850's", (1850, 1859)),
            ("late 1850s", (1850, 1859)),
            ("the 1800s", (1800, 1899)),
            ("mid 1900s", (1900, 1999)),
            ("about 1830", (1825, 1835)),
            ("abt 1850", (1845, 1855)),
            ("c1850", (1845, 1855)),
            ("ca. 1850", (1845, 1855)),
            ("1850?", (1845, 1855)),
            ("estimated 1850", (1845, 1855)),
            ("calculated 1850", (1845, 1855)),
            ("1850 or thereabouts", (1845, 1855)),
            ("between 1861 and 1871", (1861, 1871)),
            ("between 1861 & 1871", (1861, 1871)),
            ("1861-1871", (1861, 1871)),
            ("1861-71", (1861, 1871)),
            ("1900-50", (1900, 1950)),
            ("1916-7", (1916, 1917)),
            ("1850-9", (1850, 1859)),
            ("1958-5", (1958, 1958)),
            ("1850/60", (1850, 1860)),
            ("from 1850 to 1860", (1850, 1860)),
            ("about 1900 to 1950", (1895, 1955)),
            ("1850 or 1851", (1850, 1851)),
            ("before 1850", (None, 1850)),
            ("by 1850", (None, 1850)),
            ("to 1850", (None, 1850)),
            ("after 1850", (1850, None)),
            ("from about 1900", (1895, None)),
            ("since 1850", (1850, None)),
            ("sometime after 1900", (1900, None)),
            ("vers 1850", (1845, 1855)),
            ("um 1850", (1845, 1855)),
            ("le 12 mai 1850", (1850, 1850)),
            ("März 1850", (1850, 1850)),
            ("entre 1861 et 1871", (1861, 1871)),
            ("tussen 1861 en 1871", (1861, 1871)),
            ("avant 1850", (None, 1850)),
            ("1850, Leeds, England", (1850, 1850)),
            ("May 12, 1850, Leeds", (1850, 1850)),
            ("1850 in Leeds", (1850, 1850)),
            ("1850 near Leeds", (1850, 1850)),
            ("1850, near Leeds, England", (1850, 1850)),
            ("1850, Ward 3, Leeds", (1850, 1850)),
            ("1850, Leeds LS1 4AB", (1850, 1850)),
        ):
            with self.subTest(words=words):
                self.assertEqual((dates.first_year(words), dates.year(words)), years)

    def test_what_is_not_understood_gives_no_year_at_all(self):
        for words in (
            "20th century",
            "1850 census",
            "census 1850",
            "aged 40 in 1891",
            "1850 Mill Road",
            "1850ish",
            "an XV",
            "an 0",
            "an 1890",
            "5 an VII",
            "25 December 1915/7 January 1916",
            "1900+",
            ">1900",
            "1900 or after",
            "in or after 1900",
            "after 1900-50",
            "0000",
            "31 Feb 1850",
            "1855s",
            "1850/53x",
            "1850, though some say 1950",
            "1850, leeds",  # a place is written as one
            "1850, 1950",
            "1850, 195?",
            "1850, 12",
            "1850, 12 Mill Road, Leeds",  # a part that begins with a figure: which number is the year?
            "1850, 4 May 1955",
            "1530, 4 May 1955",
            "1850, Leeds (born 1955)",
            "1850, (1950)",
            "1850, 1950s",
            "1850, Leeds 1955",
            "1850 in 1955 Leeds",
            "1850 in Leeds, 4 May 1955",
            "1850, at the wedding",
            "1850, in hospital",
            "1850, near enough",
            "1850, +",
            "1850 in >",
            "1850, (still going strong)",
            "1850 1950",
            "1850 (not 1950)",
            "1850s-1950s",
            "1850 and 1950",
            "1850??",
            "from 1850 on",
            "",
            None,
        ):
            with self.subTest(words=words):
                self.assertEqual((dates.first_year(words), dates.year(words)), (None, None))

    def test_a_census_dates_a_record_and_no_birth(self):
        self.assertEqual(dates.year("1850 census", census=True), 1850)
        self.assertEqual(dates.year("the 1850 census", census=True), 1850)
        self.assertIsNone(dates.year("as in the 1850 census", census=True))

    def test_a_death_after_a_year_shows_that_they_were_alive_in_it(self):
        for words, year in (
            ("after 1891", 1891),
            ("after about 1891", 1896),
            ("1902", 1902),
            ("about 1902", 1907),
            ("before 1902", 1902),
            ("sometime", None),
            ("1891 or after", None),
        ):
            with self.subTest(words=words):
                self.assertEqual(dates.seen(words), year)

    def test_whether_a_year_may_be_recent_errs_late(self):
        for words, year in (("1850", 1850), ("the 1850s", 1859), ("1850 Mill Road", 1850), ("the war", None)):
            with self.subTest(words=words):
                self.assertEqual(dates.at_latest(words), year)
        self.assertTrue(T.recent(dates.at_latest("after 1700")))


class Somewhere(unittest.TestCase):
    def test_a_place_may_be_somewhere_near_another(self):
        for text, place in (
            ("roughly 1930, somewhere near Leeds", "somewhere near Leeds"),
            ("about 1930, somewhere in Kent", "somewhere in Kent"),
        ):
            with self.subTest(text=text):
                self.assertEqual(dates.split(text), (text.partition(",")[0], place))
        self.assertEqual(dates.split("1930, somewhere warm")[0], "")


class AHouseNumberOrADay(unittest.TestCase):
    def test_a_month_after_the_number_makes_it_a_day_and_no_place(self):
        for month in (*dates.MONTH_NAMES, *dates.CODES, "sept"):
            name = month.title()
            for behind in (f"4 {name}", f"4th of {name}", f"4 {name}., Leeds", f"4 {name} in Leeds"):
                for text in (f"1890, {behind}", f"3 May 1890, {behind}"):
                    with self.subTest(text=text):
                        self.assertEqual(dates.date_and_place(text), ("", text))

    def test_a_house_number_before_a_street_stays_a_place(self):
        for place in ("14 High Street", "4 March Street", "4 May Terrace", "4 May Terrace, Leeds"):
            with self.subTest(place=place):
                self.assertEqual(dates.date_and_place(f"1890, {place}"), ("1890", place))


if __name__ == "__main__":
    unittest.main()
