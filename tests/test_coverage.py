import json
import unittest
from pathlib import Path

from kinsmith import coverage as C
from kinsmith import tree as T
from tests import test_steps

DATA = C.load(Path(__file__).parent / "records.json")


def family(born="", died="", facts=()):
    """Ada, with whatever is known about her."""
    t = T.empty("Mine", "Ada Quillfeather")
    t["people"][0].update({k: v for k, v in (("born", born), ("died", died)) if v})
    for place, fact in enumerate(facts, 1):
        row = {"id": f"C{place}", "kind": "fact", "person": "P1", "rating": "uncertain", "review": None}
        t["claims"].append(dict(row, summary="A fact", reason="", evidence=[], **fact))
    return t


def rows(t, log=(), needs=(), child="P1", role="father"):
    return C.checklist(t, list(log), list(needs), child, role, DATA)


def keys(found):
    return [r["key"] for r in found]


def by_key(found):
    return {r["key"]: r for r in found}


def search(record, result="absent", read="original", task="P1-father", **more):
    row = dict(id=f"R-{record}-{result}-{read}", task=task, record=record, result=result, read=read, claims=[])
    return dict(row, **more)


def need(status="open", record="", used=False, question="P1-father"):
    return {"id": 1, "question": question, "record": record, "status": status, "used": used}


ENGLISH = family("1862, Nether Sallow, England")


def elsewhere():
    """The same list with one kind of record for countries it does not name."""
    data = json.loads(json.dumps(DATA))
    data["countries"]["Elsewhere"] = []
    next(r for r in data["records"] if r["key"] == "baptism")["where"]["Elsewhere"] = {"from": None, "to": None}
    return data


class Elsewhere(unittest.TestCase):
    def offered(self, *about, **more):
        return keys(C.checklist(family(*about, **more), [], [], "P1", "father", elsewhere()))

    def test_a_place_in_a_country_not_on_the_list_still_gets_records_to_try(self):
        for place in ("1862, Tbilisi, Georgia", "about 1862, a village near Baku", "Sucre"):
            self.assertEqual(self.offered(place), ["baptism"], place)

    def test_the_republic_of_georgia_is_not_the_american_state(self):
        data = C.load()
        for place in ("Kutaisi, Republic of Georgia", "Batumi, Soviet Georgia"):
            self.assertIsNone(C.country(place, data), place)
        self.assertEqual(C.country("Macon, Georgia", data), "United States")

    def test_a_date_alone_is_not_a_place(self):
        for date in (
            "1862",
            "about 1862",
            "between 1860 and 1865",
            "12 March 1862",
            "c. 1862?",
            "before 1870",
            "1860s",
        ):
            self.assertEqual(self.offered(date), ["find-place"], date)

    def test_a_country_that_is_known_is_used_instead(self):
        facts = [{"place": "The mill, England"}]
        self.assertIn("civil-birth", self.offered("1862, Nether Sallow", facts=facts))


class Applies(unittest.TestCase):
    def test_every_kind_that_exists_then_and_there_strongest_first(self):
        self.assertEqual(
            keys(rows(ENGLISH)), ["civil-birth", "baptism", "census-child", "church-marriage", "civil-death", "will"]
        )

    def test_a_record_that_did_not_exist_yet_is_left_out(self):
        early = keys(rows(family("1790, Nether Sallow, England")))
        self.assertIn("baptism", early)
        self.assertNotIn("civil-birth", early)

    def test_about_widens_the_window_by_five_years(self):
        self.assertNotIn("civil-birth", keys(rows(family("1834, England"))))
        widened = by_key(rows(family("about 1834, England")))["baptism"]
        self.assertEqual(widened["years"], [1829, 1840])

    def test_nothing_is_offered_from_after_their_death(self):
        child = keys(rows(family("1862, England", "1870, England")))
        self.assertIn("census-child", child)
        self.assertNotIn("church-marriage", child)

    def test_a_row_says_what_it_holds_and_where_it_is_uneven(self):
        row = by_key(rows(ENGLISH))["civil-birth"]
        self.assertEqual((row["countries"], row["note"]), (["England"], "Patchy before 1875"))
        self.assertEqual((row["status"], row["searches"], row["years"]), ("untried", [], [1862, 1864]))


class Began(unittest.TestCase):
    """The register of births in England began in 1837 in this list."""

    def test_nobody_born_before_a_register_began_is_looked_for_in_it(self):
        for born in ("1835, England", "1836, England", "about 1830, England", "between 1825 and 1830, England"):
            self.assertNotIn("civil-birth", keys(rows(family(born))), born)
        for born, years in (("1837, England", [1837, 1839]), ("about 1834, England", [1837, 1841])):
            self.assertEqual(by_key(rows(family(born)))["civil-birth"]["years"], years, born)

    def test_a_search_from_its_first_year_on_is_a_whole_search(self):
        row = by_key(rows(family("about 1834, England"), [search("civil-birth", scope="Births 1837 to 1841")]))
        self.assertEqual(row["civil-birth"]["status"], "absent")

    def test_nor_is_one_looked_for_after_it_ended(self):
        found = by_key(rows(family("1910, England")))["census-child"]
        self.assertEqual(found["years"], [1910, 1921])

    def test_each_country_is_given_the_years_of_its_own_register(self):
        both = family("about 1834", facts=[{"event": "birth", "place": place} for place in ("England", "Ohio")])

        def births(*log):
            return by_key(C.checklist(both, list(log), [], "P1", "father", C.load()))["civil-birth"]

        self.assertEqual(C.where_and_when(births()), "England and Wales 1837-1841 and United States 1829-1841")
        ohio = search("civil-birth", scope="Births 1829-1841, Ohio")
        self.assertEqual(births(ohio)["status"], "partial")
        england = search("civil-birth", scope="Births 1837-1841, England", id="R2")
        self.assertEqual(births(ohio, england)["status"], "absent")

    def test_the_same_years_are_said_once(self):
        both = family("1862", facts=[{"event": "birth", "place": place} for place in ("England", "Ohio")])
        self.assertEqual(C.where_and_when(by_key(rows(both))["baptism"]), "England and United States, 1862-1863")


class Countries(unittest.TestCase):
    def test_the_longest_name_at_the_end_wins(self):
        for text, country in (
            ("Boston, New England", "United States"),
            ("England Road, Ohio, U.S.A.", "United States"),
            ("Nether Sallow, Yorkshire", "England"),
            ("Scotland, 14 March 1862", "Scotland"),
            ("Buenos Aires, Argentina", None),
        ):
            self.assertEqual(C.country(text, DATA), country, text)

    def test_the_event_picks_the_country(self):
        found = by_key(rows(family("1862, England", "1930, Ohio")))
        self.assertEqual(found["civil-birth"]["countries"], ["England"])
        self.assertEqual(found["civil-death"]["countries"], ["United States"])

    def test_an_unknown_place_falls_back_to_every_country_known(self):
        self.assertEqual(by_key(rows(family("1862", "1930, England")))["civil-birth"]["countries"], ["England"])

    def test_no_known_country_means_finding_one_first(self):
        for t in (family(), family("1862"), family("1862, Buenos Aires, Argentina")):
            self.assertEqual(keys(rows(t)), ["find-place"])

    def test_without_the_data_file_the_program_still_works(self):
        empty = C.load(Path(__file__).parent / "no-such-file.json")
        self.assertEqual(keys(C.checklist(ENGLISH, [], [], "P1", "father", empty)), ["find-place"])


class FindPlace(unittest.TestCase):
    def test_the_command_in_its_tip_is_complete(self):
        tip = rows(family())[0]["tip"]
        for needed in ("add claim fact", "--event residence", "--place", "--summary", "--with"):
            self.assertIn(needed, tip)


class Years(unittest.TestCase):
    def test_they_come_from_event_claims_too(self):
        t = family(facts=[{"event": "baptism", "date": "9 April 1862", "place": "Nether Sallow, England"}])
        self.assertEqual(by_key(rows(t))["civil-birth"]["years"], [1862, 1864])

    def test_a_rejected_claim_says_nothing(self):
        t = family(facts=[{"event": "baptism", "date": "1862", "place": "England"}])
        t["claims"][0]["rating"] = "rejected"
        self.assertEqual(keys(rows(t)), ["find-place"])

    def test_they_are_worked_out_from_the_nearest_generation(self):
        t = family("1889, Nether Sallow, England")
        t["people"].append({"id": "P2", "name": "Bram Quillfeather", "aliases": [], "life": "deceased"})
        t["people"][1]["died"] = "Nether Sallow, England"
        t["claims"].append(
            {"id": "C1", "kind": "parent", "person": "P1", "other": "P2", "role": "father", "rating": "uncertain"}
        )
        self.assertEqual(by_key(rows(t, child="P2"))["baptism"]["years"], [1854, 1865])


class Guessed(unittest.TestCase):
    """The register of births in England began in 1837 in this list."""

    def parent(self, born, generations=1, **own):
        """The list for the father, or a father further back, of a child born then. `own` is what is known of him."""
        t = family(born)
        for number in range(2, generations + 2):
            t["people"].append({"id": f"P{number}", "name": "Bram", "aliases": [], "life": "deceased"})
            link = dict(id=f"C{number}", kind="parent", person=f"P{number - 1}", other=f"P{number}", role="father")
            t["claims"].append(dict(link, rating="uncertain"))
        t["people"][-1].update({"died": "Leeds, England", **own})
        return rows(t, child=t["people"][-1]["id"])

    def test_a_guessed_birth_hides_no_record_that_he_can_be_in(self):
        """Thirty years before a child of 1861 is before the register. A father of 24 or younger is in it."""
        for born in range(1850, 1870):
            self.assertIn("civil-birth", keys(self.parent(f"{born}, Leeds, England")), born)
        self.assertEqual(by_key(self.parent("1861, Leeds, England"))["civil-birth"]["years"], [1837, 1851])
        self.assertEqual(by_key(self.parent("1889, Leeds, England", 2))["civil-birth"]["years"], [1837, 1857])

    def test_what_no_father_can_be_in_is_left_out(self):
        for born, generations in (("1840, Leeds, England", 1), ("1860, Leeds, England", 2)):
            self.assertNotIn("civil-birth", keys(self.parent(born, generations)), born)

    def test_what_the_guess_makes_unlikely_comes_last(self):
        self.assertEqual(keys(self.parent("1861, Leeds, England"))[-1], "civil-birth")
        self.assertEqual(keys(self.parent("1875, Leeds, England"))[0], "civil-birth")

    def test_a_marriage_or_a_death_only_guesses_at_a_birth(self):
        for own in ({"died": "1880, Leeds, England"}, {"died": "1845, Leeds, England"}):
            t = family(**own)
            self.assertIn("civil-birth", keys(rows(t)), own)
        t = family(facts=[{"event": "marriage", "date": "1856", "place": "Leeds, England"}])
        self.assertIn("civil-birth", keys(rows(t)))  # he may have been 19
        t["claims"][0]["date"] = "1848"
        self.assertNotIn("civil-birth", keys(rows(t)))

    def test_after_and_before_are_open_on_that_side(self):
        for born, there in (
            ("after 1830, England", True),
            ("since 1820, England", True),
            ("before 1870, England", True),
            ("about 1830, England", False),
            ("before 1830, England", False),
        ):
            self.assertEqual("civil-birth" in keys(rows(family(born))), there, born)
        self.assertEqual(by_key(rows(family("after 1830, England")))["civil-birth"]["years"], [1837, 1847])
        self.assertEqual(by_key(rows(family("before 1870, England")))["baptism"]["years"], [1855, 1876])
        self.assertIn("will", keys(rows(family("1862, England", "after 1870, England"))))

    def test_two_open_dates_close_each_other(self):
        facts = [{"event": "baptism", "date": date, "place": "England"} for date in ("after 1830", "before 1870")]
        self.assertEqual(by_key(rows(family(facts=facts)))["civil-birth"]["years"], [1837, 1877])


class Status(unittest.TestCase):
    def status(self, *log, needs=(), key="civil-birth", role="father"):
        return by_key(rows(ENGLISH, log, needs, role=role))[key]["status"]

    def test_each_result_as_the_log_tells_it(self):
        for result, read, status in (
            ("found", "original", "found"),
            ("partial", "original", "partial"),
            ("absent", "original", "absent"),
            ("absent", "copy", "absent"),
            ("absent", "index", "index-only"),
            ("absent", "catalogue", "partial"),
            ("unreadable", "original", "unreadable"),
            ("blocked", "catalogue", "blocked"),
        ):
            self.assertEqual(self.status(search("civil-birth", result, read)), status, (result, read))

    def test_the_best_result_stands(self):
        record = "civil-birth"
        self.assertEqual(self.status(search(record, "absent", "index"), search(record, "found")), "found")
        self.assertEqual(self.status(search(record, "partial"), search(record, "blocked")), "blocked")

    def test_a_newer_read_replaces_an_older_block(self):
        record = "civil-birth"
        self.assertEqual(self.status(search(record, "blocked"), search(record, "partial")), "partial")
        used = [need("done", used=True)]
        self.assertEqual(self.status(search(record, "blocked"), search(record, "partial"), needs=used), "partial")

    def test_what_was_not_there_for_one_parent_is_not_there_for_the_other(self):
        self.assertEqual(self.status(search("civil-birth"), role="mother"), "absent")

    def test_a_record_found_for_one_parent_is_still_to_be_read_for_the_other(self):
        self.assertEqual(self.status(search("civil-birth", "found"), role="mother"), "partial")

    def test_a_search_of_the_wrong_country_or_years_does_not_count(self):
        elsewhere = {"countries": ["Scotland"], "years": [1862, 1864]}
        later = {"countries": ["England"], "years": [1872, 1874]}
        for covered in (elsewhere, later):
            self.assertEqual(self.status(search("civil-birth", covered=covered)), "untried", covered)
        same = {"countries": ["England"], "years": [1857, 1869]}
        self.assertEqual(self.status(search("civil-birth", covered=same)), "absent")

    def test_waiting_on_the_owner_blocks_that_row(self):
        self.assertEqual(self.status(needs=[need(record="civil-birth")]), "blocked")
        self.assertEqual(self.status(needs=[need(record="baptism")]), "untried")

    def test_once_the_owner_has_answered_a_block_no_longer_counts(self):
        blocked = search("civil-birth", "blocked")
        self.assertEqual(self.status(blocked, needs=[need("done")]), "untried")
        self.assertEqual(self.status(blocked, needs=[need("done", used=True)]), "blocked")
        self.assertEqual(self.status(blocked, needs=[need("skipped")]), "blocked")


class Scope(unittest.TestCase):
    """A search closes only the places and years it covered."""

    TWO = family("1862, England", facts=[{"event": "birth", "place": "Ohio"}])

    def baptism(self, t, *log):
        return by_key(rows(t, log))["baptism"]["status"]

    def covered(self, countries, years, scope="", **more):
        return search("baptism", covered={"countries": countries, "years": years}, scope=scope, **more)

    def test_a_scope_that_names_one_country_leaves_the_other_open(self):
        both, years = ["England", "United States"], [1862, 1863]
        leeds = self.covered(both, years, "Leeds, England only")
        self.assertEqual(self.baptism(self.TWO, leeds), "partial")
        ohio = self.covered(both, years, "Ohio only", id="R2")
        self.assertEqual(self.baptism(self.TWO, leeds, ohio), "absent")
        self.assertEqual(self.baptism(self.TWO, self.covered(both, years, "The county registers")), "absent")

    def test_a_scope_that_names_years_leaves_the_others_open(self):
        searched = self.covered(["England"], [1862, 1863], "Registers 1862-1862")
        self.assertEqual(self.baptism(ENGLISH, searched), "partial")

    def test_a_corrected_birth_opens_the_years_nobody_searched(self):
        searched = self.covered(["England"], [1885, 1888], "Births 1885-1887")
        self.assertEqual(self.baptism(family("about 1892, England"), searched), "partial")
        self.assertEqual(self.baptism(family("1885, England"), self.covered(["England"], [1885, 1886])), "absent")

    def test_two_searches_that_cover_the_years_between_them_close_the_row(self):
        first = self.covered(["England"], [1861, 1862])
        second = self.covered(["England"], [1863, 1864], id="R2")
        self.assertEqual(self.baptism(family("1862, England"), first, second), "absent")


class Left(unittest.TestCase):
    """An index already searched is not worth another round on its own."""

    def test_index_rows_go_along_only_with_something_new_to_search(self):
        found = rows(ENGLISH, [search("civil-birth", "absent", "index")])
        self.assertIn("civil-birth", keys(C.left(found)))
        log = [search(key, "absent", "index") for key in keys(rows(ENGLISH))]
        found = rows(ENGLISH, log)
        self.assertEqual((C.left(found), C.chance(found, log, DATA)), ([], 0.0))
        self.assertIn("checked in an index only", C.reason(found, []))


class IndexOnly(test_steps.Setup):
    def test_the_question_does_not_go_round_again_for_the_same_searches(self):
        self.ready()
        step = self.next()["steps"][0]
        card = self.board.take(step["agent"], step["question"])
        folder = self.case.folder / "work" / card["folder"]
        searches = json.loads((folder / "attempts.json").read_text())
        for n, row in enumerate(searches):
            row.update(query=f"q{n}", locator="index", finding="No line", alternative="None", limit="Pages")
            row.update(next="x", read="index", result="absent", check="A neighbour was listed")
            row["spellings"] = ["Quillfeather", "Quillfeatber"]
        (folder / "attempts.json").write_text(json.dumps(searches))
        votes = {k: {"rating": "uncertain", "reason": "Index only"} for k in card["claims"]}
        (folder / "judgments.json").write_text(json.dumps(votes))
        (folder / "research.md").write_text("Read the index.")
        self.board.submit(step["question"], step["agent"])
        self.review(self.next()["steps"][0])
        card = self.board.accept(step["question"])
        self.assertEqual(card["status"], "blocked")
        self.assertIn("checked in an index only", card["reason"])


class Chance(unittest.TestCase):
    FEW = dict(DATA, records=[r for r in DATA["records"] if r["key"] in ("civil-birth", "baptism", "census-child")])

    def chance(self, *log):
        found = C.checklist(ENGLISH, list(log), [], "P1", "father", self.FEW)
        return C.chance(found, list(log), self.FEW)

    def test_the_chance_that_at_least_one_untried_row_succeeds(self):
        self.assertEqual(self.chance(), 0.8)  # 1 - 0.5 * 0.5 * 0.8

    def test_the_cases_own_log_moves_the_odds(self):
        found = [search("census-child", "found", task="P2-father"), search("census-child", "found", task="P3-father")]
        self.assertEqual(self.chance(*found), 0.8667)  # census becomes (2 + 0.8) / 6

    def test_a_blocked_search_is_not_a_try(self):
        self.assertEqual(self.chance(search("census-child", "blocked", task="P2-father")), 0.8)

    def test_an_index_alone_leaves_a_row_at_half_weight(self):
        self.assertEqual(self.chance(search("civil-birth", "absent", "index")), 0.68)  # 1 - 0.8 * 0.5 * 0.8

    def test_only_the_three_likeliest_left_count_so_a_long_list_is_not_a_near_certainty(self):
        long = [
            {"key": f"r{n}", "parent": parent, "status": "untried"}
            for n, parent in enumerate(["weak"] * 9 + ["strong", "fair", "fair", "fair"])
        ]
        self.assertEqual(C.chance(long, [], self.FEW), 0.68)  # 1 - 0.5 * 0.8 * 0.8


class Reason(unittest.TestCase):
    def test_a_stop_is_explained_from_the_rows(self):
        log = [
            search("civil-birth"),
            search("baptism"),
            search("census-child"),
            search("church-marriage", "unreadable"),
            search("civil-death", "blocked"),
            search("will", "found"),
        ]
        self.assertEqual(
            C.reason(rows(ENGLISH, log), []),
            "Searched 6 kinds of record. 1 was found but did not settle it, 3 had nothing, 1 is unreadable, "
            "1 could not be opened.",
        )

    def test_only_an_open_need_makes_a_row_need_you(self):
        log = [search("civil-death", "blocked")]
        waiting = [need(record="civil-death")]
        self.assertIn("1 needs you", C.reason(rows(ENGLISH, log, waiting), waiting))
        self.assertIn("1 could not be opened", C.reason(rows(ENGLISH, log), []))

    def test_a_block_the_owner_passed_over_no_longer_needs_them(self):
        found = rows(family("1862, England", "1862, England"), [search("civil-birth", "blocked")])
        self.assertIn("1 could not be opened", C.reason(found, [need("skipped", "civil-birth")]))

    def test_nothing_on_the_list_and_nowhere_to_look(self):
        self.assertIn("No kind of record", C.reason([], []))
        self.assertIn("Nothing read so far says where", C.reason(rows(family(), [search("find-place")]), []))

    def test_a_search_for_where_they_lived_is_reported_as_the_log_has_it(self):
        def why(result, needs=()):
            found = rows(family(), [search("find-place", result, "copy", task="P1-mother")], needs)
            return C.reason(found, list(needs))

        self.assertIn("no place is recorded", why("found"))
        self.assertNotIn("Nothing read", why("found"))
        self.assertIn("could not be opened", why("blocked"))


if __name__ == "__main__":
    unittest.main()
