"""Command line. Every command works on one case folder on this computer."""

import argparse
import difflib
import functools
import json
import os
import shlex
import shutil
import sqlite3
import sys
import textwrap
from datetime import date
from pathlib import Path

from . import (
    __version__,
    approval,
    archives,
    coverage,
    fetch,
    gedcom,
    index,
    interview,
    look,
    privacy,
    report,
    sheet,
    site,
    spellings,
    steps,
    stories,
    tree,
    update,
)
from .board import CORRECT, NEEDS, Board
from .case import COMMAND, OWNERS_CALL, Case, Refused, digest, require, untouched, write
from .plan import family_only
from .unread import NO_COUNTRY

STATUS = {
    "untried": "not searched yet",
    "partial": "only partly read",
    "index-only": "checked in an index only",
    "found": "found",
    "absent": "nothing there",
    "unreadable": "could not be read",
    "blocked": "needs you",
}


def show(value):
    print(json.dumps(value, indent=2, ensure_ascii=False))


def show_rows(found):
    """JSON with one line for each row of a list, so that indenting is not most of what an agent reads."""
    parts = []
    for key, value in found.items():
        if isinstance(value, list) and value:
            rows = ",\n  ".join(json.dumps(row, ensure_ascii=False) for row in value)
            parts.append(f' "{key}": [\n  {rows}\n ]')
        else:
            parts.append(f' "{key}": {json.dumps(value, ensure_ascii=False)}')
    print("{\n" + ",\n".join(parts) + "\n}")


def find_case(folder):
    if folder:
        return Case(folder)
    here = Path.cwd()
    for place in (here, *here.parents):
        if (place / "tree.json").is_file() and (place / "searches.jsonl").is_file():
            return Case(place)
    return Case(here)


PEOPLE = ("new", "demo", "page", "export", "needs", "allow", "update", "report")  # the rest are the agent's


def typed():
    """The program as the person typed it, so that a hint can be copied. A case's own command says what that was."""
    said = os.environ.get("KINSMITH_TYPED") or sys.argv[0]
    return "python3 -m kinsmith" if Path(said).name == "__main__.py" else shlex.quote(said)


class Parser(argparse.ArgumentParser):
    def _check_value(self, action, value):
        """A mistyped command gets one line with the nearest one, not a list of all of them."""
        if action.dest == "command" and value not in action.choices:
            near = difflib.get_close_matches(value, action.choices, n=1)
            meant = f" Did you mean {near[0]}?" if near else ""
            if value == "share":  # the word for the copy that relatives get
                meant = f" For a copy to give to relatives: {typed()} page --share FOLDER."
            self.exit(2, f"There is no command {value}.{meant} All commands: {typed()} --help\n")
        super()._check_value(action, value)


def listed(lines, names):
    """One line of help for each command, wrapped to fit a narrow window."""
    wrap = textwrap.TextWrapper(width=80, subsequent_indent=" " * 18)
    return "\n".join(wrap.fill(f"  {name:<16}{lines[name]}") for name in names)


@functools.cache  # the demo gives 130 commands in one run
def parser():
    about_it = "Build a sourced family tree with the AI agent you already use."
    layout = argparse.RawDescriptionHelpFormatter
    top = Parser(prog="kinsmith", description=about_it, formatter_class=layout, allow_abbrev=False)
    top.add_argument("--version", action="version", version=__version__)
    top.add_argument("--case", metavar="FOLDER", help="the case to use. Default: the one you are inside")
    commands = top.add_subparsers(dest="command", metavar="COMMAND", help="one of those below")
    lines = {}

    def command(name, text, *words):
        lines[name] = text  # listed below, in two groups
        sub = commands.add_parser(name, description=text)
        for word in words:
            sub.add_argument(word)
        return sub

    sub = command("new", "start a case in a new folder", "folder")
    sub.add_argument("--person", required=True, help="the person the tree starts from")
    sub.add_argument("--title")
    sub = command("demo", "run the whole process on an invented family")
    sub.add_argument("folder", nargs="?")
    sub.add_argument("--steps", action="store_true", help="print every step and what it did")
    command("report", "what to send with a bug report: versions and counts, with no names in it")
    command("update", "bring this case's instructions up to date with Kinsmith. What you edited is left alone")

    command("check", "check the tree, the search log and every accepted review")
    sub = command("questions", "what is still unproved, most useful first")
    sub.add_argument("--all", action="store_true", help="include finished questions")
    sub = command("brief", "everything already known about a person, claim, source, search or question", "id")
    sub.add_argument("--agent", help="what this agent has to do on a question, or on the survey, as `next` says")
    sub = command("search", "search names, readings, claims, sources, past searches and saved pages")
    sub.add_argument("words", nargs="+")
    sub.add_argument("--layer", choices=index.LAYERS)
    sub.add_argument("--limit", type=int, help="how many to show")
    sub.add_argument("--in", dest="within", metavar="S1", help="one source's saved file: the text around each place")
    sub.add_argument("--copies", action="store_true", help="show every copy of a record, not one hit per record")
    sub.add_argument("--spellings", action="store_true", help="also try spellings recorded as aliases")
    command("lines", "every ancestor line, numbered: father of n is 2n, mother is 2n+1")

    def let(sub):
        sub.add_argument(
            "--with",
            dest="let",
            metavar="SOURCE",
            nargs="+",
            action="extend",
            default=[],
            help="include what these sources say. Only after the owner has read them and found nobody living",
        )

    sub = command("page", "build the family site, which opens from disk")
    sub.allow_abbrev = False  # Claude Code asks before --share is used, and knows it only by its whole name
    sub.add_argument("--share", metavar="FOLDER", help="write a copy for relatives, with living people left out")
    let(sub)
    sub.add_argument(
        "--pictures",
        metavar="SOURCE",
        nargs="+",
        default=[],
        help="send these pictures along. Only after the owner has looked at each and found nobody living on it",
    )
    sub = command("next", "what can happen now, as steps to carry out")
    sub.add_argument("--parallel", type=int, default=1, help="how many agents may be at work, with those already out")
    sub.add_argument("--story", metavar="P2", default="", help="the owner wants a story about this person now")
    said = sub.add_mutually_exclusive_group()
    said.add_argument("--go-on", action="store_true", help="the owner saw where it stands and wants more")
    said.add_argument("--run-through", action="store_true", help="the owner wants no more pauses")
    command("plan", "which records could settle a question, and which were tried", "question")
    command("needs", "what only the owner can do")

    def about(sub, name=False):
        if name:
            sub.add_argument("--name")
        sub.add_argument("--alias", action="append", help="another spelling or name. Repeat for more")
        sub.add_argument("--born", help="date and place, as well as they are known")
        sub.add_argument("--died")
        sub.add_argument("--life", choices=tree.LIFE)

    adds = command("add", "add to the tree. New claims always start unreviewed").add_subparsers(
        dest="what", required=True
    )
    sub = adds.add_parser("person", help="someone new. Add relationships as claims")
    sub.add_argument("name")
    about(sub)
    sub = adds.add_parser("source", help="one entry or page, not a whole register")
    sub.add_argument("citation")
    sub.add_argument("--copy-of", metavar="S1", help="the source this was copied, indexed or transcribed from")
    sub.add_argument("--file", help="saved copy, as documents/NAME")
    sub.add_argument("--url")
    sub.add_argument("--opened", help="the date the page was read")
    sub = adds.add_parser(
        "claim", help="a relationship or fact to test, such as: claim parent CHILD PARENT --role father"
    )
    sub.add_argument("kind", choices=tree.KINDS)
    sub.add_argument("person", help="for a parent claim, the child")
    sub.add_argument("other", nargs="?", help="for a parent claim, the parent")
    sub.add_argument("--role", choices=tree.ROLES)
    sub.add_argument("--summary", required=True)
    sub.add_argument("--family", action="store_true", help="known only from family testimony")
    sub.add_argument("--event", choices=tree.EVENTS, help="for a fact: what happened")
    sub.add_argument("--date", help="for a fact or marriage: when")
    sub.add_argument("--place", help="for a fact or marriage: where, such as 'Town, Country'")
    sub.add_argument("--with", dest="judged_with", metavar="P1-father", help="judge it along with that question")
    one = adds.add_parser("reading", help="what one source says about one claim")
    one.add_argument("claim")
    one.add_argument("source")
    new = adds.add_parser(
        "parent", help="somebody new as a parent of CHILD, with the link and what was read, in one go"
    )
    new.add_argument("child")
    new.add_argument("name")
    new.add_argument("--role", choices=tree.ROLES, required=True)
    about(new)
    new.add_argument("--source", required=True)
    for sub in (one, new):
        sub.add_argument("--where", required=True, help="page, entry or line")
        sub.add_argument("--says", required=True, help="the words in the record")
        sub.add_argument("--stance", choices=tree.STANCES, default="supports")
        sub.add_argument(
            "--access",
            choices=tree.ACCESS,
            required=True,
            help="what you actually read: the original, a full copy, an index line, or testimony, which is what "
            "someone says, in a family tree or a compiled account too",
        )

    about(command("set", "correct what is recorded about a person", "person"), name=True)
    sub = command("correct", "put right a slip in a source, a claim or one reading. It is then reviewed again", "id")
    sub.add_argument("--citation")
    sub.add_argument("--url")
    one = sub.add_mutually_exclusive_group()
    one.add_argument("--file", help="use this file, as documents/NAME, or the same one as it is now")
    one.add_argument("--no-file", action="store_true", help="the source has no saved file any more")
    one = sub.add_mutually_exclusive_group()
    one.add_argument("--copy-of", metavar="S1")
    one.add_argument("--no-copy", action="store_true", help="it is not a copy of another source")
    for word in ("--summary", "--date", "--place"):
        sub.add_argument(word)
    sub.add_argument("--event", choices=tree.EVENTS)
    sub.add_argument("--reading", type=int, metavar="1", help="which reading of the claim, counted from 1")
    for word in ("--source", "--where", "--says"):
        sub.add_argument(word)
    sub.add_argument("--stance", choices=tree.STANCES)
    sub.add_argument("--access", choices=tree.ACCESS)
    sub = command("withdraw", "take out a source, a claim or one reading that should not be there", "id")
    sub.add_argument("--reading", type=int, metavar="1", help="which reading of the claim, counted from 1")
    sub.add_argument("--note", required=True, help="why it should not be there")
    command("restore", "undo what was changed by hand and is wrong in the tree and the search log, and list it")
    command("join", "judge a claim about the other parent along with this question", "claim", "question")
    sub = command("answer", "record what the owner said to an interview question", "topic")
    about(sub, name=True)
    sub.add_argument("--unknown", action="store_true", help="the owner does not know")

    needs = command("need", "record or close something only the owner can do").add_subparsers(dest="act", required=True)
    sub = needs.add_parser("add", help="ask the owner for one thing. The question waits for it")
    sub.add_argument("--question", required=True)
    sub.add_argument("--kind", choices=NEEDS, required=True)
    sub.add_argument("--what", required=True, help="what to look for or decide")
    sub.add_argument("--why", required=True)
    sub.add_argument("--url", default="")
    sub.add_argument("--save-as", default="", help="documents/NAME")
    sub.add_argument("--cost", default="")
    sub.add_argument("--record", default="", help="the checklist row this is for")
    for act, text in (("done", "the owner did it"), ("skip", "the owner will not do it")):
        sub = needs.add_parser(act, help=text)
        sub.add_argument("number", type=int)
        sub.add_argument("--note", default="")
        if act == "done":
            sub.add_argument("--file", default="", help="what was saved, as documents/NAME")
            sub.add_argument("--source", default="", help="the source that file is a copy of")

    sub = command("import", "add a family tree file (GEDCOM) to the case", "file")
    sub.add_argument("--as", dest="start", metavar="KEY", help="which person in the file is the starting person")
    sub.add_argument("--add", action="store_true", help="add to a case that already has a tree")
    sub = command("export", "write the tree as a GEDCOM file", "file")
    sub.add_argument("--living", action="store_true", help="name living people, with their details")
    sub.add_argument("--version", choices=gedcom.VERSIONS, default=gedcom.VERSIONS[0], help="of GEDCOM")
    let(sub)
    command("spellings", "how a name might have been written or misread", "name")
    sub = command("look", "enlarge part of a page image, to read small handwriting", "file")
    sub.add_argument(
        "box", nargs=4, type=float, metavar="0-1", help="left, top, right, bottom, as fractions of the page"
    )
    sub = command("sheet", "see many pages at once on one picture, to find the right one")
    sub.add_argument(
        "what",
        nargs="+",
        help="a folder of scans, pictures, a PDF, or one https address with {n} where the page number is "
        "({nnnn} for 0001)",
    )
    sub.add_argument("--pages", metavar="20-60", help="which pages. 1-800/20 is every twentieth, 7,20-30 a list")
    sub.add_argument(
        "--box", nargs=4, type=float, metavar="0-1", default=(0, 0, 1, 1), help="the same part of every page"
    )
    sub.add_argument("--across", type=int, metavar="4", help="tiles in a row. Fewer are larger")
    sub = command("save", "save one public page into the case and register it as a source", "url")
    sub.add_argument("--citation", required=True)
    sub.add_argument("--copy-of", metavar="S1")

    def work(name, text, *words):
        sub = command(name, text, "question", *words)
        sub.add_argument("--agent", required=True)
        return sub

    sub = command("take", "take a question. Without an ID, the most useful free one")
    sub.add_argument("question", nargs="?")
    sub.add_argument("--agent", required=True)
    sub.add_argument("--minutes", type=int, default=120)
    sub = work("release", "put a question down")
    sub.add_argument("--note", required=True)
    sub.add_argument("--blocked", action="store_true", help="every kind of record was tried, so it should stop")
    work("submit", "lock the work folder and hand it in for review")
    sub = command("packet", "what a reviewer needs, with the fingerprint to approve", "question")
    sub.add_argument("--agent", help="keep it for this reviewer, so that nobody else is started on it")
    sub.add_argument(
        "--conclusions", action="store_true", help="show the judgments, notes and searches. Open the records first"
    )
    sub = work("review", "decide on a packet you did not work on")
    decision = sub.add_mutually_exclusive_group(required=True)
    decision.add_argument("--pass", dest="decision", action="store_const", const="pass")
    decision.add_argument("--return", dest="decision", action="store_const", const="return")
    sub.add_argument("--fingerprint", required=True)
    sub.add_argument(
        "--opened", nargs="+", default=[], help="for a pass: the IDs of the sources you opened, such as: S1 S3"
    )
    sub.add_argument("--note", required=True, help="why, in a sentence or two")
    command("accept", "apply a passed review to the tree and the search log", "question")
    sub = command("reopen", "look again at a stopped or settled question, or take back one claim's rating", "question")
    sub.add_argument("--note", required=True, help="what changed")
    command("history", "who did what on a question, and when", "question")
    sub = command("survey", "write down what is already published, once, before research. It proves nothing")
    sub.add_argument("--agent", help="take it under this name")
    one = sub.add_mutually_exclusive_group()
    one.add_argument("--done", metavar="WHAT", help="finish: what was looked at, what refused, which lines are left")
    one.add_argument("--stopped", action="store_true", help="hand it back for an agent that is gone")
    one.add_argument("--skip", action="store_true", help="the owner does not want it")

    tells = command("story", "short stories in which every sentence rests on a record, written and then checked")
    tells = tells.add_subparsers(dest="act", required=True)

    def tell(name, text, key="story", **how):
        sub = tells.add_parser(name, help=text)
        sub.add_argument("story", metavar=key, **how)
        return sub

    tell("start", "take one: a person, or a story to write again", "P2|T1").add_argument("--agent", required=True)
    tell("submit", "hand in what you wrote in the work folder", "T1").add_argument("--agent", required=True)
    tell("stop", "hand it back for an agent that is gone", "T1").add_argument("--agent", required=True)
    sub = tell("review", "open one you did not write, then decide on it", "T1")
    sub.add_argument("--agent", required=True)
    decision = sub.add_mutually_exclusive_group()
    decision.add_argument("--pass", dest="decision", action="store_const", const="pass", default="")
    decision.add_argument("--return", dest="decision", action="store_const", const="return")
    sub.add_argument("--opened", nargs="+", default=[], help="for a pass: the sources you opened, such as: S1 S3")
    sub.add_argument("--sentence", nargs="+", default=[], help="for a return: which, such as: 1.2 unknown.1 title")
    sub.add_argument("--note", default="", help="why, in a sentence or two")
    sub = tell("skip", "not this one, nobody about this person, or none at all", "P2|T1", nargs="?", default="")
    sub.add_argument("--agent", default="owner", help="a writer who found nothing to tell")
    sub.add_argument("--note", default="")
    sub.add_argument("--undo", action="store_true", help="the owner wants it after all")
    tells.add_parser("list", help="every story and where it stands")

    sub = command("only", "say which records are the only ones to read")
    sub.add_argument("what", nargs="?", help='such as "The two registers in volumes/"')
    sub.add_argument("--clear", action="store_true", help="look everywhere again")

    sub = command("allow", "let your agent read one site in your own browser. Off until you say", "site")
    say = sub.add_mutually_exclusive_group()
    say.add_argument("--yes", action="store_true", help="turn it on")
    say.add_argument("--no", action="store_true", help="turn it off")

    command("archives", "where to look, by country").add_argument("region", nargs="?")
    sub = command("lookup", "search addresses on the big sign-in sites, for you to open. Sends nothing", "person")
    sub.add_argument("--site", help=f"{', '.join(archives.LOOKUPS)}, or an address such as ancestry.co.uk")
    sub.add_argument("--for", dest="event", choices=[event for event in archives.FOR if event])
    sub.add_argument("--spelling", metavar="NAME", help="search under this name instead")
    sub = command("archive-search", "plan a search of a public archive. Sends nothing without --send")
    sub.add_argument("provider", choices=[*archives.ENDPOINTS, *archives.CLOSED])
    sub.add_argument("query", help='words; "a name in quotes" is a phrase. Never a living person')
    sub.add_argument("--limit", type=int, default=5)
    sub.add_argument("--from", dest="first", type=int, metavar="YEAR", help="loc: newspapers from this year")
    sub.add_argument("--to", dest="last", type=int, metavar="YEAR", help="loc: to this year")
    sub.add_argument("--state", help="loc: printed in this US state")
    sub.add_argument("--send", action="store_true")
    rest = [name for name in lines if name not in PEOPLE]
    top.epilog = f"For you:\n{listed(lines, PEOPLE)}\n\nYour agent uses the rest:\n{listed(lines, rest)}"
    return top


def outside(args):
    """Commands that need no case. Returns False if this is not one of them."""
    if args.command == "new":
        case = Case.create(args.folder, args.title or f"The family of {args.person}", args.person)
        there = shlex.quote(str(case.folder))
        print(f"Started {case.folder}\nNext:  cd {there}\n       claude   (or: codex)")
        print("Say:   Let's start my family tree.")
    elif args.command == "demo":
        from . import demo

        return demo.play(args.folder, args.steps)
    elif args.command == "report":
        print(report.text(lambda: find_case(args.case)))
    elif args.command == "update":
        print(update.run(find_case(args.case).folder))
    elif args.command == "spellings":
        show(spellings.likely(args.name))
    elif args.command == "archives":
        rows = archives.guide(args.region)
        show({"note": "Open these in your own browser. Several refuse automated visits.", "archives": rows})
    elif args.command == "archive-search":
        how = {"first": args.first, "last": args.last, "state": args.state}
        url = archives.search_url(args.provider, args.query, args.limit, **how)
        try:
            case = find_case(args.case)
        except Refused:
            case = None
        if case:
            privacy.refuse_living(case.valid_tree(), args.query, "search")
        plan = {"sent": bool(case) and args.send, "url": url}
        if not case:
            plan["note"] = "There is no case here, so I cannot check for living people. Nothing is sent without that"
        if plan["sent"]:
            how["wait"] = functools.partial(archives.wait, case, Board(case))
            plan.update(archives.send(args.provider, args.query, args.limit, **how))
        show(plan)
    else:
        return False
    return 0


def personal(args):
    given = {"name": args.name, "aliases": args.alias, "born": args.born, "died": args.died, "life": args.life}
    return {k: v for k, v in given.items() if v}


def add(board, args):
    if args.what in ("person", "parent"):
        person = dict({"name": args.name, "aliases": [], "life": "unknown"}, **personal(args))
        if args.what == "person":
            return board.add("people", person)
        return board.add_parent(args.child, args.role, person, {k: getattr(args, k) for k in tree.READING})
    if args.what == "source":
        extra = {"copy_of": args.copy_of, "file": args.file, "url": args.url, "opened": args.opened}
        return board.add("sources", dict(citation=args.citation, **{k: v for k, v in extra.items() if v}))
    if args.what == "claim":
        require(args.kind == "fact" or args.other, f"A {args.kind} claim needs two people, such as P1 then P2")
        extra = {"other": args.other, "role": args.role, "event": args.event, "date": args.date, "place": args.place}
        extra["with"] = args.judged_with
        return board.add(
            "claims",
            dict(
                kind=args.kind,
                person=args.person,
                summary=args.summary,
                rating="family" if args.family else "uncertain",
                **{k: v for k, v in extra.items() if v},
            ),
        )
    return board.add_reading(args.claim, {k: getattr(args, k) for k in tree.READING})


def correct(board, args):
    fields = [f for group in CORRECT.values() for f in group]
    changes = {f: getattr(args, f) for f in fields if getattr(args, f) is not None}
    changes.update({"file": None} if args.no_file else {}, **({"copy_of": None} if args.no_copy else {}))
    return board.correct(args.id, changes, args.reading)


def plan(board, key):
    """One question's checklist in words an owner can read."""
    card = next((c for c in board.cards() if c["id"].lower() == key.lower()), None)
    require(card, f"No question {key}. See: ./kinsmith questions")
    data = board.case.valid_tree()
    hidden = privacy.for_brief(data)  # a brief sends its agent here too
    if data.get("only"):  # the one row there is then holds the owner's own words
        card = dict(card, checklist=privacy.unworded(card["checklist"], hidden.text))
    state = {"blocked": "stopped"}.get(card["status"], card["status"]).capitalize()
    title, reason = privacy.retitled(card["title"], hidden), hidden.part(card["reason"])
    lines = [f"{card['id']}: {title}", f"{state}. {reason}".strip()]
    if not card["place"]:
        return "\n".join(lines + ["One statement to check against its record. There is no checklist for it."])
    if card["status"] in ("done", "stale"):  # nothing here is work any more
        rest = [r for r in card["checklist"] if not r["searches"] and r["status"] in ("untried", "blocked")]
        left, states = [], dict(STATUS, blocked="could not be reached")
        groups = [("Tried", [r for r in card["checklist"] if r not in rest]), ("Not tried", rest)]
    else:
        rest, left, states = [], coverage.left(card["checklist"]), STATUS
        groups = [("Still to try", left), ("Tried", [r for r in card["checklist"] if r not in left])]
    for title, rows in groups:
        if rows:
            lines += ["", title]
        for row in rows:
            searched = f" ({', '.join(row['searches'])})" if row["searches"] else ""
            name = ", ".join(filter(None, (row["name"], coverage.where_and_when(row))))
            state = "not searched" if row in rest else states[row["status"]]
            if row["status"] == "untried" and row["searches"]:  # its source was withdrawn, or it looked elsewhere
                state = "searched, without settling it"
            lines.append(f"  {name}: {state}{searched}")
            if row in left and row["tip"]:
                lines.append(f"      Tip: {row['tip']}")
    return "\n".join(lines)


def packet(case, board, question, conclusions=False):
    """What a reviewer approves, without the names of the living: all the rest of each text is there to be judged."""
    data = case.valid_tree()
    shown = privacy.cut(data, _packet(case, board, data, question, conclusions))
    if privacy.SOMEONE in json.dumps(shown):
        shown["left_out"] = privacy.STANDS_FOR
    return shown


def _packet(case, board, data, question, conclusions):
    """Everything shown at first is covered by the fingerprint, names beside IDs."""
    card = board.card(question)
    require(card["status"] in ("submitted", "passed"), f"{card['id']} has nothing submitted")
    parts, seen = case.packet(card["folder"]), card["seen"]
    found = {"question": card["title"], "fingerprint": card["signature"], "worked_on_by": board.worked_on(card)}
    if conclusions:
        searches = [row for row in parts["attempts"] if not untouched(row)]
        left = len(parts["attempts"]) - len(searches)
        found.update(judgments=parts["judgments"], notes=parts["notes"], searches=searches)
        return dict(found, left_untouched=left) if left else found
    names = {p["id"]: f"{p['id']} {approval.who(p)}" for p in seen["people"]}
    names.update({s["id"]: f"{s['id']} {s['citation']}" for s in seen["sources"]})
    claims = [
        dict(
            c,
            **{k: names.get(c[k], c[k]) for k in ("person", "other") if c.get(k)},
            evidence=[dict(r, source=names.get(r["source"], r["source"])) for r in c["evidence"]],
        )
        for c in card["before"]
    ]
    return dict(
        found,
        claims=claims,
        people=seen["people"],
        records=seen["sources"],
        decided=steps.decided(data, card),
        warnings=steps.doubtful(data, card) + card.get("left", []),
        next=f"Open these records, then run: {COMMAND} packet {card['id']} --conclusions",
    )


def history_text(case, board, task):
    """One short line for each step: when, who, what, and the note if there was one."""
    hidden = privacy.for_brief(case.valid_tree())
    lines = []
    for step in board.history(task):
        note = " ".join(hidden.text(step["note"]).split())
        lines.append(f"{steps.when(step['at'])} {step['agent']} {step['action']}" + (f": {note}" if note else ""))
    return "\n".join(lines) or f"Nobody has taken a step on {task}."


def needs_text(found):
    waiting = [n for n in found if n["status"] == "open"]
    if not waiting:
        return "Nothing needs you."
    kinds = {"open": "Open", "order": "Order", "ask": "Ask", "decide": "Decide"}
    lines = []
    for need in waiting:
        lines.append(f"{need['id']}. {kinds[need['kind']]}: {need['what']}  [{need['question']}]")
        for label, field in (("Why", "why"), ("Address", "url"), ("Save it as", "save_as"), ("Cost", "cost")):
            if need[field]:
                lines.append(f"   {label}: {need[field]}")
        file = f" --file {shlex.quote(need['save_as'])}" if need["save_as"] else ""
        lines.append(f"   When done: {COMMAND} need done {need['id']}{file}")
    return "\n".join(lines)


def need(board, args):
    if args.act == "add":
        return board.add_need(
            args.kind, args.question, args.what, args.why, args.url, args.save_as, args.cost, args.record
        )
    if args.act == "done":
        return board.need_done(args.number, args.file, args.source, args.note)
    return board.need_skip(args.number, args.note)


def only(case, board, args):
    what = (args.what or "").strip()
    require(bool(what) != args.clear, 'Say which records, such as ./kinsmith only "The box of letters", or --clear')
    if what:
        privacy.refuse_living(case.valid_tree(), what, "description", "kept")
    board.edit(lambda tree, db: tree.update(only=what) if what else tree.pop("only", None))
    return {"only": what or None}


def allow(board, args):
    """The owner's say about one site. Without --yes or --no it only tells them what is known."""
    row = archives.listed(args.site)
    host = row["host"]
    if args.no:
        if host not in [entry["site"] for entry in board.case.valid_tree().get("allowed", [])]:
            return f"{host} was not allowed, so nothing changed."
    else:
        require(row["access"] != "no-agents", "Its terms do not allow AI agents. Open it yourself.")
        if not args.yes:
            return archives.allow_text(row)

    def change(tree, db):
        entries = [entry for entry in tree.pop("allowed", []) if entry["site"] != host]
        entries += [{"site": host, "date": date.today().isoformat()}] if args.yes else []
        if entries:
            tree["allowed"] = entries
        return {}

    board.edit(change)
    if args.no:
        return f"{host} is off. Your agent gives you links and you open them."
    return (
        f"Your agent may now read pages on {host} in your own browser, one at a time, where you are signed in.\n"
        f"{archives.NOTICE}\nTo turn it off: {COMMAND} allow {host} --no"
    )


def survey(board, args):
    action = "skip" if args.skip else "release" if args.stopped else "take" if args.done is None else "done"
    card = board.set_survey(action, "owner" if args.skip else args.agent, args.done or "")
    if action == "take":
        return {"until": steps.when(card["expires"]), "next": "Do what your brief says"}
    return {"survey": card["status"], "next": f"{COMMAND} next"}


def story(board, args):
    if args.act == "review":
        opened = " ".join(args.opened)
        return stories.review(board, args.story, args.agent, args.decision, opened, args.note, args.sentence)
    if args.act == "skip":
        return stories.skip(board, args.story, args.note, args.agent, args.undo)
    if args.act == "list":
        return stories.listing(board)
    return {"start": stories.start, "submit": stories.submit, "stop": stories.stop}[args.act](
        board, args.story, args.agent
    )


ADOPTIVE = (
    "The tree follows birth parents. Record an adoptive or step parent as a fact about the child, in the family's "
    f'words: {COMMAND} add claim fact ID --event other --family --summary "WHAT THE FAMILY SAYS". To research the '
    f"family that raised someone, start a second case with that parent as the starting person: "
    f'{COMMAND} new FOLDER --person "NAME"'
)


def bring_in(case, board, args):
    """Keep a copy of the file in the case, then add what it says."""
    path = Path(args.file).expanduser()
    require(path.is_file(), f"There is no file {path}")
    rows = gedcom.load(path)
    name = f"documents/import-{digest(path.read_bytes())[:8]}.ged"
    kept = case.folder / name
    new = not kept.exists()
    if new:
        shutil.copyfile(path, kept)
        kept.chmod(0o600)
    try:
        citation = f"Family tree file {path.name}, handed over by the owner"
        result = board.bring_in(rows, citation, name, start=args.start, add=args.add)
        said = result.pop("not_taken", [])
        places = [line for line in said if NO_COUNTRY in line]  # an import lists what it did not use in one place
        result["skipped"] += places[: gedcom.NAMED]
        if len(places) > gedcom.NAMED:
            result["skipped"].append(f"{len(places) - gedcom.NAMED} more places, for the same reason")
        if rest := [line for line in said if line not in places]:
            result["not_taken"] = rest
        if any("not a birth parent" in line for line in result["skipped"]):
            result["next"] = ADOPTIVE
        return result
    except Refused:
        if new:
            kept.unlink()
        raise


def export(case, board, args):
    path = Path(args.file).expanduser().resolve()
    require(not path.exists(), f"{path} is already there. Choose a new name")
    data = board.sound_tree()
    agents = {row["agent"] for row in board.activity()}
    screen = None if args.living else privacy.Screen(data, args.let, agents)
    write(path, gedcom.dump(data, living=args.living, screen=screen, version=args.version))
    print(f"Wrote {path}" + (". It names living people" if args.living else ""))
    count = gedcom.unproved(data, screen.living if screen else set())
    if count == 1:
        print("1 link is written as a note, not as a family link, because nobody has proved it.")
    elif count:
        print(f"{count} links are written as notes, not as family links, because nobody has proved them.")
    note = screen and screen.notice(f"{COMMAND} export NEW-FILE")
    if note:
        print(note)


def list_lines(case):
    read = case.valid_tree()
    found = tree.lines(read)
    if len(found) < tree.Descent(read).total():
        said = f"Not every line back is listed: the first {tree.MAX_LINES}, then the nearest to each other ancestor."
        print(said, file=sys.stderr)
    return found


def rebuild(case, board):
    """A page that exists follows along. Failing to draw it never fails the command that was run."""
    try:
        site.refresh(case, board)
    except Exception as error:
        why = " ".join(str(error).split()) or type(error).__name__
        print(f"Done, but the page was not brought up to date: {why}", file=sys.stderr)


def stayed(home, could, screen, again):
    """Which stories are not in the copy, every source that each one needs, and the command that lets them go along.

    `home` holds each with what it needs, and `could` the IDs of those for which that is enough.
    """
    joined, order = privacy.joined, functools.partial(sorted, key=tree.number)
    lines = [f"{'1 story stays' if len(home) == 1 else f'{len(home)} stories stay'} at home:"]
    plain, filed = {}, {}  # those that need records alone, and those that need a family tree file as well
    for story, needs in home:
        key, files = story["id"], needs & screen.files
        if key in could:
            (filed if files else plain)[key] = needs
            words = [*order(needs - files), *(f"{file}, your family tree file" for file in order(files))]
            said = f"needs {joined(words)}"
        else:
            said = "may name somebody living, so it cannot go along"
        lines.append(f'  {key} "{story["title"]}" {said}.')
    if plain:
        needs = set().union(*plain.values())
        who, go = ("they name" if len(needs) > 1 else "it names"), ("go" if len(plain) > 1 else "goes")
        lines.append(
            f"Read {joined(order(needs))}. If {who} nobody living, {joined([*plain])} {go} along: "
            f"{again} --with {' '.join(order(screen.let | needs))}"
        )
    if filed:
        needs = set().union(*filed.values())
        lines.append(
            f"A family tree file names living people too, so {joined(order(needs & screen.files))} is not like a "
            "record: what was taken from there about everybody who has died would go along. If you still want "
            f"{joined([*filed])}, read the copy before you send it: "
            f"{again} --with {' '.join(order(screen.let | needs))}"
        )
    return "\n".join(lines)


def share(case, board, args):
    """Write a copy for relatives, and say what stayed at home and how the owner lets it go along."""
    data, seen = board.sound_tree(), dict.fromkeys(args.pictures)
    screen = privacy.Screen(data, args.let)
    copy, every = site.share_data(case, board, screen), stories.told(case, board)["stories"]
    goes = {story["id"] for story in copy["stories"]}
    told = [story for story in every if story["id"] in goes]
    home = [(story, stories.needed(story, copy["claims"], screen)) for story in every if story["id"] not in goes]
    home.sort(key=lambda row: tree.number(row[0]["id"]))
    shown = [picture["source"] for story in told for picture in story.get("pictures", ())]
    wrong = [key for key in seen if key not in shown]
    require(not wrong, f"{', '.join(wrong)}: no story in this copy has a picture from there")
    print(f"Wrote a copy for relatives: {site.share(case, board, args.share, screen, seen)}")
    print("Send the whole folder, not index.html alone: the page needs the files beside it.")
    again = f"{COMMAND} page --share FOLDER"
    along = again + (f" --pictures {' '.join(seen)}" if seen else "")
    note = screen.notice(along)
    if note:
        print(note)
    if home:
        whole = privacy.Screen(data, set(args.let).union(*(needs for _, needs in home)))
        could = {story["id"] for story in site.share_data(case, board, whole)["stories"]}
        print(stayed(home, could, screen, along))
    left = [key for key in dict.fromkeys(shown) if key not in seen]
    if left:
        again += f" --with {' '.join(args.let)}" if args.let else ""
        print(
            f"Left out the {'picture' if len(left) == 1 else 'pictures'} from {', '.join(left)}. Nobody but you "
            "can say who is on a picture. Look at each, and if nobody on it is living, name it: "
            f"{again} --pictures {' '.join([*seen, *left])}"
        )


def inside(args, case):
    board = Board(case)
    name = args.command
    if name == "check":
        found = board.problems() or stories.trouble(case)
        require(not found, "this case needs attention:\n  " + "\n  ".join(found))
        data, count = case.tree(), len(case.log())
        people, claims = len(data["people"]), len(data["claims"])
        reviewed = sum(c["rating"] in tree.REVIEWED for c in data["claims"])
        states = [c["status"] for c in board.cards()]
        queue = [
            f", {states.count(s)} {text}"
            for s, text in (("submitted", "waiting for review"), ("passed", "passed, waiting to be accepted"))
            if s in states
        ]
        print(
            f"OK: {people} {'person' if people == 1 else 'people'}, {claims} {'claim' if claims == 1 else 'claims'}, "
            f"{reviewed} settled by a separate review, "
            f"{count} {'search' if count == 1 else 'searches'} logged" + "".join(queue)
        )
    elif name == "questions":
        others = [dict(row, status="family", owner=None) for row in family_only(case.valid_tree())]
        for card in board.cards() + others:
            if args.all or card["status"] not in ("done", "stale"):
                who = f" ({card['owner']})" if card["owner"] else ""
                why = ""
                if card["status"] in ("blocked", "waiting", "family"):
                    why = f"\n             {card['reason']}"
                size = f"{card['lines']} {'line' if card['lines'] == 1 else 'lines'}"
                print(f"{card['status'] + who:<12} {card['id']:<12} {card['title']} [{size}]{why}")
    elif name == "packet":
        if args.agent:
            board.hold(args.question, args.agent)
        show(packet(case, board, args.question, args.conclusions))
    elif name == "page" and args.share:
        share(case, board, args)
    elif name == "page":
        require(not args.let and not args.pictures, "--with and --pictures only go with --share")
        print(f"Built {site.build(case, board)}")
    elif name == "next":
        if args.go_on or args.run_through:
            board.go_on(through=args.run_through)
        show(dict(steps.next_steps(case, board, args.parallel, args.story), **update.notice(case.folder)))
    elif name == "plan":
        print(plan(board, args.question))
    elif name == "history":
        print(history_text(case, board, args.question))
    elif name == "needs":
        print(needs_text(board.needs()))
    elif name == "answer":
        given = personal(args)
        show(interview.answer(board, args.topic, given, unknown=args.unknown))
    elif name == "need":
        show(need(board, args))
    elif name == "lookup":
        found = (args.person, args.site, args.event, args.spelling)
        print(archives.lookup_text(case.valid_tree(), board.cards(), *found))
    elif name == "allow":
        print(allow(board, args))
    elif name == "only":
        show(only(case, board, args))
    elif name == "import":
        show(bring_in(case, board, args))
    elif name == "export":
        export(case, board, args)
    elif name == "save":
        show(fetch.save(case, board, args.url, args.citation, copy_of=args.copy_of))
    elif name == "look":
        print(look.look(case, args.file, args.box))
    elif name == "sheet":
        print(sheet.sheet(case, board, args.what, args.pages, args.box, args.across))
    elif name == "accept":
        show(steps.reply(case, board, board.accept(args.question)))
    elif name == "search" and args.within:
        print(index.within(case, " ".join(args.words), args.within, 8 if args.limit is None else args.limit))
    elif name == "search":
        limit = 20 if args.limit is None else args.limit
        hits = index.search(case, " ".join(args.words), args.layer, limit, args.copies, args.spellings)
        show(hits)
        if not any(h["all_words"] for h in hits) and args.layer in (None, "page") and (doubt := index.doubt(case)):
            print(doubt, file=sys.stderr)
    elif name == "take":
        show(steps.reply(case, board, board.take(args.agent, args.question, args.minutes)))
    elif name == "submit":
        show(steps.reply(case, board, board.submit(args.question, args.agent)))
    elif name == "review":
        opened = " ".join(args.opened)
        card = board.review(args.question, args.agent, args.decision, args.fingerprint, opened, args.note)
        show(steps.reply(case, board, card))
    elif name == "release":
        show(steps.reply(case, board, board.release(args.question, args.agent, args.note, args.blocked)))
    elif name == "brief":
        if args.agent:
            print(steps.brief(case, board, args.id, args.agent))
        else:
            show_rows(index.brief(case, args.id))
    else:
        show(
            {
                "lines": lambda: list_lines(case),
                "add": lambda: add(board, args),
                "set": lambda: board.set_person(args.person, personal(args)),
                "correct": lambda: correct(board, args),
                "withdraw": lambda: board.withdraw(args.id, args.note, args.reading),
                "restore": lambda: board.restore(),
                "join": lambda: board.join(args.claim, args.question),
                "reopen": lambda: board.reopen(args.question, args.note),
                "survey": lambda: survey(board, args),
                "story": lambda: story(board, args),
            }[name]()
        )
    if board.changed:
        rebuild(case, board)
    return 0


def readable(args):
    """A zero byte, or bytes that are not UTF-8, cannot be kept in a case: say so before anything is done."""
    for value in vars(args).values():
        for text in value if isinstance(value, list) else [value]:
            require(
                not (isinstance(text, str) and any(c == "\0" or "\ud800" <= c <= "\udfff" for c in text)),
                "Something typed after the command is not readable text: it holds a zero byte, or bytes that are "
                "not UTF-8. Type it again",
            )


def as_words(command, typed_words):
    """An owner's choice written as --share=FOLDER is one word, and Codex's rules could not see into it to ask."""
    if command in OWNERS_CALL:
        for option in ("--case", *OWNERS_CALL["page"]):
            require(
                not any(word.startswith(f"{option}=") for word in typed_words),
                f"Write {option} and what follows it as two words, with a space instead of =. Only then can your "
                "agent's app ask you first",
            )


def main(argv=None):
    if os.name == "posix":
        os.umask(0o077)
    args = parser().parse_args(argv)
    if not args.command:
        print(f"For you: {', '.join(PEOPLE)}.\nYour agent uses the rest: {typed()} --help")
        return 0
    try:
        readable(args)
        as_words(args.command, sys.argv[1:] if argv is None else argv)
        done = outside(args)
        return done if done is not False else inside(args, find_case(args.case))
    except Refused as error:
        print(f"Refused: {error}", file=sys.stderr)
    except (OSError, sqlite3.Error) as error:
        print(f"Could not finish: {error}", file=sys.stderr)
    return 1
