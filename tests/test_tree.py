import unittest

from kinsmith import tree as T
from tests.family import tree


def claim(t, key):
    return next(c for c in t["claims"] if c["id"] == key)


class MayBeLiving(unittest.TestCase):
    """In 2026. Whoever cannot be placed more than 110 years back counts as living."""

    def alive(self, *links, by=T.living, **people):
        """people: P1={"born": "1850"}. links: ("parent", child, parent) and the like."""
        rows = [dict({"id": k, "name": k, "aliases": [], "life": "unknown"}, **row) for k, row in people.items()]
        claims = [
            dict({"id": f"C{n}", "kind": kind, "person": one, "other": two, "rating": "uncertain"}, **more)
            for n, (kind, one, two, more) in enumerate(links, 1)
        ]
        return sorted(by({"root": "P1", "people": rows, "claims": claims}, 2026))

    def test_from_their_own_dates(self):
        for dates, living in (
            ({"born": "1850"}, False),
            ({"born": "about 1966"}, True),
            ({"born": "between 1910 and 1920"}, True),
            ({"born": "after 1900"}, True),
            ({"died": "1900"}, False),
            ({"born": "1966", "died": "2025"}, False),
            ({"died": "nobody knows"}, True),
            ({"born": "in the spring"}, True),
            ({}, True),
            ({"life": "deceased"}, False),
            ({"life": "living", "born": "1850"}, True),
        ):
            self.assertEqual(self.alive(P1=dates), ["P1"] if living else [], dates)

    def test_from_what_a_record_says_of_them(self):
        fact = dict(event="residence", date="1885")
        self.assertEqual(self.alive(("fact", "P1", None, fact), P1={}), [])
        self.assertEqual(self.alive(("fact", "P1", None, dict(event="burial", date="1999")), P1={}), [])
        self.assertEqual(self.alive(("fact", "P1", None, dict(event="burial", date="")), P1={}), ["P1"])
        settled = dict(event="burial", date="", rating="probable")  # a review has read the record
        self.assertEqual(self.alive(("fact", "P1", None, settled), P1={}), [])
        self.assertEqual(self.alive(("fact", "P1", None, dict(fact, rating="rejected")), P1={}), ["P1"])
        self.assertEqual(self.alive(("marriage", "P1", "P2", {"date": "June 1884"}), P1={}, P2={}), [])

    def test_a_birth_or_a_death_that_was_ruled_out_does_not_come_back_from_the_person(self):
        """It was that of somebody else, so it shows nothing about this one, who may be living."""
        for event, typed, said, alive in (
            ("birth", {"born": "1890"}, "1890", ["P1"]),
            ("birth", {"born": "3 May 1890, Leeds"}, "May 3, 1890", ["P1"]),
            ("birth", {"born": "1890"}, "3 May 1890", []),  # only one entry of that year was ruled out
            ("death", {"died": "1950"}, "1950", ["P1"]),
            ("death", {"died": "1950"}, "1951", []),
        ):
            with self.subTest(event, typed=typed, said=said):
                out = ("fact", "P1", None, dict(event=event, date=said, rating="rejected"))
                self.assertEqual(self.alive(out, P1=typed), alive)
                again = ("fact", "P1", None, dict(event=event, date=said, rating="uncertain"))
                self.assertEqual(self.alive(out, again, P1=typed), [])  # and put forward again since

    def test_a_recent_birth_that_was_ruled_out_makes_nobody_long_dead(self):
        """It proves nothing any more, but an older one that nobody has proved must not take its place."""
        out = ("fact", "P1", None, dict(event="birth", date="1950", rating="rejected"))
        old = ("fact", "P1", None, dict(event="birth", date="1890"))
        self.assertEqual(self.alive(out, old, P1={"born": "1950"}), ["P1"])
        self.assertEqual(self.alive(out, old, P1={}), [])
        kin = {"root": "P1", "people": [dict(id="P1", name="P1", aliases=[], life="unknown", born="1950")]}
        claims = [dict({"id": "C1", "rating": "uncertain", "kind": "fact", "person": "P1"}, **c[3]) for c in (out, old)]
        self.assertEqual(T.births(dict(kin, claims=claims)), {"P1": 1950})

    def test_ruling_out_one_january_leaves_the_year_that_was_typed(self):
        for said in ("January 1862", "1 January 1862", "Q1 1862"):
            with self.subTest(said):
                out = ("fact", "P1", None, dict(event="birth", date=said, rating="rejected"))
                self.assertEqual(self.alive(out, P1={"born": "1862"}), [])

    def test_an_age_or_an_old_style_day_makes_no_other_date_of_it(self):
        for field, event, typed, said in (
            ("died", "death", "14 March 1931, aged 69", "14 March 1931"),
            ("born", "birth", "3/15 March 1897", "15 March 1897"),
        ):
            with self.subTest(typed):
                out = ("fact", "P1", None, dict(event=event, date=said, rating="rejected"))
                self.assertEqual(self.alive(out, P1={field: typed}), ["P1"])

    def test_a_year_in_a_record_dates_the_record_and_not_the_death(self):
        """A stone cut for two when the first one dies names the other, who may be living."""
        stone = dict(source="S1", where="front, 2005", stance="supports", access="original")
        stone["says"] = "EDITH 1950 - 2005 beloved wife of COLIN 1948 -"
        burial = dict(event="burial", date="", summary="The stone names him", evidence=[stone])
        self.assertEqual(self.alive(("fact", "P1", None, burial), P1={"born": "1948"}), ["P1"])
        self.assertEqual(self.alive(("fact", "P1", None, dict(burial, event="death")), P1={}), ["P1"])
        self.assertEqual(self.alive(("fact", "P1", None, dict(burial, rating="confirmed")), P1={"born": "1948"}), [])
        self.assertEqual(self.alive(("fact", "P1", None, dict(burial, date="2005")), P1={"born": "1948"}), [])

    def test_a_parent_is_older_than_the_child(self):
        up = [("parent", "P1", "P2", {}), ("parent", "P2", "P3", {})]
        self.assertEqual(self.alive(*up, P1={"born": "1866"}, P2={}, P3={}), [])
        self.assertEqual(self.alive(*up, P1={"born": "1990"}, P2={}, P3={}), ["P1", "P2", "P3"])
        self.assertEqual(self.alive(*up, P1={"born": "1950"}, P2={}, P3={}), ["P1", "P2"])

    def test_the_parent_of_somebody_living_was_not_born_centuries_ago(self):
        up = ("parent", "P1", "P2", {})
        for year, alive in (("1425", ["P1", "P2"]), ("1700", ["P1", "P2"]), ("1870", ["P1"])):
            self.assertEqual(self.alive(up, P1={"life": "living"}, P2={"born": year}), alive, year)
        self.assertEqual(self.alive(up, P1={"life": "deceased"}, P2={"born": "1700"}), [])

    def test_nothing_is_concluded_about_the_children_of_someone_long_dead(self):
        down = [("parent", "P2", "P1", {}), ("parent", "P3", "P2", {})]
        self.assertEqual(self.alive(*down, P1={"born": "1866"}, P2={}, P3={}), ["P2", "P3"])
        self.assertEqual(self.alive(*down, P1={"born": "1700"}, P2={}, P3={}), [])

    def test_who_is_too_recent_to_research(self):
        up, down = ("parent", "P1", "P2", {}), ("parent", "P2", "P1", {})
        for links, people, alive in (
            ([], {"P1": {"life": "living", "born": "1850"}}, ["P1"]),
            ([], {"P1": {"born": "1930"}}, ["P1"]),
            ([], {"P1": {"born": "1930", "died": "2004"}}, []),
            ([], {"P1": {}}, ["P1"]),  # nothing known is no reason to think they have died
            ([up], {"P1": {"born": "1960"}, "P2": {}}, ["P1", "P2"]),
            ([down], {"P1": {"born": "1862"}, "P2": {}}, ["P2"]),  # born by 1937 at the latest: may be living
            ([down], {"P1": {"born": "1830"}, "P2": {}}, []),  # born by 1905 at the latest
            ([("fact", "P1", None, {"event": "residence", "date": "1890"})], {"P1": {}}, []),
            # a record does not say how old they were: seen in 1920 or baptised in 1958, they may have been born then
            ([("fact", "P1", None, {"event": "residence", "date": "1920"})], {"P1": {}}, ["P1"]),
            ([("fact", "P1", None, {"event": "baptism", "date": "1958"})], {"P1": {}}, ["P1"]),
            ([("fact", "P1", None, {"event": "birth", "date": "1958"})], {"P1": {}}, ["P1"]),
            ([("fact", "P1", None, {"event": "residence", "date": "1990"})], {"P1": {}}, ["P1"]),
        ):
            self.assertEqual(self.alive(*links, **people), alive, (links, people))

    def test_a_family_loop_ends(self):
        loop = [("parent", "P1", "P2", {}), ("parent", "P2", "P1", {})]
        self.assertIsInstance(self.alive(*loop, P1={"born": "1990"}, P2={}), list)


class Problems(unittest.TestCase):
    def found(self, t):
        return "\n".join(T.problems(t))

    def test_the_invented_family_is_valid(self):
        self.assertEqual(T.problems(tree()), [])

    def test_a_new_case_with_one_person_is_valid(self):
        self.assertEqual(T.problems(T.empty("Mine", "Ada Quillfeather")), [])

    def test_unknown_person_is_named(self):
        t = tree()
        claim(t, "C1")["other"] = "P99"
        self.assertIn("C1: unknown person P99", self.found(t))

    def test_parent_claim_without_a_role_is_explained(self):
        t = tree()
        del claim(t, "C1")["role"]
        self.assertIn("C1: a parent claim needs the role father or mother", self.found(t))

    def test_repeated_id(self):
        t = tree()
        t["people"].append(dict(t["people"][0]))
        self.assertIn("P1: repeated ID", self.found(t))

    def test_copy_loop(self):
        t = tree()
        t["sources"][0]["copy_of"] = "S2"
        self.assertIn("copies form a loop", self.found(t))

    def test_a_person_cannot_be_their_own_ancestor(self):
        t = tree()
        t["claims"].append(dict(claim(t, "C1"), id="C5", person="P2", other="P1"))
        self.assertIn("own ancestor", self.found(t))

    def test_two_confirmed_fathers(self):
        t = tree()
        for key in ("C3", "C4"):
            claim(t, key).update(rating="confirmed", reason="Because")
        self.assertIn("P2: two confirmed fathers", self.found(t))

    def test_a_strong_rating_needs_a_supporting_reading(self):
        t = tree()
        claim(t, "C1").update(rating="probable", reason="Because", evidence=[])
        self.assertIn("C1: probable needs a supporting reading", self.found(t))

    def test_a_malformed_tree_is_reported_and_does_not_crash(self):
        t = tree()
        t["claims"][0] = {"id": "C1"}
        t["people"].append("P7")
        self.assertIn("C1: missing", self.found(t))


class Origins(unittest.TestCase):
    def test_a_copy_belongs_to_the_record_it_was_made_from(self):
        self.assertEqual(T.origins(tree()), {"S1": "S1", "S2": "S1", "S3": "S3"})


class Lines(unittest.TestCase):
    def test_numbering_gives_father_2n_and_mother_2n_plus_1(self):
        lines = T.lines(tree())
        self.assertEqual(
            [(x["number"], x["person"]) for x in lines], [(1, "P1"), (2, "P2"), (3, "P3"), (4, "P4"), (4, "P5")]
        )

    def test_a_line_lists_its_unproved_steps(self):
        t = tree()
        claim(t, "C1")["rating"] = "confirmed"
        line = next(x for x in T.lines(t) if x["person"] == "P4")
        self.assertEqual((line["trail"], line["gaps"]), (["C1", "C3"], ["C3"]))

    def test_a_rejected_parent_is_not_followed(self):
        t = tree()
        claim(t, "C1")["rating"] = "rejected"
        self.assertEqual([x["person"] for x in T.lines(t)], ["P1", "P3"])


def fact(**changes):
    row = {
        "id": "C5",
        "kind": "fact",
        "person": "P2",
        "rating": "uncertain",
        "review": None,
        "summary": "Bram was born at the mill",
        "reason": "",
        "evidence": [],
    }
    return dict(row, **changes)


class Additions(unittest.TestCase):
    def found(self, t):
        return "\n".join(T.problems(t))

    def test_a_fact_may_carry_an_event_a_date_and_a_place(self):
        t = tree()
        t["claims"].append(fact(event="birth", date="1862", place="Nether Sallow, England", **{"with": "P2-father"}))
        t["sources"][0].update(sha256="a" * 64, opened="2026-12-29")
        self.assertEqual(T.problems(t), [])

    def test_an_unknown_event_is_refused(self):
        t = tree()
        t["claims"].append(fact(event="wedding"))
        self.assertIn("C5: event must be one of birth, baptism, marriage", self.found(t))

    def test_a_date_and_a_place_are_text(self):
        t = tree()
        t["claims"].append(fact(date=1862))
        t["people"][0]["born"] = 1889
        self.assertIn("C5: date must be text", self.found(t))
        self.assertIn("P1: born must be text", self.found(t))

    def test_with_names_a_question_about_someone_in_the_tree(self):
        for target in ("P9-father", "nonsense", "C99", "C5"):
            t = tree()
            t["claims"].append(fact(**{"with": target}))
            self.assertIn("C5: with must name a question", self.found(t), target)

    def test_a_parent_claim_can_only_be_judged_with_the_other_parent(self):
        for target in ("P2-father", "P2-mother", "P1-father", "C2"):
            t = tree()
            claim(t, "C1")["with"] = target
            self.assertIn("C1: a parent claim can only be judged with the other parent", self.found(t), target)
        t = tree()
        claim(t, "C1")["with"] = "P1-mother"
        self.assertEqual(T.problems(t), [])

    def test_a_fingerprint_has_64_characters(self):
        t = tree()
        t["sources"][0]["sha256"] = "abc"
        self.assertIn("S1: sha256", self.found(t))


class Living(unittest.TestCase):
    def family(self, life="living", rating="family", **more):
        t = tree()
        t["people"][0].update(life=life, **more)
        claim(t, "C1")["rating"] = rating
        return next(x for x in T.lines(t) if x["person"] == "P2")

    def test_the_familys_word_settles_a_living_childs_parent(self):
        self.assertEqual(self.family()["gaps"], [])

    def test_it_does_not_settle_anyone_elses(self):
        self.assertEqual(self.family(life="deceased")["gaps"], ["C1"])
        self.assertEqual(self.family(life="unknown", born="1850")["gaps"], ["C1"])
        self.assertEqual(self.family(rating="uncertain")["gaps"], ["C1"])


if __name__ == "__main__":
    unittest.main()
