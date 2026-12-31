"""What the timeline and the stats page are given. Everyone here is invented."""

import itertools
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kinsmith import chronicle, site
from kinsmith.board import Board
from kinsmith.case import Case
from tests.test_board import Setup


def person(key, name, life="deceased", **more):
    return dict({"id": key, "name": name, "aliases": [], "life": life}, **more)


def claim(key, kind, who, rating, **more):
    reading = {"source": "S9", "where": "p. 4", "says": "as entered", "stance": "supports", "access": "original"}
    row = {"id": key, "kind": kind, "person": who, "rating": rating, "review": None, "summary": f"{key} about {who}"}
    return dict(dict(row, reason="Read", evidence=[reading]), **more)


def link(key, child, parent, role="father", rating="confirmed", **more):
    return claim(key, "parent", child, rating, other=parent, role=role, **more)


def fact(key, who, event, date, rating="confirmed", **more):
    return claim(key, "fact", who, rating, event=event, date=date, **more)


def marriage(key, one, two, date, rating="confirmed", **more):
    return claim(key, "marriage", one, rating, other=two, date=date, **more)


def tree(people, claims, sources=()):
    value = {"format": 1, "title": "Invented family", "root": "P1", "people": people}
    sources = list(sources)
    if any(row["source"] == "S9" for c in claims for row in c["evidence"]):
        sources.append({"id": "S9", "citation": "Nether Sallow parish register"})
    return dict(value, sources=sources, claims=claims)


class Page(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        self.cases = 0

    def case_with(self, value):
        self.cases += 1
        case = Case.create(self.temp / f"mine-{self.cases}", "Mine", "Ada Quillfeather")
        case.write_tree(value)
        return case

    def data(self, value):
        case = self.case_with(value)
        return site.data(case, Board(case))

    def shared(self, value):
        case = self.case_with(value)
        return site.share_data(case, Board(case))


def marks(data):
    return [(e["what"], e["people"], e["first"], e["last"], e["claim"]) for e in data["events"]]


class Events(Page):
    def family(self, *claims, **born):
        people = [
            person("P1", "Ada Quillfeather"),
            person("P2", "Bram Quillfeather"),
            person("P3", "Odile Marrowby"),
            person("P4", "Tobias Quillfeather"),
        ]
        for row in people:
            row.update(born.get(row["id"], {}))
        links = [link("C1", "P1", "P2"), link("C2", "P1", "P3", "mother", "probable"), link("C3", "P2", "P4")]
        return tree(people, [*links, *claims])

    def test_a_tree_of_known_events_gives_exactly_those_marks_in_time_order(self):
        data = self.data(
            self.family(
                fact("C4", "P2", "baptism", "3 May 1862", place="Nether Sallow"),
                marriage("C5", "P2", "P3", "1885"),
                fact("C6", "P4", "burial", "1895"),
                fact("C7", "P4", "residence", "1871"),
                fact("C8", "P4", "migration", "1866"),
                fact("C9", "P4", "occupation", "1861"),
                fact("C10", "P4", "military", "1855"),
                fact("C11", "P4", "other", "1860"),
                fact("C12", "P4", "residence", ""),
                P1={"born": "1889, Leek", "died": "1950"},
            )
        )
        self.assertEqual(
            marks(data),
            [
                ("military", ["P4"], 1855, 1855, "C10"),
                ("other", ["P4"], 1860, 1860, "C11"),
                ("occupation", ["P4"], 1861, 1861, "C9"),
                ("baptism", ["P2"], 1862, 1862, "C4"),
                ("migration", ["P4"], 1866, 1866, "C8"),
                ("residence", ["P4"], 1871, 1871, "C7"),
                ("marriage", ["P2", "P3"], 1885, 1885, "C5"),
                ("birth", ["P1"], 1889, 1889, None),
                ("burial", ["P4"], 1895, 1895, "C6"),
                ("death", ["P1"], 1950, 1950, None),
            ],
        )
        baptism = data["events"][3]
        self.assertEqual(
            {k: baptism[k] for k in ("id", "branch", "date", "place")},
            {"id": "C4", "branch": 0, "date": "3 May 1862", "place": "Nether Sallow"},
        )
        born = data["events"][7]
        self.assertEqual((born["id"], born["date"], born["place"]), ("P1-born", "1889", "Leek"))
        self.assertEqual(data["events"][0]["branch"], 1)  # the father's father

    def test_a_dated_note_is_told_in_its_own_words(self):
        note = fact("C9", "P4", "other", "July and August 1926", summary="Tobias drove to the coast and back")
        data = self.data(self.family(note, fact("C10", "P4", "other", "1927")))
        data["claims"][-1]["summary"] = ""  # as where the copy for relatives held the words back
        (event,) = chronicle.events(data)["events"]
        self.assertEqual(
            (event["what"], event["first"], event["last"], event["summary"]),
            ("other", 1926, 1926, "Tobias drove to the coast and back"),
        )

    def test_a_note_shows_nobody_alive_and_dates_nobody(self):
        """A stone can be set, or a will read, long after: a note is no sign of life."""
        rows = [fact("C9", "P4", "burial", "1891"), fact("C10", "P2", "residence", "1871")]
        with_notes = [*rows, fact("C11", "P4", "other", "1950"), fact("C12", "P3", "other", "1902")]
        before, after = self.data(self.family(*rows)), self.data(self.family(*with_notes))
        self.assertEqual(after["spans"], before["spans"])
        self.assertEqual(after["undated"], before["undated"])
        self.assertIn("P3", after["undated"])

    def test_a_date_covers_the_years_its_words_allow_and_no_more_exactly(self):
        said = {
            "about 1866": (1861, 1871),
            "1862": (1862, 1862),
            "before 1850": (None, 1850),
            "after 1891": (1891, None),
            "between 1860 and 1865": (1860, 1865),
            "1890s": (1890, 1899),
        }
        rows = [fact(f"C{10 + n}", "P4", "residence", words) for n, words in enumerate(said)]
        none = [fact("C20", "P4", "residence", ""), fact("C21", "P4", "residence", "long ago")]
        data = self.data(self.family(*rows, *none))
        self.assertEqual({e["date"]: (e["first"], e["last"]) for e in data["events"]}, said)

    def test_a_claim_is_drawn_by_how_sure_it_is_and_one_ruled_out_not_at_all(self):
        ratings = ("confirmed", "probable", "family", "uncertain", "rejected")
        rows = [fact(f"C{10 + n}", "P2", "residence", str(1870 + n), rating) for n, rating in enumerate(ratings)]
        data = self.data(self.family(*rows))
        self.assertEqual(
            {e["claim"]: e["sure"] for e in data["events"]},
            {"C10": True, "C11": True, "C12": True, "C13": False},
        )

    def test_events_of_somebody_whose_link_is_not_established_are_open(self):
        for rating, sure in (("confirmed", True), ("probable", True), ("uncertain", False), ("family", False)):
            with self.subTest(rating):
                born = fact("C8", "P4", "birth", "1830")
                value = self.family(fact("C9", "P4", "residence", "1871"), born)
                value["claims"][2]["rating"] = rating
                self.assertEqual({e["sure"] for e in self.data(value)["events"]}, {sure})

    def test_a_relative_off_the_line_is_sure_only_through_established_links(self):
        people = [person(f"P{n}", f"Person {n} Quillfeather") for n in range(1, 7)]
        claims = [
            *(fact(f"C{10 + n}", f"P{n}", "birth", str(1800 + n)) for n in range(1, 7)),
            link("C1", "P1", "P2", "father", "uncertain"),
            link("C2", "P1", "P3", "mother", "confirmed"),
            marriage("C3", "P1", "P4", "1830"),
            claim("C4", "sibling", "P1", "uncertain", other="P5"),
            # P6 is the half brother through the mother. His own father says nothing about P2.
            link("C5", "P6", "P3", "mother", "confirmed"),
            link("C6", "P6", "P2", "father", "confirmed"),
        ]
        data = self.data(tree(people, claims))
        born = {e["people"][0]: e["sure"] for e in data["events"] if e["what"] == "birth"}
        self.assertEqual(born, {"P1": True, "P2": False, "P3": True, "P4": True, "P5": False, "P6": True})

    def test_a_birth_written_on_the_person_and_claimed_too_is_one_event(self):
        data = self.data(
            self.family(
                fact("C9", "P2", "birth", "3 May 1862", "uncertain"),
                fact("C10", "P2", "birth", "about 1864", "uncertain"),
                fact("C11", "P2", "baptism", "1862"),
                fact("C12", "P4", "death", "1899", "probable"),
                fact("C13", "P4", "death", "1901", "uncertain"),
                marriage("C14", "P2", "P3", "1885"),
                fact("C15", "P3", "marriage", "1885"),
                P2={"born": "1862"},
                P4={"died": "1899"},
            )
        )
        self.assertEqual(
            sorted((what, claim) for what, _, _, _, claim in marks(data)),
            [("baptism", "C11"), ("birth", "C9"), ("death", "C12"), ("marriage", "C14")],
        )

    def test_a_date_that_was_ruled_out_does_not_come_back_from_the_person(self):
        data = self.data(
            self.family(
                fact("C9", "P2", "birth", "1862", "rejected"),
                fact("C10", "P4", "birth", "1830", "rejected"),
                P2={"born": "1862"},
                P4={"born": "1834"},
            )
        )
        self.assertEqual(marks(data), [("birth", ["P4"], 1834, 1834, None)])

    def test_somebody_ruled_out_as_a_parent_has_no_lane(self):
        value = self.family(link("C9", "P2", "P5", "mother", "rejected"), fact("C10", "P5", "residence", "1870"))
        value["people"].append(person("P5", "Wenna Oddwick", born="1835"))
        data = self.data(value)
        self.assertEqual(data["events"], [])

    def test_undated_lists_the_family_with_no_event(self):
        value = self.family(marriage("C9", "P2", "P3", "1885"), P1={"born": "1889"})
        value["people"].append(person("P5", "Wenna Oddwick"))  # linked to nobody, so not on the page's list
        self.assertEqual(self.data(value)["undated"], ["P4"])


class Alive(Page):
    """The years in which the case shows somebody alive. Hill, rows, sentence and ages all read these."""

    def family(self, *claims, father=None, mother=None, child=None, links=("confirmed", "confirmed")):
        people = [
            person("P1", "Ada Quillfeather", **(child or {})),
            person("P2", "Bram Quillfeather", **(father or {})),
            person("P3", "Odile Marrowby", **(mother or {})),
        ]
        two = [link("C1", "P1", "P2", rating=links[0]), link("C2", "P1", "P3", "mother", links[1])]
        return tree(people, [*two, *claims])

    def rows(self, value):
        return {row["person"]: row for row in self.data(value)["spans"]}

    def years(self, value):
        return {key: row["alive"] for key, row in self.rows(value).items()}

    def test_a_date_that_is_only_written_on_a_person_is_not_settled_by_a_settled_link(self):
        """A review rates the link. No claim carries the date, so no record was held against it."""
        typed = self.family(father={"born": "1862", "died": "1899"}, child={"born": "1889"})
        data = self.data(typed)
        self.assertEqual({e["sure"] for e in data["events"]}, {False})
        found = self.rows(typed)["P2"]
        # The years they were alive are still shown, and the link is still a settled one.
        self.assertEqual((found["alive"], found["settled"], found["sure"]), ([1862, 1899], None, True))
        claimed = [fact("C9", "P2", "birth", "1862"), fact("C10", "P2", "death", "1899")]
        found = self.rows(self.family(*claimed, father={"born": "1862", "died": "1899"}))["P2"]
        self.assertEqual((found["settled"], found["sure"]), ([1862, 1899], True))

    def test_a_parent_with_only_a_birth_is_alive_until_the_child_is_on_the_way(self):
        found = self.rows(self.family(father={"born": "1862"}, mother={"born": "1865"}, child={"born": "1889"}))
        self.assertEqual(
            {key: row["alive"] for key, row in found.items()},
            {"P1": [1889, 1889], "P2": [1862, 1888], "P3": [1865, 1889]},
        )
        self.assertEqual((found["P2"]["open"], found["P2"]["children"]), ([False, True], ["P1-born"]))

    def test_a_later_date_of_their_own_reaches_further(self):
        found = self.years(
            self.family(fact("C9", "P2", "residence", "1911"), father={"born": "1862"}, child={"born": "1889"})
        )
        self.assertEqual(found["P2"], [1862, 1911])

    def test_a_mother_with_no_date_of_her_own_was_alive_when_her_child_was_born(self):
        data = self.data(self.family(child={"born": "1889"}))
        found = {row["person"]: row for row in data["spans"]}
        self.assertEqual((found["P3"]["alive"], found["P3"]["open"]), ([1889, 1889], [True, True]))
        self.assertEqual(found["P2"]["alive"], [1888, 1888])
        self.assertEqual(data["undated"], ["P2", "P3"])  # still so: nothing is dated to themselves

    def test_nobody_is_alive_after_a_death_or_a_burial(self):
        """A child born two years after a burial says that a link is wrong, not that the dead were alive."""
        for ended, child, last, shown in (("1860", "1862", 1860, []), ("1861", "1862", 1861, ["P1-born"])):
            with self.subTest(ended):
                value = self.family(
                    fact("C8", "P2", "burial", ended),
                    fact("C9", "P2", "residence", "1871"),
                    father={"born": "1820"},
                    child={"born": child},
                )
                found = self.rows(value)["P2"]
                self.assertEqual((found["alive"], found["last"], found["children"]), ([1820, last], last, shown))
                self.assertEqual(found["open"], [False, False])
        self.assertEqual(
            self.years(self.family(mother={"born": "1840", "died": "1880"}, child={"born": "1889"}))["P3"], [1840, 1880]
        )

    def test_a_burial_ends_what_a_rough_death_leaves_open(self):
        for words in ("about 1890", "after 1885"):
            with self.subTest(words):
                death, burial = fact("C8", "P2", "death", words), fact("C9", "P2", "burial", "1891")
                found = self.rows(self.family(death, burial, father={"born": "1830"}))["P2"]
                self.assertEqual((found["alive"], found["last"], found["open"]), ([1830, 1885], 1891, [False, False]))

    def test_dates_that_cannot_all_be_true_show_nobody_alive_between_them(self):
        found = self.rows(self.family(father={"born": "1862", "died": "1850"}))["P2"]
        self.assertEqual((found["alive"], found["settled"], found["first"], found["last"]), (None, None, 1850, 1862))
        # A home before the birth is somebody else's.
        claimed = [fact("C7", "P2", "birth", "1862"), fact("C8", "P2", "death", "1899")]
        value = self.family(fact("C9", "P2", "residence", "1851"), *claimed)
        self.assertEqual(self.years(value)["P2"], [1862, 1899])

    def test_a_settled_date_outlives_an_unsettled_death(self):
        value = self.family(
            fact("C7", "P2", "birth", "1830"),
            fact("C8", "P2", "death", "1870", "uncertain"),
            fact("C9", "P2", "residence", "1881"),
        )
        found = self.rows(value)["P2"]
        self.assertEqual((found["alive"], found["settled"], found["open"]), ([1830, 1881], [1830, 1881], [False, True]))

    def test_what_was_ruled_out_shows_nobody_alive(self):
        born, home = {"born": "1862"}, fact("C9", "P2", "residence", "1911", "rejected")
        self.assertEqual(self.years(self.family(home, father=born, child={"born": "1889"}))["P2"], [1862, 1888])
        value = self.family(father=born, child={"born": "1889"}, links=("rejected", "confirmed"))
        self.assertNotIn("P2", self.rows(value))
        value = self.family(fact("C9", "P1", "birth", "1889", "rejected"), father=born, child={"born": "1889"})
        self.assertEqual(self.years(value), {"P2": [1862, 1862]})

    def test_an_unsettled_date_stretches_a_life_only_as_unsettled(self):
        born = [fact("C7", "P2", "birth", "1862"), fact("C8", "P1", "birth", "1889")]
        value = self.family(fact("C9", "P2", "residence", "1911", "uncertain"), *born)
        found = self.rows(value)["P2"]
        self.assertEqual((found["alive"], found["settled"], found["sure"]), ([1862, 1911], [1862, 1888], True))
        value = self.family(*born, links=("uncertain", "confirmed"))
        found = self.rows(value)["P2"]
        self.assertEqual((found["alive"], found["settled"], found["sure"]), ([1862, 1888], None, False))

    def test_a_child_known_by_a_baptism_alone_says_only_perhaps(self):
        """It can have been born years before, so the baptism puts no year of the mother's life beyond doubt."""
        value = self.family(fact("C9", "P1", "baptism", "1889"), mother={"born": "1865"})
        found = self.rows(value)
        self.assertEqual((found["P3"]["alive"], found["P3"]["last"]), ([1865, 1865], 1889))
        self.assertEqual((found["P2"]["alive"], found["P2"]["last"]), (None, 1888))

    def test_a_baptism_after_a_year_says_nothing_of_the_parents(self):
        self.assertEqual(set(self.rows(self.family(fact("C9", "P1", "baptism", "after 1850")))), {"P1"})

    def test_every_sort_of_date_gives_a_span_with_its_years_in_order(self):
        said = ["1850", "about 1850", "before 1850", "after 1850", "between 1848 and 1852", "1850s"]
        for one, two, three in itertools.product(said, [*said, "1840", "1870"], said):
            value = self.family(
                fact("C8", "P2", "burial", two), fact("C9", "P1", "baptism", three), father={"born": one}
            )
            for key, row in self.rows(value).items():
                with self.subTest(f"{key}: {one}, {two}, {three}"):
                    self.assertLessEqual(row["first"], row["last"])
                    for since, until in filter(None, (row["settled"], row["alive"])):
                        self.assertTrue(row["first"] <= since <= until <= row["last"], row)

    def test_a_marriage_shows_both_alive(self):
        found = self.years(self.family(marriage("C9", "P2", "P3", "1885"), father={"born": "1862"}))
        self.assertEqual(found, {"P2": [1862, 1885], "P3": [1885, 1885]})

    def test_a_rough_date_counts_for_no_more_than_its_words(self):
        found = self.rows(
            self.family(father={"born": "about 1820", "died": "about 1880"}, child={"born": "about 1850"})
        )
        self.assertEqual((found["P2"]["alive"], found["P2"]["first"], found["P2"]["last"]), ([1825, 1875], 1815, 1885))
        self.assertEqual((found["P3"]["alive"], found["P3"]["first"], found["P3"]["last"]), (None, 1845, 1855))

    def test_one_person_alone(self):
        self.assertEqual(self.data(tree([person("P1", "Ada Quillfeather")], []))["spans"], [])
        born = fact("C1", "P1", "birth", "1889")
        row = self.data(tree([person("P1", "Ada Quillfeather")], [born]))["spans"][0]
        self.assertEqual(
            (row["person"], row["alive"], row["settled"], row["open"]),
            ("P1", [1889, 1889], [1889, 1889], [False, True]),
        )

    def test_the_living_are_alive_until_today_and_in_the_copy_for_relatives_nowhere(self):
        value = self.family(father={"born": "1950", "life": "living"}, child={"born": "1975", "died": "1999"})
        found = self.rows(value)["P2"]
        self.assertEqual((found["alive"], found["last"], found["open"]), ([1950, None], None, [False, False]))
        shared = self.shared(value)
        self.assertEqual([e["people"] for e in shared["events"]], [["P1"], ["P1"]])
        self.assertEqual({row["person"] for row in shared["spans"]}, {"P1", "P3"})  # not the father, by his child


class ForRelatives(Page):
    LIVING = ("Xanthe", "Vellacott", "Uniqueville", "Newtown", "1990", "1994", "1996", "2019", "P6", "P7")

    def family(self):
        people = [
            person("P1", "Ada Quillfeather", born="1889", died="1975"),
            person("P2", "Bram Quillfeather", born="1860", died="1931"),
            person("P3", "Odile Marrowby", born="1862", died="1930"),
            person("P4", "Tobias Quillfeather"),  # long dead, and nothing dated is known
            person("P6", "Xanthe Vellacott", "living", born="1990, Uniqueville"),
            # The namesake: somebody living who is called what the dead man was
            person("P7", "Bram Quillfeather", "living", born="1994, Newtown"),
            person("P8", "Odile Quillfeather", "living"),
        ]
        sources = [
            {"id": "S1", "citation": "Nether Sallow baptisms, 1850-1899"},
            {"id": "S2", "citation": "Letter from Xanthe Vellacott", "url": "https://xanthe.example.org/a"},
        ]
        reading = {"where": "p. 4", "stance": "supports", "access": "original"}
        claims = [
            link("C1", "P1", "P2", evidence=[dict(reading, source="S1", says="daughter of Bram")]),
            link("C2", "P1", "P3", "mother"),
            link("C3", "P6", "P1", "mother", "family", evidence=[dict(reading, source="S2", says="I am Xanthe")]),
            link("C4", "P7", "P1", "mother", "family"),
            fact("C5", "P6", "birth", "1990-05-03", place="Uniqueville"),
            fact("C6", "P7", "residence", "2019", place="Newtown"),
            marriage("C7", "P1", "P7", "1996", place="Newtown"),
            link("C8", "P2", "P4"),
        ]
        return tree(people, claims, sources)

    def test_the_private_page_of_the_same_family_has_them(self):
        said = json.dumps(self.data(self.family())["events"])
        for needle in ("Uniqueville", "Newtown", "1990", "1994", "1996", "2019", "P6", "P7"):
            self.assertIn(needle, said)

    def test_nothing_of_anyone_who_may_be_living_is_in_the_events_or_the_stats(self):
        data = self.shared(self.family())
        said = json.dumps({key: data[key] for key in ("events", "undated", "stats")})
        for needle in self.LIVING:
            self.assertNotIn(needle, said)
        self.assertNotIn("P8", said)
        self.assertEqual(
            sorted((e["what"], e["people"], e["first"]) for e in data["events"]),
            [
                ("birth", ["P1"], 1889),
                ("birth", ["P2"], 1860),
                ("birth", ["P3"], 1862),
                ("death", ["P1"], 1975),
                ("death", ["P2"], 1931),
                ("death", ["P3"], 1930),
            ],
        )
        # Xanthe, the namesake and the other Odile have no date in this copy either, and are not listed for it
        self.assertEqual(data["undated"], ["P4"])
        self.assertLess(set(data["undated"]), {p["id"] for p in data["people"] if p["life"] != "living"})

    def test_the_copy_has_no_history_of_the_research(self):
        stats = self.shared(self.family())["stats"]
        self.assertEqual(sorted(stats), ["kinds", "links", "reach", "sites"])
        self.assertEqual(stats["links"], ["C1", "C2", "C8"])  # no link of anybody living
        self.assertEqual([g["sources"] for g in stats["kinds"]], [["S1", "S9"]])  # and not the letter from Xanthe


class Stats(Page):
    def test_every_place_in_the_tree_is_counted_by_side_and_generation(self):
        people = [person(f"P{n}", f"Person {n} Quillfeather") for n in range(1, 10)]
        claims = [
            link("C1", "P1", "P2", "father", "confirmed"),
            link("C2", "P1", "P3", "mother", "uncertain"),
            link("C3", "P2", "P4", "father", "probable"),
            link("C4", "P2", "P5", "father", "uncertain"),  # a rival for the same place
            link("C5", "P3", "P6", "father", "confirmed"),
            link("C6", "P3", "P7", "mother", "family"),
            link("C7", "P4", "P8", "father", "confirmed"),
            link("C8", "P6", "P8", "father", "confirmed"),  # cousins married: one man in two places
            link("C9", "P2", "P9", "mother", "rejected"),
        ]

        def places(generation, places, **filled):
            row = {"generation": generation, "places": places, "confirmed": [], "probable": [], "uncertain": []}
            row.update(family=[], open=places - sum(map(len, filled.values())))
            row.update(filled)
            return row

        stats = self.data(tree(people, claims))["stats"]
        self.assertEqual(
            stats["reach"],
            [
                {"branch": 0, "generations": [places(1, 2, confirmed=[2], uncertain=[3])]},
                {"branch": 1, "generations": [places(2, 1, probable=[4]), places(3, 2, probable=[8])]},
                {"branch": 2, "generations": [places(2, 1), places(3, 2)]},
                # Behind an uncertain mother nothing is more than uncertain
                {"branch": 3, "generations": [places(2, 1, uncertain=[6]), places(3, 2, uncertain=[12])]},
                {"branch": 4, "generations": [places(2, 1, uncertain=[7]), places(3, 2)]},
            ],
        )
        # A link is established by its own rating, as Home counts them. It is the place that takes the weakest.
        self.assertEqual(stats["links"], ["C1", "C3", "C5", "C7", "C8"])

    def test_a_place_held_on_the_family_word_alone_is_counted_as_that(self):
        people = [person("P1", "Ada Quillfeather", "living"), person("P2", "Bram Quillfeather", "living")]
        row = self.data(tree(people, [link("C1", "P1", "P2", rating="family")]))["stats"]["reach"][0]
        self.assertEqual(row["generations"][0]["family"], [2])

    def test_a_case_with_nothing_yet_has_every_near_place_open(self):
        reach = self.data(tree([person("P1", "Ada Quillfeather")], []))["stats"]["reach"]
        opened = [(side["branch"], side["generations"][0]["open"]) for side in reach]
        self.assertEqual(opened, [(0, 2), (1, 1), (2, 1), (3, 1), (4, 1)])

    def test_every_record_is_marked_once_by_kind_and_by_website(self):
        sources = [
            {"id": "S1", "citation": "Nether Sallow parish register, baptisms"},
            {"id": "S2", "citation": "Index to the register", "copy_of": "S1", "url": "https://www.example.org/1"},
            {"id": "S3", "citation": "Census of 1871, folio 3", "url": "https://example.org/2"},
            {"id": "S4", "citation": "Census of 1881, folio 9", "url": "https://records.example.net/3"},
            {"id": "S5", "citation": "A family letter", "url": "https://[half an address"},
        ]
        data = self.data(tree([person("P1", "Ada Quillfeather")], [], sources))
        self.assertEqual(
            data["stats"]["kinds"],
            [
                {"name": "Census", "sources": ["S3", "S4"]},
                {"name": "Church registers", "sources": ["S1"]},
                {"name": "Family papers and memories", "sources": ["S5"]},
            ],
        )
        self.assertEqual(
            data["stats"]["sites"],
            [
                {"name": "example.org", "sources": ["S1", "S3"]},
                {"name": "No web address", "sources": ["S5"]},
                {"name": "records.example.net", "sources": ["S4"]},
            ],
        )
        for group in ("kinds", "sites"):
            self.assertEqual(sum(len(g["sources"]) for g in data["stats"][group]), data["counts"]["records"])


class History(Setup):
    """What the board did, counted from all of it and from the reviews that still stand."""

    def stats(self):
        return site.data(self.case, self.board)["stats"]

    def test_links_reviews_and_searches_are_counted_and_taken_off_again(self):
        self.board.take("kit", "P1-mother")
        self.board.release("P1-mother", "kit", "Away today")
        card = self.submitted()
        self.board.review(card["id"], "lou", "return", card["signature"], "p. 4", "Read the next page")
        card = self.submitted()
        self.board.review(card["id"], "lou", "pass", card["signature"], "S1 S2 S3", "Names and roles agree")
        self.board.accept("P1-father")
        with mock.patch.object(site, "RECENT", 1):  # the page lists the latest steps only
            stats = self.stats()
        self.assertEqual(stats["reviews"], {"passed": ["P1-father"], "returned": ["P1-father"], "taken_back": []})
        day = self.case.tree()["claims"][0]["review"]["date"]
        self.assertEqual(stats["growth"], [{"day": day, "links": ["C1"]}])
        self.assertEqual(stats["links"], ["C1"])
        results = [e["result"] for e in self.case.log()]
        self.assertEqual(stats["searches"]["absent"], len(results))
        self.assertEqual(sum(stats["searches"].values()), len(results))

        self.board.reopen("C1", "A second register turned up")
        stats = self.stats()
        self.assertEqual(stats["reviews"]["taken_back"], ["C1"])
        self.assertEqual((stats["growth"], stats["links"]), ([], []))

    def test_a_doubt_that_is_looked_at_again_is_not_an_approval_taken_back(self):
        card = self.reviewed(ratings={"C1": "uncertain"})
        self.board.accept(card["id"])
        row = {"source": "S1", "where": "p. 9", "says": "and Bram", "stance": "supports", "access": "original"}
        self.board.add_reading("C1", row)
        self.assertIsNone(self.case.tree()["claims"][0]["review"])
        self.assertEqual(self.stats()["reviews"]["taken_back"], [])

    def test_a_board_from_before_a_review_kept_what_it_approved_still_opens_and_counts(self):
        self.board.accept(self.reviewed()["id"])
        db = sqlite3.connect(self.case.folder / "board.sqlite")
        with db:
            for seq, after in db.execute("SELECT seq, after FROM history").fetchall():
                card = json.loads(after)
                (card.get("review") or {}).pop("rated", None)
                db.execute("UPDATE history SET after = ? WHERE seq = ?", (json.dumps(card), seq))
        db.close()
        self.board.reopen("C1", "A second register turned up")
        reviews = self.stats()["reviews"]
        # What that review approved is not known, so nothing is said to have been taken back.
        self.assertEqual(reviews, {"passed": ["P1-father"], "returned": [], "taken_back": []})

    def test_a_search_partly_done_is_counted_as_that(self):
        card = self.board.take("kit", "P1-father")
        self.fill(card, {"C1": "uncertain"}, result="partial")
        card = self.board.submit("P1-father", "kit")
        self.board.review(card["id"], "lou", "pass", card["signature"], "S1", "As the entry says")
        self.board.accept("P1-father")
        self.assertEqual(
            self.stats()["searches"], {"found": 0, "absent": 0, "partial": 1, "unreadable": 0, "blocked": 0}
        )


if __name__ == "__main__":
    unittest.main()
