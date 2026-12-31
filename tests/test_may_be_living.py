"""People not known to be dead: imported as unknown, protected as before, and the owner is asked."""

import json
import shlex

from kinsmith import gedcom, interview, plan, privacy, site
from kinsmith import tree as T
from kinsmith.case import Refused
from tests.test_cli import run
from tests.test_gedcom import document, family, record
from tests.test_steps import Setup

EDNA, WILFRED = "Edna Birtwhistle", "Wilfred Ashgrove"


def born(year):
    return ["1 BIRT", f"2 DATE {year}", "2 PLAC Nether Sallow, England"]


# Ada has died. Her parents have no death entry.
FILE = document(
    record("I1", "Ada /Quillfeather/", "1 SEX F", *born(1950), "1 DEAT", "2 DATE 2011"),
    record("I2", "Edna /Birtwhistle/", "1 SEX F", *born(1918)),
    record("I3", "Wilfred /Ashgrove/", "1 SEX M"),
    family("F1", "1 HUSB @I3@", "1 WIFE @I2@", "1 CHIL @I1@"),
)


class Imports(Setup):
    def bring(self, content=FILE):
        path = self.case.folder.parent / "plain.ged"
        path.write_text(content, encoding="utf-8")
        code, out, err = run("--case", str(self.case.folder), "import", str(path))
        self.assertEqual(code, 0, err)
        return json.loads(out)

    def people(self):
        return {p["name"]: p for p in self.case.tree()["people"]}

    def ask(self):
        return interview.next_question(self.case.tree(), self.board.answers())

    def interview(self, life):
        """Answer everything: parents are not known, and `life` is what the owner says of each person asked about."""
        asked = []
        for _ in range(30):  # the interview must end on its own
            asking = self.ask()
            if not asking:
                return asked
            topic = asking["topic"]
            asked.append(asking)
            if "-" in topic or life == "unknown":
                interview.answer(self.board, topic, {}, unknown=True)
            else:
                interview.answer(self.board, topic, {"life": life})
        self.fail("the interview did not end")

    def stopped(self):
        summary = self.follow()["steps"][0]
        return {s["question"]: s["reason"] for s in summary["stopped"]}

    def unsettled(self):
        alive = T.living(self.case.tree())
        return {
            f"{c['person']}-{c['role']}"
            for c in self.case.tree()["claims"]
            if c["kind"] == "parent" and c["rating"] != "rejected" and not T.settled(c, alive)
        }

    def accounted(self, why):
        """Every unsettled link is a question or a stopped branch with a reason."""
        cards = {key for c in self.board.cards() if c["status"] != "stale" for key in c["covers"]}
        self.assertEqual(self.unsettled() - cards - set(why), set())
        self.assertTrue(all(why.values()), why)


class Unknown(Imports):
    def test_no_death_entry_is_not_read_as_living(self):
        self.bring()
        self.assertEqual((self.people()[EDNA]["life"], self.people()[WILFRED]["life"]), ("unknown", "unknown"))

    def test_nobody_loses_protection(self):
        self.bring()
        tree, keys = self.case.tree(), {self.people()[EDNA]["id"], self.people()[WILFRED]["id"]}
        self.assertLessEqual(keys, T.living(tree))
        for name in (EDNA, WILFRED):
            with self.assertRaisesRegex(Refused, "may be living"):
                privacy.refuse_living(tree, f"https://example.org/?q={name}")
        for text in (json.dumps(site.share_data(self.case, self.board)), gedcom.dump(tree)):
            self.assertNotIn("Edna", text)
            self.assertNotIn("Wilfred", text)

    def test_a_family_with_no_year_anywhere_is_still_left_alone(self):
        self.bring(
            document(
                record("I1", "Ada /Quillfeather/"),
                record("I2", "Bram /Quill/"),
                family("F1", "1 HUSB @I2@", "1 CHIL @I1@"),
            )
        )
        tree = self.case.tree()
        self.assertEqual(T.living(tree), {"P1", "P2"})
        self.assertEqual(plan.questions(tree), [])

    def test_an_undated_relative_off_the_line_who_may_be_living_is_not_researched(self):
        self.bring(
            document(
                record("I1", "Ada /Quillfeather/", *born(1950), "1 DEAT Y"),
                record("I2", "Bram /Quill/", *born(1900), "1 DEAT Y"),
                record("I3", "Dora /Quill/"),
                family("F1", "1 HUSB @I2@", "1 CHIL @I1@", "1 CHIL @I3@"),
            )
        )
        tree = self.case.tree()
        dora = self.people()["Dora Quill"]["id"]
        self.assertIn(dora, T.living(tree))
        self.assertEqual([c["rating"] for c in tree["claims"] if c["person"] == dora], ["family"])
        self.assertEqual([q["id"] for q in plan.questions(tree) if q["id"].startswith(dora)], [])

    def test_an_ancestor_that_only_an_elder_dates_is_not_researched(self):
        self.bring(
            document(
                record("I1", "Ada /Quillfeather/"),
                record("I2", "Bram /Quill/"),
                record("I3", "Corin /Quill/", *born(1900), "1 DEAT Y"),
                family("F1", "1 HUSB @I2@", "1 CHIL @I1@"),
                family("F2", "1 HUSB @I3@", "1 CHIL @I2@"),
            )
        )
        self.assertIn(self.people()["Bram Quill"]["id"], T.living(self.case.tree()))


class Asked(Imports):
    def test_the_owner_is_asked_about_the_nearest_first_and_only_once(self):
        self.bring()
        asked = [a for a in self.interview("unknown") if "-" not in a["topic"]]
        ids = [self.people()[n]["id"] for n in (WILFRED, EDNA)]
        self.assertEqual([a["topic"] for a in asked], ids)
        self.assertEqual(asked[1]["ask"], f"Is {EDNA}, born 1918, still living?")
        self.assertEqual(asked[0]["ask"], f"Is {WILFRED} still living?")
        self.assertEqual(
            (asked[1]["living"], asked[1]["died"], asked[1]["unknown"]),
            (
                f"./kinsmith answer {ids[1]} --life living",
                f"./kinsmith answer {ids[1]} --life deceased",
                f"./kinsmith answer {ids[1]} --unknown",
            ),
        )
        self.assertIsNone(self.ask())

    def test_nobody_is_asked_where_the_answer_would_open_nothing(self):
        """Her child and both her parents are living, so hearing that she has died would start no search."""
        interview.answer(self.board, "tree-file", {}, unknown=True)
        interview.answer(self.board, "P1", {"born": "1950, England", "life": "living"})
        interview.answer(self.board, "P1-father", {}, unknown=True)
        interview.answer(self.board, "P1-mother", {"name": EDNA, "born": "1930", "life": "unknown"})
        interview.answer(self.board, "P2-father", {"name": "Bram Birtwhistle", "life": "living"})
        interview.answer(self.board, "P2-mother", {"name": "Dora Birtwhistle", "life": "living"})
        self.assertIsNone(self.ask())

    def test_dont_know_keeps_them_protected_and_says_what_would_open_the_branch(self):
        self.bring()
        self.interview("unknown")
        why = self.stopped()
        self.accounted(why)
        edna = self.people()[EDNA]["id"]
        for key in ("P1-mother", f"{edna}-father"):
            self.assertIn("may still be living", why[key])
            self.assertIn("died", why[key])
            self.assertNotIn(" is living", why[key])
        self.assertIn(f"./kinsmith set {edna} --life deceased", why["P1-mother"])

    def test_died_opens_the_branch(self):
        self.bring()
        self.interview("deceased")
        asked = {key for c in self.board.cards() for key in c["covers"]}
        edna, wilfred = self.people()[EDNA]["id"], self.people()[WILFRED]["id"]
        self.assertLessEqual({"P1-mother", "P1-father", f"{edna}-father", f"{wilfred}-mother"}, asked)
        self.accounted(self.stopped())

    def test_a_link_off_the_direct_line_to_such_a_parent_is_listed_too(self):
        self.bring(
            document(
                record("I1", "Ada /Quillfeather/", *born(1950), "1 DEAT Y"),
                record("I2", "Bram /Quill/", *born(1900), "1 DEAT Y"),
                record("I3", "Dora /Quill/", "1 DEAT Y"),
                record("I4", "Ysolde /Marrowby/"),
                family("F1", "1 HUSB @I2@", "1 CHIL @I1@", "1 CHIL @I3@"),
                family("F2", "1 WIFE @I4@", "1 CHIL @I3@"),
            )
        )
        dora = self.people()["Dora Quill"]["id"]
        rows = {r["id"]: r for r in plan.family_only(self.case.tree())}
        self.assertIn("Ysolde Marrowby may still be living", rows[f"{dora}-mother"]["reason"])
        for command in ("questions", "page"):
            code, out, err = run("--case", str(self.case.folder), command)
            self.assertEqual(code, 0, err)

    def test_the_family_is_said_to_be_living_only_when_somebody_said_so(self):
        self.bring()
        self.interview("living")
        why = self.stopped()
        self.accounted(why)
        self.assertEqual(why["P1-mother"], f"{EDNA} is living, so only the family can say.")


class Adoption(Imports):
    def test_adoption_is_mentioned_once_where_the_parents_are_asked_for(self):
        interview.answer(self.board, "tree-file", {}, unknown=True)
        interview.answer(self.board, "P1", {"born": "1980, England", "life": "living"})
        first = self.ask()
        self.assertIn("If you were adopted, tell me.", first["ask"])
        self.assertIn("add claim fact P1", first["adopted"])
        self.assertIn("--family", first["adopted"])
        interview.answer(self.board, first["topic"], {}, unknown=True)
        self.assertNotIn("adopted", self.ask()["ask"])

    def test_a_left_out_adoptive_link_says_what_to_do_next(self):
        result = self.bring(
            document(
                record("I1", "Ada /Quillfeather/", "1 FAMC @F1@", "2 PEDI adopted"),
                record("I2", "Bram /Quill/", "1 SEX M"),
                family("F1", "1 HUSB @I2@", "1 CHIL @I1@"),
            )
        )
        self.assertIn("fact", result["next"])
        self.assertIn("./kinsmith new FOLDER", result["next"])


class Commands(Imports):
    def typed(self, command):
        """Run a command as it was printed, with the owner's words where a gap was left."""
        words = shlex.split(command)[1:]
        code, out, err = run("--case", str(self.case.folder), *words)
        self.assertEqual(code, 0, err)

    def test_the_commands_given_for_each_answer_work_as_printed(self):
        self.bring()
        for _ in range(30):
            asking = self.ask()
            if asking and "-" not in asking["topic"]:
                break
            interview.answer(self.board, asking["topic"], {}, unknown=True)
        key = asking["topic"]
        for answer in ("living", "died", "unknown"):
            self.typed(asking[answer])
        self.assertEqual(self.case.tree()["people"][int(key[1:]) - 1]["life"], "deceased")

    def test_an_adoption_is_recorded_as_a_fact_and_never_as_a_parent(self):
        interview.answer(self.board, "tree-file", {}, unknown=True)
        interview.answer(self.board, "P1", {"born": "1980, England", "life": "living"})
        self.typed(self.ask()["adopted"].replace("WHAT THE FAMILY SAYS ABOUT THE ADOPTION", "Bram Quill adopted Ada"))
        claims = self.case.tree()["claims"]
        self.assertEqual([(c["kind"], c["person"], c["rating"]) for c in claims], [("fact", "P1", "family")])
        self.assertEqual(T.problems(self.case.tree()), [])


class NothingKnown(Imports):
    """A starting person about whom nothing is known may be living."""

    def never(self, *keys):
        """No question, no research step and so no brief for these, and each stops with what would open it."""
        self.assertEqual([q["id"] for q in plan.questions(self.case.tree()) if q["id"] in keys], [])
        self.assertEqual([c["id"] for c in self.board.cards() if c["id"] in keys and c["status"] != "stale"], [])
        found = self.next(6)["steps"]
        self.assertEqual([s["do"] for s in found], ["done"])
        why = {s["question"]: s["reason"] for s in found[0]["stopped"]}
        for key in keys:
            self.assertIn("may still be living", why[key])
            self.assertIn("./kinsmith set P1 --life deceased", why[key])
            self.assertIn("--born YEAR", why[key])

    def unknown(self):
        interview.answer(self.board, "tree-file", {}, unknown=True)
        interview.answer(self.board, "P1", {}, unknown=True)
        for role in T.ROLES:
            interview.answer(self.board, f"P1-{role}", {}, unknown=True)

    def test_after_dont_know_nothing_is_researched_about_them_or_their_parents(self):
        self.unknown()
        self.never("P1-father", "P1-mother")

    def test_a_case_is_never_researched_before_anything_is_said(self):
        self.assertEqual(plan.questions(self.case.tree()), [])
        self.assertEqual(self.does(), ["ask"])

    def test_a_place_without_a_year_does_not_open_it(self):
        interview.answer(self.board, "tree-file", {}, unknown=True)
        interview.answer(self.board, "P1", {"born": "Leeds, England"})
        for role in T.ROLES:
            interview.answer(self.board, f"P1-{role}", {}, unknown=True)
        self.never("P1-father", "P1-mother")

    def test_it_opens_when_the_owner_says_they_have_died(self):
        self.unknown()
        self.never("P1-father")
        self.assertEqual(run("--case", str(self.case.folder), "set", "P1", "--life", "deceased")[0], 0)
        self.assertEqual(sorted(q["id"] for q in plan.questions(self.case.tree())), ["P1-father", "P1-mother"])

    def test_it_opens_when_the_owner_gives_a_year_long_enough_ago(self):
        self.unknown()
        self.assertEqual(run("--case", str(self.case.folder), "set", "P1", "--born", "about 1850")[0], 0)
        self.assertEqual(sorted(q["id"] for q in plan.questions(self.case.tree())), ["P1-father", "P1-mother"])

    def test_a_living_child_with_no_year_shields_the_parent(self):
        interview.answer(self.board, "tree-file", {}, unknown=True)
        interview.answer(self.board, "P1", {"born": "Leeds, England", "life": "living"})
        interview.answer(self.board, "P1-father", {"name": "Bram Quillfeather", "born": "Leeds, England"})
        for key in ("P1-mother", "P2-father", "P2-mother"):
            interview.answer(self.board, key, {}, unknown=True)
        interview.answer(self.board, "P2", {}, unknown=True)
        self.assertEqual(plan.questions(self.case.tree()), [])
        self.assertEqual(self.does(), ["done"])


class Wording(Imports):
    def test_no_question_reads_out_field_names(self):
        interview.answer(self.board, "tree-file", {}, unknown=True)
        root = self.ask()
        interview.answer(self.board, "P1", {"born": "1980, England", "life": "living"})
        father = self.ask()
        interview.answer(self.board, "P1-father", {}, unknown=True)
        mother = self.ask()
        for asking in (root, father, mother):
            self.assertNotIn("LIFE", asking["ask"])
            self.assertNotIn("deceased", asking["ask"])
        self.assertIn("still living?", root["ask"])
        self.assertIn("whether he is still living", father["ask"])
        self.assertIn("whether she is still living", mother["ask"])
