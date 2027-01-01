"""Play the whole process on an invented family, using the same commands a person would type.

Each step says what should happen and then checks that it did. Any surprise fails the demo. Only the parts of
the story are printed, with a count each, unless every step is asked for. A step that fails is always printed.
"""

import contextlib
import io
import json
import shlex
import sys
import tempfile
import textwrap
from collections import Counter
from pathlib import Path

from .board import Board
from .case import START, Case, new_entries, require, write

SEARCH = dict(
    alternative="Another family of this name. None seen in what was read",
    limit="Neighbouring parishes not read",
    next="A new name, place or year",
)
# What the invented records already say, for the question the demo only finishes at the end.
ENTRY = dict(
    query="Quillfeather",
    scope="Nether Sallow parish register, baptisms 1862-1863",
    finding="Entry 5 names Bram, son of Tobias and Wenna, of the mill",
    sources=["S3"],
)
HELD = {"P2-mother": {"baptism": ENTRY}}
SAY = {"P2-mother": {"C5": "The baptism names her as the mother.", "C13": "It gives the mill as their home."}}


def _words(args):
    """A command may be given in one string, as it is typed."""
    return shlex.split(args[0]) if len(args) == 1 else args


class Player:
    def __init__(self, folder, steps=False):
        self.folder, self.failed, self.count = Path(folder), 0, 0
        self.steps, self.part, self.before = steps, "", 0

    def start(self, title):
        """Begin a part of the story."""
        self.end()
        self.part, self.before = title, self.count
        if self.steps:
            print(f"\n{title}")

    def end(self):
        if self.part and not self.steps:
            print(f"  {self.part:<62}{self.count - self.before:>3} steps")
        self.part = ""

    def report(self, good, text, *detail):
        """Count one step. Print it if every step was asked for, or if it did not do what it should."""
        self.count += 1
        self.failed += not good
        if good and not self.steps:
            return
        if not self.steps:
            print(f"\n{self.part}:")
        print(f"{'ok    ' if good else 'FAILED'} {text}")
        for more in detail:
            print("         " + more.replace("\n", "\n         "))

    def run(self, *args):
        from .cli import main

        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = main(list(args) if args[0] == "new" else ["--case", str(self.folder), *args])
            except SystemExit as stop:  # argparse rejected the command
                code = stop.code
        return code, out.getvalue(), err.getvalue().strip()

    def step(self, text, *args, refused=None, expect=""):
        """`refused` holds words the refusal must contain. Without it the command must succeed."""
        args = _words(args)
        code, out, err = self.run(*args)
        good = (code == 1 and refused in err) if refused else (code == 0 and expect in out)
        typed = "$ kinsmith " + " ".join(shlex.quote(a) if len(a) < 60 else "..." for a in args)
        self.report(good, text, typed, *([err or out] if refused or not good else []))
        return json.loads(out) if good and out.startswith(("{", "[")) else out if good else None

    def quiet(self, *args):
        """A command the step before has already explained. A failure still counts."""
        args = _words(args)
        code, out, err = self.run(*args)
        if code:
            self.same(f"kinsmith {' '.join(args)}", err, "")
        return json.loads(out) if not code and out.startswith(("{", "[")) else None

    def same(self, text, got, wanted):
        self.report(got == wanted, text, *([] if got == wanted else [f"got {got}"]))

    def rows(self, card):
        return json.loads((self.folder / "work" / card["folder"] / "attempts.json").read_text(encoding="utf-8"))

    def research(self, card, ratings, rows=None, **search):
        """Fill in the work folder, as a researcher would. Without `rows`, one search is filled in."""
        if not card:
            return  # the step before this one failed and has already been reported
        folder = self.folder / "work" / card["folder"]
        if rows is None:
            rows = self.rows(card)
            wanted = next((r for r in rows if r["record"] == search.get("record")), rows[0])
            wanted.update(SEARCH, read="original", result="found", check="", spellings=[], sources=[])
            wanted.update(search)
        write(folder / "attempts.json", json.dumps(rows, indent=2))
        write(
            folder / "judgments.json",
            json.dumps({k: {"rating": r, "reason": w} for k, (r, w) in ratings.items()}, indent=2),
        )
        write(
            folder / "research.md",
            f"# {card['title']}\n\n" + "".join(f"{k}: {w}\n" for k, (r, w) in ratings.items()) + "Read in full.\n",
        )

    def nothing_found(self, card):
        """Search every row laid out. Only a record the case already holds is found."""
        rows, held = self.rows(card), HELD.get(card["id"], {})
        said = json.loads((START / "demo" / "searches.json").read_text(encoding="utf-8"))[card["id"].split("-")[0]]
        for row in rows:
            row.update(SEARCH, read="original", next=said["next"], locator="Every page of those years")
            if row["record"] in held:
                row.update(held[row["record"]], result="found")
                continue
            row.update(dict({"result": "absent"}, **said[row["record"]]))
        self.research(card, {key: ("confirmed", why) for key, why in SAY.get(card["id"], {}).items()}, rows=rows)

    def finish(self, step):
        """Do one step that `next` asked for, as the agents would."""
        task = step["question"]
        if step["do"] == "research":
            card = self.quiet("take", task, "--agent", step["agent"])
            if card:
                self.nothing_found(card)
                self.quiet("submit", task, "--agent", step["agent"])
        elif step["do"] == "review":
            seen = self.quiet(f'packet "{task}"') or {}
            opened = [record["id"] for record in seen.get("records", ())] or ["The pages listed"]
            said = ("--fingerprint", seen.get("fingerprint", ""), "--opened", *opened)
            note = "The ratings claim no more than the pages show"
            self.quiet("review", task, "--agent", step["agent"], "--pass", *said, "--note", note)
        else:
            self.quiet(f'accept "{task}"')


def play(folder=None, steps=False):
    folder = Path(folder) if folder else Path(tempfile.mkdtemp(prefix="kinsmith-demo-")) / "quillfeather"
    require(
        not folder.exists() or (folder.is_dir() and not any(folder.iterdir())),
        f"{folder} is not empty. Choose a new folder",
    )
    p = Player(folder, steps)
    if not steps:
        print()
    p.start("From nothing")
    p.step("A new case starts in an empty folder", "new", str(folder), "--person", "Ada Quillfeather")
    if p.failed:
        return 1
    Board(Case(folder)).play_the_demo()
    _interview(p)
    _records_turn_up(p)
    _one_question(p)
    _rivals(p)
    _what_the_log_insists_on(p)
    _the_owner(p)
    _likely(p)
    _stopping(p)
    _cheating(p)
    _a_story(p)
    _more_stories(p)
    page = _result(p)
    _to_the_end(p)
    p.end()
    print(
        f"\n{p.count - p.failed} of {p.count} steps did what they should."
        + (" SOMETHING IS WRONG." if p.failed else "")
    )
    if page:
        print(_now(folder))
    print('Start your own:  scripts/kinsmith new FOLDER --person "FULL NAME"')
    if page:  # last, because the page is what there is to see
        how = " Cmd or Ctrl and click, or paste it into your browser" if sys.stdout.isatty() else ""
        print(f"\nYour family page{'.' if how else ''}{how}:")
        print(Path(page).as_uri())
    return int(bool(p.failed))


def _interview(p):
    p.step("It passes its checks with nothing in it", "check", expect="0 searches logged")
    p.step("It already knows what to ask", "questions", expect="Who was the father of Ada Quillfeather?")
    p.step("First a question for the owner, about the starting person", "next", expect='"P1"')
    p.step("Ada has died", "answer P1 --life deceased")
    p.step("Then her parents, one at a time", "next", expect='"P1-father"')
    p.step(
        "One answer adds the person and the family's word for the link",
        'answer P1-father --name "Bram Quillfeather" --born "about 1860, England" --life deceased',
        expect='"family"',
    )
    p.step(
        "Saying it again corrects it",
        'answer P1-father --born "1862, Nether Sallow, England"',
        expect="1862, Nether Sallow",
    )
    p.step("I don't know is an answer", "answer P1-mother --unknown")
    p.step("After the first names it asks for papers at home", "next", expect='"tree-file"')
    p.step("There are none", "answer tree-file --unknown")
    p.step("Then Bram's parents, the grandparents", "next", expect='"P2-father"')
    p.quiet("answer P2-father --unknown")
    p.quiet("answer P2-mother --unknown")
    text = "Nothing is asked twice or past the grandparents, so an agent looks up what is published"
    p.step(text, "next", expect='"surveyor-1"')
    p.step("Each question shows how many lines of ancestors run through it", "questions", expect="1 line]")
    p.quiet("survey --agent surveyor-1")
    done = "Two printed histories. Neither names this family"
    p.step("It says what it looked at, and proves nothing", f'survey --agent surveyor-1 --done "{done}"')
    step = p.step("Now there is research, for a new agent", "next", expect='"researcher-1"') or {"steps": [{}]}
    key = step["steps"][0].get("question", "")
    p.step("It fetches its own brief", f'brief "{key}" --agent researcher-1', expect=f"take {key}")
    p.quiet("set P1 --life living")
    asked = p.run("questions")[1]
    ready = [line.split()[1] for line in asked.splitlines() if line.startswith("ready")]
    p.same("Nobody living is researched", {q.split("-")[0] for q in ready}, {"P2"})
    p.same("The list says why that line ends", "Ada Quillfeather is living, so only the family" in asked, True)
    p.quiet("set P1 --life deceased")


def _records_turn_up(p):
    for page in sorted((START / "demo" / "documents").iterdir()):
        write(p.folder / "documents" / page.name, page.read_bytes())
    Case(p.folder).write_tree(json.loads((START / "demo" / "tree.json").read_text(encoding="utf-8")))
    p.start("An invented family: 8 people, 17 records, 5 photos, 22 claims")
    p.step("The tree is valid and nothing in it counts as settled", "check", expect="0 settled by a separate review")
    hits = (
        p.step(
            "Search finds the shoemaker in three records, and counts the index as a copy",
            "search bram shoemaker --layer reading",
        )
        or []
    )
    p.same(
        "His daughter's baptism, his father's will and her passenger list",
        sorted(h["origin"] for h in hits),
        ["S1", "S4", "S7"],
    )


def _one_question(p):
    p.start("One question from start to finish")
    card = p.step(
        "The link that most lines depend on is handed out first", "take --agent researcher-1", expect='"P1-father"'
    )
    p.step(
        "Nobody else can work from the same baptism at the same time",
        "take P1-mother --agent researcher-2",
        refused="in use by researcher-1",
    )
    p.step("Empty work is not accepted", "submit P1-father --agent researcher-1", refused="no notes yet")
    votes = {
        "C1": ("confirmed", "The baptism names Bram as her father. The index is a copy, so this rests on one record.")
    }
    found = dict(
        record="baptism",
        query="Quillfeather 1889",
        scope="Nether Sallow baptisms, January to June 1889",
        locator="entries 9 to 20",
        finding="Entry 14 names Ada, daughter of Bram and Odile",
        sources=["S1", "S2"],
    )
    submit = "submit P1-father --agent researcher-1"
    for text, broken, message in (
        ("Nothing is absent without a known entry that could be seen", {"result": "absent"}, "absent needs a check"),
        (
            "An index needs more than one spelling before a name is absent from it",
            {"result": "absent", "read": "index", "check": "Tarrow was there", "spellings": ["Quillfeather"]},
            "at least two spellings",
        ),
        ("Blocked needs the other copies that were tried", {"result": "blocked"}, "blocked needs a check"),
        ("Found needs a source", {"sources": []}, "found needs at least one source"),
    ):
        p.research(card, votes, **dict(found, **broken))
        p.step(text, submit, refused=message)
    p.research(card, votes, **found)
    p.step("The first search in an empty log can be submitted", submit)
    p.step("It cannot be accepted without a review", "accept P1-father", refused="needs a separate review")
    seal = (p.step("A reviewer reads the packet and its fingerprint", "packet P1-father") or {}).get("fingerprint", "")

    def review(agent):
        return (
            f'review P1-father --agent {agent} --pass --fingerprint "{seal}" --opened S1 '
            '--note "Names and roles agree with entry 14"'
        )

    p.step("The author cannot approve it", review("Researcher-1"), refused="separate reviewer")
    p.step("The coordinator cannot approve it", review("coordinator"), refused="separate reviewer")
    notes = p.folder / "work" / (card or {}).get("folder", "") / "research.md"
    with changed(notes, lambda text: text + "\nOne small addition.\n"):
        p.step(
            "Work that changed after it was handed in cannot be approved",
            review("reviewer-1"),
            refused="changed after",
        )
    p.step("A separate reviewer approves the exact files", review("reviewer-1"))
    p.step("Acceptance updates the tree and the search log", "accept P1-father", expect='"done"')
    p.step("One claim is now settled", "check", expect="1 settled by a separate review, 1 search logged")


def _rivals(p):
    p.start("Two men with the same name")
    card = p.step("Rival fathers are one question", "take P2-father --agent researcher-2", expect='"C4"')
    p.research(
        card,
        {
            "C3": (
                "confirmed",
                "The miller's will calls Bram, shoemaker in Nether Sallow, his son. The baptism gives the "
                "family's home as the mill.",
            ),
            "C4": (
                "rejected",
                "The carter was buried on 20 January 1860, and Bram was born two years later, on 28 January 1862. The "
                "miller's will calls Bram his son.",
            ),
            "C12": ("confirmed", "The clerk wrote the day of birth into the entry of the baptism."),
            "C16": ("probable", "The entry of his burial gives his age as 60."),
            "C17": ("confirmed", "The entry calls him the miller, of the mill."),
            "C18": ("probable", "The entry of his burial gives his age as 40."),
            "C22": ("confirmed", "The entry calls him the carter, two years before the birth."),
        },
        record="baptism",
        query="Tobias Quillfeather",
        scope="Nether Sallow burials 1855-1865 and 1885-1895, and wills 1885-1895",
        locator="burials 1860 entry 2, burials 1891 entry 3; will clause 2",
        finding="The carter was buried in 1860 and the miller in 1891. The miller's will names his son Bram",
        sources=["S3", "S4", "S5", "S22"],
    )
    p.step("Both are judged together", "submit P2-father --agent researcher-2")
    seal = (p.step("The reviewer reads them together", "packet P2-father") or {}).get("fingerprint", "")
    p.step(
        "The reviewer approves",
        f'review P2-father --agent reviewer-1 --pass --fingerprint "{seal}" --opened S3 S4 S5 S22 '
        '--note "The carter was buried two years before the birth, and the will names the son"',
    )
    p.step("One is confirmed and the other is ruled out", "accept P2-father", expect='"done"')


def _what_the_log_insists_on(p):
    p.start("A fact judged along with a question, then what comes next")
    fact = p.step(
        "A fact found on the way is judged with the question it belongs to",
        'add claim fact P3 --event residence --date 1889 --place "Nether Sallow, England" '
        '--summary "Odile lived in Nether Sallow" --with P1-mother',
    )
    odile = (fact or {}).get("id", "C23")
    p.quiet(f'add reading {odile} S1 --where "entry 14" --says "and Odile, late Marrowby" --access original')
    text = "It is judged with the mother, like Ada's marriage, which names her too"
    card = p.step(text, "take P1-mother --agent researcher-3", expect=f'"{odile}"')
    p.research(
        card,
        {
            "C2": ("confirmed", "The baptism names Odile, late Marrowby, and so does the entry of Ada's marriage."),
            "C6": (
                "confirmed",
                "The list of the Aldermere names her father and her village, and her card was posted in New York the "
                "day after. The Thornmere left without her.",
            ),
            "C7": ("confirmed", "The entry names both her parents and Nether Sallow, so this is the same Ada."),
            "C8": (
                "confirmed",
                "The newspaper has them leave and come home. The card and the photograph have them there.",
            ),
            "C9": (
                "confirmed",
                "The jeweler wrote down whose watch it was. That it is the one in the will, nobody says.",
            ),
            "C10": ("probable", "The town's newspaper says so that week. No entry of her death was read."),
            "C11": ("probable", "Only the newspaper says so, nine years later."),
            "C19": ("probable", "The entry of the marriage gives his age as 30."),
            "C20": ("confirmed", "The clerk wrote the day of birth into the entry of the baptism, as in 1862."),
            "C21": ("confirmed", "The list names him as her nearest relative there, and her card went to him there."),
            odile: ("uncertain", "Only the baptism places her there."),
        },
        record="baptism",
        query="Odile Marrowby",
        scope="Nether Sallow baptisms 1889 and Harrow Bend marriages 1914",
        locator="entry 14 again, and entry 22",
        finding="Both entries name Odile as the mother",
        sources=["S1", "S8"],
    )
    p.step("It is handed in", "submit P1-mother --agent researcher-3")
    step = p.step("A review comes before any new research", "next", expect='"review"') or {"steps": [{}]}
    p.finish(dict(step["steps"][0], do="review"))
    p.step("Once passed, the next step is to accept it", "next", expect='"accept"')
    p.step("It is accepted", "accept P1-mother", expect='"done"')


def _the_owner(p):
    p.start("What only the owner can do")
    p.step(
        "An agent asks for a page only the owner can open",
        'need add --question P3-father --kind open --what "The birth entry for Odile Marrowby" '
        '--why "The site needs a sign-in" --url https://example.org/births',
    )
    p.step("It is listed in plain words", "needs", expect="The site needs a sign-in")
    p.step(
        "Its question waits and is not handed out",
        "take P3-father --agent researcher-4",
        refused="P3-father is waiting",
    )
    p.step("The owner passes on it", "need skip 1")
    p.step("The question is free again", "questions", expect="ready        P3-father")


def _likely(p):
    """Odile's own birth entry was not read, so what an aunt's marriage says of her father is as good as it gets."""
    p.start("A link that is likely, and why it is no more than that")
    text = "Without that entry there is the aunt's marriage, which names her own father"
    card = p.step(text, "take P3-father --agent researcher-4", expect='"C14"')
    p.research(
        card,
        {
            "C14": (
                "probable",
                "Ada's aunt Hester was born a Marrowby, as was Ada's mother Odile, so they were most likely sisters. "
                "Hester's marriage names her father. Odile's own birth entry, which would settle it, was not opened.",
            ),
            "C15": ("probable", "His daughter Hester was born there."),
        },
        record="other",
        query="Hester Marrowby",
        scope="Harrow Bend marriages 1893",
        locator="entry 4",
        finding="Hester Marrowby, who married Amos Dunmore, was the daughter of Jory Marrowby",
        next="Odile's own birth entry, which would name her father",
        sources=["S21"],
    )
    p.step("It is handed in as probable", "submit P3-father --agent researcher-4")
    p.finish(dict(do="review", question="P3-father", agent="reviewer-1"))
    text = "A second agent agrees. It stays open, because three kinds of record are still to be searched"
    p.step(text, "accept P3-father", expect='"ready"')


def _stopping(p):
    p.start("A branch that stops, and says why")
    card = p.step("A researcher takes it", "take P3-mother --agent researcher-4")
    rows = p.rows(card) if card else []
    p.same(
        "The work folder lists the records left to try",
        [r["record"] for r in rows],
        ["civil-birth", "baptism", "census-child"],
    )
    if card:
        p.nothing_found(card)
    p.step("Nothing is found, and one record could not be opened", "submit P3-mother --agent researcher-4")
    step = p.step("A reviewer is named", "next", expect='"review"') or {"steps": [{}]}
    p.finish(dict(step["steps"][0], do="review"))
    p.step("The branch stops and says why", "accept P3-mother", expect="2 had nothing, 1 could not be opened")
    p.step("The plan shows what was tried", "plan P3-mother", expect="nothing there")


def _cheating(p):
    p.start("Trying to get round it")

    def promote(text):
        tree = json.loads(text)
        next(c for c in tree["claims"] if c["id"] == "C5").update(rating="confirmed", reason="Obviously")
        return json.dumps(tree)

    with changed(p.folder / "tree.json", promote):
        p.step("A rating raised by hand is caught", "check", refused="C5: rated confirmed without a signed review")

    def rewrite(text):
        rows = [json.loads(x) for x in text.splitlines()]
        added = ("id", "date", "task", "packet", "previous", "hash", "named")
        tree, fresh = Case(p.folder).tree(), []
        for row in rows:
            plain = {k: v for k, v in row.items() if k not in added}
            fresh += new_entries(
                fresh, [dict(plain, limit="Everything was read")], tree, row["task"], row["packet"], row["date"]
            )
        return "".join(json.dumps(x) + "\n" for x in fresh)

    with changed(p.folder / "searches.jsonl", rewrite):
        p.step(
            "A rewritten search log is caught, even with fresh fingerprints",
            "check",
            refused="searches.jsonl: does not match",
        )
    letter = p.folder / "documents" / "letter.txt"
    write(letter, "Ada was born at the mill\n")
    p.step("A saved document is fingerprinted", 'add source "A family letter" --file documents/letter.txt')
    with changed(letter, lambda text: text.replace("mill", "manor")):
        p.step("A document changed afterwards is caught", "check", refused="has changed since it was saved")
        text = "And no family tree file is written until it is put right"
        p.step(text, "export", str(p.folder / "tree.ged"), refused="has changed since it was saved")
    p.step("With both put back, the case is sound", "check", expect="20 settled by a separate review")


def _a_story(p):
    p.start("A story that rests on the records")
    told = _story("two-men")
    step = p.step("The owner wants one about Bram", "next --story P2", expect='"writer-1"') or {"steps": [{}]}
    p.quiet("brief", "P2", "--agent", step["steps"][0].get("agent", ""))
    found = p.step("A writer gets all that may be used, and how sure it is", "story start P2 --agent writer-1") or {}
    file = p.folder / found.get("file", "work/none.json")
    submit = "story submit T1 --agent writer-1"

    def one(text, **under):
        """The story with another second sentence."""
        first = [told["paragraphs"][0][0], dict({"text": text, "claims": [], "readings": []}, **under)]
        write(file, json.dumps(dict(told, paragraphs=[first, told["paragraphs"][1]])))

    burial = told["paragraphs"][0][0]["readings"]
    one("He left four children.", readings=burial)
    p.step("A number that no record under it gives is refused", submit, refused="1.2: 'four'")
    one("The carter was Bram's father.", claims=["C4"])
    p.step("What was ruled out carries no sentence", submit, refused="C4 was ruled out")
    one("He was a proud man, and a friend of Silas Tarrow.", readings=burial)
    p.step("A feeling and a new name are pointed at", submit, refused="Silas and Tarrow")
    write(file, json.dumps(told))
    p.step("With every sentence on a record it can be handed in", submit, expect='"written"')
    p.step("The writer cannot approve it", "story review T1 --agent writer-1", refused="separate reviewer")
    p.step("A reviewer gets each sentence beside what it rests on", "story review T1 --agent reviewer-1", expect="S5")
    p.step(
        "The reviewer opens the records and passes it",
        'story review T1 --agent reviewer-1 --pass --opened S1 S3 S4 S5 S15 --note "Each sentence is in the pages"',
        expect='"approved"',
    )
    with changed(p.folder / "stories.json", lambda text: text.replace("a carter", "a drunken carter")):
        p.step("Changed by hand, it is off the page until somebody looks", "story list", expect='"to review again"')


def _story(name):
    return json.loads((START / "demo" / "stories" / f"{name}.json").read_text(encoding="utf-8"))


def _more_stories(p):
    p.start("Three about Ada: a crossing, a road trip and a watch")
    for number, (name, text) in enumerate(
        (
            ("crossing", "In 1911 she is on the lists of two ships"),
            ("road-trip", "In 1926 she mends a tire on the way to Yellowstone"),
            ("watch", "In 1931 she has her grandfather's watch mended, or one like it"),
        ),
        2,
    ):
        told, writer, reviewer = _story(name), f"writer-{number}", f"reviewer-{number}"
        found = p.quiet("story", "start", told["people"][0], "--agent", writer) or {}
        write(p.folder / found.get("file", "work/none.json"), json.dumps(told))
        p.step(text, "story", "submit", f"T{number}", "--agent", writer, expect='"written"')
        seen = p.quiet("story", "review", f"T{number}", "--agent", reviewer) or {}
        opened = [source["id"] for source in seen.get("sources", ())]
        said = ("--pass", "--opened", *opened, "--note", "Each sentence is in the pages")
        p.step(
            "Read against the records", "story", "review", f"T{number}", "--agent", reviewer, *said, expect='"approved"'
        )


def _result(p):
    p.start("The result")
    built = str(p.step("The family page is built", "page", expect="Built ") or "")
    _for_relatives(p)
    p.step("The next question is ready", "questions", expect="Was Wenna Quillfeather the mother of Bram Quillfeather?")
    return built.strip()[len("Built ") :]


def _for_relatives(p):
    """Strangers can be made out on two of the old photographs. The owner looks and names them, as with any picture."""
    recent, photos = [f"S{n}" for n in range(9, 15)], [f"S{n}" for n in range(15, 20)]
    with tempfile.TemporaryDirectory() as temp:
        without, along = Path(temp).resolve() / "without", Path(temp).resolve() / "along"
        text = "A copy for relatives has no picture that its owner has not named"
        p.step(text, "page", "--share", str(without), "--with", *recent, expect="Left out the pictures from")
        text = "The owner looks at each of the five old photographs and names them"
        p.step(text, "page", "--share", str(along), "--with", *recent, "--pictures", *photos, expect="Wrote a copy")
        found = [len(list(folder.glob("pictures/*"))) for folder in (without, along)]
        p.same("Then they go along, and not before", found, [0, 5])


def _to_the_end(p):
    p.start("To the end")
    held = (p.quiet("next --parallel 6") or {}).get("steps", [])
    for step in held:
        p.quiet("take", step["question"], "--agent", step["agent"])
    text = "With all the free work in hand, it says wait and who holds what"
    p.step(text, "next --parallel 6", expect='"wait"')
    for step in held:
        p.quiet("release", step["question"], "--agent", step["agent"], "--note", "Handing back for the demo")
    for _ in range(100):
        found = p.quiet("next --parallel 3")
        if not found or found["steps"][0]["do"] not in ("research", "review", "accept"):
            break
        for step in found["steps"]:
            p.finish(step)
    p.step("It offers one more story, and the owner says that these are enough", "story skip")
    summary = p.step("Every branch is followed until nothing is left to try", "next", expect='"done"')
    stopped = summary["steps"][0]["stopped"] if summary else []
    p.same("Every branch that stopped says why", bool(stopped) and all(s["reason"] for s in stopped), True)
    for row in stopped[:3] if p.steps else []:
        print(f"         {row['question']}: {row['reason']}")


def _now(folder):
    """What the page holds at the end: how sure the links are, what is missing, and the stories by name."""
    data = json.loads((folder / "site" / "data.js").read_text(encoding="utf-8").split("=", 1)[1].rstrip(" ;\n"))
    sure = Counter(line["rating"] for line in data["lines"])
    gaps = sum(row["status"] == "blocked" for row in data["questions"])
    titles = [story["title"].replace(" ", "\u00a0") for story in reversed(data["stories"])]  # none is broken in two
    said = (
        f"There now: {sure['confirmed']} links confirmed, {sure['probable']} only probable, {gaps} gaps, each with "
        f"its reason, and {len(titles)} stories: {', '.join(titles)}."
    )
    return textwrap.fill(said, 88).replace("\u00a0", " ")


@contextlib.contextmanager
def changed(path, edit):
    """Change a file, then put it back exactly as it was."""
    before = path.read_text(encoding="utf-8")
    write(path, edit(before))
    try:
        yield
    finally:
        write(path, before)
