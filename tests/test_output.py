"""What an agent reads back: said once, no more than it needs, and reasonable input taken."""

import json
import shlex

from kinsmith import index, steps
from kinsmith.case import Refused
from kinsmith.cli import parser
from tests import test_fetch
from tests.family import told
from tests.test_cli import run
from tests.test_steps import DATA, Setup

BOOKKEEPING = ('"checklist"', '"before"', '"seen"', '"history"', '"authors"', '"basis"', '"covered"', '"signature"')


class Answering(Setup):
    def cli(self, *args):
        code, out, err = run("--case", str(self.case.folder), *args)
        self.assertEqual((code, err), (0, ""), out)
        return out

    def short(self, out):
        for word in BOOKKEEPING:
            self.assertNotIn(word, out)
        self.assertLess(len(out), 900, out)
        return json.loads(out)

    def hand_in(self, card):
        folder = self.case.folder / "work" / card["folder"]
        rows = json.loads((folder / "attempts.json").read_text())
        rows[0].update(query="q", locator="page 1", finding="Read", alternative="None", limit="None", next="x")
        rows[0].update(read="original", result="partial")
        (folder / "attempts.json").write_text(json.dumps(rows))
        (folder / "judgments.json").write_text(
            json.dumps({k: {"rating": "uncertain", "reason": "Not settled"} for k in card["claims"]})
        )
        (folder / "research.md").write_text("Looked.\n")


class Short(Answering):
    def test_take_says_the_folder_its_files_until_when_and_what_to_run(self):
        self.family()
        card = self.short(self.cli("take", "P1-mother", "--agent", "kit"))
        self.assertEqual((card["id"], card["status"], card["claims"]), ("P1-mother", "active", ["C2"]))
        for name in card["files"]:
            self.assertTrue((self.case.folder / name).is_file(), name)
        self.assertEqual(len(card["files"]), 3)
        self.assertRegex(card["until"], r"^\d{4}-\d\d-\d\d \d\d:\d\d$")
        self.assertIn("./kinsmith brief P1-mother", card["next"])
        self.assertIn("./kinsmith submit P1-mother --agent kit", card["next"])

    def test_submit_review_and_accept_say_the_state_and_what_comes_next(self):
        self.family()
        card = self.short(self.cli("take", "P1-mother", "--agent", "kit"))
        self.hand_in(card)
        self.assertEqual(self.short(self.cli("submit", "P1-mother", "--agent", "kit"))["status"], "submitted")
        seal = json.loads(self.cli("packet", "P1-mother"))["fingerprint"]
        said = ("--fingerprint", seal, "--opened", "p", "--note", "n")
        passed = self.short(self.cli("review", "P1-mother", "--agent", "lou", "--pass", *said))
        self.assertEqual((passed["status"], passed["next"]), ("passed", "./kinsmith accept P1-mother"))
        done = self.short(self.cli("accept", "P1-mother"))
        self.assertEqual((done["id"], done["next"]), ("P1-mother", "./kinsmith next"))

    def test_release_says_the_same(self):
        self.family()
        self.cli("take", "P1-mother", "--agent", "kit")
        put = self.short(self.cli("release", "P1-mother", "--agent", "kit", "--note", "Stopped at page 4"))
        self.assertEqual((put["status"], put["next"]), ("ready", "./kinsmith next"))

    def test_take_still_shows_what_a_reviewer_and_the_owner_said(self):
        self.family()
        self.board.add_need("ask", "P1-mother", "The Bible page", "It may name her")
        self.board.need_done(1, note="She was Odile")
        card = self.board.take("kit", "P1-mother")
        self.hand_in(card)
        card = self.board.submit("P1-mother", "kit")
        self.board.review("P1-mother", "lou", "return", card["signature"], "p", "Cite the page")
        again = self.short(self.cli("take", "P1-mother", "--agent", "kit2"))
        self.assertEqual(again["sent_back"], "lou: Cite the page")
        self.assertIn("She was Odile", again["owner"][0])


class SaidOnce(Answering):
    def brief(self):
        return told(self, self.next()["steps"][0])

    def test_the_brief_gives_the_exact_lines_and_says_one_command_a_call(self):
        self.ready()
        brief = self.brief()
        self.assertIn("One kinsmith command for each call, with no cd, pipes or loops.", brief)
        for line in (
            './kinsmith save URL --citation "',
            './kinsmith add source "',
            './kinsmith add person "',
            "./kinsmith add claim parent P1 PARENT --role father --summary ",
            "./kinsmith add claim fact P1 --event ",
            "./kinsmith add reading CLAIM SOURCE --where ",
            "./kinsmith need add --question P1-father --kind ",
        ):
            self.assertIn(line, brief)

    def test_every_line_the_brief_gives_is_a_command_the_program_reads(self):
        self.ready()
        lines = [x.strip() for x in self.brief().splitlines() if x.strip().startswith("./kinsmith ")]
        self.assertGreater(len(lines), 5)
        for line in lines:
            with self.subTest(line=line):
                parser().parse_args(shlex.split(line.replace("original|copy|index|testimony", "copy"))[1:])

    def test_a_tip_or_note_that_many_records_share_is_said_once(self):
        self.ready()
        brief = self.brief()
        rows = [x for x in brief.splitlines() if x.startswith("- ") and ": " in x]
        sentences = [s for row in rows for s in row.split(". ") if len(s) > 40]
        self.assertEqual(sorted({s for s in sentences if sentences.count(s) > 1}), [])
        self.assertNotIn("Holds:", brief)
        self.assertNotIn(", untried", brief)

    def test_earlier_searches_are_counted_in_the_brief_and_listed_by_brief_question(self):
        self.ready()
        self.research(self.next()["steps"][0], result="partial")
        self.review({"agent": "lou", "question": "P1-father"})
        self.board.accept("P1-father")
        step = next(s for s in self.next(6)["steps"] if s.get("question") == "P1-father")
        count = len(self.case.log())
        self.assertIn(f"Already searched: {count} ", told(self, step))
        self.assertNotIn("R1 civil-birth", told(self, step))
        shown = index.brief(self.case, "P1-father")["searches"]
        self.assertEqual(len(shown), count)
        self.assertEqual(shown[0]["finding"], "Read")

    def test_brief_leaves_out_the_boards_bookkeeping(self):
        self.family()
        self.research(self.next()["steps"][0], result="partial")
        self.review({"agent": "lou", "question": "P1-father"})
        self.board.accept("P1-father")
        out = self.cli("brief", "P1-father")
        for word in ('"hash"', '"previous"', '"packet"', '"sha256"', '"review"', '"named"'):
            self.assertNotIn(word, out)
        self.assertEqual(json.loads(out)["about"]["id"], "P1-father")
        self.assertLess(len(out.splitlines()), 40)  # one line a claim, a record and a search

    def test_a_search_made_for_another_child_is_not_said_to_be_under_an_old_name(self):
        self.family()
        card = self.board.take("kit", "P1-father")
        folder = self.case.folder / "work" / card["folder"]
        rows = json.loads((folder / "attempts.json").read_text())[:1]
        rows[0].update(query="q", locator="p", finding="Read", alternative="None", limit="None", next="x")
        rows[0].update(read="original", result="partial", people=["P1", "P2"])
        (folder / "attempts.json").write_text(json.dumps(rows))
        (folder / "judgments.json").write_text(
            json.dumps({k: {"rating": "uncertain", "reason": "Not settled"} for k in card["claims"]})
        )
        (folder / "research.md").write_text("Looked.\n")
        card = self.board.submit("P1-father", "kit")
        self.board.review("P1-father", "lou", "pass", card["signature"], "p", "Agrees")
        self.board.accept("P1-father")
        (found,) = index.brief(self.case, "P2-father")["searches"]
        self.assertNotIn("searched_as", found)


class Taken(Answering):
    def test_naming_the_questions_own_claim_with_with_is_ignored(self):
        self.ready()
        parent = self.board.add("people", {"name": "Bram Quillfeather", "aliases": [], "life": "deceased"})["id"]
        link = ("add", "claim", "parent", "P1", parent, "--role", "father", "--summary", "s")
        made = json.loads(self.cli(*link, "--with", "P1-father"))
        self.assertNotIn("with", made)
        self.assertEqual(self.board.card("P1-father")["claims"], [made["id"]])

    def test_submit_names_every_empty_field_at_once(self):
        self.family()
        card = self.board.take("kit", "P1-mother")
        with self.assertRaises(Refused) as refused:
            self.board.submit("P1-mother", "kit")
        said = str(refused.exception)
        self.assertIn("research.md has no notes yet", said)
        self.assertIn("judgments.json: C2 needs a reason and a rating", said)
        self.assertIn("Fill in at least one search in attempts.json", said)
        folder = self.case.folder / "work" / card["folder"]
        rows = json.loads((folder / "attempts.json").read_text())
        for row in rows[:2]:
            row.update(query="q")
        (folder / "attempts.json").write_text(json.dumps(rows))
        with self.assertRaises(Refused) as refused:
            self.board.submit("P1-mother", "kit")
        said = str(refused.exception)
        for row in (1, 2):
            self.assertIn(f"search {row}: locator, read, result, finding, alternative, limit, next are empty", said)


class Refusals(test_fetch.Setup):
    def brief(self):
        self.board.data = DATA
        tree = self.case.tree()
        card = next(c for c in self.board.cards() if c["status"] == "ready" and c["place"])
        return steps._research_brief(self.case, self.board, tree, card, "kit")

    def test_an_http_address_is_fetched_as_https(self):
        web = test_fetch.Web()
        source = self.save(web, "http://example.org/register")
        self.assertEqual(source["url"], "https://example.org/register")
        self.assertEqual(web.asked, ["https://example.org/robots.txt", "https://example.org/register"])

    def test_a_page_refused_by_an_archive_that_kinsmith_can_search_does_not_close_the_search(self):
        """The Library of Congress refuses its page views, and answers searches of its newspapers."""
        web = test_fetch.Web({"https://www.loc.gov/resource/a": (403, {}, b"no")})
        self.refused(web, "https://www.loc.gov/resource/a", "403")
        self.assertIn("www.loc.gov (answered 403; archive-search still works there)", self.brief())

    def test_a_site_that_refused_is_named_in_the_brief_with_the_reason(self):
        self.assertNotIn("Refused in this case", self.brief())
        web = test_fetch.Web({"https://shut.example.org/a": (403, {}, b"no")})
        self.refused(web, "https://shut.example.org/a", "403")
        self.assertIn("Refused in this case, so do not try them again: shut.example.org (answered 403)", self.brief())

    def test_a_page_not_found_or_a_busy_site_is_not_a_refusal(self):
        for status in (404, 429, 503):
            web = test_fetch.Web({"https://busy.example.org/a": (status, {}, b"no")})
            self.refused(web, "https://busy.example.org/a", str(status))
        self.assertNotIn("Refused in this case", self.brief())

    def test_a_site_that_has_given_a_page_is_not_named_for_refusing_another(self):
        web = test_fetch.Web({"https://example.org/locked": (403, {}, b"no")})
        self.save(web, "https://example.org/open")
        with self.assertRaises(Refused):
            self.save(web, "https://example.org/locked")
        self.assertNotIn("Refused in this case", self.brief())


class SentBack(Answering):
    NO_SEARCH = "Make no new search unless the reviewer asks for one."

    def setUp(self):
        super().setUp()
        self.family()
        card = self.research(self.next()["steps"][0], result="partial")
        self.board.review(card["id"], "lou", "return", card["signature"], "p", "Put the name right")

    def again(self):
        return next(s for s in self.next(6)["steps"] if s.get("question") == "P1-father")

    def test_the_brief_names_plan_and_lists_no_records_to_try(self):
        brief = told(self, self.again())
        self.assertIn("lou: Put the name right", brief)
        self.assertIn(self.NO_SEARCH, brief)
        self.assertIn("./kinsmith plan P1-father", brief)
        self.assertNotIn("Records still to try", brief)
        self.assertNotIn("- civil-birth", brief)

    def test_it_can_be_handed_in_again_without_a_new_search(self):
        step = self.again()
        self.board.take(step["agent"], "P1-father")
        card = self.board.submit("P1-father", step["agent"])
        self.board.review("P1-father", "robin", "pass", card["signature"], "p", "Put right")
        self.board.accept("P1-father")
        self.assertGreater(len(self.case.log()), 0)

    def test_the_records_are_listed_when_no_earlier_search_still_counts(self):
        self.board.set_person("P1", {"name": "Ada Marrowby"})  # what was searched was for another name
        brief = told(self, self.again())
        self.assertIn("Records still to try", brief)
        self.assertNotIn(self.NO_SEARCH, brief)
