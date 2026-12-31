import base64
import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kinsmith import cli, fetch, gedcom, privacy, site
from kinsmith.board import Board
from kinsmith.case import Case, Refused, digest
from tests import site_data
from tests.family import tree
from tests.test_board import Setup
from tests.test_cli import run

ASSETS = Path(site.__file__).parent / "site"
FILES = ["app.css", "app.js", "data.js", "index.html", "stats.js", "stories.js", "timeline.js"]
SCRIPTS = [name for name in site.PAGES if name.endswith(".js")]


def written(*names):
    """The text of some of the page's own files, or of all its scripts."""
    return "\n".join((ASSETS / name).read_text(encoding="utf-8") for name in names or SCRIPTS)


def contrast(one, two):
    """The contrast of two colours written as #rrggbb, from 1 to 21."""

    def light(colour):
        parts = (int(colour[at : at + 2], 16) / 255 for at in (1, 3, 5))
        red, green, blue = (v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in parts)
        return 0.2126 * red + 0.7152 * green + 0.0722 * blue

    low, high = sorted((light(one), light(two)))
    return (high + 0.05) / (low + 0.05)


def colours():
    """The page's named colours, on light paper and on dark."""
    css = (ASSETS / "app.css").read_text(encoding="utf-8")
    marks = (":root {", "@media screen and (prefers-color-scheme: dark)", "@media print {")
    start, dark, end = (css.index(mark) for mark in marks)
    named = re.compile(r"(--[\w-]+): (#[0-9a-f]{6})")
    light = dict(named.findall(css[start:dark]))
    return {"light": light, "dark": dict(light, **dict(named.findall(css[dark:end])))}


def read(path):
    text = path.read_text(encoding="utf-8")
    assert text.startswith("window.KIN = ") and text.endswith(";\n")
    return json.loads(text[len("window.KIN = ") : -2])


class Folder(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)

    def case_with(self, value):
        case = Case.create(self.temp / "mine", "Mine", "Ada Quillfeather")
        case.write_tree(value)
        return case


class Built(Folder):
    def build(self, case, board=None):
        return read(site.build(case, board or Board(case)).parent / "data.js")

    def test_a_new_case_has_a_site_with_its_first_questions(self):
        case = Case.create(self.temp / "mine", "Mine", "Ada Quillfeather")
        path = site.build(case, Board(case))
        self.assertEqual(path, case.folder / "site" / "index.html")
        self.assertEqual(sorted(p.name for p in path.parent.iterdir()), FILES)
        data = read(path.parent / "data.js")
        self.assertIn("Who was the father of Ada Quillfeather?", [q["title"] for q in data["questions"]])
        self.assertEqual(data["root"], "P1")

    def research(self, folder):
        """What the Research page is given, by question: (state, reason)."""
        case = Case(folder)
        return {q["id"]: (q["status"], q["reason"]) for q in self.build(case)["questions"]}

    def test_a_branch_the_owner_has_not_been_asked_about_yet_has_not_stopped(self):
        folder = self.temp / "new"
        run("new", str(folder), "--person", "Ada Tarn Jr.")
        found = self.research(folder)
        self.assertEqual(
            {key: state for key, (state, _) in found.items()}, {"P1-father": "asking", "P1-mother": "asking"}
        )
        for _, reason in found.values():
            self.assertIn("first questions", reason)
            self.assertNotIn("--life", reason)

        def answer(*args):
            self.assertEqual(run("--case", str(folder), "answer", *args)[0], 0, args)

        answer("tree-file", "--unknown")
        answer("P1", "--unknown")
        answer("P1-father", "--unknown")
        found = self.research(folder)
        self.assertEqual((found["P1-father"][0], found["P1-mother"][0]), ("blocked", "asking"))
        answer("P1-mother", "--unknown")
        found = self.research(folder)
        self.assertEqual({state for state, _ in found.values()}, {"blocked"})
        for _, reason in found.values():  # the person who reads this is most often Ada
            self.assertLess(reason.index("set P1 --life living"), reason.index("set P1 --life deceased"))

    def test_the_page_has_words_for_every_state_a_question_can_be_in(self):
        script = (ASSETS / "app.js").read_text(encoding="utf-8")
        words = script[script.index("const STATUS = {") : script.index("const TALLY")]
        for state in ("ready", "active", "submitted", "passed", "done", "blocked", "stale", "waiting", "asking"):
            self.assertIn(f" {state}: '", words)
        self.assertIn(" probable: 'Stopped, with a probable answer'", words)
        self.assertIn("your agent is still asking you the first questions", script)

    @unittest.skipUnless(os.name == "posix", "file modes")
    def test_the_site_is_readable_only_by_its_owner(self):
        case = Case.create(self.temp / "mine", "Mine", "Ada Quillfeather")
        path = site.build(case, Board(case))
        self.assertEqual(path.parent.stat().st_mode & 0o077, 0)
        for file in path.parent.iterdir():
            self.assertEqual(file.stat().st_mode & 0o077, 0, file.name)

    def test_every_link_carries_its_rating_and_its_evidence(self):
        data = self.build(self.case_with(tree()))
        claim = data["claims"][0]
        self.assertEqual(claim["rating"], "uncertain")
        self.assertEqual(claim["evidence"][0]["says"], "Ada, daughter of Bram Quillfeather, shoemaker")
        self.assertEqual(data["sources"][0]["citation"], "Nether Sallow baptisms, 1850-1899")

    def test_sources_are_sorted_into_kinds_of_record(self):
        kinds = {
            "Nether Sallow parish register, baptisms 1889, entry 14": "Church registers",
            "Printed index to the Nether Sallow registers, 1905": "Indexes and copies",
            "Will of Tobias Quillfeather of the mill, proved 1891": "Wills and probate",
            "Census of 1871, Nether Sallow, folio 3": "Census",
            "Civil birth certificate, 1889": "Births, marriages and deaths",
            "Gravestone at Saint Quill": "Graves",
            "A family letter": "Family papers and memories",
            "Nether Sallow Gazette, 4 May 1890": "Newspapers",
            "A ledger from the mill": "Other records",
        }
        value = tree()
        value["sources"] = value["sources"][:1] + [
            {"id": f"S{i}", "citation": citation} for i, citation in enumerate(kinds, 2)
        ]
        value["claims"] = value["claims"][:1]
        data = self.build(self.case_with(value))
        self.assertEqual({s["citation"]: s["kind"] for s in data["sources"][1:]}, kinds)

    def test_the_kind_is_what_was_cited_and_not_the_website_it_was_read_on(self):
        kinds = {
            "FamilySearch, parish registers of St Mary, baptisms 1812": "Church registers",
            "FamilySearch (https://www.familysearch.org/ark:/61903/1:1:Q), civil registration, births": (
                "Births, marriages and deaths"
            ),
            "Find a Grave, memorial 4411, biography of Bram Quillfeather": "Later books and websites",
            "Find a Grave, memorial 9, Nether Sallow Cemetery": "Graves",
            "Find a Grave, memorial 5512, Bram Quillfeather (1850-1920)": "Graves",
            "Ancestry.com, Public Member Family Trees": "Later books and websites",
            "MyHeritage, Quillfeather family tree": "Later books and websites",
            "Genealogical Society of Sallow, burials of St Quill": "Church registers",
            "Vital Records of Nether Sallow, to the End of the Year 1849": "Births, marriages and deaths",
            "Obituary of Bram Quillfeather, The Sallow Mirror": "Newspapers",
            "Early Records of the Town of Nether Sallow, vol. 1": "Town, court and government records",
            "Sallow State Papers vol. 12, Town Papers": "Town, court and government records",
            "The Genealogy of the Marrowby Family, 1903": "Later books and websites",
            "The Quillfeather Family in America, 1903, p. 93": "Later books and websites",
            "History of the Town of Nether Sallow, 1861": "Later books and websites",
            "Wikipedia, Odile Marrowby": "Later books and websites",
            "Sallow State Papers vol. 33, p. 501, estate of Tobias Quillfeather": "Wills and probate",
        }
        self.assertEqual({citation: site._kind(citation) for citation in kinds}, kinds)

    def test_the_sources_page_can_filter_by_every_kind_the_program_gives(self):
        script = (ASSETS / "app.js").read_text(encoding="utf-8")
        listed = script[script.index("const RECORDS = [") : script.index("const SIDES")]
        kinds = [name for name, _ in site.KINDS] + [site.OTHER, site.PLACES]
        self.assertEqual(sorted(re.findall(r"'([^']+)'", listed)), sorted(kinds))

    def test_a_question_about_both_parents_says_which_places_it_covers(self):
        case = self.case_with(tree())
        board = Board(case)
        board.join("C2", "P1-father")
        asked = {q["id"]: q for q in self.build(case, board)["questions"] if q["status"] != "stale"}
        self.assertNotIn("P1-mother", asked)
        self.assertEqual(asked["P1-father"]["covers"], ["P1-father", "P1-mother"])
        self.assertEqual(asked["P1-father"]["title"], "Who were the parents of Ada Quillfeather?")

    def test_dates_are_carried(self):
        value = tree()
        value["people"][1].update(born="1862", died="about 1930")
        person = self.build(self.case_with(value))["people"][1]
        self.assertEqual((person["born"], person["died"]), ("1862", "about 1930"))

    def test_an_entry_number_is_not_repeated(self):
        value = tree()
        value["sources"][0]["citation"] = "Baptisms 1889, p. 4"
        data = self.build(self.case_with(value))
        self.assertEqual(data["claims"][0]["evidence"][0]["where"], "")
        self.assertEqual(data["claims"][2]["evidence"][0]["where"], "clause 2")

    def test_a_rejected_candidate_stays_visible_but_is_not_a_parent(self):
        value = tree()
        value["claims"][3].update(rating="rejected", reason="He died first")
        case = self.case_with(value)
        board = Board(case)
        with board.tx() as db:
            db.execute("INSERT INTO decision VALUES ('C4', 'P2-father', ?)", (digest(value["claims"][3]),))
        data = self.build(case, board)
        self.assertEqual(data["claims"][3]["reason"], "He died first")
        self.assertEqual([p["id"] for p in data["people"][1]["parents"]], ["P4"])

    def test_family_around_a_person_and_their_place_in_the_tree(self):
        value = tree()
        value["people"].append({"id": "P6", "name": "Cosima Quillfeather", "aliases": [], "life": "deceased"})
        value["claims"].append(dict(value["claims"][0], id="C5", person="P6"))
        people = {p["id"]: p for p in self.build(self.case_with(value))["people"]}
        self.assertEqual([c["id"] for c in people["P2"]["children"]], ["P1", "P6"])
        self.assertEqual([s["id"] for s in people["P6"]["siblings"]], ["P1"])
        self.assertEqual(people["P4"]["generation"], 2)
        self.assertEqual([people[k]["branch"] for k in ("P1", "P2", "P4", "P5", "P6")], [0, 0, 1, 1, 0])

    def test_a_line_shows_its_own_rating_and_the_weakest_below_it(self):
        value = tree()
        value["claims"][0].update(rating="family")
        lines = {x["person"]: x for x in self.build(self.case_with(value))["lines"]}
        self.assertEqual((lines["P4"]["rating"], lines["P4"]["weakest"]), ("uncertain", "uncertain"))
        self.assertEqual((lines["P2"]["rating"], lines["P2"]["weakest"]), ("family", "family"))
        self.assertEqual(lines["P1"]["claim"], None)

    def test_copies_count_as_one_record(self):
        data = self.build(self.case_with(tree()))
        self.assertEqual((data["counts"]["sources"], data["counts"]["records"]), (3, 2))
        self.assertEqual(data["sources"][1]["record"], "S1")
        self.assertEqual(data["sources"][1]["claims"], ["C2", "C4"])

    def test_living_people_are_counted(self):
        value = tree()
        value["people"][0]["life"] = "living"
        value["people"][1]["life"] = "unknown"
        counts = self.build(self.case_with(value))["counts"]
        self.assertEqual((counts["living"], counts["unsure"]), (1, 1))

    def test_only_web_links_and_files_inside_the_case_are_offered(self):
        value = tree()
        value["sources"][0].update(url="javascript:alert(1)", file="../outside.txt")
        value["sources"][1].update(url="https://records.example.org/1", file="documents/index.txt")
        case = self.case_with(value)
        (case.folder / "documents" / "index.txt").write_text("line 9\n", encoding="utf-8")
        (self.temp / "outside.txt").write_text("secret\n", encoding="utf-8")
        first, second = site.data(case, Board(case))["sources"][:2]
        self.assertEqual((first["url"], first["file"]), ("", ""))
        self.assertEqual((second["url"], second["file"]), ("https://records.example.org/1", "documents/index.txt"))

    def test_data_cannot_end_the_script_or_break_a_line(self):
        case, board = site_data.hostile(self.temp / "hostile")
        text = (site.build(case, board).parent / "data.js").read_text(encoding="utf-8")
        for needle in ("<", ">", "\u2028", "\u2029"):
            self.assertNotIn(needle, text)
        self.assertEqual(json.loads(text[len("window.KIN = ") : -2])["people"][0]["name"], site_data.HOSTILE[0])

    def test_text_cannot_turn_the_words_around_it_backwards(self):
        value = tree()
        value["people"][1]["name"] = "Bram \u202egnp.exe\u2069"
        value["sources"][0]["citation"] = "Line\u2028break\u2029here"
        shown = site.data(self.case_with(value), Board(Case(self.temp / "mine")))
        self.assertEqual(shown["people"][1]["name"], "Bram gnp.exe")
        self.assertEqual(shown["sources"][0]["citation"], "Line\nbreak\nhere")

    def test_the_page_never_reads_text_as_markup(self):
        for needle in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function"):
            self.assertNotIn(needle, written())

    def test_the_page_loads_nothing_from_the_internet_and_stores_nothing(self):
        for name in site.PAGES:
            text = written(name)
            for needle in ("@import", "url(http", 'src="http', 'href="http', "fetch(", "XMLHttpRequest"):
                self.assertNotIn(needle, text, name)
            for needle in ("localStorage", "sessionStorage", "indexedDB", "document.cookie", "sendBeacon"):
                self.assertNotIn(needle, text, name)
        self.assertIn("default-src 'none'", (ASSETS / "index.html").read_text(encoding="utf-8"))

    def test_the_tab_icon_is_carried_inside_the_page(self):
        page = (ASSETS / "index.html").read_text(encoding="utf-8")
        icons = re.findall(r'<link rel="icon"[^>]*href="([^"]*)"', page)
        self.assertEqual([icon.split(",")[0] for icon in icons], ["data:image/svg+xml"])
        # Everything the page names is beside it on disk or written into it.
        for address in re.findall(r'(?:href|src)="([^"]*)"', page):
            self.assertTrue(address in FILES or address.startswith(("#", "data:")), address)

    def test_the_page_loads_each_of_its_scripts_and_the_one_that_draws_comes_last(self):
        loaded = re.findall(r'<script src="([^"]*)"></script>', written("index.html"))
        self.assertEqual(sorted(loaded), sorted([*SCRIPTS, "data.js"]))
        self.assertEqual(loaded[-1], "app.js")

    def test_the_lines_of_the_tree_stand_out_from_the_paper(self):
        for scheme, named in colours().items():
            for line in ("--ink", "--band", "--said", "--soft"):  # the bars, the band, the family's word, an open link
                self.assertIn(line, named, f"{scheme}: the lines have no colour of their own")
                for ground in ("--wash", "--card", "--paper"):  # the tree is drawn on the first
                    self.assertGreaterEqual(contrast(named[line], named[ground]), 3, f"{scheme} {line} on {ground}")

    def test_the_band_beside_checked_by_stands_out_from_its_ground(self):
        script = (ASSETS / "app.js").read_text(encoding="utf-8")
        self.assertRegex(script, r"'Checked by', banded\(claim\) \?", "no sign stands beside the words")
        css = (ASSETS / "app.css").read_text(encoding="utf-8")
        band = re.search(r"\.mark \.band \{ fill: var\((--[\w-]+)\)", css)
        self.assertTrue(band, "the band in a sign has no colour")
        for scheme, named in colours().items():
            for ground in ("--paper", "--card", "--wash"):
                self.assertGreaterEqual(contrast(named[band[1]], named[ground]), 3, f"{scheme} on {ground}")

    def test_no_site_is_built_from_a_case_that_fails_its_checks(self):
        value = tree()
        value["claims"][0].update(rating="confirmed", reason="Obvious")
        case = self.case_with(value)
        with self.assertRaisesRegex(Refused, "without a signed review"):
            site.build(case, Board(case))

    def test_refresh_rewrites_only_a_site_that_exists(self):
        case = self.case_with(tree())
        site.refresh(case, Board(case))
        self.assertFalse((case.folder / "site").exists())
        path = site.build(case, Board(case)).parent / "data.js"
        first = read(path)["revision"]
        site.refresh(case, Board(case))
        self.assertEqual(read(path)["revision"], first)
        value = tree()
        value["people"][1]["born"] = "1862"
        case.write_tree(value)
        site.refresh(case, Board(case))
        self.assertNotEqual(read(path)["revision"], first)

    def test_a_real_board_gives_every_question_its_records_to_try(self):
        value = tree()
        value["people"][1]["born"] = "1862, England"
        data = self.build(self.case_with(value))
        self.assertEqual(data["needs"], [])
        asked = [q for q in data["questions"] if q["role"]]
        self.assertTrue(asked and all(q["checklist"] for q in asked))
        self.assertTrue(all(row["name"] and row["status"] == "untried" for q in asked for row in q["checklist"]))

    def test_a_search_is_named_after_the_question_it_was_for(self):
        data = self.build(*site_data.big(self.temp / "big", size=60))
        titles = {q["id"]: q["title"] for q in data["questions"]}
        named = [(s["title"], titles[s["question"]]) for s in data["searches"] if s["question"] in titles]
        self.assertTrue(named)
        self.assertEqual([a for a, _ in named], [b for _, b in named])

    def test_checklists_and_needs_are_shown_when_the_board_has_them(self):
        case, board = site_data.big(self.temp / "big", size=60)
        data = self.build(case, board)
        asked = [q for q in data["questions"] if q["role"]]
        self.assertTrue(all(q["checklist"] for q in asked))
        self.assertEqual([n["kind"] for n in data["needs"]], ["open", "order", "ask", "decide"])
        self.assertEqual(
            {s["result"] for s in data["searches"]} - {"found", "absent"}, {"partial", "unreadable", "blocked"}
        )
        self.assertIn("release", [a["action"] for a in data["activity"]])


class Look(unittest.TestCase):
    """The page is drawn from one short list of values, which stands at the top of its stylesheet."""

    def setUp(self):
        self.css = (ASSETS / "app.css").read_text(encoding="utf-8")
        plain = re.sub(r"/\*.*?\*/|@font-face \{[^}]*\}", "", self.css, flags=re.S)
        at = plain.index("\n* {")  # the first rule after the list
        self.list, self.rules = plain[:at], plain[at:]

    def given(self, *properties):
        """What the rules give these properties, with the longer names that begin with them."""
        found = re.findall(rf"(?<![\w-])((?:{'|'.join(properties)})[\w-]*):\s*([^;}}]+)", self.rules)
        self.assertTrue(found, properties)
        return [(name, value.strip()) for name, value in found]

    def test_the_list_is_short(self):
        for kind, most in (("text", 8), ("space", 9), ("corner", 3), ("weight", 3)):
            names = set(re.findall(rf"(--{kind}[\w-]*):", self.list))
            self.assertTrue(0 < len(names) <= most, f"{kind}: {sorted(names)}")

    def test_every_colour_comes_from_the_list(self):
        written = r"#[0-9a-fA-F]{3,8}\b|\b(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch|color)\("
        named = r"(?<![\w-])(?:white|black|gr[ae]y|red)(?![\w-])"
        self.assertEqual(sorted(set(re.findall(f"{written}|{named}", self.rules))), [])

    def test_sizes_spaces_corners_and_weights_come_from_the_list(self):
        for name, value in self.given("font-size", "font-weight", "margin", "padding", "gap", "row-gap", "column-gap"):
            self.assertNotRegex(value, r"\d(px|r?em|ch|pt|v\w+)\b|^[1-9]\d\d$|bold", f"{name}: {value}")
        for name, value in self.given("border-radius", "border-top-", "border-bottom-"):
            if "radius" in name:
                self.assertNotRegex(value, r"\d(px|r?em)\b", f"{name}: {value}")
        self.assertEqual({value for name, value in self.given("font") if name == "font"}, {"inherit"})

    def test_every_name_that_is_used_exists_and_every_name_in_the_list_is_used(self):
        listed, used = set(re.findall(r"(--[\w-]+):", self.list)), set(re.findall(r"var\((--[\w-]+)", self.rules))
        local = set(re.findall(r"(--[\w-]+):", self.rules)) | set(re.findall(r"'(--[\w-]+)'", written()))
        self.assertEqual(sorted(used - listed - local), [])
        self.assertEqual(sorted(listed - used), [])

    def test_the_letters_are_carried_in_the_page_with_their_licence(self):
        fonts = re.findall(r"@font-face \{[^}]*url\(data:font/woff2;base64,([\w+/=]+)\)", self.css)
        self.assertEqual(len(fonts), 1)
        self.assertLessEqual(len(fonts[0]), 60 * 1024)
        self.assertTrue(base64.b64decode(fonts[0]).startswith(b"wOF2"))
        licence = (ASSETS.parents[1] / "LICENSE-Commissioner.txt").read_text(encoding="utf-8")
        self.assertIn("SIL OPEN FONT LICENSE Version 1.1", licence)
        self.assertIn(licence.strip(), self.css)
        policy = re.search(r'Content-Security-Policy" content="([^"]*)"', (ASSETS / "index.html").read_text("utf-8"))[1]
        self.assertEqual(re.findall(r"font-src ([^;]*)", policy), ["data:"])


LIVING = ("Xanthe", "Vellacott", "Moonbury", "Xan Thistle", "1990-05-03", "Uniqueville", "xanthe")


class History(Setup):
    """What anyone did, with the agent kept apart from what was said."""

    def steps(self):
        data = read(site.build(self.case, self.board).parent / "data.js")
        return [(a["action"], a["by"], a["note"]) for a in data["activity"]]

    def test_an_accepted_answer_is_credited_to_the_agent_that_checked_it(self):
        self.reviewed()
        self.board.accept("P1-father")
        self.assertEqual(self.steps()[0], ("accept", "lou", "Names and roles agree"))

    def test_a_question_put_down_or_sent_back_says_why_without_a_name_in_front(self):
        self.board.take("kit", "P1-mother")
        self.board.release("P1-mother", "kit", "Away today: back later")
        card = self.submitted()
        self.board.review(card["id"], "lou", "return", card["signature"], "p. 4", "Read the next page")
        steps = self.steps()
        self.assertIn(("release", "kit", "Away today: back later"), steps)
        self.assertEqual(steps[0], ("return", "lou", "Read the next page"))

    def test_a_question_carries_what_a_reviewer_sent_it_back_with_until_an_answer_is_accepted(self):
        def carried():
            questions = site.data(self.case, self.board)["questions"]
            return next(q for q in questions if q["id"] == "P1-father")["sent_back"]

        card = self.submitted()
        self.assertIsNone(carried())
        self.board.review(card["id"], "lou", "return", card["signature"], "p. 4", "Cite the page: it is missing")
        self.assertEqual(carried(), {"by": "lou", "note": "Cite the page: it is missing"})
        self.assertNotIn("Cite the page", site.script(site.share_data(self.case, self.board)))
        self.fill(self.board.take("ann", "P1-father"), {"C1": "confirmed"})
        card = self.board.submit("P1-father", "ann")
        self.board.review("P1-father", "max", "pass", card["signature"], "S1", "Cited now")
        self.board.accept("P1-father")
        self.assertIsNone(carried())


class Shared(Folder):
    def family(self):
        """Ada's child Xanthe is living, and everything that can quote a person quotes Xanthe."""
        value = tree()
        value["title"] = "The family of Xanthe Vellacott"
        value["root"] = "P6"
        value["people"].append(
            {
                "id": "P6",
                "name": "Xanthe Vellacott-Moonbury",
                "aliases": ["Xan Thistle"],
                "life": "living",
                "born": "1990-05-03, Uniqueville",
            }
        )
        mention = "Xanthe was brought by Bram"
        value["sources"].append(
            {
                "id": "S4",
                "citation": "Letter from Xanthe Vellacott-Moonbury",
                "url": "https://records.example.org/xanthe-vellacott",
                "file": "documents/xanthe.txt",
            }
        )
        reading = {"source": "S4", "where": "Xan Thistle, page 1", "says": mention, "stance": "supports"}
        reading["access"] = "testimony"
        value["claims"][0].update(summary=mention, reason="Xan Thistle remembers it")
        value["claims"][0]["evidence"].append(reading)
        value["claims"].append(
            {
                "id": "C5",
                "kind": "parent",
                "person": "P6",
                "other": "P1",
                "role": "mother",
                "rating": "family",
                "review": None,
                "summary": "Ada is the mother of Xanthe Vellacott-Moonbury",
                "reason": "",
                "evidence": [reading],
            }
        )
        value["claims"].append(
            dict(
                value["claims"][4],
                id="C6",
                kind="fact",
                other=None,
                event="birth",
                date="1990-05-03",
                place="Uniqueville",
                summary="Born at Uniqueville",
                evidence=[],
            )
        )
        value["places"] = [{"id": "L1", "name": "Uniqueville", "at": [0, 0]}]
        value["people"].insert(0, {"id": "P7", "name": "Grandmother of Xanthe", "aliases": [], "life": "deceased"})
        odd = {"id": "C7", "kind": "fact", "person": "P2", "other": "Xanthe", "role": "Xanthe's", "event": "other"}
        value["claims"].append(dict(value["claims"][0], **odd, summary="Bram kept a mill", reason="", evidence=[]))
        case = self.case_with(value)
        (case.folder / "documents" / "xanthe.txt").write_text(mention + "\n", encoding="utf-8")
        return case

    def share(self, case, board=None):
        folder = self.temp / "for-relatives"
        site.share(case, board or Board(case), folder)
        self.assertEqual(sorted(p.name for p in folder.rglob("*")), FILES)
        return folder

    def test_a_living_person_appears_nowhere(self):
        folder = self.share(self.family())
        for path in folder.iterdir():
            text = path.read_text(encoding="utf-8")
            for needle in LIVING:
                self.assertNotIn(needle, text, f"{needle} in {path.name}")
        data = read(folder / "data.js")
        person = data["people"][-1]
        self.assertEqual(
            (person["name"], person["aliases"], person["born"], person["facts"]), ("Living person", [], "", [])
        )
        self.assertEqual([p["id"] for p in person["parents"]], ["P1"])
        self.assertEqual(data["root"], "P6")

    def test_what_mentions_a_living_person_is_replaced_whole(self):
        data = read(self.share(self.family()) / "data.js")
        claim = next(c for c in data["claims"] if c["id"] == "C1")
        self.assertEqual((claim["summary"], claim["reason"], claim["less"]), ("", "", True))
        self.assertEqual(claim["evidence"][1]["says"], "")
        # Ada had a child in 1990, so what a record says about her is held until the owner has read it.
        self.assertEqual(claim["evidence"][0]["says"], "")
        self.assertEqual(claim["other"], "P2")

    def test_research_needs_agents_and_documents_are_left_out(self):
        case, board = site_data.big(self.temp / "big", size=60)
        folder = self.share(case, board)
        data = read(folder / "data.js")
        for key in ("questions", "needs", "searches", "activity"):
            self.assertEqual(data[key], [], key)
        self.assertEqual({s["file"] for s in data["sources"]}, {""})
        text = (folder / "data.js").read_text(encoding="utf-8")
        for needle in ("researcher-", "reviewer-"):
            self.assertNotIn(needle, text)
        self.assertTrue(data["share"])

    def test_an_agent_named_long_ago_is_still_left_out(self):
        value = tree()
        value["claims"][0]["summary"] = "night-owl-7 read this entry"
        rows = [
            dict(at=n, action="take", question="P1-father", title="", agent=f"helper-{n}", note="") for n in range(99)
        ]
        rows[0]["agent"] = "night-owl-7"

        class Busy(Board):
            def activity(self):
                return rows

        case = self.case_with(value)
        text = (self.share(case, Busy(case)) / "data.js").read_text(encoding="utf-8")
        self.assertNotIn("night-owl-7", text)

    def test_nobody_in_a_large_shared_family_is_named_while_living(self):
        case, board = site_data.big(self.temp / "big", size=150)
        text = (self.share(case, board) / "data.js").read_text(encoding="utf-8")
        living = [p for p in case.tree()["people"] if p["life"] == "living"]
        self.assertTrue(living)
        for person in living:
            self.assertNotIn(person["name"], text)

    def test_forebears_of_someone_long_dead_are_named_though_nobody_said_they_died(self):
        value = tree()
        value["people"][0]["born"] = "1889, Nether Sallow"
        for person in value["people"][1:]:
            person["life"] = "unknown"
        case = self.case_with(value)
        text = (self.share(case, Board(case)) / "data.js").read_text(encoding="utf-8")
        self.assertIn("Bram Quillfeather", text)
        self.assertNotIn("Living person", text)

    def test_a_name_is_found_however_it_is_written(self):
        hidden = privacy.Hidden([{"name": "Zoë Quillfeather", "aliases": ["Z. Q. Ferrier"]}], [])
        for text in (
            "ZOE was there",
            "Quillfeather, Zoë",
            "zoequillfeather.jpg",
            "https://example.org/Zo%C3%AB-Quillfeather",
            "Zoë's mother",
            "Z Quillfeather",
        ):
            self.assertEqual(hidden.text(text), privacy.WITHHELD, text)
        self.assertEqual(hidden.text("Bram the miller"), "Bram the miller")

    def test_a_name_is_found_through_characters_that_cannot_be_seen(self):
        hidden = privacy.Hidden([{"name": "Xanthe Moonbury", "aliases": []}], [])
        for mark in ("\u00ad", "\u200b", "\u200d", "\u2060", "\u202e", "%C2%AD"):
            self.assertEqual(hidden.text(f"Xan{mark}the called"), privacy.WITHHELD, ascii(mark))

    def test_a_surname_that_the_dead_share_stays(self):
        hidden = privacy.Hidden([{"name": "Zoë Quillfeather", "aliases": []}], ["Bram Quillfeather"])
        self.assertEqual(hidden.text("Bram Quillfeather, miller"), "Bram Quillfeather, miller")
        alone = privacy.Hidden([{"name": "Zoë Moonbury", "aliases": []}], ["Bram Quillfeather"])
        self.assertEqual(alone.text("Mrs Moonbury called"), privacy.WITHHELD)

    def test_a_folder_with_other_files_is_not_shared_into(self):
        case = self.case_with(tree())
        folder = self.temp / "busy"
        folder.mkdir()
        (folder / "notes.txt").write_text("keep me\n", encoding="utf-8")
        with self.assertRaisesRegex(Refused, "is not empty"):
            site.share(case, Board(case), folder)
        with self.assertRaisesRegex(Refused, "outside your family's folder"):
            site.share(case, Board(case), case.folder / "site")

    def test_a_page_of_somebody_elses_is_not_written_over(self):
        """The names of our files are common ones, so an earlier copy is known by what is in its data."""
        case = self.case_with(tree())
        folder = self.temp / "own"
        folder.mkdir()
        theirs = ("window.DATA = [1, 2]", "window.KIN = my own words", 'window.KIN = {"share":false};\n', "")
        for name, words in (*((name, "my own page") for name in site.FILES), *(("data.js", text) for text in theirs)):
            with self.subTest(name, words=words):
                (folder / name).write_text(words, encoding="utf-8")
                with self.assertRaisesRegex(Refused, "is not empty. Choose a new folder"):
                    site.share(case, Board(case), folder)
                self.assertEqual([(p.name, p.read_text(encoding="utf-8")) for p in folder.iterdir()], [(name, words)])
                (folder / name).unlink()
        (folder / "data.js").write_bytes(b"\xff\xfe\x00")
        with self.assertRaisesRegex(Refused, "is not empty"):
            site.share(case, Board(case), folder)
        copy = self.share(case)
        (copy / "notes.txt").write_text("somebody_elses", encoding="utf-8")  # beside a copy of ours
        with self.assertRaisesRegex(Refused, "is not empty"):
            site.share(case, Board(case), copy)

    def test_sharing_twice_into_the_same_folder_works(self):
        case = self.case_with(tree())
        self.share(case)
        self.share(case)
        (self.temp / "new").mkdir()
        for name in ("for-relatives", "new"):  # the Finder leaves such a file in each folder that it has shown
            (self.temp / name / ".DS_Store").write_bytes(b"")
            site.share(case, Board(case), self.temp / name)


class FollowsAlong(Folder):
    """A page that exists keeps up with the commands. Only accepting used to redraw it."""

    def setUp(self):
        super().setUp()
        self.case = self.case_with(tree())
        site.build(self.case, Board(self.case))

    def kp(self, *args):
        code, out, err = run("--case", str(self.case.folder), *args)
        self.assertEqual(code, 0, err)
        return out, err

    def page(self):
        return read(self.case.folder / "site" / "data.js")

    def status(self, key):
        return next(q["status"] for q in self.page()["questions"] if q["id"] == key)

    def test_an_answer_shows_on_the_page(self):
        self.kp("answer", "P1", "--born", "1889")
        self.assertEqual(self.page()["people"][0]["born"], "1889")

    def test_a_finished_need_stops_waiting_for_the_owner(self):
        need = ["--kind", "order", "--what", "A birth certificate", "--why", "It names both parents"]
        self.kp("need", "add", "--question", "P1-father", *need)
        self.assertEqual([n["status"] for n in self.page()["needs"]], ["open"])
        self.kp("need", "done", "1")
        self.assertEqual([n["status"] for n in self.page()["needs"]], ["done"])

    def test_handing_in_reviewing_and_accepting_show_on_the_page(self):
        out, _ = self.kp("take", "P1-father", "--agent", "kit")
        self.assertEqual(self.status("P1-father"), "active")
        site_data.fill(self.case, json.loads(out), {"C1": "uncertain"})
        self.kp("submit", "P1-father", "--agent", "kit")
        self.assertEqual(self.status("P1-father"), "submitted")
        seen = Board(self.case).card("P1-father")["signature"]
        review = ["--pass", "--fingerprint", seen, "--opened", "S1 p. 4", "--note", "It reads as quoted"]
        self.kp("review", "P1-father", "--agent", "robin", *review)
        self.assertEqual(self.status("P1-father"), "passed")

    def test_reading_a_case_does_not_touch_the_page(self):
        before = (self.case.folder / "site" / "data.js").stat().st_mtime_ns
        for command in (["questions"], ["check"], ["needs"], ["lines"]):
            self.kp(*command)
        self.assertEqual((self.case.folder / "site" / "data.js").stat().st_mtime_ns, before)

    def by_hand(self):
        value = self.case.tree()
        value["claims"][0]["summary"] = "Bram the king"
        self.case.write_tree(value)

    def accepted(self, task, ratings):
        board = Board(self.case)
        card = board.take("kit", task)
        site_data.fill(self.case, card, dict(dict.fromkeys(card["claims"], "uncertain"), **ratings))
        signature = board.submit(task, "kit")["signature"]
        board.review(task, "lou", "pass", signature, "S1", "It fits")
        board.accept(task)

    def every_command(self):
        """Each command that works on a case, in an order in which each of them succeeds."""
        need = ("--question", "P4-father", "--kind", "ask", "--what", "Ask them", "--why", "They knew")
        reading = ("--where", "p. 4", "--says", "Ada", "--access", "original")
        yield from (
            ("set", "P1", "--born", "1889, Leeds, England"),
            ("answer", "P1", "--died", "1951"),
            ("add", "source", "Another register"),
            ("add", "person", "Wenna Quillfeather"),
            ("add", "claim", "fact", "P2", "--summary", "He was a miller"),
            ("add", "reading", "C2", "S4", *reading),
            ("correct", "S4", "--citation", "The other register"),
            ("correct", "C2", "--reading", "2", "--says", "and Odile"),
            ("withdraw", "C2", "--reading", "2", "--note", "Misread"),
            ("withdraw", "S4", "--note", "Not needed"),
            ("save", "https://example.org/", "--citation", "A saved page"),
            ("import", self.gedcom, "--add"),
            ("need", "add", *need),
            ("need", "done", "1"),
            ("need", "add", *need),
            ("need", "skip", "2"),
            ("survey", "--agent", "ann"),
            ("add", "parent", "P1", "Tobias Quill", "--role", "father", "--source", "S1", *reading),
            ("survey", "--agent", "ann", "--done", "One printed history"),
            ("take", "P1-father", "--agent", "kit"),
            ("join", "C2", "P1-father"),
        )
        card = Board(self.case).card("P1-father")
        votes = dict.fromkeys(card["claims"], "uncertain")
        site_data.fill(self.case, card, dict(votes, C1="confirmed"))
        yield ("submit", "P1-father", "--agent", "kit")
        yield ("packet", "P1-father")
        said = ("--fingerprint", Board(self.case).card("P1-father")["signature"], "--opened", "S1", "--note", "It fits")
        yield from (
            ("review", "P1-father", "--agent", "lou", "--pass", *said),
            ("accept", "P1-father"),
            ("correct", "S1", "--citation", "A third register"),
            ("take", "P1-father", "--agent", "kit"),
            ("release", "P1-father", "--agent", "kit", "--note", "Later"),
            ("only", "The box"),
            ("only", "--clear"),
            ("allow", "familysearch.org", "--yes"),
            ("story", "skip", "P1", "--note", "Not her"),
        )
        self.accepted("P1-father", {"C1": "confirmed"})
        self.by_hand()
        yield ("restore",)
        yield ("reopen", "P1-father", "--note", "Look again")
        yield from (
            ("export", str(self.temp / "out.ged")),
            ("brief", "P1"),
            ("search", "Ada"),
            ("plan", "P4-father"),
            ("history", "P1-father"),
            *((name,) for name in ("check", "questions", "lines", "next", "needs", "page")),
        )

    def test_it_is_right_after_every_command_there_is(self):
        self.gedcom = str(self.temp / "family.ged")
        Path(self.gedcom).write_text(
            "0 HEAD\n1 CHAR UTF-8\n0 @I1@ INDI\n1 NAME Ada /Quillfeather/\n1 OCCU Miller\n0 TRLR\n"
        )
        # These start, describe or look things up. None of them opens a case's tree to change it.
        elsewhere = {
            "new",
            "demo",
            "report",
            "update",
            "archives",
            "lookup",
            "archive-search",
            "spellings",
            "look",
            "sheet",
        }
        names, wrote = set(), set()

        def saved(case, board, url, citation, copy_of=None):
            return board.add("sources", dict(citation=citation, url=url))

        with mock.patch.object(fetch, "save", saved):
            for args in self.every_command():
                before = self.case.read("tree.json")
                with self.subTest(args=args):
                    self.kp(*args)
                    shown = self.page()["revision"]
                    self.assertEqual(shown, site.data(self.case, Board(self.case))["revision"])
                names.add(args[0])
                wrote |= {args[0]} if self.case.read("tree.json") != before else set()
        self.assertLessEqual({"correct", "withdraw", "restore", "import", "accept", "reopen", "only", "allow"}, wrote)
        commands = next(a for a in cli.parser()._actions if hasattr(a, "choices") and a.choices).choices
        self.assertEqual(set(commands) - names, elsewhere, "Add a new command to one list or the other")

    def test_a_page_that_cannot_be_built_never_fails_the_command(self):
        value = self.case.tree()
        value["sources"][0]["file"] = "documents/gone.jpg"
        self.case.write_tree(value)
        out, err = self.kp("answer", "P1", "--born", "1889")
        self.assertIn("P1", out)
        self.assertEqual(len(err.strip().splitlines()), 1, err)
        self.assertIn("page was not brought up to date", err)
        self.assertIn("gone.jpg", err)


class FromTheFamily(Folder):
    """Nobody searches records about a living child, so the family's word there does not weaken the line."""

    def built(self, owner="living", father="family", grandfather="confirmed"):
        value = tree()
        value["people"][0]["life"] = owner
        value["claims"] = [value["claims"][0], value["claims"][2]]
        for claim, rating in zip(value["claims"], (father, grandfather)):
            claim["rating"] = rating
            if rating in ("confirmed", "probable"):
                claim["reason"] = "The entry names both of them"
                claim["review"] = {"reviewer": "robin", "date": "2026-03-01"}
        case = self.case_with(value)
        board = Board(case)
        with board.tx() as db:
            for claim in value["claims"]:
                if claim["review"]:
                    place = f"{claim['person']}-{claim['role']}"
                    db.execute("INSERT INTO decision VALUES (?, ?, ?)", (claim["id"], place, digest(claim)))
        data = read(site.build(case, board).parent / "data.js")
        lines = {x["number"]: (x["rating"], x["weakest"]) for x in data["lines"]}
        return data, lines

    def test_a_confirmed_ancestor_of_a_living_owner_shows_as_confirmed(self):
        data, lines = self.built()
        self.assertEqual(lines[4], ("confirmed", "confirmed"))
        self.assertEqual(lines[2], ("vouched", "vouched"))
        self.assertEqual(data["claims"][0]["rating"], "vouched")
        self.assertEqual(data["people"][0]["parents"][0]["rating"], "vouched")

    def test_the_family_account_of_a_dead_child_still_weakens_the_line(self):
        _, lines = self.built(owner="deceased")
        self.assertEqual((lines[2], lines[4]), (("family", "family"), ("confirmed", "family")))

    def test_a_line_is_no_better_than_the_weakest_link_a_record_could_prove(self):
        for rating in ("probable", "uncertain"):
            with self.subTest(rating):
                self.setUp()
                _, lines = self.built(grandfather=rating)
                self.assertEqual(lines[4], (rating, rating))


# What somebody wrote about a year, and the few words the tree, the list and the profile may cut it down to.
CUT_DOWN = {
    "1830": "1830",
    "12 May 1830": "1830",
    "1830-05-12": "1830",
    "about 1830": "about 1830",
    "abt. 1830": "about 1830",
    "c1830": "about 1830",
    "circa 1830": "about 1830",
    "~1830": "about 1830",
    "roughly 1830": "about 1830",
    "around 1830": "about 1830",
    "probably 1832": "about 1832",
    "perhaps 1832": "about 1832",
    "1833?": "about 1833",
    "1833 or thereabouts": "about 1833",
    "estimated 1926": "about 1926",
    "EST 1926": "about 1926",
    "calculated 1926": "about 1926",
    "the 1840s": "1840s",
    "probably the 1840s": "about 1840s",
    "early 1840s": "early 1840s",
    "spring 1850": "1850",
    "1845 or 1849": "1845 or 1849",
    "1845-1849": "1845 to 1849",
    "1861/71": "1861 to 1871",
    "1731/2": "1731/2",
    "3 Feb 1701/2": "1701/2",
    "3 Feb 1701/02": "1701/2",
    "11 Feb 1731/32": "1731/2",
    "1709/10": "1709/10",
    "about 1701/2": "about 1701/2",
    "1861-62": "1861 to 1862",
    "3/15 March 1897": "1897",
    "between 1860 and 1865": "between 1860 and 1865",
    "from 1860 to 1865": "1860 to 1865",
    "by 1838": "by 1838",
    "bef. 3 May 1838": "before 1838",
    "after 1891": "after 1891",
    "since 1891": "since 1891",
    "until 1838": "until 1838",
    "before about 1850": "before about 1850",
    "about 1850 or 1860": "about 1850 or 1860",
    "born about 1830": "about 1830",
    "about 1830, Leeds": "about 1830",
    "1830 (aged 39)": "1830",
    "12 mai 1850": "1850",
    "vers 1850": "about 1850",
    "an VII": "1798 or 1799",
    "1830 or so": "1830 or so",
    "1850 census": "1850 census",
    "before the war": "",
    "living": "",
}


class RoughYears(Folder):
    def test_a_rough_year_looks_rough_wherever_the_page_cuts_a_date_short(self):
        value = tree()
        value["people"] += [
            {"id": f"P{n}", "name": "Cosima Quillfeather", "aliases": [], "life": "deceased", "born": words}
            for n, words in enumerate(CUT_DOWN, 100)
        ]
        people = site.data(self.case_with(value), Board(Case(self.temp / "mine")))["people"]
        shown = {p["born"]: p.get("born_short") for p in people if p["id"][1:] >= "100" and len(p["id"]) == 4}
        self.assertEqual(shown, CUT_DOWN)

    def test_a_death_and_a_claim_are_cut_short_the_same_way_in_both_copies(self):
        value = tree()
        value["people"][1].update(born="roughly 1830", died="the 1890s")
        value["claims"][3]["date"] = "probably 1832"
        case = self.case_with(value)
        for data in (site.data(case, Board(case)), site.share_data(case, Board(case))):
            person = data["people"][1]
            self.assertEqual((person.get("born_short"), person.get("died_short")), ("about 1830", "1890s"))
            self.assertEqual(data["claims"][3].get("date_short"), "about 1832")

    def test_the_script_reads_no_date_of_its_own(self):
        self.assertNotRegex(written(), r"inShort|yearOf\((p|c)\.(born|died|date)\)")


class SaidOnThePage(Folder):
    """What the page may not claim."""

    def test_the_page_is_given_no_chance(self):
        case = self.case_with(tree())
        self.assertEqual([q for q in site.data(case, Board(case))["questions"] if "chance" in q], [])
        self.assertNotIn("Chance", written())

    def test_what_to_look_for_is_said_once(self):
        case = self.case_with(tree())
        board = Board(case)
        for kind, what in (("open", "Look for the baptism"), ("order", "look for: a will"), ("ask", "Who was Bram?")):
            board.add_need(kind, "P1-father", what, "It names both parents")
        self.assertEqual(
            [n["what"] for n in site.data(case, board)["needs"]], ["the baptism", "a will", "Who was Bram?"]
        )

    def test_a_reviewed_search_that_found_nothing_counts_as_checked(self):
        case, board = site_data.ended(self.temp / "ended")
        self.assertTrue(site.data(case, board).get("checked"))
        fresh = self.case_with(tree())
        self.assertFalse(site.data(fresh, Board(fresh)).get("checked", True))

    def earliest(self, value):
        """What the page says, and what the copy for relatives says."""
        case = Case.create(self.temp / f"e{len(list(self.temp.iterdir()))}", "Mine", "Ada Quillfeather")
        case.write_tree(value)
        return [make(case, Board(case)).get("earliest") for make in (site.data, site.share_data)]

    def test_the_earliest_year_says_when_nothing_proves_it(self):
        value = tree()
        value["people"][1]["born"] = "about 1830"
        value["claims"] = value["claims"][:1]
        value["sources"] = [dict(value["sources"][0], citation="Register of Nether Sallow, page 1850")]
        self.assertEqual(self.earliest(value), [{"year": "about 1830", "proved": False}] * 2)

    def test_a_year_in_the_name_of_a_record_is_no_year_of_the_family(self):
        """A citation holds the years a collection covers, the number of an image and that of a film."""
        value = tree()
        value["people"][0]["born"], value["people"][1]["born"] = "1889", "1862"
        value["claims"], value["sources"] = value["claims"][:1], value["sources"][:1]
        value["claims"][0].update(rating="confirmed", reason="The entry names both")  # and it cites that record
        for words in (
            "England Births and Christenings, 1538-1975, database, FamilySearch, Ada Quill, 4 May 1889",
            "Nether Sallow register, 1889, image 1612 of 1840",
            "Nether Sallow register, 1889, FHL film 1657",
            "Harleian Society vol. 1560, a pedigree of the family",
            "Nether Sallow tithe map, 1841",
        ):
            with self.subTest(words):
                value["sources"][0]["citation"] = words
                self.assertEqual(self.earliest(value), [{"year": "1862", "proved": False}] * 2)
        case, board = site_data.living_owner(self.temp / "owner")  # with a tithe map of 1841
        self.assertEqual(site.data(case, board).get("earliest"), {"year": "between 1860 and 1865", "proved": False})

    def test_a_confirmed_link_to_somebody_does_not_settle_the_year_they_were_born(self):
        """The page behind the number lists what carries the year, so the number may say no more than that list."""
        value = tree()
        value["people"][1]["born"] = "about 1830"
        link, birth = value["claims"][0], dict(value["claims"][1], id="C9", kind="fact", person="P2", event="birth")
        link.update(rating="confirmed", reason="The entry names both")
        birth.update(date="about 1830", rating="uncertain", summary="Bram was born about 1830")
        del birth["other"], birth["role"]
        value["claims"] = [link, birth]
        value["sources"][0]["citation"] = "Nether Sallow tithe map, 1830"  # the confirmed link cites it
        self.assertEqual(self.earliest(value), [{"year": "about 1830", "proved": False}] * 2)
        birth.update(rating="probable", reason="His age is given")
        self.assertEqual(self.earliest(value), [{"year": "about 1830", "proved": True}] * 2)

    def test_a_settled_birth_does_not_settle_the_year_while_the_link_to_that_person_is_open(self):
        """Two men with good records, and no telling which of them was the father."""
        value = tree()
        value["claims"] = [dict(value["claims"][0], rating="uncertain", reason=""), fact(9, "P2", "birth", "1820")]
        self.assertEqual(self.earliest(value), [{"year": "1820", "proved": False}] * 2)

    def test_a_birth_that_was_ruled_out_or_replaced_is_not_the_earliest_year(self):
        value = tree()
        value["people"][0]["born"], value["people"][1]["born"] = "1902", "1776"
        link = dict(value["claims"][0], rating="confirmed", reason="The entry names both")
        value["claims"] = [link, dict(fact(9, "P2", "birth", "1776", "rejected"), reason="Another Bram")]
        self.assertEqual(self.earliest(value), [{"year": "1902", "proved": False}] * 2)
        value["people"][1]["born"] = "about 1856"
        value["claims"] = [link, fact(8, "P2", "birth", "1840", "uncertain"), fact(9, "P2", "birth", "3 May 1862")]
        self.assertEqual(self.earliest(value), [{"year": "1862", "proved": True}] * 2)


def fact(number, person, event, date, rating="confirmed"):
    reading = {"source": "S1", "where": "p. 4", "says": "As written", "stance": "supports", "access": "original"}
    return dict(
        id=f"C{number}",
        kind="fact",
        person=person,
        event=event,
        date=date,
        place="",
        rating=rating,
        review=None,
        summary=f"{event} of {person}",
        reason="As the record says" if rating in ("confirmed", "probable") else "",
        evidence=[reading],
    )


class FoundYears(Folder):
    """A birth and a death that the agents found stand wherever a person's years stand."""

    def years(self, value, key="P2"):
        case = Case.create(self.temp / f"y{len(list(self.temp.iterdir()))}", "Mine", "Ada Quillfeather")
        case.write_tree(value)
        person = next(p for p in site.data(case, Board(case))["people"] if p["id"] == key)
        return [(row["event"], row["date"], row["mark"]) for row in person["years"]]

    def found(self, *facts, **typed):
        value = tree()
        value["people"][1].update(typed)
        value["claims"] += [fact(10 + at, "P2", *row) for at, row in enumerate(facts)]
        return self.years(value)

    def test_the_years_of_somebody_who_may_be_living_stay_out_of_the_copy(self):
        value = tree()
        value["people"][0].update(life="living", born="3 May 1990")
        value["people"][1].update(life="unknown")  # nothing shows that Bram has died
        value["claims"] += [  # none needs a review: the copy is refused over a settled claim that has none
            fact(10, "P1", "birth", "3 May 1990", "uncertain"),
            fact(11, "P1", "baptism", "1991", "family"),
            fact(12, "P2", "birth", "1962", "uncertain"),
        ]
        case = Case.create(self.temp / "theirs", "Mine", "Ada Quillfeather")
        case.write_tree(value)
        site.share(case, Board(case), self.temp / "copy")
        people = {p["id"]: p for p in read(self.temp / "copy" / "data.js")["people"]}
        self.assertEqual((people["P1"]["years"], people["P2"]["years"]), ([], []))
        text = (self.temp / "copy" / "data.js").read_text(encoding="utf-8")
        for year in ("1990", "1991", "1962"):
            self.assertNotIn(year, text)

    def test_a_birth_and_a_death_that_the_agents_found_are_given(self):
        found = self.found(("birth", "28 January 1862"), ("death", "14 March 1931", "probable"))
        self.assertEqual(found, [("birth", "1862", None), ("death", "1931", None)])

    def test_a_settled_fact_comes_before_what_was_typed(self):
        found = self.found(("birth", "1862"), born="about 1870", died="1940")
        self.assertEqual(found, [("birth", "1862", None), ("death", "1940", "uncertain")])

    def test_an_imported_date_and_the_fact_made_from_it_are_one(self):
        """So that the page of a person who came with a family tree file does not tell each date twice."""
        value = tree()
        value["people"][1].update(born="3 May 1862, Leeds")
        value["claims"].append(dict(fact(10, "P2", "birth", "3 May 1862", "uncertain"), place="Leeds"))
        case = Case.create(self.temp / "one", "Mine", "Ada Quillfeather")
        row = {"event": "birth", "date": "1862", "mark": "uncertain"}
        for changed, key in (({}, "C10"), ({"date": "1862"}, None), ({"place": "York"}, None)):
            with self.subTest(changed):  # a day or a place that the fact has not got would be lost with it
                case.write_tree(dict(value, claims=[*value["claims"][:-1], dict(value["claims"][-1], **changed)]))
                self.assertEqual(site.data(case, Board(case))["people"][1]["years"], [dict(row, claim=key)])
        value["people"][1]["born"] = "1862"  # and a fact that says more than what was typed takes nothing away
        case.write_tree(value)
        self.assertEqual(site.data(case, Board(case))["people"][1]["years"], [dict(row, claim="C10")])

    def test_ruling_out_one_day_leaves_the_year_that_was_typed(self):
        found = self.found(("birth", "3 May 1862", "rejected"), born="1862")
        self.assertEqual(found, [("birth", "1862", "uncertain")])
        self.assertEqual(self.found(("birth", "3 May 1862", "rejected"), born="May 3, 1862, Leeds"), [])

    def test_what_was_typed_comes_before_a_fact_that_is_not_settled(self):
        found = self.found(("death", "1931", "uncertain"), died="1940")
        self.assertEqual(found, [("death", "1940", "uncertain")])
        self.assertEqual(self.found(("death", "1931", "family")), [("death", "1931", "family")])

    def test_a_burial_or_baptism_is_never_turned_into_a_death_or_a_birth(self):
        found = self.found(("baptism", "1862"), ("burial", "13 January 1891"))
        self.assertEqual(found, [("baptism", "1862", None), ("burial", "1891", None)])
        # A death or a birth that is known at all is given under its own name.
        found = self.found(("baptism", "1862"), ("burial", "1891"), born="1861", died="1890")
        self.assertEqual(found, [("birth", "1861", "uncertain"), ("death", "1890", "uncertain")])
        found = self.found(("death", "1890", "uncertain"), ("burial", "1891"))
        self.assertEqual(found, [("burial", "1891", None)])

    def test_a_year_that_was_ruled_out_is_not_given(self):
        self.assertEqual(self.found(("death", "1931", "rejected")), [])
        self.assertEqual(self.found(("death", "1931", "rejected"), died="1931"), [])
        self.assertEqual(self.found(("death", "1931", "rejected"), died="1940"), [("death", "1940", "uncertain")])

    def test_the_copy_for_relatives_has_them_for_the_dead(self):
        value = tree()
        value["people"][0]["born"] = "1889"
        value["claims"].append(fact(10, "P2", "death", "1891", "uncertain"))
        case = self.case_with(value)
        site.share(case, Board(case), self.temp / "copy")
        person = read(self.temp / "copy" / "data.js")["people"][1]
        self.assertEqual([(row["event"], row["date"]) for row in person["years"]], [("death", "1891")])


# A small family tree file from another program. Its people are invented, and recent enough for every word to be held.
FILED = """0 HEAD
1 GEDC
2 VERS 5.5.1
1 CHAR UTF-8
0 @I1@ INDI
1 NAME Ada /Quillfeather/
1 BIRT
2 DATE EST 1926
1 DEAT
2 DATE 1999
1 FAMC @F1@
0 @I2@ INDI
1 NAME Bram /Quillfeather/
1 BIRT
2 DATE ABT 1890
1 DEAT
2 DATE BEF 1960
1 FAMS @F1@
0 @F1@ FAM
1 HUSB @I2@
1 CHIL @I1@
0 TRLR
"""


class LeftOutSaidOnce(Folder):
    """What relatives may not be shown is left out, and said once, not repeated card after card."""

    def imported(self):
        case = Case.create(self.temp / "theirs", "Theirs", "Ada Quillfeather")
        (self.temp / "family.ged").write_text(FILED, encoding="utf-8")
        for more in ((), ("--add",)):
            code, _, err = run("--case", str(case.folder), "import", str(self.temp / "family.ged"), *more)
            self.assertEqual(code, 0, err)
        return case

    def test_a_card_with_nothing_to_show_is_marked_to_be_left_out(self):
        case = self.imported()
        data = site.share_data(case, Board(case))
        text = site.script(data)
        self.assertNotIn("Held back", text)
        self.assertNotIn("Left out: this mentions", text)
        kinds = {(c["kind"], c.get("bare")) for c in data["claims"]}
        self.assertEqual(kinds, {("parent", False), ("fact", True)})
        self.assertEqual(data.get("left_out"), privacy.PARTLY)
        self.assertEqual({s["citation"] for s in data["sources"]}, {""})
        self.assertEqual(data["people"][0]["born_short"], "about 1926")

    def test_nothing_is_said_to_be_left_out_where_nothing_was(self):
        value = tree()
        for person in value["people"]:
            person["born"] = "1850"
        case = self.case_with(value)
        self.assertEqual(site.share_data(case, Board(case)).get("left_out"), "")

    def test_the_export_says_it_once_and_writes_no_empty_note(self):
        case = self.imported()
        for version in gedcom.VERSIONS:
            with self.subTest(version):
                text = gedcom.dump(case.valid_tree(), version=version)
                top = [line for line in text.split("\n") if line.startswith("1 NOTE")]
                notes = [n for line in text.split("\n1 NOTE ")[1:] for n in [re.split(r"\n[01] ", line)[0]]]
                self.assertEqual([n for n in notes if "Held back" in n], [], top)
                self.assertEqual(sum("father of Ada" in n for n in notes), 1)
                self.assertEqual(re.sub(r"\n2 CON[CT] ?", "", text).count(privacy.PARTLY), 1)


class SentOn(Folder):
    def test_sharing_says_to_send_the_whole_folder(self):
        case = self.case_with(tree())
        code, out, err = run("--case", str(case.folder), "page", "--share", str(self.temp / "for-relatives"))
        self.assertEqual(code, 0, err)
        self.assertIn("Send the whole folder", out)


if __name__ == "__main__":
    unittest.main()
