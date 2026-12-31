"""Random work on one family, held against a ledger that is kept here and not by the program.

Hands edit tree.json, commands run and some are killed, readings are withdrawn and `restore` puts things back. The
ledger notes every claim when its review is accepted. After every step it is held against the case:

- a judged claim that was in the tree is in the tree, or listed as withdrawn as a whole row;
- of two links of one child that were judged from one record, neither stands alone;
- no claim is unjudged in the board's copy of the tree while it has a signed review and stands in the tree. A hand
  can type "confirmed" into any row, so this counts where `check` passes or the row is the one that was signed;
- whatever is refused prints a step, and the printed steps end in a case that passes `check`;
- a judged claim is as it was judged until a command names it: no hand edit lowers it, changes it or takes it out.

The seeds in the suite are fixed, and each of them found a fault before it was mended:

- 9 and 26: a judged claim was gone and not listed, after one of its readings had been withdrawn;
- 427 and 437: a claim stood on a signed review while the board's copy held it unjudged;
- 383: a loop and a broken tree at once, and every printed step was refused;
- 599: a link stood alone after the other one, which had no row left anywhere, was reopened;
- 2323: a link stood alone after a command made their record the copy of another one.

Those seven run with the hand edits and commands they were found with, so that each still walks the same way. Four
more seeds also write back tree.json as it was some steps ago, make every link uncertain, and import a file. On the
code before the last rule a confirmed link was uncertain after each of them, and `check` passed:

- 5017 and 5103: an older tree.json was written back;
- 5016: every link was made uncertain;
- 5074: both links of one child were lowered.

And after that rule, a command that took a link back did not say so where tree.json no longer showed it as judged:

- 11061: a hand had deleted the link;
- 11401: a hand had made every link uncertain.

More of them, from Kinsmith's folder: python3 -m tests.test_ledger FIRST LAST [STEPS]
"""

import copy
import json
import random
import re
import shlex
import shutil
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

from kinsmith import board, case, coverage
from tests.test_cli import run

GOOD = ("confirmed", "probable")
QUESTIONS = ("P1-father", "P1-mother", "P2-father", "P2-mother")
FILES = ("board.undo", "searches.jsonl", "tree.json")
STEPS = 30
TURNS = 12  # printed steps that are followed before the case has to pass `check`
PRINTED = re.compile(r"\./kinsmith ((?:withdraw|reopen|correct) .*?)(?:,|$| or )", re.M)
HANDS = "delete delete delete lower lower reject raise swap says cite copy_of name source person unread old both "
HANDS += "unlist twin"
MORE = " ago ago ago blank"  # an older file written back, and a file with every link made uncertain
READS = ("check", "next", "questions", "page", "packet", "take", "submit", "review", "release")  # they change no row


class Fault(AssertionError):
    """The case broke one of the rules."""


class Killed(BaseException):
    """Stands for the end of the process: nothing that tidies up may run after it."""


class Death:
    """Kills a command right after it wrote one of the case's files, as a power cut would."""

    def __init__(self):
        self.left, self.dead = 0, False
        self.write, self.undo = case.write, board.Board._undo

    def written(self, path, text):
        self.write(path, text)
        if self.left and path.name in FILES:
            self.left -= 1
            if not self.left:
                self.dead = True
                raise Killed()

    def patches(self):
        def undone(held, saved=None):
            if not self.dead:  # a dead process puts nothing back. The next command does
                self.undo(held, saved)

        return (
            mock.patch.object(case, "write", self.written),
            mock.patch.object(board, "write", self.written),
            mock.patch.object(board.Board, "_undo", undone),
            mock.patch.object(coverage, "DEFAULT", Path(__file__).parent / "records.json"),
        )


def family(folder):
    """Ada, her parents and her father's parents, every link confirmed from a register. S4 is a transcript of S1.

    Returns what the ledger says of them.
    """
    say = Ledger(folder, 0)
    run("new", str(folder), "--person", "Ada Quillfeather")
    say.must("answer", "tree-file", "--unknown")
    say.must("answer", "P1", "--born", "1889, Nether Sallow, England", "--life", "deceased")
    parents = (("Bram Quillfeather", "1860"), ("Odile Marrow", "1862"), ("Ned Quillfeather", "1830"))
    for question, (name, born) in zip(QUESTIONS, (*parents, ("Hester Kimber", "1832"))):
        say.must("answer", question, "--name", name, "--born", f"{born}, Nether Sallow, England", "--life", "deceased")
    for citation in ("baptisms 1889", "baptisms 1860", "marriages 1885"):
        say.must("add", "source", f"Nether Sallow {citation}")
    say.must("add", "source", "Transcript of the 1889 baptisms", "--copy-of", "S1")
    for claim, source in (("C1", "S1"), ("C2", "S4"), ("C3", "S2"), ("C4", "S2"), ("C1", "S3"), ("C2", "S3")):
        words = ("--where", "an entry", "--says", f"{claim} in {source}", "--access", "original")
        say.must("add", "reading", claim, source, *words)
    for question in QUESTIONS:
        say.accept(say.handed_in(question, sure=True))
    say.must("check")
    return say.judged


class Ledger:
    def __init__(self, folder, seed, kills=True, more=False):
        self.folder, self.dice, self.kills, self.more = Path(folder), random.Random(seed), kills, more
        self.death, self.count, self.step, self.trail = Death(), 100 * bool(seed), 0, []
        self.judged, self.passed, self.waiting, self.saved = {}, None, None, None
        self.code = self.out = self.said = None
        self.named, self.ages = set(), []  # what commands named since `check` last passed; tree.json after each step

    # Running commands

    def at(self, *args, kill=0):
        """Run one command. False if it was refused, None if it was killed."""
        self.death.left, self.death.dead = kill, False
        try:
            self.code, self.out, self.said = run("--case", str(self.folder), *map(str, args))
        except Killed:
            self.trail.append(f"KILLED {' '.join(map(str, args))}")
            self.named.add("any")  # it may have gone through, and nobody read what it took back
            return None
        finally:
            self.death.left, self.death.dead = 0, False
        self.trail.append(f"{' '.join(map(str, args))} -> {self.code} {self.said.strip()[:160]}")
        if not self.code and args[0] not in READS:  # `restore` names what it takes back, not what it puts back
            told = json.loads(self.out).get("taken_back", []) if args[0] == "restore" else [*map(str, args), self.out]
            self.named |= {found for text in told for found in re.findall(r"\bC\d+\b", text)}
        return not self.code

    def must(self, *args):
        if not self.at(*args):
            raise Fault(f"{args}: {self.said}")
        return json.loads(self.out) if self.out.startswith(("{", "[")) else self.out

    def tree(self):
        return json.loads((self.folder / "tree.json").read_text())

    def number(self):
        self.count += 1
        return self.count

    def on_board(self, *queries):
        with closing(sqlite3.connect(self.folder / "board.sqlite")) as db:
            return [db.execute(query).fetchall() for query in queries]

    def ready(self):
        (cards,) = self.on_board("SELECT data FROM card")
        return sorted(card["id"] for card in map(json.loads, (data for (data,) in cards)) if card["status"] == "ready")

    # A round of work on one question

    def handed_in(self, question, sure=False):
        """Take a question, judge its claims and have the packet passed. Returns it, or None if anything is refused."""
        agent = f"researcher-{self.number()}"
        if not self.at("take", question, "--agent", agent):
            return None
        card, tree, dice = json.loads(self.out), self.tree(), self.dice
        folder, rows = self.folder / "work" / card["folder"], {c["id"]: c for c in tree["claims"]}
        (folder / "research.md").write_text("# Notes\nLooked and compared.\n")
        votes, places = {}, set()
        for key in card["claims"]:
            row = rows[key]
            read = any(r["stance"] == "supports" and r["access"] in ("original", "copy") for r in row["evidence"])
            place = (row["person"], row.get("role"), row["kind"])
            if read and place not in places:
                rating = "confirmed" if sure else dice.choice(["confirmed"] * 5 + ["probable", "uncertain", "rejected"])
            else:
                rating = dice.choice(["uncertain", "rejected"]) if row["evidence"] else "uncertain"
            places |= {place} if rating == "confirmed" else set()
            votes[key] = {"rating": rating, "reason": "The entry names them."}
        (folder / "judgments.json").write_text(json.dumps(votes))
        sources, mark = [s["id"] for s in tree["sources"]], self.number()
        search = dict(json.loads((folder / "attempts.json").read_text())[0], query=f"q{mark}", locator=f"p. {mark}")
        search.update(scope="The register", read="original", finding="Read", check="Bram Pike, entry 12, was plain")
        search.update(alternative="none seen", limit="nothing outside", next="Try the census")
        search.update(result="found" if sources else "absent", sources=[dice.choice(sources)] if sources else [])
        (folder / "attempts.json").write_text(json.dumps([search]))
        if not self.at("submit", question, "--agent", agent):
            self.at("release", question, "--agent", agent, "--note", "It was refused")
            return None
        if not self.at("packet", question):
            return None
        packet = json.loads(self.out)
        read = [record["id"] for record in packet["records"]] or ["all"]
        reviewer = ("--agent", f"reviewer-{self.number()}", "--pass", "--fingerprint", packet["fingerprint"])
        return question if self.at("review", question, *reviewer, "--opened", *read, "--note", "Fits") else None

    def accept(self, question, kill=0):
        before = {c["id"]: c["review"] for c in self.tree()["claims"]}
        if not self.at("accept", question, kill=kill):
            return
        tree = self.tree()
        for claim in tree["claims"]:
            review = claim["review"]
            if review and review.get("task") == question and review != before.get(claim["id"]):
                self.note(tree, claim)

    def note(self, tree, claim):
        """Write into the ledger what this review judged: the row, who is in it, and the records it rests on."""
        copied = {s["id"]: s.get("copy_of") for s in tree["sources"]}
        people = {p["id"]: p["name"] for p in tree["people"]}

        def origin(key):
            met = set()
            while copied.get(key) and key not in met:
                met.add(key)
                key = copied[key]
            return key

        speaking = [r for r in claim["evidence"] if r["stance"] == "supports" and r["access"] != "testimony"]
        cited = {r["source"] for r in claim["evidence"]}
        self.judged[claim["id"]] = dict(
            step=self.step,
            row=copy.deepcopy(claim),
            child=claim["person"],
            records={origin(r["source"]) for r in speaking},
            names={key: people[key] for key in (claim["person"], claim.get("other")) if key},
            cited={s["id"]: (s["citation"], s.get("copy_of")) for s in tree["sources"] if s["id"] in cited},
        )

    # The rules

    def look(self):
        """Hold the case against the ledger. Returns whether `check` passes."""
        self.at("check")
        sound = not self.code
        self.no_review_without_its_copy(sound)
        if not sound:
            return False
        tree = self.tree()
        rows = {c["id"]: c for c in tree["claims"]}
        stand = {key for key, row in rows.items() if row["rating"] in GOOD}
        for key in sorted(stand):
            self.as_it_was_judged(tree, key, rows[key])
        was = self.passed
        if was:
            self.nothing_judged_is_lost(tree, rows, was)
            self.nothing_stands_alone(rows, stand, was)
            self.only_a_command_changes_what_was_judged(rows, was)
        self.passed = dict(stand=stand, step=self.step, rows=rows, judged=copy.deepcopy(self.judged))
        self.named = set()
        return True

    def no_review_without_its_copy(self, sound):
        """A link that stands in the tree on a signed review is judged in the board's copy too."""
        kept, signed = self.on_board(
            "SELECT data FROM kept WHERE name = 'tree.json'", "SELECT claim, hash FROM decision"
        )
        try:
            unjudged = {c["id"] for c in json.loads(kept[0][0])["claims"] if c["rating"] not in (*GOOD, "rejected")}
            stand = {(c["id"], case.digest(c)) for c in self.tree()["claims"] if c.get("rating") in GOOD}
        except (IndexError, KeyError, TypeError, ValueError, AttributeError):
            return  # no copy, or a tree that cannot be read: `check` says so
        held = {key for key, _ in signed} if sound else set()
        split = unjudged & {key for key, seal in stand if key in held or (key, seal) in signed}
        if split:
            raise Fault(f"{sorted(split)}: unjudged in the kept copy, with a signed review, and standing in the tree")

    def as_it_was_judged(self, tree, key, row):
        if key not in self.judged:
            raise Fault(f"{key} stands and no review of it was accepted")
        noted = self.judged[key]
        if row != noted["row"]:
            fields = sorted(f for f in {*row, *noted["row"]} if row.get(f) != noted["row"].get(f))
            raise Fault(f"{key} stands and is not what was judged: {fields}")
        people = {p["id"]: p["name"] for p in tree["people"]}
        sources = {s["id"]: (s["citation"], s.get("copy_of")) for s in tree["sources"]}
        for person, name in noted["names"].items():
            if people.get(person) != name:
                raise Fault(f"{key} stands though {person} was {name} and is {people.get(person)}")
        for source, words in noted["cited"].items():
            if sources.get(source) != words:
                raise Fault(f"{key} stands though {source} was {words} and is {sources.get(source)}")

    def nothing_judged_is_lost(self, tree, rows, was):
        whole = {gone["id"] for gone in tree.get("withdrawn", []) if "source" not in gone["was"]}
        for key in sorted(was["judged"].keys() & was["rows"].keys()):
            if key not in rows and key not in whole:
                raise Fault(f"{key} was judged, is gone and is not listed as withdrawn")

    def nothing_stands_alone(self, rows, stand, was):
        for fell in sorted(was["stand"] - stand):
            old = was["judged"][fell]
            for key in sorted(stand):
                noted = self.judged[key]
                both = rows[key]["kind"] == "parent" == was["rows"][fell]["kind"]
                same = noted["child"] == old["child"] and noted["records"] & old["records"]
                if both and same and noted["step"] <= was["step"]:
                    raise Fault(f"{fell} fell and {key} still stands on the same record {sorted(same)}")

    def only_a_command_changes_what_was_judged(self, rows, was):
        """Whatever was judged when `check` last passed is the same row now, or a command named it since.

        A command names a claim in what it is given or in what it prints, and `restore` in what it says it took back.
        """
        for key, old in sorted(was["rows"].items()):
            if old["rating"] in (*GOOD, "rejected") and rows.get(key) != old and not self.named & {"any", key}:
                now = rows[key]["rating"] if key in rows else "gone"
                raise Fault(f"{key} was {old['rating']} and is {now}, and no command named it")

    def put_right(self):
        """Do what is printed, and nothing else, until `check` passes."""
        for _ in range(TURNS):
            if self.at("check"):
                return
            told = self.said
            first = self.dice.random() < 0.6 or "reopen" not in told
            if first and self.at("restore"):
                continue
            if first:  # where `restore` refuses and prints the steps that settle it, those come first
                told = self.said if self.more and PRINTED.search(self.said) else f"{told}\n{self.said}"
            ways = [way for way in PRINTED.findall(told) if "--note" in way or way.startswith("correct")]
            if not ways:
                raise Fault(f"no step is printed: {told[:400]}")
            way = self.dice.choice(ways)
            self.at(*shlex.split(way.split(" --note")[0]), *(["--note", "n"] if "--note" in way else []))
        if not self.at("check"):
            raise Fault(f"the printed steps lead nowhere: {self.said[:400]}")

    # What happens to the case

    def by_hand(self):
        dice, tree, kind = self.dice, self.tree(), self.dice.choice((HANDS + MORE * self.more).split())
        claims, sources, people = tree["claims"], tree["sources"], tree["people"]
        links = [c for c in claims if c["kind"] == "parent"] or claims
        try:
            if kind == "delete":
                claims.remove(dice.choice(links))
            elif kind == "both":
                for claim in dice.sample(links, 2):
                    claims.remove(claim)
            elif kind == "lower":
                dice.choice(links).update(
                    rating="uncertain", reason="hand", **({"review": None} if dice.random() < 0.5 else {})
                )
            elif kind == "reject":
                dice.choice(links).update(rating="rejected", reason="hand")
            elif kind == "raise":
                dice.choice(links).update(rating=dice.choice(GOOD), reason="hand")
            elif kind == "swap":
                dice.choice(links)["other"] = dice.choice(people)["id"]
            elif kind == "says":
                dice.choice(dice.choice(links)["evidence"])["says"] = f"hand {self.number()}"
            elif kind == "cite":
                dice.choice(sources)["citation"] = f"hand {self.number()}"
            elif kind == "copy_of":
                copied, original = dice.sample(sources, 2)
                copied["copy_of"] = original["id"]
            elif kind == "name":
                dice.choice(people)["name"] = f"Hand Edit{self.number()}"
            elif kind == "source":
                gone = dice.choice(sources)
                sources.remove(gone)
                if dice.random() < 0.6:
                    for claim in claims:
                        claim["evidence"] = [r for r in claim["evidence"] if r["source"] != gone["id"]]
            elif kind == "person":
                gone = dice.choice(people[1:])
                people.remove(gone)
                if dice.random() < 0.6:
                    tree["claims"] = [c for c in claims if gone["id"] not in (c["person"], c.get("other"))]
            elif kind == "unread":
                dice.choice(links)["evidence"].pop()
            elif kind == "unlist":
                tree.pop("withdrawn", None)
            elif kind == "twin":
                claims.append(dict(copy.deepcopy(dice.choice(links)), id=f"C{80 + self.number()}"))
            elif kind == "ago":
                tree = json.loads(self.ages[-dice.randint(1, min(12, len(self.ages)))])
            elif kind == "blank":
                for claim in claims:
                    claim.update(rating="uncertain", review=None)
            elif self.saved:
                tree = json.loads(self.saved)
        except (IndexError, ValueError, KeyError):
            return  # there is nothing of that kind to edit
        self.trail.append(f"BY HAND {kind}")
        (self.folder / "tree.json").write_text(json.dumps(tree))

    def command(self):
        dice, tree, mark = self.dice, self.tree(), self.number()
        claims = [c["id"] for c in tree["claims"]] or ["C1"]
        sources = [s["id"] for s in tree["sources"]] or ["S1"]
        people = [p["id"] for p in tree["people"]]
        claim, source = dice.choice(claims), dice.choice(sources)
        readings = len(next((c["evidence"] for c in tree["claims"] if c["id"] == claim), ()))
        said = ("--where", "w", "--says", f"said {mark}", "--access")
        ways = [
            ("withdraw", claim, "--note", "n"),
            ("withdraw", source, "--note", "n"),
            ("withdraw", claim, "--reading", dice.randint(1, max(1, readings)), "--note", "n"),
            ("withdraw", claim, "--reading", dice.randint(1, max(1, readings)), "--note", "n"),
            ("reopen", claim, "--note", "n"),
            ("reopen", dice.choice(QUESTIONS), "--note", "n"),
            ("correct", claim, "--summary", f"Summary {mark}"),
            ("correct", source, "--citation", f"Citation {mark}"),
            ("correct", source, "--copy-of", dice.choice(sources)),
            ("correct", claim, "--reading", "1", "--says", f"better {mark}"),
            ("set", dice.choice(people), "--name", f"New Name{mark}"),
            ("set", dice.choice(people), "--alias", f"Alias{mark}"),
            ("set", dice.choice(people), "--life", dice.choice(["deceased", "deceased", "unknown", "living"])),
            ("add", "reading", claim, source, *said, dice.choice(["original", "copy"])),
            ("add", "reading", claim, source, *said, "copy", "--stance", "contradicts"),
            ("add", "source", f"Source {mark}"),
            ("add", "person", f"Per Son{mark}", "--life", "deceased"),
        ]
        new = ("add", "parent", dice.choice(people), f"Per Son{mark}", "--life", "deceased", "--source", source, *said)
        ways.append((*new, dice.choice(["copy", "testimony"]), "--role", dice.choice(["father", "mother"])))
        links = (("P2", "P1", "father"), ("P3", "P1", "mother"), ("P4", "P1", "father"), ("P5", "P2", "mother"))
        links += (("P1", dice.choice(people), "father"), ("P1", dice.choice(people), "mother"))
        links += (("P2", dice.choice(people), "father"),)
        ways += [
            ("add", "claim", "parent", child, parent, "--role", role, "--summary", f"x{mark}")
            for child, parent, role in links
        ]
        if self.more and dice.random() < 0.06:
            ways = [("import", self.file(tree), "--as", "I1", *(["--add"] if dice.random() < 0.8 else []))]
        self.at(*dice.choice(ways), kill=self.kill())

    def file(self, tree):
        """A family tree file with two people of the case as a child and a parent."""
        child, parent = self.dice.sample(tree["people"], 2)
        lines = ["0 HEAD", "1 GEDC", "2 VERS 5.5.1", "1 CHAR UTF-8"]
        for key, person, family in (("I1", child, "1 FAMC @F1@"), ("I2", parent, "1 FAMS @F1@")):
            *first, last = person["name"].split() if " " in person["name"] else (person["name"], "Pike")
            lines += [f"0 @{key}@ INDI", f"1 NAME {' '.join(first)} /{last}/", "1 SEX M", "1 DEAT Y", family]
        lines += ["0 @F1@ FAM", "1 HUSB @I2@", "1 CHIL @I1@", "0 TRLR"]
        path = self.folder.parent / f"file-{self.number()}.ged"
        path.write_text("\n".join(lines) + "\n")
        return path

    def kill(self):
        return self.dice.randint(1, 3) if self.kills and self.dice.random() < 0.2 else 0

    def go(self, steps=STEPS):
        dice = self.dice
        self.look()
        for self.step in range(1, steps + 1):
            turn = dice.random()
            if self.passed and dice.random() < 0.1:
                self.saved = json.dumps(self.tree())
            if turn < 0.28:
                self.by_hand()
            elif turn < 0.62:
                self.command()
            elif turn < 0.74 and not self.waiting:
                ready = self.ready()
                self.waiting = self.handed_in(dice.choice(ready)) if ready else None
            elif turn < 0.80 and self.waiting:
                self.accept(self.waiting, self.kill())
                self.waiting = None
            elif turn < 0.88:
                self.put_right()
            elif turn < 0.92:
                self.at("restore", kill=self.kill())
            else:
                ready = self.ready()
                question = self.handed_in(dice.choice(ready)) if ready and not self.waiting else None
                if question:
                    self.accept(question)
            self.look()
            self.ages.append((self.folder / "tree.json").read_text())
        self.put_right()
        self.look()


class Cases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.temp = Path(temp.name)
        for patch in Death().patches()[3:]:
            patch.start()
            cls.addClassCleanup(patch.stop)
        cls.judged = family(cls.temp / "family")

    def played(self, seed, steps=STEPS, kills=True, more=False):
        """One run. Returns the ledger, with the fault it met or None."""
        folder = self.temp / f"case-{seed}"
        shutil.copytree(self.temp / "family", folder)
        ledger = Ledger(folder, seed, kills, more)
        ledger.judged = copy.deepcopy(self.judged)
        patches = ledger.death.patches()[:3]
        try:
            for patch in patches:
                patch.start()
            ledger.go(steps)
            ledger.fault = None
        except Fault as fault:
            ledger.fault = fault
        finally:
            for patch in patches:
                patch.stop()
            shutil.rmtree(folder)
        return ledger


class EveryRule(Cases):
    SEEDS = (9, 26, 383, 427, 437, 599, 2323)
    MORE = (5016, 5017, 5074, 5103, 11061, 11401)

    def test_random_work_breaks_none_of_the_rules(self):
        for seed in self.SEEDS + self.MORE:
            with self.subTest(seed=seed):
                ledger = self.played(seed, more=seed in self.MORE)
                self.assertIsNone(ledger.fault, "\n".join(ledger.trail[-40:]))


def main(first, last, steps=STEPS):
    """More runs with other seeds, from the command line."""
    cases = Cases()
    Cases.setUpClass()
    faults = {}
    try:
        for seed in range(first, last):
            ledger = cases.played(seed, steps, more=True)
            if ledger.fault:
                kind = re.sub(r"\b[CSPR]\d+\b", "_", str(ledger.fault))[:70]
                faults.setdefault(kind, []).append(seed)
                print(seed, ledger.fault, flush=True)
    finally:
        Cases.doClassCleanups()
    print(f"{last - first} runs of {steps} steps, {sum(map(len, faults.values()))} with a fault")
    for kind, seeds in sorted(faults.items()):
        print(f"  {len(seeds):4} {kind}: seeds {seeds[:12]}")
    return 1 if faults else 0


if __name__ == "__main__":
    sys.exit(main(*map(int, sys.argv[1:])))
