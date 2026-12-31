"""Who has died is decided by one rule, whichever way the words came in: a file, an answer, or any other command."""

import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from kinsmith import archives
from kinsmith.board import Board
from kinsmith.case import Case as Folder
from kinsmith.case import Refused
from tests.awkward import (
    BORN_LONG_AGO,
    ENDED,
    FIGURE_MISSING,
    FILED_FIGURE_MISSING,
    FILED_IN_BRACKETS,
    FILED_LONG_AGO,
    LEFT_OPEN,
    MAY_BE_RECENT,
    NO_LATEST_YEAR,
    NOT_BORN,
    OLD,
    RECENT_BEHIND,
    THIS_YEAR,
    TYPED_ENDED,
    TYPED_LEFT_OPEN,
    typed,
)
from tests.family import command
from tests.test_cli import run
from tests.test_gedcom import document, family, record

BORN = "1960, Leeds, England"
PLACES = ("copy", "export", "address", "research")  # where nobody who may be living is named
SAYS_DEAD = [*dict.fromkeys(filter(None, map(typed, ENDED))), *TYPED_ENDED]
SAYS_NOTHING = [*dict.fromkeys(filter(None, map(typed, LEFT_OPEN))), *TYPED_LEFT_OPEN]


def called(number):
    """A name for each row of a table that no other row shares a word with."""
    first, second = divmod(number, 20)
    end = "bcdfghjklmnpqrstvwxz"[second] + "aeiou"[first % 5] + "nrlst"[first // 5]
    return f"Col{end} Quan{end}"


class Case(unittest.TestCase):
    surveyed = ""  # the brief of the survey, where `next` gave one

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        self.folder = self.temp / "mine"
        self.assertEqual(run("new", str(self.folder), "--person", "Zephyrine Ashgrove")[0], 0)
        self.ok("answer", "tree-file", "--unknown")
        self.ok("answer", "P1", "--born", "1985, Leeds, England", "--life", "living")

    def at(self, *args):
        return run("--case", str(self.folder), *args)

    def ok(self, *args):
        code, out, err = self.at(*args)
        self.assertEqual((code, err), (0, ""), out)
        return json.loads(out) if out.startswith("{") else out

    def add(self, name, *said):
        return self.ok("add", "person", name, *said)

    def named(self, people):
        """Which of {ID: name} the copy, the export or an address for a search names, and who is researched."""
        self.ok("page", "--share", str(self.temp / "copy"))
        (self.temp / "tree.ged").unlink(missing_ok=True)
        self.ok("export", str(self.temp / "tree.ged"))
        copy = (self.temp / "copy" / "data.js").read_text(encoding="utf-8")
        export = (self.temp / "tree.ged").read_text(encoding="utf-8").replace("/", "")
        found = {"copy": set(), "export": set(), "address": set(), "research": self.researched(people)}
        addresses = self.addresses(people)
        for key, name in people.items():
            for where, text in (("copy", copy), ("export", export), ("address", addresses[key])):
                if name in text:
                    found[where].add(key)
        return found

    def addresses(self, keys):
        """What `lookup` prints for each of these, with the tree and the board read once for all of them.

        A command for each reads both again every time, which is most of the work in a large tree. A few are also
        asked as commands, one of them printed and one refused, so that this stays the same thing as the command.
        """
        case = Folder(self.folder)
        tree, cards, found = case.valid_tree(), Board(case).cards(), {}
        for key in keys:
            try:
                found[key] = archives.lookup_text(tree, cards, key, "familysearch") + "\n"
            except Refused:  # the command then prints nothing but the reason, which goes to stderr
                found[key] = ""
        for key in {next(iter(found)), *{bool(text): key for key, text in found.items()}.values()}:
            self.assertEqual(self.at("lookup", key, "--site", "familysearch")[1], found[key])
        return found

    def researched(self, people):
        """Which of {ID: name} agents are sent after: a question on the board is about them, or a brief names them.

        This is looked at in a copy of the case, in which the owner answers "I don't know" to all that is still
        asked. `questions` lists every question, and `next` hands out the first six with their briefs. Each brief
        sends its agent on to `brief QUESTION`.
        """
        folder = self.temp / "asked"
        shutil.rmtree(folder, ignore_errors=True)
        shutil.copytree(self.folder, folder)

        def at(*args):
            code, out, err = run("--case", str(folder), *args)
            self.assertEqual((code, err), (0, ""), out)
            return out

        steps = self.steps(at)
        claims = json.loads((folder / "tree.json").read_text(encoding="utf-8"))["claims"]
        found = set()
        asked = re.findall(r"(?m)^(\w+) +(\S+) +(.*)$", at("questions"))
        for status, key, title in asked:
            if status == "family":
                continue  # nobody looks: it waits for the owner
            child, _, role = key.partition("-")
            roles = ("father", "mother") if title.startswith("Who were the parents") else (role,)
            found |= {child} if role else set()
            for claim in claims:
                about = claim["id"] == key or (claim["kind"] == "parent" and claim["person"] == child)
                if about and claim["rating"] != "rejected" and (not role or claim.get("role") in roles):
                    found |= {claim["person"], claim.get("other")}
        briefs = self.briefs(at, steps)
        one = {key for _, key, title in asked if title.startswith(("Who was the ", "Was "))}  # one parent, not both
        for step in (s for s in steps if s["do"] == "research" and s["question"] in one):
            # what an agent wrote down of a record may name anybody: the next briefs must not hand that on
            self.round(folder, at, step, people.values())
            child, role = step["question"].split("-")
            other = f"{child}-{'mother' if role == 'father' else 'father'}"  # the next agent to ask about this child
            briefs += self.briefs(at, self.steps(at)) + run("--case", str(folder), "brief", other)[1]
            break
        return {key for key, name in people.items() if key in found or name in briefs}

    def steps(self, at):
        """What `next` hands out once the owner has answered "I don't know" to all that is asked."""
        self.surveyed = ""
        for _ in range(200):
            steps = json.loads(at("next", "--parallel", "6"))["steps"]
            if steps[0]["do"] == "survey":
                self.surveyed = at(*command(steps[0]))
                at("survey", "--skip")
            elif steps[0]["do"] != "ask":
                return steps
            else:
                at("answer", steps[0]["topic"], "--unknown")
        self.fail("the questions never end")

    def briefs(self, at, steps):
        """The briefs, the survey's too, and what `brief QUESTION` shows, which each brief sends its agent on to."""
        found = [self.surveyed, *(step["brief"] + at(*command(step)) for step in steps if "brief" in step)]
        return " ".join(found + [at("brief", step["question"]) for step in steps if step["do"] == "research"])

    def round(self, folder, at, step, names):
        """One round of research, reviewed and accepted, whose reasons, citations and search name these people.

        One record speaks for a parent, who is taken as probable: the one the case names, or else one nobody knew
        of. Another record speaks for somebody else, who is ruled out.
        """
        said, (child, role) = ", ".join(names), step["question"].split("-")
        card = json.loads(at("take", step["question"], "--agent", step["agent"]))
        kinds = {c["id"]: c["kind"] for c in json.loads((folder / "tree.json").read_text(encoding="utf-8"))["claims"]}
        work, sources = folder / "work" / card["folder"], []
        claims = [key for key in card["claims"] if kinds[key] == "parent"][:1]
        (folder / "documents").mkdir(exist_ok=True)
        for number, (name, kind) in enumerate((("Osbert Vane", "Death notice"), ("Tobias Vane", "Register"))):
            (folder / "documents" / f"{kind}.txt").write_text(f"{kind}: the child of {name}\n", encoding="utf-8")
            cited = (f"{kind}, given by {said}", "--file", f"documents/{kind}.txt")
            sources.append(json.loads(at("add", "source", *cited))["id"])
            if len(claims) == number:
                parent = json.loads(at("add", "person", name, "--life", "deceased"))["id"]
                link = ("parent", child, parent, "--role", role, "--summary", f"{name} is the {role}, says {said}")
                claims.append(json.loads(at("add", "claim", *link))["id"])
            read = ("--where", "line 1", "--says", "the child of", "--access", "original")
            at("add", "reading", claims[number], sources[number], *read)
        rows = json.loads((work / "attempts.json").read_text(encoding="utf-8"))
        rows[0].update(query=f"the child, known to {said}", locator=f"the notice that {said} gave")
        rows[0].update(finding=f"{said} gave the notice", read="original", result="found")
        rows[0].update(sources=sources, claims=claims, alternative=f"Another man, says {said}", limit="None", next="-")
        (work / "attempts.json").write_text(json.dumps(rows), encoding="utf-8")
        votes = dict.fromkeys(card["claims"], "uncertain") | dict(zip(claims, ("probable", "rejected")))
        votes = {key: {"rating": rating, "reason": f"As {said} told it"} for key, rating in votes.items()}
        (work / "judgments.json").write_text(json.dumps(votes), encoding="utf-8")
        (work / "research.md").write_text("Read both.\n", encoding="utf-8")
        at("submit", step["question"], "--agent", step["agent"])
        review = next(s for s in self.steps(at) if s["do"] == "review" and s["question"] == step["question"])
        packet = json.loads(at("packet", step["question"]))
        read = [record["id"] for record in packet["records"]]
        passed = ("--pass", "--fingerprint", packet["fingerprint"], "--opened", *read, "--note", "Agreed")
        at("review", step["question"], "--agent", review["agent"], *passed)
        at("accept", step["question"])

    def asked(self, name="Colin Quandary"):
        """What the owner is asked about this person once everything asked before it is answered "I don't know"."""
        for _ in range(20):
            step = self.ok("next")["steps"][0]
            if step["do"] != "ask":
                return None
            if f"Is {name}" in step["ask"]:
                return step["ask"]
            self.ok("answer", step["topic"], "--unknown")
        self.fail("the questions never end")

    def filed(self, births):
        """Which rows of these dates of birth, each in a family tree file, the copy, the export or an address names."""
        people = [
            record(f"I{number}", " /".join(called(number).split()) + "/", "1 BIRT", f"2 DATE {words}")
            for number, words in enumerate(births)
        ]
        (self.temp / "family.ged").write_text(
            document(*people, record("I999", "Zephyrine /Ashgrove/")), encoding="utf-8"
        )
        self.told = self.ok("import", str(self.temp / "family.ged"), "--add")
        tree = json.loads((self.folder / "tree.json").read_text(encoding="utf-8"))
        keys = {row["name"]: row["id"] for row in tree["people"]}
        found = self.named({keys[called(number)]: called(number) for number in range(len(births))})
        numbers = {keys[called(number)]: number for number in range(len(births))}
        return {where: {numbers[key] for key in named} for where, named in found.items()}

    def decided(self, rows):
        """Check {ID: (name, words, whether they mean that somebody has died, what the command answered)}."""
        found = self.named({key: name for key, (name, *_) in rows.items()})
        for key, (_, words, dead, told) in rows.items():
            with self.subTest(words=words):
                self.assertEqual(
                    [where for where in ("copy", "export") if key in found[where]], ["copy", "export"] * dead
                )
                if not dead:
                    self.assertNotIn(key, found["address"])
                    self.assertNotIn(key, found["research"])
                if told is not None:
                    self.assertEqual(any(key in line for line in told.get("not_taken", ())), not dead, told)


class Death(Case):
    """Everyone here was born in 1960, so only what is said of their death can show that they have died."""

    TABLE = [(words, True) for words in SAYS_DEAD] + [(words, False) for words in SAYS_NOTHING]

    def test_from_an_answer(self):
        rows = {}
        for number, (words, dead) in enumerate(self.TABLE):
            child = self.add(f"Wen {called(number)[3:6]}", "--life", "living", "--born", "1985")["id"]
            life = ("--life", "unknown") if number % 2 else ()
            told = self.ok(
                "answer", f"{child}-father", "--name", called(number), "--born", BORN, f"--died={words}", *life
            )
            with self.subTest(written=words):
                self.assertEqual(told["person"]["life"] == "deceased", dead and not life)
            rows[told["person"]["id"]] = called(number), words, dead, told
        self.decided(rows)

    def test_from_add_person(self):
        rows = {}
        for number, (words, dead) in enumerate(self.TABLE):
            told = self.add(called(number), "--born", BORN, f"--died={words}")
            rows[told["id"]] = called(number), words, dead, told
        self.decided(rows)

    def test_from_set(self):
        rows = {}
        for number, (words, dead) in enumerate(self.TABLE):
            key = self.add(called(number), "--born", BORN)["id"]
            rows[key] = called(number), words, dead, self.ok("set", key, f"--died={words}")
        self.decided(rows)

    def test_from_a_fact_the_family_tells(self):
        rows = {}
        for number, (words, dead) in enumerate(self.TABLE):
            if words.strip("?- ").casefold() in ("y", "yes"):
                continue  # that is no date for a fact
            key = self.add(called(number), "--born", BORN)["id"]
            event = "burial" if number % 2 else "death"
            said = ("--family", "--summary", "What the family says")
            told = self.ok("add", "claim", "fact", key, "--event", event, f"--date={words}", *said)
            rows[key] = called(number), words, dead, told
        self.decided(rows)

    def test_from_a_file(self):
        table = [(lines, True) for lines in ENDED] + [(lines, False) for lines in LEFT_OPEN]
        people = [
            record(f"I{number}", " /".join(called(number).split()) + "/", "1 BIRT", "2 DATE 1960", *lines)
            for number, (lines, _) in enumerate(table)
        ]
        (self.temp / "family.ged").write_text(
            document(*people, record("I999", "Zephyrine /Ashgrove/", "1 BIRT", "2 DATE 1985")), encoding="utf-8"
        )
        self.ok("import", str(self.temp / "family.ged"), "--add")
        people = json.loads((self.folder / "tree.json").read_text(encoding="utf-8"))["people"]
        keys = {row["name"]: row["id"] for row in people}
        self.decided({keys[called(n)]: (called(n), lines, dead, None) for n, (lines, dead) in enumerate(table)})


class Birth(Case):
    """Nobody here has a word said about their death, so only an old year of birth can show that they have died."""

    TABLE = [(words, True) for words in BORN_LONG_AGO] + [(words, False) for words in NOT_BORN]

    def decided(self, rows):
        super().decided({key: (name, words, dead, None) for key, (name, words, dead, _) in rows.items()})
        for _, words, dead, told in rows.values():
            with self.subTest(told=words):
                self.assertEqual("not read as a year of birth" in " ".join(told.get("not_taken", ())), not dead, told)

    def test_from_an_answer(self):
        rows = {}
        for number, (words, dead) in enumerate(self.TABLE):
            child = self.add(f"Wen {called(number)[3:6]}")["id"]
            told = self.ok("answer", f"{child}-father", "--name", called(number), "--born", words, "--life", "unknown")
            rows[told["person"]["id"]] = called(number), words, dead, told
        self.decided(rows)

    def test_from_add_person_and_set(self):
        rows = {}
        for number, (words, dead) in enumerate(self.TABLE):
            if number % 2:
                told = self.add(called(number), "--born", words)
            else:
                told = self.ok("set", self.add(called(number))["id"], "--born", words)
            rows[told["id"]] = called(number), words, dead, told
        self.decided(rows)

    def test_from_a_file(self):
        table = [*self.TABLE, *((words, True) for words in FILED_LONG_AGO)]
        found = self.filed([words for words, _ in table])
        for number, (words, dead) in enumerate(table):
            with self.subTest(words=words):
                self.assertEqual((number in found["copy"], number in found["export"]), (dead, dead))
                self.assertLessEqual(number in found["address"], dead)
                self.assertLessEqual(number in found["research"], dead)


class Recent(Case):
    """Nothing is known of these people but words about a birth or a record that can mean a year in living memory.

    So they are named nowhere, whichever way the words came in.
    """

    TABLE = [(words, False) for words in MAY_BE_RECENT]
    TABLE += [(words, True) for words in (*NO_LATEST_YEAR, *FIGURE_MISSING, *RECENT_BEHIND)]

    def unnamed(self, rows):
        """Check {ID: (name, words, whether the command must say that it read no latest year, what it answered)}."""
        found = self.named({key: name for key, (name, *_) in rows.items()})
        self.assertEqual(tuple(found), PLACES)
        for key, (_, words, unread, told) in rows.items():
            with self.subTest(words=words):
                self.assertEqual([where for where in found if key in found[where]], [])
                if unread:  # it says so, and what would settle it
                    said = " ".join(told.get("not_taken", ()))
                    self.assertRegex(said, rf"kinsmith (set {key}|correct {told['id']}) --")

    def test_from_an_answer(self):
        rows = {}
        for number, (words, unread) in enumerate(self.TABLE):
            child = self.add(f"Wen {called(number)[3:6]}")["id"]
            said = ("--name", called(number), f"--born={words}", "--life", "unknown")
            told = self.ok("answer", f"{child}-father", *said)
            rows[told["person"]["id"]] = called(number), words, unread, dict(told, id=told["person"]["id"])
        self.unnamed(rows)

    def test_from_add_person_and_set(self):
        rows = {}
        for number, (words, unread) in enumerate(self.TABLE):
            if number % 2:
                told = self.add(called(number), f"--born={words}")
            else:
                told = self.ok("set", self.add(called(number))["id"], f"--born={words}")
            rows[told["id"]] = called(number), words, unread, told
        self.unnamed(rows)

    def fact(self, event):
        rows = {}
        for number, (words, unread) in enumerate(self.TABLE):
            key = self.add(called(number))["id"]
            told = self.ok("add", "claim", "fact", key, "--event", event, f"--date={words}", "--summary", "As told")
            rows[key] = called(number), words, unread, told
        self.unnamed(rows)

    def test_from_a_marriage(self):
        rows = {}
        for number, (words, unread) in enumerate(self.TABLE):
            key, other = self.add(called(number))["id"], self.add(f"Wen {called(number)[3:6]}")["id"]
            told = self.ok("add", "claim", "marriage", key, other, f"--date={words}", "--summary", "As told")
            rows[key] = called(number), words, unread, told
        self.unnamed(rows)

    def test_from_a_fact_of_birth(self):
        self.fact("birth")

    def test_from_a_residence_with_no_birth(self):
        self.fact("residence")

    def test_from_a_file(self):
        table = [words for words, _ in (*self.TABLE, *FILED_IN_BRACKETS)] + [*FILED_FIGURE_MISSING]
        found = self.filed(table)
        for number, words in enumerate(table):
            with self.subTest(words=words):
                self.assertEqual([where for where in found if number in found[where]], [])

    def test_a_file_says_which_births_gave_no_year(self):
        unread = [*FIGURE_MISSING, *FILED_FIGURE_MISSING, *(words for words, read in FILED_IN_BRACKETS if not read)]
        table = [(words, True) for words in (*NO_LATEST_YEAR, *unread)]
        table += [(words, False) for words in (*MAY_BE_RECENT, *FILED_LONG_AGO)]
        for start in range(0, len(table), 15):  # an import names up to twenty people for one reason
            self.setUp()
            people = [
                record(f"I{number}", " /".join(called(number).split()) + "/", "1 BIRT", f"2 DATE {words}")
                for number, (words, _) in enumerate(table[start : start + 15], start)
            ]
            people.append(record("I999", "Zephyrine /Ashgrove/"))
            (self.temp / "family.ged").write_text(document(*people), encoding="utf-8")
            told = self.ok("import", str(self.temp / "family.ged"), "--add")
            said = " ".join([*told["skipped"], *told.get("not_taken", ())])
            for number, (words, mentioned) in enumerate(table[start : start + 15], start):
                with self.subTest(words=words):
                    self.assertEqual(called(number) in said, mentioned, said)

    def test_from_a_file_that_dates_only_a_marriage_or_a_home_of_the_parents(self):
        """The starting person was born in 1978. Nothing else dates the parents but a year with a figure missing."""
        for married, lived in (
            (("1 MARR", "2 DATE 197?"), ()),
            ((), ("1 RESI", "2 DATE 198?")),
            ((), ("1 CHR", "2 DATE MAY 195?")),
        ):
            self.setUp()
            with self.subTest(married=married, lived=lived):
                people = (
                    record("I1", "Zephyrine /Ashgrove/", "1 BIRT", "2 DATE 1978", "1 FAMC @F1@"),
                    record("I2", "Colin /Quandary/", "1 SEX M", *lived, "1 FAMS @F1@"),
                    record("I3", "Delphine /Marsh/", "1 SEX F", "1 FAMS @F1@"),
                    family("F1", "1 HUSB @I2@", "1 WIFE @I3@", *married, "1 CHIL @I1@"),
                )
                (self.temp / "family.ged").write_text(document(*people), encoding="utf-8")
                told = self.ok("import", str(self.temp / "family.ged"), "--as", "I1")
                found = self.named({"P2": "Colin Quandary", "P3": "Delphine Marsh"})
                self.assertEqual([where for where in found if found[where]], [])
                self.assertRegex(" ".join(told["skipped"]), '(Colin Quandary|Delphine Marsh).*"(May )?19[5-9][?]"')

    def test_from_the_year_of_a_child_or_of_a_parent(self):
        """A relative's year with a figure missing shows nothing about anybody."""
        self.ok("set", "P1", "--born", "197?")
        mother = self.ok("answer", "P1-mother", "--name", "Delphine Marsh", "--life", "unknown")["person"]["id"]
        rowan = self.add("Rowan Quandary", "--born", "195?", "--life", "living")["id"]
        son = self.add("Osric Quandary")["id"]
        self.ok("add", "claim", "parent", son, rowan, "--role", "father", "--family", "--summary", "As told")
        found = self.named({mother: "Delphine Marsh", son: "Osric Quandary"})
        self.assertEqual([where for where in found if found[where]], [])


class Mother(Case):
    """The mother of somebody living, as a family tree file gives her. Nothing in it says that she has died."""

    def bring(self, *lines):
        people = (
            record("I1", "Zephyrine /Ashgrove/", "1 BIRT", "2 DATE 13 AUG 1985", "1 FAMC @F1@"),
            record("I2", "Delphine /Marsh/", "1 SEX F", *lines, "1 FAMS @F1@"),
            family("F1", "1 WIFE @I2@", "1 CHIL @I1@"),
        )
        (self.temp / "family.ged").write_text(document(*people), encoding="utf-8")
        return self.ok("import", str(self.temp / "family.ged"), "--as", "I1")

    def left_alone(self):
        """Nobody names her or looks for her, and the owner is asked. Once she is said to have died, they do."""
        found = self.named({"P2": "Delphine Marsh"})
        self.assertEqual([where for where in found if found[where]], [])
        asked = self.asked("Delphine Marsh")
        self.assertIn("still living?", asked or "")
        self.ok("answer", "P2", "--life", "deceased")
        self.assertEqual(self.named({"P2": "Delphine Marsh"})["research"], {"P2"})
        return asked

    def test_a_place_that_is_not_written_as_one_takes_nothing_from_the_date(self):
        """The file gives the date and the place apart, so the year is read whatever the place looks like."""
        for place in (
            "Leeds, Yorkshire, England",
            "of Leeds, Yorkshire, England",
            "leeds, yorkshire, england",
            "'s-Hertogenbosch",
            "den Haag",
            "Springfield, Clark County, Ohio, usa",
            "probably Leeds",
            "1958 Mill Road, Leeds",
        ):
            self.setUp()
            with self.subTest(place=place):
                told = self.bring("1 BIRT", "2 DATE 22 SEP 1958", f"2 PLAC {place}")
                self.assertNotIn("not_taken", told)
                self.assertIn("born 22 Sep 1958,", self.left_alone())

    def test_a_record_does_not_say_how_old_she_was(self):
        for lines in (
            ("1 CHR", "2 DATE 1958"),
            ("1 BAPM", "2 DATE 12 OCT 1958", "2 PLAC of Leeds"),
            ("1 RESI", "2 DATE 1970"),
            ("1 BIRT", "2 DATE AFT 1950"),
            ("1 OCCU nurse", "2 DATE 1979"),
        ):
            self.setUp()
            with self.subTest(lines=lines):
                self.bring(*lines)
                self.left_alone()

    def test_neither_does_a_birth_that_is_typed_as_a_fact(self):
        self.bring()
        self.ok("add", "claim", "fact", "P2", "--event", "birth", "--date", "1958", "--summary", "As told")
        self.left_alone()

    def test_a_year_long_before_her_child_shows_nothing_whatever_it_dates(self):
        """1875 for 1975 is a slip. No mother is born more than 75 years before her child."""
        for lines in (
            ("1 BIRT", "2 DATE 1858", "2 PLAC Leeds"),
            ("1 RESI", "2 DATE 1875"),
            ("1 CHR", "2 DATE 1858"),
            ("1 EVEN", "2 TYPE marriage", "2 DATE 1875"),
        ):
            self.setUp()
            with self.subTest(lines=lines):
                self.bring(*lines)
                self.left_alone()

    def test_nor_does_the_mistyped_year_of_a_marriage_for_either_parent(self):
        people = (
            record("I1", "Zephyrine /Ashgrove/", "1 BIRT", "2 DATE 13 AUG 1985", "1 FAMC @F1@"),
            record("I2", "Delphine /Marsh/", "1 SEX F", "1 FAMS @F1@"),
            record("I3", "Colin /Quandary/", "1 SEX M", "1 FAMS @F1@"),
            family("F1", "1 HUSB @I3@", "1 WIFE @I2@", "1 MARR", "2 DATE 1885", "1 CHIL @I1@"),
        )
        (self.temp / "family.ged").write_text(document(*people), encoding="utf-8")
        self.ok("import", str(self.temp / "family.ged"), "--as", "I1")
        found = self.named({"P2": "Delphine Marsh", "P3": "Colin Quandary"})
        self.assertEqual([where for where in found if found[where]], [])


class Pedigree(Case):
    """Six generations in a file, 63 people, each 30 years older than their child. A quarter have no death entry.

    However the file writes its births, those who may be living are asked about and never researched, and the long
    dead are researched without a question to the owner.
    """

    START = THIS_YEAR - 41
    KINDS = {
        "ordinary dates": lambda year: ("1 BIRT", f"2 DATE 3 MAR {year}", "2 PLAC Leeds, Yorkshire, England"),
        "of a place": lambda year: ("1 BIRT", f"2 DATE 3 MAR {year}", "2 PLAC of Leeds, Yorkshire, England"),
        "small letters": lambda year: ("1 BIRT", f"2 DATE 3 MAR {year}", "2 PLAC leeds, yorkshire, england"),
        "about": lambda year: ("1 BIRT", f"2 DATE ABT {year}"),
        "after": lambda year: ("1 BIRT", f"2 DATE AFT {year}"),
        "a figure missing": lambda year: ("1 BIRT", f"2 DATE {year // 10}?"),
        "no births at all": lambda year: (),
    }

    def years(self):
        return {n: self.START - 30 * (n.bit_length() - 1) - n % 7 for n in range(1, 64)}

    def bring(self, birth):
        years, people = self.years(), []
        self.undated = {n for n in years if n % 4 == 3 or n < 4}  # nothing is said of their death
        for n, year in years.items():
            died = () if n in self.undated else ("1 DEAT", f"2 DATE {year + 68}")
            links = (f"1 FAMC @F{n}@",) * (n < 32) + (f"1 FAMS @F{n // 2}@",) * (n > 1)
            people.append(record(f"I{n}", " /".join(called(n).split()) + "/", *birth(year), *died, *links))
        for n in range(1, 32):
            wed = ("1 MARR", f"2 DATE {years[n] - 2}")
            people.append(family(f"F{n}", f"1 HUSB @I{2 * n}@", f"1 WIFE @I{2 * n + 1}@", f"1 CHIL @I{n}@", *wed))
        (self.temp / "family.ged").write_text(document(*people), encoding="utf-8")
        self.ok("import", str(self.temp / "family.ged"), "--as", "I1")
        self.ok("answer", "P1", "--life", "living")
        tree = json.loads((self.folder / "tree.json").read_text(encoding="utf-8"))
        return {next(n for n in years if called(n) == row["name"]): row["id"] for row in tree["people"][1:]}

    def test_who_is_asked_about_and_who_is_researched(self):
        for kind, birth in self.KINDS.items():
            self.setUp()
            with self.subTest(kind=kind):
                keys, years = self.bring(birth), self.years()
                found = self.named({key: called(n) for n, key in keys.items()})
                recent = {n for n in self.undated - {1} if years[n] > OLD}  # by the year the file was made from
                unnamed = {n for n, key in keys.items() if not any(key in found[where] for where in PLACES)}
                self.assertLessEqual(recent, unnamed)
                asked = set()
                for _ in range(len(keys)):
                    step = self.ok("next")["steps"][0]
                    if step["do"] != "ask":
                        break
                    asked |= {n for n, key in keys.items() if key == step["topic"]}
                    self.ok(
                        "answer",
                        step["topic"],
                        *(("--life", "deceased") if "living?" in step["ask"] else ("--unknown",)),
                    )
                self.assertLessEqual(recent, asked)
                self.assertLessEqual(asked, self.undated)
                self.assertLessEqual(len(asked), 2 * len(recent))  # the long dead are not asked about one by one
                self.assertRegex(self.ok("questions"), "(?m)^ready ")


class Called(Case):
    """What else a file calls somebody names them as their name does."""

    def bring(self, *called_too):
        people = (
            record("I1", "Zephyrine /Ashgrove/", *called_too, "1 BIRT", "2 DATE 13 AUG 1985", "1 FAMC @F1@"),
            record(
                "I2",
                "Wilhelmina /Marsh/",
                *("1 BIRT", "2 DATE 1850", "1 DEAT", "2 DATE 1920"),
                *("1 OCCU baker, the business passed to Zeffie later", "2 DATE 1900", "1 FAMS @F1@"),
            ),
            family("F1", "1 WIFE @I2@", "1 CHIL @I1@"),
        )
        (self.temp / "family.ged").write_text(document(*people), encoding="utf-8")
        self.ok("import", str(self.temp / "family.ged"), "--as", "I1")

    def shown(self):
        """What the copy and the exported file hold once the owner has let the file's own words through."""
        self.ok("page", "--share", str(self.temp / "copy"), "--with", "S1")
        (self.temp / "tree.ged").unlink(missing_ok=True)
        self.ok("export", str(self.temp / "tree.ged"), "--with", "S1")
        return (self.temp / "copy" / "data.js").read_text() + (self.temp / "tree.ged").read_text()

    def test_a_nickname_from_a_file_is_held_back_like_the_name(self):
        for line in ("2 NICK Zeffie", "1 NICK Zeffie", "2 _AKA Zeffie", "1 _AKA Zeffie", "1 ALIA Zeffie"):
            self.setUp()
            with self.subTest(line=line):
                self.bring(line)
                self.assertNotIn("Zeffie", self.shown())
                self.assertIn("baker", (self.folder / "tree.json").read_text(encoding="utf-8"))
                self.assertNotIn("Zeffie", self.at("brief", "P2")[1])
                for address in ("https://example.org/?q=Zeffie+Ashgrove", "https://example.org/zeffie-ashgrove.htm"):
                    code, _, said = self.at("add", "source", "A page", "--url", address)
                    self.assertEqual((code, "who may be living" in said), (1, True), address)

    def test_without_one_the_file_is_shown_as_the_owner_let_it_through(self):
        self.bring()
        self.assertIn("Zeffie", self.shown())


class Written(Case):
    """What an agent wrote down of a record names somebody living. The next agent is not handed that."""

    def test_a_reason_a_citation_and_a_search_reach_no_brief(self):
        self.ok("answer", "P1-mother", "--name", "Delphine Marsh", "--born", "1952, Leeds, England", "--life", "living")
        said = ("--name", "Osbert Marsh", "--born", "1921, Leeds, England", "--died", "1999", "--life", "deceased")
        father = self.ok("answer", "P2-father", *said)["person"]["id"]
        steps = self.steps(lambda *args: self.ok(*args) if args[0] != "next" else json.dumps(self.ok(*args)))
        self.assertEqual([s["question"] for s in steps][:1], [f"{father}-father"])

        def at(*args):
            code, out, err = self.at(*args)
            self.assertEqual((code, err), (0, ""), out)
            return out

        self.round(self.folder, at, steps[0], ["Delphine Marsh"])
        tree = json.loads((self.folder / "tree.json").read_text(encoding="utf-8"))
        self.assertIn("As Delphine Marsh told it", [c["reason"] for c in tree["claims"]])  # the record stays
        steps = self.steps(at)
        mother = next(s for s in steps if s["question"] == f"{father}-mother")
        for words in ("The father is Osbert Vane", "Ruled out as the father: Tobias Vane", "spoke for", "found"):
            self.assertIn(words, at(*command(mother)))
        shown = json.loads(at("brief", mother["question"]))
        self.assertEqual(len(shown["searches"]), 1)
        for part, words in shown.items():
            with self.subTest(part=part):
                self.assertNotIn("Delphine", json.dumps(words))
        for step in steps:
            with self.subTest(question=step["question"]):
                self.assertNotIn("Delphine", step["brief"] + at(*command(step)) + at("brief", step["question"]))
        again = json.loads(at("brief", f"{father}-father"))  # the question that was worked on, for whoever reopens it
        self.assertEqual([c["rating"] for c in again["claims"]], ["probable"])
        self.assertEqual((len(again["records"]), len(again["searches"])), (1, 1))
        self.assertNotIn("Delphine", json.dumps(again))


class Nameless(Case):
    """A file calls both parents "Living Quandary". The question says which of them is meant."""

    def test_the_owner_is_told_which_parent_is_asked_about(self):
        people = (
            record("I1", "Zephyrine /Ashgrove/", "1 BIRT", "2 DATE 13 AUG 1985", "1 FAMC @F1@"),
            record("I2", "Living /Quandary/", "1 SEX F", "1 FAMS @F1@"),
            record("I3", "Living /Quandary/", "1 SEX M", "1 FAMS @F1@"),
            family("F1", "1 HUSB @I3@", "1 WIFE @I2@", "1 CHIL @I1@"),
        )
        (self.temp / "family.ged").write_text(document(*people), encoding="utf-8")
        self.ok("import", str(self.temp / "family.ged"), "--as", "I1")
        asked = []
        for _ in range(20):
            step = self.ok("next")["steps"][0]
            if step["do"] != "ask":
                break
            asked.append(step["ask"])
            self.ok("answer", step["topic"], "--unknown")
        self.assertIn("Is Zephyrine Ashgrove's father still living?", asked)
        self.assertIn("Is Zephyrine Ashgrove's mother still living?", asked)
        self.assertEqual([ask for ask in asked if "Living Quandary" in ask], [])


class Parent(Case):
    """The father of somebody living, as the owner is asked about him."""

    def father(self, *said):
        told = self.ok("answer", "P1-father", "--name", "Colin Quandary", *said)
        return told["person"]["id"], told

    def test_what_was_not_taken_is_said_and_then_asked(self):
        for said, words in (
            (("--born", "1425 Elm Street, Cleveland, Ohio", "--life", "unknown"), "not read as a year of birth"),
            (("--born", "1950, Cleveland, Ohio", "--died", "unknown"), "not taken as a death"),
            (("--born", "1950, Cleveland, Ohio", "--died", "still living in 2019", "--life", "unknown"), "2019"),
        ):
            self.setUp()
            with self.subTest(said=said):
                key, told = self.father(*said)
                self.assertIn(words, " ".join(told["not_taken"]))
                self.assertEqual(self.named({key: "Colin Quandary"}), dict.fromkeys(PLACES, set()))
                self.assertIn("still living?", self.asked() or "")

    def test_a_birth_that_may_be_recent_is_asked_about(self):
        for born in ("mid 1900s, Ohio", "sometime after 1900", "1900+", "about 1850, ohio"):
            self.setUp()
            with self.subTest(born=born):
                key, _ = self.father("--born", born, "--life", "unknown")
                self.assertIn("still living?", self.asked() or "")
                self.assertNotRegex(self.ok("questions"), "(?m)^ready ")

    def test_a_date_with_no_latest_year_is_said_with_what_would_settle_it(self):
        told = self.add("Colin Quandary", "--born", "sometime after 1850, Ohio")  # nobody's father: only this dates him
        key, (line,) = told["id"], told["not_taken"]
        self.assertIn(f'{key}: "sometime after 1850" sets no latest year of birth', line)
        self.assertIn(f'./kinsmith set {key} --born "between 1850 and YEAR, TOWN, COUNTRY"', line)
        self.assertIn(f"./kinsmith set {key} --life deceased", line)
        told = self.ok("add", "claim", "fact", key, "--event", "residence", "--date", "after 1860", "--summary", "Seen")
        (line,) = told["not_taken"]
        self.assertIn(f'{told["id"]}: "after 1860" sets no latest year', line)
        self.assertIn(f'./kinsmith correct {told["id"]} --date "between 1860 and YEAR"', line)
        self.assertEqual(self.named({key: "Colin Quandary"})["copy"], set())
        self.ok("correct", told["id"], "--date", "between 1860 and 1870", "--summary", "Seen")
        self.assertNotIn("not_taken", self.ok("set", key, "--born", "between 1850 and 1860, Ohio"))
        self.assertEqual(self.named({key: "Colin Quandary"})["copy"], {key})

    def test_a_place_that_is_not_written_as_one_is_said(self):
        _, told = self.father("--born", "about 1850, ohio", "--life", "unknown")
        self.assertIn("A place behind it begins with a capital letter", " ".join(told["not_taken"]))

    def test_figures_that_are_no_year_are_called_that(self):
        """Nothing else stands with them, and the command that is offered must not fail in the same way."""
        for words in ("0195", "0999", "2100", "2100, Leeds, England"):
            self.setUp()
            with self.subTest(words=words):
                key, told = self.father("--born", words, "--life", "unknown")
                said = " ".join(told["not_taken"])
                self.assertIn("because a year has four figures, from 1000 to 2099", said)
                self.assertNotIn("other words", said)
                self.assertNotIn(f'--born "{words[:4]},', said)
                told = self.ok(
                    "add", "claim", "fact", key, "--event", "residence", f"--date={words[:4]}", "--summary", "x"
                )
                said = " ".join(told["not_taken"])
                self.assertIn("because a year has four figures, from 1000 to 2099", said)
                self.assertNotIn(f"--date {words[:4]}", said)

    def test_a_number_before_a_recent_date_says_what_a_place_looks_like(self):
        _, told = self.father("--born", "1425, Elm Grove, Cleveland, 4 May 1955", "--life", "unknown")
        self.assertIn("begins with a capital letter and holds no year", " ".join(told["not_taken"]))

    def test_an_undated_death_the_family_tells_of_does_not_end_a_life_and_says_what_would(self):
        key, _ = self.father("--born", "1950, Cleveland, Ohio", "--life", "unknown")
        summary = "The family does not know whether he has died"
        told = self.ok("add", "claim", "fact", key, "--event", "death", "--family", "--summary", summary)
        self.assertIn(f"./kinsmith set {key} --life deceased", " ".join(told["not_taken"]))
        self.assertEqual(self.named({key: "Colin Quandary"})["copy"], set())
        self.assertIn("still living?", self.asked() or "")
        self.assertNotIn("not_taken", self.ok("correct", told["id"], "--date", "1999", "--summary", "He died"))
        self.assertEqual(self.named({key: "Colin Quandary"})["copy"], {key})

    def test_a_date_beside_words_that_he_is_alive_is_no_death(self):
        key, _ = self.father("--born", "1950, Cleveland, Ohio", "--life", "unknown")
        for summary in ("Still living in 2019", "He was still alive then", "Not dead"):
            told = self.ok(
                "add", "claim", "fact", key, "--event", "death", "--date", "2019", "--family", "--summary", summary
            )
            self.assertIn(told["id"], " ".join(told["not_taken"]))
        self.assertEqual(self.named({key: "Colin Quandary"})["copy"], set())

    def test_a_year_in_a_record_dates_the_record_and_not_the_death(self):
        """An undated death or burial ends no life until it has a date of its own, or a review has judged it."""
        stone = "Gravestone, Elm Grove cemetery, Cleveland"
        no_date = "The stone names him but gives no date of death"
        shared = "EDITH 1950 - 2005 beloved wife of COLIN QUANDARY 1948 -"
        deed = "Plot 12 sold to Colin Quandary, 3 May 1998"
        for event, citation, summary, reading in (
            # a stone cut for both when the first one dies, and one where the only year is that of the photograph
            ("burial", stone, no_date, ("front", shared, "original")),
            ("burial", f"{stone}, photographed 12 May 2024", no_date, ("front", "COLIN QUANDARY 1948 -", "original")),
            ("death", f"{stone}, photographed 12 May 2024", no_date, ("front", "COLIN QUANDARY 1948 -", "original")),
            ("burial", "Elm Grove cemetery, register of plots", "He has bought a plot", ("p. 4", deed, "original")),
            # what the record says may well be his burial. It is for whoever read it to give the date
            ("death", "Leeds burials", "He has died", ("entry 14", "bur. 14 Mar 1999", "copy")),
            ("death", "Leeds burials, 1999", "He has died", ("entry 14", "Colin Quandary", "index")),
            ("death", "Leeds burials", "He has died", ("1999, entry 14", "Colin", "original")),
            ("death", "What an aunt said", "He has died", ("a call", "He died in 1999", "testimony")),
        ):
            self.setUp()
            with self.subTest(citation=citation, reading=reading):
                key, _ = self.father("--born", "1948, Cleveland, Ohio", "--life", "unknown")
                said = ("--event", event, "--place", "Elm Grove cemetery, Cleveland", "--summary", summary)
                claim = self.ok("add", "claim", "fact", key, *said)["id"]
                source = self.ok("add", "source", citation)["id"]
                where, says, access = reading
                told = self.ok("add", "reading", claim, source, "--where", where, "--says", says, "--access", access)
                self.assertIn(f"correct {claim} --date YEAR", " ".join(told.get("not_taken", ())))
                self.assertEqual(self.named({key: "Colin Quandary"}), dict.fromkeys(PLACES, set()))
                self.assertIn("still living?", self.asked() or "")
                self.assertNotIn("not_taken", self.ok("correct", claim, "--date", "14 Mar 1999", "--summary", summary))
                self.assertEqual(self.named({key: "Colin Quandary"})["export"], {key})

    def test_a_parent_born_too_long_before_their_child_is_asked_about(self):
        for born in ("1850, Cleveland, Ohio", "1425, Cleveland, Ohio"):  # 1950, with a slip
            self.setUp()
            with self.subTest(born=born):
                key, _ = self.father("--born", born, "--life", "unknown")
                self.assertEqual(self.named({key: "Colin Quandary"})["copy"], set())
                self.assertIn("still living?", self.asked() or "")
                self.ok("answer", key, "--life", "deceased")
                self.assertEqual(self.named({key: "Colin Quandary"})["copy"], {key})

    def test_a_year_that_is_not_read_in_another_fact_is_said_too(self):
        key, _ = self.father("--life", "unknown")
        for event, words, read in (
            ("residence", "1850 Mill Road", False),
            ("birth", "1850 census", False),
            ("military", "unit 1916", False),
            ("residence", "1950 census", True),
            ("residence", "from 1950 to 1960", True),
        ):
            with self.subTest(words=words):
                told = self.ok("add", "claim", "fact", key, "--event", event, "--date", words, "--summary", "Seen")
                self.assertEqual(f"correct {told['id']} --date" in " ".join(told.get("not_taken", ())), not read, told)
        self.assertEqual(self.named({key: "Colin Quandary"})["copy"], set())

    def test_the_number_of_a_house_is_in_no_question_and_no_address(self):
        for born in ("1425 Elm Street, Cleveland, Ohio", "1425, Elm Street, Cleveland, Ohio"):
            self.setUp()
            with self.subTest(born=born):
                key, _ = self.father("--born", born, "--life", "unknown")
                self.assertIn("Is Colin Quandary still living?", self.asked())
                self.ok("answer", key, "--life", "deceased")
                address = self.ok("lookup", key, "--site", "familysearch")
                self.assertNotRegex(address, "14[0-9][0-9]")
                self.assertIn("Elm Street", address)

    def test_neither_is_a_grandparent_whose_child_has_no_year(self):
        key, _ = self.father("--life", "unknown")
        told = self.ok("answer", f"{key}-father", "--name", "Walter Tarrick", "--born", "1700", "--life", "unknown")
        self.assertEqual(self.named({told["person"]["id"]: "Walter Tarrick"})["copy"], set())

    def test_someone_who_really_has_died_is_researched(self):
        for said in (
            ("--died", "died 1902"),
            ("--died", "bur. 14 Mar 1887"),
            ("--born", "about 1830", "--life", "unknown"),
            ("--born", "between 1861 and 1871", "--life", "unknown"),
            ("--died", "after 1891"),
            ("--born", "1899, Cleveland, Ohio", "--died", "1960"),
        ):
            self.setUp()
            with self.subTest(said=said):
                self.ok("set", "P1", "--born", "1925, Cleveland, Ohio", "--life", "deceased")
                key, told = self.father(*said)
                self.assertNotIn("not_taken", told)
                self.assertEqual(self.named({key: "Colin Quandary"})["copy"], {key})
                self.assertIsNone(self.asked())
                self.assertRegex(self.ok("questions"), rf"(?m)^ready +({key}-father|P1-father)")
