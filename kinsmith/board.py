"""The task board: who is working on what, who reviewed it, and what was accepted.

Work moves ready -> active -> submitted -> passed -> done. A question the owner has to help with is waiting. One
with nothing left to try is blocked: stopped, with the reason, until something new turns up. The board also keeps
its own record of every accepted review, so later edits to the tree, the search log or the notes show up in
`problems`.
"""

import copy
import json
import re
import shutil
import sqlite3
import time
from contextlib import closing, contextmanager
from datetime import datetime
from itertools import zip_longest
from uuid import uuid4

from . import approval, coverage, merge, precheck, privacy, repair
from . import tree as T
from .case import (
    COMMAND,
    LISTS,
    RESTORE,
    START,
    Refused,
    chain_problems,
    compact,
    digest,
    looked_for,
    new_entries,
    no_link,
    require,
    unfilled,
    untouched,
    write,
)
from .plan import questions, unjudged
from .unread import not_taken

SCHEMA = """
CREATE TABLE IF NOT EXISTS card (id TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS history (seq INTEGER PRIMARY KEY, task TEXT NOT NULL, action TEXT NOT NULL,
    agent TEXT NOT NULL, at INTEGER NOT NULL, after TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS decision (claim TEXT PRIMARY KEY, task TEXT NOT NULL, hash TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS seen (claim TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS packet (folder TEXT PRIMARY KEY, task TEXT NOT NULL, signature TEXT NOT NULL,
    files TEXT NOT NULL, reviewer TEXT NOT NULL, at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS log (one INTEGER PRIMARY KEY CHECK (one = 1), entries INTEGER NOT NULL, head TEXT NOT NULL);
INSERT OR IGNORE INTO log VALUES (1, 0, '');
CREATE TABLE IF NOT EXISTS need (id INTEGER PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS covered (search TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS agent (role TEXT PRIMARY KEY, last INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS answer (topic TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS worked (item TEXT, agent TEXT, PRIMARY KEY (item, agent));
CREATE TABLE IF NOT EXISTS kept (name TEXT PRIMARY KEY, data TEXT NOT NULL);
"""
HEADINGS = (
    "What is established",
    "What was already checked",
    "Who or what else could fit",
    "What the record says",
    "What would settle it",
)
NEEDS = ("open", "order", "ask", "decide")
BUSY = ("active", "submitted", "passed")
BREAK = 30 * 60  # a longer gap between two steps in the history was no research: the case stood still
NO_TREE = {"people": [], "sources": [], "claims": []}  # where the board has no copy that can be used
A_COPY = "Look for a copy of it, in a backup for example, and put that in its place. Only if there is none, run:"
KEPT = {  # what a copy on the board has to be. One that is not was damaged, and counts as none
    "tree.json": repair.whole,
    "searches.jsonl": lambda log: isinstance(log, list) and all(map(_is_entry, log)),
    "numbers": lambda keys: isinstance(keys, list) and all(isinstance(key, str) and key for key in keys),
    "root": lambda key: isinstance(key, str),
    "records": lambda name: name == "demo",
}
CORRECT = {
    "source": ("citation", "copy_of", "file", "url"),
    "claim": ("summary", "event", "date", "place"),
    "reading": T.READING,
}
DEMO = START / "demo" / "records.json"
IDLE = 3  # accepted rounds that change nothing before a question stops
MOST_NEEDS = 3  # open requests to the owner for one question
STOPPED = "The agent stopped"  # the note in the command `next` gives for a question whose agent is gone
UNFINISHED = 5  # rounds in a row put down, sent back or out of time before it stops
ROWS = 6  # searches laid out in a new work folder
SURVEY = "survey"  # what is already published, written down once before research. It is no question
SURVEYS = 3  # agents that may stop halfway through it before research goes on without one


def agent_name(name):
    """Lower case, so that Kit cannot review kit."""
    name = (name or "").strip().lower()
    require(re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", name), "Give an agent name such as researcher-1")
    return name


def _blank(record, scope, person, claims):
    words = dict.fromkeys(("query", "locator", "read", "result", "finding", "check"), "")
    after = dict.fromkeys(("alternative", "limit", "next"), "")
    return dict(record=record, scope=scope, **words, spellings=[], **after, people=[person], claims=claims, sources=[])


def _still_there(row, tree):
    """An earlier round's search without what has been withdrawn since."""
    known = {group: {x["id"] for x in tree[group]} for group in LISTS}
    return dict(row, **{group: [key for key in row[group] if key in known[group]] for group in LISTS if group in row})


def _for_child(row, child, given):
    """Whether a search of an earlier round was not made for a name the child no longer has."""
    return not (child and given) or looked_for(dict(row, named=given), child)


def _scope(row):
    return ", ".join(filter(None, (row["name"], coverage.where_and_when(row))))


def _left(card):
    return [r["key"] for r in coverage.left(card["checklist"])]


def _rows(tree):
    return [row for group in repair.GROUPS for row in tree.get(group, ())]


def _is_entry(row):
    """Whether this can be a search that was accepted, as far as it is read from the board."""
    named = [row.get(group) for group in ("people", "sources", "claims")] if isinstance(row, dict) else [None]
    return all(isinstance(keys, list) for keys in named) and isinstance(row.get("id"), str)


def _listed(rests):
    """What a link rests on, in a form that can be kept."""
    return [rests[0], sorted(rests[1])] if rests else None


def _told(tree, taken):
    """Which links lost their approval, and why, for the agent whose command it was."""
    return privacy.cut(tree, taken) if taken else taken


def _was_opened(tree, votes, checked):
    """A pass needs, for each link it settles, a source that supports it and that the reviewer opened.

    For `confirmed` it has to be one that could confirm the link by itself. Only IDs with no other word count:
    "S1 not opened" names S1 too.
    """
    settled = [c for c in tree["claims"] if votes.get(c["id"], {}).get("rating") in T.PROVED]
    said = re.split(r"[\s,;]+", checked.strip())
    opened, left = {*said} if all(re.fullmatch(r"S\d+", word) for word in said) else set(), []
    needs = ""
    for claim in settled:
        speaking = [r for r in claim["evidence"] if r["stance"] == "supports"]
        confirmed = votes[claim["id"]]["rating"] == "confirmed"
        if confirmed:
            speaking = [r for r in speaking if approval.was_read({"evidence": [r]})]
        sources = list(dict.fromkeys(r["source"] for r in speaking))
        if not opened.intersection(sources):
            left.append(f"{claim['id']} ({' or '.join(sources)})")
            if confirmed:
                needs = " `confirmed` needs the record or a full copy of it, not an index line or a family tree."
    require(
        not left,
        f"--opened names no source that is enough for {', '.join(left)}.{needs} Open one for each, and give the "
        "IDs with no other word, such as: --opened S1 S3. What you read in them goes in --note. If you cannot open "
        "one, use --return",
    )


def _missing(named, tree):
    """The sources and claims among these that are not in the tree and were not withdrawn: {ID: the search}."""
    held = {row["id"] for group in ("sources", "claims") for row in tree.get(group, ())} | repair.taken_out(tree)
    return {key: search for key, search in named.items() if key[0] in "SC" and key not in held}


class Board:
    def __init__(self, case, clock=time.time, data=None):
        self.case, self.clock = case, clock
        self.path, self.undo = case.folder / "board.sqlite", case.folder / "board.undo"
        self.changed = False  # whether a command run through this board changed anything
        if not self.path.exists():
            self.path.touch(mode=0o600)
        no_link(self.path)
        with self._opened() as db:
            db.executescript(SCHEMA)
            known = db.execute("SELECT 1 FROM kept WHERE name = 'root'").fetchone()
            demo = self._kept(db, "records")
        self.data = coverage.load(demo and DEMO) if data is None else data
        if not known:
            self._first_look()
        elif self.undo.exists():
            with self.tx():
                pass  # undoes what a killed command left

    @contextmanager
    def _opened(self, **how):
        """The database. A damaged file raises DatabaseError itself, and a busy or full disk one of its subclasses."""
        try:
            with closing(sqlite3.connect(self.path, timeout=30, **how)) as db:
                yield db
        except sqlite3.DatabaseError as error:
            if type(error) is not sqlite3.DatabaseError:
                raise
            name = self.path.name
            aside = f"mv {name} {name}.damaged && {COMMAND} check"
            raise Refused(f"{name} is damaged: {error}. {A_COPY} {aside}") from error

    def play_the_demo(self):
        """The invented family has its own short list of records, for this and for every later command."""
        with self.tx() as db:
            self._keep(db, "records", "demo")
        self.data = coverage.load(DEMO)

    def _first_look(self):
        """Remember who the tree starts from, which no command changes, and the files as they are now."""
        with self.tx() as db:
            try:
                tree, log = self.case.valid_tree(), self.case.log()
            except (Refused, OSError):
                return  # `problems` says what is wrong
            self._keep(db, "root", tree["root"])
            self._keep_sound(db, tree, log)

    @staticmethod
    def _keep(db, name, value):
        text = compact(value)
        if db.execute("SELECT data FROM kept WHERE name = ?", (name,)).fetchone() != (text,):
            db.execute("INSERT OR REPLACE INTO kept VALUES (?, ?)", (name, text))

    def _keep_sound(self, db, tree, log=None):
        """Keep each file that passes its checks, for `restore` to hold a later one against."""
        gone = _missing(self._named(db), tree)
        known = gone and _missing(gone, self._kept(db, "tree.json") or tree)  # no copy has these
        if gone == known and not self._unsound(db, tree) and not self._moved(db, tree):
            self._keep(db, "tree.json", tree)
            self._keep(db, "root", tree["root"])
        if log is not None and not self._log_problems(db, log):
            self._keep(db, "searches.jsonl", log)

    @contextmanager
    def tx(self, shown=True):
        """One writer at a time. The same lock covers tree.json and searches.jsonl.

        The files and the board change together or not at all: what they held is in board.undo until the board is saved.
        `shown` is false for a change that no page shows.
        """
        with self._opened(isolation_level=None) as db:
            db.execute("BEGIN IMMEDIATE")
            self._undo(db.execute("SELECT data FROM kept WHERE name = 'written'").fetchone())
            try:
                yield db
            except BaseException:
                self._undo()
                db.execute("ROLLBACK")
                raise
            db.execute("COMMIT")
            self.undo.unlink(missing_ok=True)
            self.changed = self.changed or (shown and db.total_changes > 0)

    def _write(self, db, tree=None, log=None):
        """Write the case's files. Once for each command, so that one record of what they held undoes it."""
        values = {name: v for name, v in (("searches.jsonl", log), ("tree.json", tree)) if v is not None}
        mark = uuid4().hex
        files = {name: {"held": self._text(name), "given": digest(v)} for name, v in values.items()}
        write(self.undo, compact({"mark": mark, "files": files}))
        self._keep(db, "written", mark)
        if log is not None:
            self.case.write_log(log)
        if tree is not None:
            self.case.write_tree(tree)

    def _text(self, name):
        try:
            return self.case.read(name)
        except Refused:  # gone or unreadable, so there is nothing to go back to
            return None

    def _undo(self, saved=None):
        """Put the files back if the command that wrote them never got as far as saving the board."""
        if not self.undo.is_file():
            return
        try:
            record = json.loads(no_link(self.undo).read_text(encoding="utf-8"))
        except ValueError:  # not as it was written, so it says nothing
            record = {"mark": "", "files": {}}
        for name, read in (("tree.json", self.case.tree), ("searches.jsonl", self.case.log)):
            file = record["files"].get(name)
            if file and file["held"] is not None and saved != (compact(record["mark"]),):
                try:
                    if digest(read()) == file["given"]:  # otherwise it was never written, or edited since
                        write(self.case.folder / name, file["held"])
                except Refused:
                    pass  # `check` says what is wrong with it
        self.undo.unlink()

    # Reading

    @staticmethod
    def _all(db):
        return {key: json.loads(data) for key, data in db.execute("SELECT id, data FROM card")}

    def _one(self, db, task):
        row = db.execute("SELECT data FROM card WHERE id = ?", (task,)).fetchone()
        require(row, f"No question {task}. See: ./kinsmith questions")
        return json.loads(row[0])

    def cards(self):
        with self.tx() as db:
            self._sync(db)
            return sorted(self._all(db).values(), key=lambda c: c["rank"])

    def as_synced(self, task):
        """The question as it stands, or None, for a command that has just brought the board up to date."""
        with self.tx() as db:
            row = db.execute("SELECT data FROM card WHERE id = ?", (task,)).fetchone()
            return json.loads(row[0]) if row else None

    def card(self, task):
        with self.tx() as db:
            self._sync(db)
            return self._one(db, task)

    def history(self, task):
        """Each step a person or an agent took, with what was noted at it."""
        found, noted = [], 0
        with self.tx() as db:
            rows = db.execute("SELECT action, agent, at, after FROM history WHERE task = ? ORDER BY seq", (task,))
            for action, agent, at, after in rows:
                card = json.loads(after)
                note = card["notes"][-1] if len(card["notes"]) > noted else ""
                noted = len(card["notes"])
                if action not in ("sync", "warn"):
                    note = card["review"]["note"] if action == "pass" else note.removeprefix(f"{agent}: ")
                    note = "" if action == "accept" else note  # it repeats what the reviewer noted at "pass"
                    found.append(dict(action=action, agent=agent, at=at, note=note))
        return found

    def activity(self):
        """Everything anyone did, oldest first. The board's own bookkeeping is left out."""
        found = []
        with self.tx() as db:
            rows = db.execute(
                "SELECT task, action, agent, at, after FROM history WHERE action NOT IN ('sync', 'warn') ORDER BY seq"
            )
            for task, action, agent, at, after in rows:
                card = json.loads(after)
                note = card["notes"][-1] if card["notes"] and action in ("release", "return", "accept") else ""
                row = dict(at=at, action=action, question=task, title=card["title"], agent=agent, note=note)
                found.append(dict(row, rated=(card.get("review") or {}).get("rated", [])))
        return found

    def needs(self):
        with self.tx() as db:
            return self._needs(db)

    def answers(self):
        with self.tx() as db:
            return {topic: json.loads(data) for topic, data in db.execute("SELECT topic, data FROM answer")}

    @staticmethod
    def note_answer(db, topic, data):
        db.execute("INSERT OR REPLACE INTO answer VALUES (?, ?)", (topic, compact(data)))

    @staticmethod
    def _needs(db):
        return [dict(json.loads(data), id=key) for key, data in db.execute("SELECT id, data FROM need ORDER BY id")]

    def _log(self, db):
        """The search log, each entry with the countries and years it looked in."""
        covered = {key: json.loads(data) for key, data in db.execute("SELECT search, data FROM covered")}
        return [dict(e, covered=covered.get(e.get("id"))) for e in self.case.log()]

    def _questions(self, db, tree, needs):
        return questions(tree, self._log(db), needs, self.data)

    def name_for(self, role):
        """A name nobody in this case has had."""
        with self.tx(shown=False) as db:
            row = db.execute("SELECT last FROM agent WHERE role = ?", (role,)).fetchone()
            used = [a for (a,) in db.execute("SELECT DISTINCT agent FROM history")]
            taken = [int(a[len(role) + 1 :]) for a in used if re.fullmatch(role + r"-\d{1,9}", a)]
            number = 1 + max([row[0] if row else 0, *taken])
            db.execute("INSERT OR REPLACE INTO agent VALUES (?, ?)", (role, number))
            return f"{role}-{number}"

    def worked_on(self, card):
        """Everyone who ever worked on this question or a claim in it, in any round."""
        with self.tx() as db:
            return self._worked_on(db, card)

    @staticmethod
    def _worked_on(db, card):
        rows = db.execute("SELECT item, agent FROM worked").fetchall()
        return sorted({*card["authors"], *(agent for item, agent in rows if item in card["covers"] + card["claims"])})

    # Writing

    def _save(self, db, card, action, agent, step=True):
        db.execute("INSERT OR REPLACE INTO card VALUES (?, ?)", (card["id"], compact(card)))
        worked = [(item, author) for item in card["covers"] + card["claims"] for author in card["authors"]]
        db.executemany("INSERT OR IGNORE INTO worked VALUES (?, ?)", worked)
        if step:
            self._history(db, card, action, agent)

    def _history(self, db, card, action, agent):
        db.execute(
            "INSERT INTO history (task, action, agent, at, after) VALUES (?, ?, ?, ?, ?)",
            (card["id"], action, agent, int(self.clock()), compact(card)),
        )

    def _sync(self, db):
        """Bring the board in line with the tree. Work in progress is taken away only if it is about someone living."""
        cards, now = self._all(db), self.clock()
        needs, tree = self._needs(db), self.case.valid_tree()
        asked = self._questions(db, tree, needs)
        for rank, question in enumerate(asked):
            card = cards.pop(question["id"], None)
            before, noted = compact(card), card and len(card["notes"])
            if card is None:
                card = dict(
                    question,
                    status="new",
                    owner=None,
                    expires=None,
                    folder=None,
                    signature=None,
                    review=None,
                    authors=[],
                    earlier=[],
                    notes=[],
                    reason="",
                )
            else:
                self._expire(card, now)
            card["rank"] = rank
            if card["status"] not in ("submitted", "passed"):
                card.update(question)
                if card["status"] != "active":
                    self._settle(card, needs)
            if compact(card) != before:
                # `history` counts notes from one row to the next. A new place in the queue is no step anybody took
                self._save(db, card, "sync", "board", step=noted != len(card["notes"]))
        for card in cards.values():  # no longer asked
            alive = self._alive(tree, card)
            self._expire(card, now)
            if card["status"] in BUSY and alive:
                self._free(card, "ready", f"Dropped: {alive} may be living")
            if card["status"] in ("ready", "blocked", "waiting"):
                why = (
                    f"{alive} may be living, and nobody living is researched"
                    if alive
                    else "The tree no longer asks this"
                )
                card.update(status="stale", rank=len(asked), reason=why, dropped=bool(alive))
                self._save(db, card, "sync", "board")
        closed = [c for c in cards.values() if c["status"] in ("done", "stale") and c["place"]]
        self._keep_rows(db, closed, tree, needs)

    def _keep_rows(self, db, cards, tree, needs):
        """Closed questions are not planned again, but their records still say what was searched."""
        if not cards:
            return
        log, known = self._log(db), coverage.Known(tree)
        for card in cards:
            child, role = card["place"]
            if child in known.people:
                rows = coverage.checklist(tree, log, needs, child, role, self.data, known)
                if compact(rows) != compact(card["checklist"]):
                    self._save(db, dict(card, checklist=rows), "sync", "board")

    def _expire(self, card, now):
        if card["status"] == "active" and card["expires"] <= now:
            self._free(card, "ready", f"{card['owner']}: ran out of time")

    @staticmethod
    def _alive(tree, card):
        """The name of someone in this question who may be living, or nothing."""
        claims = [c for c in tree["claims"] if c["id"] in card["claims"]]
        about = {(card["place"] or [None])[0], *(k for c in claims for k in (c["person"], c.get("other")))}
        about &= T.living(tree)
        return next((p["name"] for p in tree["people"] if p["id"] in about), "")

    def _open_to(self, db, task):
        """The question, for someone who wants to act on it. Whoever holds one that was dropped is told to stop."""
        card = self._one(db, task)
        dropped = card["status"] == "stale" and card.get("dropped")
        require(not dropped, f"{task} was dropped: {card['reason']}. Stop, and look for nothing more about them")
        return card

    @staticmethod
    def _pending(card, needs):
        """What there is to work from: the claims as they stand, records left to try and unread answers."""
        mine = [n for n in needs if n["question"] == card["id"]]
        answers = [n["id"] for n in mine if n["status"] == "done" and not n["used"]]
        dropped = sorted(
            f"{r['key']}: {', '.join(r['names_before'])}" for r in card["checklist"] if "names_before" in r
        )
        return dict(basis=card["basis"], left=_left(card), answers=answers, other_names=dropped)

    def _settle(self, card, needs):
        """Decide whether an idle question is ready, waiting for the owner, or stopped."""
        asked = [n["what"] for n in needs if n["question"] == card["id"] and n["status"] == "open"]
        # What a reviewer sent back is corrected first. It does not wait for the owner until two agents put it down
        correct = card.get("sent_back") and card.get("unfinished", 0) < UNFINISHED and card.get("put_down", 0) < 2
        if asked and not correct:
            card.update(status="waiting", reason="Waiting for you: " + "; ".join(asked))
            return
        if card["status"] == "waiting":  # the owner has answered
            card["unfinished"] = 0
        now = self._pending(card, needs)
        if card["status"] == "blocked":
            was = card.get("stopped") or {}
            changed = now["basis"] != was.get("basis")
            new_rows = set(now["left"]) - set(was.get("left", []))
            new_rows |= set(now["other_names"]) ^ set(was.get("other_names", []))  # or the child has a new name
            if changed or new_rows or set(now["answers"]) - set(was.get("answers", [])):
                reason = "The claims or their evidence changed" if changed else "There is something new to try"
                card.update(status="ready", reason=reason, idle=0, unfinished=0)
            return
        unjudged = card["claims"] and card["basis"] != card.get("judged")
        asked_again = card.get("reopened") or now["answers"] or correct
        again = {"done": "The claims or their evidence changed", "stale": "The tree asks this again"}
        if card["status"] in again:
            card.update(idle=0, unfinished=0)
        tired = card.get("unfinished", 0) >= UNFINISHED
        if not tired and (asked_again or ((now["left"] or unjudged) and card.get("idle", 0) < IDLE)):
            if card["status"] != "ready":
                card.update(status="ready", reason=again.get(card["status"], ""))
            return
        why = self._why(card, needs)
        if tired:
            why = f"Five rounds in a row were put down, sent back or ran out of time. {why}"
        elif card.get("idle", 0) >= IDLE:
            why = f"Three rounds of research changed nothing. {why}"
        card.update(status="blocked", reason=why, stopped=now)

    @staticmethod
    def _why(card, needs):
        if card["place"]:
            return coverage.reason(card["checklist"], [n for n in needs if n["question"] == card["id"]])
        return f"Reviewed and still open. {card.get('next', '')}".strip()

    @staticmethod
    def _progress(tree, card):
        """What a round of research can move: the records left to try and the claims' evidence."""
        claims = {c["id"]: c for c in tree["claims"]}
        held = [(k, claims[k]["rating"], len(claims[k]["evidence"])) for k in card["claims"] if k in claims]
        return compact([sorted(_left(card)), held])

    @staticmethod
    def _free(card, status, note):
        if card["folder"]:
            card["earlier"].append(card["folder"])
        card["notes"].append(note)
        card.update(status=status, owner=None, expires=None, folder=None, signature=None, review=None, reviewer=None)
        card["unfinished"] = card.get("unfinished", 0) + 1

    def take(self, agent, task=None, minutes=120):
        agent = agent_name(agent)
        require(1 <= minutes <= 480, "Take a question for 1 to 480 minutes")
        with self.tx() as db:
            self._sync(db)
            cards = self._all(db)
            busy = [c for c in cards.values() if c["status"] in BUSY]
            for card in busy:
                require(card["owner"] != agent or card["status"] != "active", f"Finish or release {card['id']} first")
            locks = {key: c for c in busy for key in c["origins"] + c["claims"]}
            if task:
                card = self._open_to(db, task)
                require(card["status"] == "ready", f"{task} is {card['status']}. {card['reason']}".strip())
                held = [k for k in card["origins"] + card["claims"] if k in locks]
                require(
                    not held,
                    f"{task} needs {', '.join(held)}, in use by "
                    f"{locks[held[0]]['owner'] if held else ''} for {locks[held[0]]['id'] if held else ''}",
                )
            else:
                free = [
                    c
                    for c in cards.values()
                    if c["status"] == "ready" and not locks.keys() & {*c["origins"], *c["claims"]}
                ]
                require(free, "Nothing is free to take right now")
                card = min(free, key=lambda c: c["rank"])
            card.update(
                status="active",
                owner=agent,
                expires=int(self.clock()) + minutes * 60,
                reason="",
                authors=sorted({*card["authors"], agent}),
                taken_on=self._progress(self.case.tree(), card),
                folder=self._open_folder(card),
            )
            self._save(db, card, "take", agent)
            return card

    def _open_folder(self, card):
        place = 1
        while (self.case.folder / "work" / f"{card['id']}-{place}").exists():
            place += 1
        folder = self.case.folder / "work" / f"{card['id']}-{place}"
        tree = self.case.tree()
        person = card["place"][0] if card["place"] else self._claims(tree, card["claims"])[0]["person"]
        notes = f"# {card['title']}\n" + "".join(f"\n## {h}\n" for h in HEADINGS)
        child = next((p for p in tree["people"] if card["place"] and p["id"] == person), None)
        given, card["named"] = card.get("named"), child["name"] if child else ""
        rows = coverage.left(card["checklist"])[:ROWS]
        attempts = [_blank(r["key"], _scope(r), person, card["claims"]) for r in rows]
        attempts = attempts or [_blank("other", f"Records bearing on: {card['title']}", person, card["claims"])]
        judgments = {}
        if card["earlier"]:
            try:
                last = self.case.packet(card["earlier"][-1])
                notes, judgments = last["notes"], dict(last["judgments"])
                kept = [_still_there(row, tree) for row in last["attempts"] if _for_child(row, child, given)]
                attempts = kept or attempts
            except (ValueError, TypeError, OSError):
                card["notes"].append(f"work/{card['earlier'][-1]} could not be read, so this starts from blank files")
        folder.mkdir(mode=0o700)
        blank = {"rating": "", "reason": ""}
        write(folder / "research.md", notes)
        for name, value in (
            ("attempts.json", attempts),
            ("judgments.json", {k: judgments.get(k, blank) for k in card["claims"]}),
        ):
            write(folder / name, json.dumps(value, indent=2, ensure_ascii=False) + "\n")
        return folder.name

    def carries_searches(self, card):
        """Whether the next work folder will start with a search that was already filled in."""
        if not card["earlier"]:
            return False
        people = self.case.valid_tree()["people"]
        child = next((p for p in people if card["place"] and p["id"] == card["place"][0]), None)
        try:
            rows = self.case.packet(card["earlier"][-1])["attempts"]
            return any(not untouched(row) and _for_child(row, child, card.get("named")) for row in rows)
        except (ValueError, TypeError, OSError):
            return False

    def _mine(self, db, task, agent, states=("active",)):
        self._sync(db)
        card = self._open_to(db, task)
        require(
            card["status"] in states and card["owner"] == agent, f"{task} is {card['status']} and not yours to change"
        )
        return card

    def release(self, task, agent, note, blocked=False):
        """Put a question down. With `blocked` it also stops, if the search log bears that out."""
        agent = agent_name(agent)
        require(note.strip(), "Say why you are putting this down")
        with self.tx() as db:
            self._sync(db)
            card = self._one(db, task)
            if (card.get("reviewer") or {}).get("owner") == agent:  # the packet goes on waiting for a review
                card["reviewer"] = None
                self._save(db, card, "sync", agent)
                return card
            card, needs = self._mine(db, task, agent, BUSY), self._needs(db)
            if blocked:
                self._nothing_untried(card)
            self._free(card, "blocked" if blocked else "ready", f"{agent}: {note.strip()}")
            card["reason"] = self._why(card, needs) if blocked else note.strip()
            if blocked:
                card["sent_back"] = ""
            elif note.strip() != STOPPED:  # an agent that is gone has decided nothing
                card["put_down"] = card.get("put_down", 0) + 1
            if blocked:
                card["stopped"] = self._pending(card, needs)
            self._save(db, card, "release", agent)
            self._sync(db)
            return self._one(db, task)

    @staticmethod
    def _nothing_untried(card):
        require(
            card["place"], f"{card['id']} has no list of records, so only a review stops it. Hand in what you found"
        )
        rows = [r["name"] for r in card["checklist"] if r["status"] == "untried"]
        count = f"{len(rows)} {'kind of record has' if len(rows) == 1 else 'kinds of record have'}"
        require(
            not rows,
            f"{card['id']} cannot stop: {count} not been searched yet: {', '.join(rows)}. Leave --blocked out. "
            "A question stops by itself, with the reason, when the search log shows that nothing is left to try",
        )

    def reopen(self, key, note):
        """Look again at a question that stopped or was settled, or at one claim. Its approvals are taken back."""
        require(note.strip(), "Say what changed since the last search")
        with self.tx() as db:
            tree = self.case.valid_tree()
            self._sync(db)
            card = self._all(db).get(key)
            claims = {c["id"]: c for c in tree["claims"]}
            signed = dict(db.execute("SELECT claim, task FROM decision").fetchall())
            require(card or key in claims or key in signed, f"No question {key}. See: {COMMAND} questions")
            spoiled = self._spoiled(db, key)
            own = {key, *(card["claims"] if card else ()), *(k for k, task in signed.items() if task == key)}
            own = {k for k in own if k in signed or (k in claims and claims[k]["rating"] in T.REVIEWED)}
            busy = card and card["status"] in BUSY
            if busy:  # work in hand is left alone, apart from what is wrong with it
                rests = {
                    k for k in own if k in claims and (claims[k]["review"] or {}).get("packet") in spoiled.values()
                }
                own &= rests | set(self._unsound(db, tree))
            state = card["status"] if card else claims.get(key, {}).get("rating")
            require(
                own or spoiled or state == "blocked",
                f"{key} is {state}. Only a question that stopped or was settled can be opened again",
            )

            def change(tree, db):
                for k in sorted(own):
                    self._forget(db, k)
                    if k in claims:
                        self._unsettle(db, claims[k])
                    else:
                        self._gone(db, tree, k, note)
                db.executemany("DELETE FROM packet WHERE folder = ?", [(folder,) for folder in spoiled])
                if card and not busy:
                    card.update(status="ready", reason=note.strip(), reopened=True, idle=0, unfinished=0)
                    card["notes"].append("reopened: " + note.strip())
                    self._save(db, card, "reopen", "coordinator")
                return {}

            found = self._edit(db, tree, change)
            return dict(self._all(db).get(key, {"id": key}), **found)

    def _spoiled(self, db, task):
        """Accepted work folders of this question that changed later, each with the mark its review left on claims."""
        rows = db.execute("SELECT folder, signature, files FROM packet WHERE task = ?", (task,)).fetchall()
        return {folder: signature[:12] for folder, signature, files in rows if not self._same_files(folder, files)}

    def _same_files(self, folder, files):
        try:
            return self.case.packet(folder)["files"] == files
        except (Refused, OSError):
            return False

    # The survey. Where it stands is its last entry in the history

    def worked(self):
        """Seconds of research since the owner last said to go on. None count once they said to run through."""
        with self.tx() as db:
            said = self._kept(db, "stretch") or {}
            steps = "SELECT at FROM history WHERE seq > ? AND action NOT IN ('sync', 'warn') ORDER BY seq"
            times = [at for (at,) in db.execute(steps, (said.get("after", 0),))] + [self.clock()]
        gaps = (later - earlier for earlier, later in zip(times, times[1:]))
        return 0 if said.get("through") else sum(gap for gap in gaps if 0 < gap <= BREAK)

    def go_on(self, through=False):
        """The owner has said to go on, or with `through` to run to the end without asking again."""
        with self.tx(shown=False) as db:
            last = db.execute("SELECT max(seq) FROM history").fetchone()[0] or 0
            self._keep(db, "stretch", {"after": last, "through": through})

    def survey(self):
        with self.tx() as db:
            return self._survey(db)

    def _survey(self, db):
        """Ready, active, done, or stale: too late, or stopped halfway too often."""
        rows = db.execute("SELECT action, after FROM history WHERE task = ? ORDER BY seq", (SURVEY,)).fetchall()
        title = "What is already published about the family"
        new = dict(id=SURVEY, title=title, status="ready", owner=None, expires=None, notes=[])
        card = json.loads(rows[-1][1]) if rows else new
        if card["status"] == "active" and card["expires"] <= self.clock():
            card["status"] = "ready"
        takes = [action for action, _ in rows].count("take")
        if card["status"] == "ready" and (takes >= SURVEYS or (not takes and self.case.log())):
            card["status"] = "stale"
        return card

    def set_survey(self, action, agent, note="", minutes=60):
        """Take the survey, finish it (done), hand it back (release) or leave it out (skip)."""
        agent = agent_name(agent)
        with self.tx() as db:
            card = self._survey(db)
            if action == "take":
                why = {
                    "active": f"{card['owner']} is doing the survey",
                    "done": "The survey is done, or was left out",
                    "stale": "The survey is over: this case has research behind it, or three agents stopped halfway",
                }
                require(card["status"] == "ready", why.get(card["status"], ""))
                if card["expires"] is None:  # nobody had it before
                    card["first"] = T.next_number(self.case.tree(), "people")
                card.update(status="active", owner=agent, expires=int(self.clock()) + minutes * 60)
            else:
                require(card["status"] != "done", "The survey is done, or was left out")
                require(action == "skip" or card["owner"] == agent, f"The survey is with {card['owner'] or 'nobody'}")
                require(action != "done" or note.strip(), "Say what was looked at and what refused")
                card.update(status="ready" if action == "release" else "done", owner=None)
                note = STOPPED if action == "release" else note
            card["notes"] += [f"{agent}: {note.strip()}"] if note.strip() else []
            self._history(db, card, action, agent)
            return card

    # Adding to the tree. None of these can raise a rating.

    def edit(self, change):
        """Change the tree under the board's lock. `change` gets the tree and the open database."""
        with self.tx() as db:
            return self._edit(db, self.case.valid_tree(), change)

    def _edit(self, db, tree, change):
        """Make one change, take back every approval it undermines, and name those in the result."""
        lapsed, judged = self._lapsed(db, tree), self._settled(db, tree)
        rated = {c["id"]: c["rating"] for c in tree["claims"] if c["rating"] in T.REVIEWED}
        had = {key for (key,) in db.execute("SELECT claim FROM decision")}
        before = copy.deepcopy(tree)
        kept = self._kept(db, "tree.json")
        kept = self._by_command(db, before, kept) if kept and not self._sound(db, before) else before
        tree["taken"] = [{"id": key} for key in self._numbers(db, before, kept)]
        row = change(tree, db)
        del tree["taken"]
        T.forget_cited(tree)
        self._keep(db, "numbers", self._numbers(db, tree))
        taken = [
            f"{c['id']} ({c['summary']}) has to be reviewed again"
            for c in tree["claims"]
            if c["id"] in rated and c["rating"] not in T.REVIEWED
        ]
        taken += self._follow(db, tree, lapsed, judged)
        self._no_loop(tree, [key for key, rating in rated.items() if rating == "rejected"])
        self._write(db, tree)
        after = repair.apply(kept, repair.differences(before, tree))
        repair.leave_out(after, repair.taken_out(tree) - {r["id"] for r in _rows(tree)})
        signed = {key for (key,) in db.execute("SELECT claim FROM decision")}
        for claim in after["claims"]:
            if claim["rating"] in T.REVIEWED and claim["id"] not in signed:
                repair.unjudge(claim)  # taken back, though a hand had lowered it before, so nothing in the tree changed
                taken.append(f"{claim['id']} ({claim['summary']}) has to be reviewed again")
        fallen = self._fallen(after, approval.resting(kept))
        fallen.update((key, judged[key]) for key in had - signed if key in judged)  # it may have no row left anywhere
        taken += self._fall_with(db, after, fallen)  # a link that a hand lowered or took out falls here, and is named
        self._keep(db, "tree.json", self._still_fits(db, after, tree))
        self._sync(db)
        old = {r["id"]: r for group in ("people", "claims") for r in before[group]}
        unsaid = not_taken(tree, [r for g in ("people", "claims") for r in tree[g] if r != old.get(r["id"])], old)
        told = {name: said for name, said in (("taken_back", _told(tree, taken)), ("not_taken", unsaid)) if said}
        return dict(row, **told) if told else row

    def _by_command(self, db, tree, kept):
        """The tree without what was changed by hand and is wrong, given how the commands left it."""
        named = self._named(db)
        known = {*T.problems(kept)}, _missing(named, kept), self._unsound(db, kept)  # by a later command, so by no hand
        return repair.by_command(kept, tree, lambda t: self._sound(db, t, named, *known))

    def _sound(self, db, tree, named=None, faults=frozenset(), gone=None, undermined=None):
        """Whether nothing is wrong with a tree, apart from what is known."""
        if not faults.issuperset(T.problems(tree)) or self._moved(db, tree):
            return False
        if not _missing(self._named(db) if named is None else named, tree).items() <= (gone or {}).items():
            return False
        return self._unsound(db, tree).items() <= (undermined or {}).items()

    def _named(self, db):
        """Everyone and everything that an accepted search names, with the first search that does."""
        found = {}
        for entry in self._kept(db, "searches.jsonl") or ():
            for key in (*entry["people"], *entry["sources"], *entry["claims"]):
                found.setdefault(key, entry["id"])
        return found

    def _numbers(self, db, *trees):
        """The last ID given in each group. None is given twice, also when what had it was deleted by hand."""
        keys = [*(self._kept(db, "numbers") or ()), *self._named(db)]
        keys += [key for (key,) in db.execute("SELECT claim FROM decision")]
        keys += [row["id"] for tree in trees for row in (*_rows(tree), *tree.get("withdrawn", ()))]
        last = {}
        for key in keys:
            last[key[0]] = max(key, last.get(key[0], key), key=T.number)
        return sorted(last.values())

    def _still_fits(self, db, kept, tree):
        """How the commands left the tree, less what was changed by hand and has no place beside a later command."""

        def fits(tried):
            tried = copy.deepcopy(tried)
            undermined = self._unsound(db, tried)
            for claim in tried["claims"]:
                if claim["id"] in undermined:
                    repair.unjudge(claim)  # as `restore` does
            return not T.problems(tried)

        kept = repair.without_loose_ends(kept)
        if not T.problems(kept) or fits(kept):
            return kept
        return repair.by_command(copy.deepcopy(tree), kept, fits)

    @staticmethod
    def _kept(db, name):
        """What the board holds under this name, or None where it holds nothing or something damaged."""
        row = db.execute("SELECT data FROM kept WHERE name = ?", (name,)).fetchone()
        try:
            value = json.loads(row[0]) if row else None
        except (TypeError, ValueError):
            return None
        return value if KEPT.get(name, lambda value: isinstance(value, dict))(value) else None

    @staticmethod
    def _no_loop(tree, ruled_out):
        """A link that was ruled out counts again once its review is taken back, and may then make a loop."""
        back = {c["id"] for c in tree["claims"] if c["id"] in ruled_out and c["rating"] != "rejected"}
        loops = [text for text in T.problems(tree) if text.endswith("is their own ancestor")] if back else []
        links = Board._loop(tree, loops[0].split(":")[0]) if loops else []
        again = [c for c in links if c["id"] in back]
        if again:
            links = [c for c in links if c not in again] + again
            doubtful = [c["id"] for c in links if c in again or c["rating"] not in T.REVIEWED]
            raise Refused(
                f"{loops[0]} if {' and '.join(c['id'] for c in again)} counts again. "
                f"{' and '.join(f'''{c['id']} ({c['summary']})''' for c in links)} cannot "
                f"{'both' if len(links) == 2 else 'all'} be true. Take out the one that is wrong first: "
                + ", or ".join(f"{COMMAND} withdraw {key} --note WHY" for key in doubtful)
            )

    @staticmethod
    def _loop(tree, person):
        """The links that lead from someone up to themselves."""
        above, ways, met = T.parents(tree), [(person, [])], set()
        for who, links in ways:  # the list grows while it is read
            for claim in above.get(who, ()):
                if claim["other"] == person:
                    return [*links, claim]
                if claim["other"] not in met:
                    met.add(claim["other"])
                    ways.append((claim["other"], [*links, claim]))
        return []

    def _follow(self, db, tree, lapsed, judged):
        """Take back the approvals that no longer hold. What had lapsed before is left for `check` to report."""
        claims, found = {c["id"]: c for c in tree["claims"]}, []
        for key, why in self._lapsed(db, tree).items():
            if key not in lapsed and key in claims:
                found.append(self._take_back(db, claims[key], why))
        for claim, rival in self._challenged(tree):
            why = f"{rival['id']} is another candidate, and rivals are judged together"
            found.append(self._take_back(db, claim, why))
        signed = {key for (key,) in db.execute("SELECT claim FROM decision")}  # still so, if only a hand lowered it
        return found + self._fall_with(db, tree, self._fallen(tree, judged, signed))

    def _take_back(self, db, claim, why):
        self._unsettle(db, claim)
        return f"{claim['id']} ({claim['summary']}) has to be reviewed again: {why}"

    def _fall_with(self, db, tree, fallen, ratings=T.REVIEWED, spare=()):
        why = "it cites the same record as {}, which no longer stands"
        tied = self._tied(db, tree, fallen, ratings, spare)
        return [self._take_back(db, claim, why.format(key)) for claim, key in tied]

    def _tied(self, db, tree, fallen, ratings=T.REVIEWED, spare=()):
        """Links of one child that cite one record stand or fall together: each that goes, and the one it goes with.

        What a link stands on is what it cites now and what its signed review was judged from. A hand or a command
        can make a record the copy of another one, and that does not part two links that were judged from it.

        `fallen` comes from `approval.resting`.
        """
        queue, cited, gone = list(fallen.items()), approval.cited(tree), {*fallen, *spare}
        judged = {key: records for key, (_, records) in self._rested(db).items()}
        for key, (child, records) in queue:  # the list grows while it is read
            for claim in tree["claims"]:
                mine = cited[claim["id"]] | judged.get(claim["id"], set())
                same = claim["kind"] == "parent" and claim["person"] == child and records & mine
                if same and claim["rating"] in ratings and claim["id"] not in gone:
                    gone.add(claim["id"])
                    rests = approval.resting(tree)[claim["id"]][1] | judged.get(claim["id"], set())
                    queue.append((claim["id"], (child, rests)))
                    yield claim, key

    @staticmethod
    def _fallen(tree, judged, but=()):
        """Those of the judged links that this tree has no judgment of."""
        stand = {c["id"] for c in tree["claims"] if c["rating"] in T.REVIEWED}
        return {key: rests for key, rests in judged.items() if key not in stand and key not in but}

    def _settled(self, db, tree):
        """Every judged link with what it rests on, also where a change by hand took the judgment or a record away."""
        found = approval.resting(tree)
        for key, (child, records) in self._rested(db).items():
            found[key] = child, records | found.get(key, (child, set()))[1]
        return found

    def _rested(self, db):
        """Every signed link with its child and the records it was judged from.

        This is kept with the review itself. A link that was deleted by hand may have no place left in the tree, nor in
        the kept copy of it, and what else rests on its records still has to fall with it.
        """
        held = self._kept(db, "tree.json")
        found, kept, rests = {}, held or NO_TREE, None
        rows = "SELECT decision.claim, data FROM decision LEFT JOIN seen USING (claim) ORDER BY decision.claim"
        for key, data in db.execute(rows).fetchall():
            seen = {"people": [], "sources": []} if data is None else approval.kept(data)
            if seen is None or "rests" not in seen:  # damaged, or judged by a version that did not keep it
                rests = approval.resting(kept) if rests is None else rests
                known = dict(seen or {}, rests=_listed(rests.get(key)))
                if held and seen is not None:  # `check` still has to find what is damaged
                    db.execute("INSERT OR REPLACE INTO seen VALUES (?, ?)", (key, compact(known)))
                seen = known
            if seen["rests"]:
                child, records = seen["rests"]
                found[key] = child, {*records}
        return found

    @staticmethod
    def _challenged(tree):
        """Settled links with a candidate for the same place that nobody has judged against them."""
        alive, found = T.living(tree), []
        for child, claims in T.parents(tree).items():
            for claim in claims if child not in alive else ():
                rivals = [c for c in claims if c["role"] == claim["role"] and unjudged(c)]
                found += [(claim, rivals[0])] if claim["rating"] in T.PROVED and rivals else []
        return found

    def _lapsed(self, db, tree):
        """Judged claims that are no longer what the reviewer saw, and why."""
        claims, shown = {c["id"]: c for c in tree["claims"]}, dict(db.execute("SELECT claim, data FROM seen"))
        now = approval.by_id(tree)
        found = {}
        for key, task, seal in db.execute("SELECT claim, task, hash FROM decision ORDER BY claim").fetchall():
            if key not in claims:
                found[key] = f"judged in {task} and no longer in the tree"
            elif digest(claims[key]) != seal:
                rating = claims[key]["rating"]
                found[key] = f"changed since its signed review in {task}" + (
                    "" if rating in T.REVIEWED else f", and rated {rating}"
                )
            elif claims[key]["rating"] in T.REVIEWED:
                saw = approval.kept(shown[key]) if key in shown else {"people": [], "sources": []}
                other = approval.changes(saw, now, self.data) if saw else []
                if saw is None:
                    found[key] = f"what was seen in its signed review in {task} cannot be read"
                elif other:
                    found[key] = f"changed since its signed review in {task}: {'; '.join(other)}"
        return found

    def add(self, group, row):
        return self.edit(lambda tree, db: self._put(db, tree, group, row))

    def _put(self, db, tree, group, row):
        rows = tree.setdefault(group, [])
        own = row.get("kind") == "parent" and row.get("with") == f"{row['person']}-{row.get('role')}"
        if own:  # a question judges its own claims anyway
            del row["with"]
        self._once(rows, row)
        new = dict(id=f"{group[0].upper()}{T.next_number(tree, group)}", **row)
        if group == "claims":
            new.update(rating="family" if row.get("rating") == "family" else "uncertain", review=None)
            new.setdefault("reason", "")
            new.setdefault("evidence", [])
            if "with" in new and new["kind"] != "parent":
                self._asked(db, tree, new["with"])
        if group == "sources" and new.get("url"):
            privacy.refuse_living(tree, new["url"], undone="kept")
        if group == "sources" and new.get("file"):
            new["sha256"] = digest(self.case.document(new["file"]).read_bytes())
        rows.append(new)
        if group == "claims" and new["kind"] == "parent" and "with" in new:
            self._join(db, tree, new, new.pop("with"))
        return new

    def add_parent(self, child, role, person, reading):
        """Somebody new, the link and what was read, all at once or not at all."""

        def change(tree, db):
            names = {p["id"]: p["name"] for p in tree["people"]}
            require(child in names, f"No person {child}")
            known = person["name"].casefold().split()
            if f"{child}-{role}" in self._all(db):
                self._open_to(db, f"{child}-{role}")
            for left in T.unlinked(tree):
                require(
                    left["name"].casefold().split() != known,
                    f"{left['id']} has that name and no link yet. If that is who you mean: "
                    f"{COMMAND} add claim parent {child} {left['id']} --role {role} --summary SUMMARY",
                )
            for claim in T.parents(tree)[child]:
                require(
                    claim["role"] != role or names[claim["other"]].casefold().split() != known,
                    f"{claim['id']} already says that. Add what you found to it: {COMMAND} add reading {claim['id']}",
                )
            new = self._put(db, tree, "people", person)
            link = dict(kind="parent", person=child, other=new["id"], role=role, evidence=[reading])
            link["summary"] = f"{new['name']} is the {role} of {names[child]}"
            return {"person": new["id"], "claim": self._put(db, tree, "claims", link)["id"]}

        return self.edit(change)

    @staticmethod
    def _once(rows, row):
        """One link is one claim, so that every reading about it counts for or against the same thing."""
        for old in rows if row.get("kind") == "parent" else ():
            if all(old.get(f) == row.get(f) for f in ("kind", "person", "other", "role")):
                raise Refused(
                    f"{old['id']} already says that and is {old['rating']}. Add what you found to it with: "
                    f"{COMMAND} add reading {old['id']}"
                )

    def _asked(self, db, tree, question):
        if question in self._all(db):
            self._open_to(db, question)
        require(
            question in [q["id"] for q in self._questions(db, tree, self._needs(db))],
            f"{question} is not an open question, so nothing would review this claim. Leave --with out",
        )

    def join(self, claim, question):
        """Judge the other parent of the same child in this question's packet: one record often names both."""

        def change(tree, db):
            row = self._claims(tree, [claim])[0]
            self._join(db, tree, row, question)
            return row

        return self.edit(change)

    def _join(self, db, tree, row, question):
        child, _, role = question.partition("-")
        fits = row["kind"] == "parent" and row["person"] == child and role in T.ROLES and row.get("role") != role
        require(
            fits, "Only a claim about the other parent of the same child can be judged along with a parent question"
        )
        rivals = [
            c for c in tree["claims"] if (c["kind"], c["person"], c.get("role")) == ("parent", child, row["role"])
        ]
        rivals = [c for c in rivals if c is row or c["rating"] != "rejected"]
        for claim in rivals:
            require(claim["rating"] != "confirmed", f"{claim['id']} is already confirmed, so there is nothing to join")
        cards, own = self._all(db), f"{child}-{row['role']}"
        busy = cards.get(own)
        require(
            not busy or busy["status"] not in BUSY,
            f"{own} is being worked on by {busy['owner'] if busy else ''}",
        )
        there = cards.get(question)
        require(
            not there or there["status"] not in ("submitted", "passed"),
            f"{question} has been handed in, so nothing can join it now",
        )
        for claim in rivals:
            self._unsettle(db, claim)
            claim.pop("with", None)
        self._asked(db, tree, question)
        for claim in rivals:
            claim["with"] = question

    @staticmethod
    def _forget(db, claim):
        for table in ("decision", "seen"):
            db.execute(f"DELETE FROM {table} WHERE claim = ?", (claim,))

    @staticmethod
    def _unsettle(db, claim):
        """Take back a judgment, so that the claim is judged again."""
        Board._forget(db, claim["id"])
        repair.unjudge(claim)

    def set_person(self, key, changes):
        def change(tree, db):
            row = next((p for p in tree["people"] if p["id"] == key), None)
            require(row, f"No person {key}")
            privacy.remember(row, changes.get("name"), changes.get("aliases"))
            row.update(changes)
            return row

        return self.edit(change)

    def add_reading(self, claim, reading):
        def change(tree, db):
            row = self._claims(tree, [claim])[0]
            asked = row.get("with") or (f"{row['person']}-{row['role']}" if row["kind"] == "parent" else claim)
            if reading["access"] != "testimony" and asked in self._all(db):
                self._open_to(db, asked)
            useful = {"confirmed": "contradicts", "rejected": "supports"}.get(row["rating"])
            require(
                useful in (None, reading["stance"]),
                f"{claim} is already {row['rating']}. Add a reading only if it speaks against that, with "
                f"--stance {useful}. That opens the question again",
            )
            self._unsettle(db, row)
            row["evidence"].append(reading)
            return row

        return self.edit(change)

    def correct(self, key, changes, reading=None):
        """Put right a slip in a source, a claim or one of its readings. `changes` holds None for what to leave out."""
        require(not key.startswith("P"), f"Correct a person with: {COMMAND} set {key}")
        require(changes, "Say what to put right, such as --citation or --summary")

        def change(tree, db):
            row = self._source(tree, key) if key.startswith("S") else self._claims(tree, [key])[0]
            kind = "source" if key.startswith("S") else "claim" if reading is None else "reading"
            part = self._reading(row, reading) if kind == "reading" else row
            wrong = set(changes) - set(CORRECT[kind])
            require(kind != "claim" or not wrong & set(T.READING), "Say which reading with --reading, counted from 1")
            require(not wrong, f"For a {kind} you can correct: {', '.join(CORRECT[kind])}")
            if changes.get("url"):
                privacy.refuse_living(tree, changes["url"], undone="kept")
            part.update(changes)
            if changes.get("file"):
                part["sha256"] = digest(self.case.document(changes["file"]).read_bytes())
            elif "file" in changes:
                part["sha256"] = None
            for field in [f for f in ("file", "sha256", "copy_of") if f in part and part[f] is None]:
                del part[field]
            if kind != "source":
                self._unsettle(db, row)
            return row

        return self.edit(change)

    def withdraw(self, key, note, reading=None):
        """Take out a source, a claim or one reading that should not be there. The tree keeps it, with the reason."""
        require(note.strip(), "Say why it should not be there")
        require(key[:1] in "SC", "You can withdraw a source, a claim or one reading of a claim")

        def change(tree, db):
            if reading is None and key in _missing(self._named(db), tree):
                return self._gone(db, tree, key, note)
            if key.startswith("S"):
                gone = self._drop_source(tree, db, key)
            elif reading is None:
                gone = self._claims(tree, [key])[0]
                self._unsettle(db, gone)
                tree["claims"].remove(gone)
                for claim in tree["claims"]:
                    if claim.get("with") == key:
                        del claim["with"]
            else:
                claim = self._claims(tree, [key])[0]
                gone = self._reading(claim, reading)
                claim["evidence"].remove(gone)
                self._unsettle(db, claim)
            return self._withdrawn(tree, key, note, gone)

        return self.edit(change)

    def _withdrawn(self, tree, key, note, was):
        date = datetime.fromtimestamp(self.clock()).date().isoformat()
        entry = {"id": key, "note": note.strip(), "date": date, "was": was}
        tree.setdefault("withdrawn", []).append(entry)
        return entry

    def _gone(self, db, tree, key, note):
        """List as withdrawn what was deleted by hand, as far as the kept copy still says what it was."""
        kept = _rows(self._kept(db, "tree.json") or NO_TREE)
        return self._withdrawn(tree, key, note, next((row for row in kept if row["id"] == key), {}))

    def _drop_source(self, tree, db, key):
        """Take out a source with everything read in it.

        Its copies stay one witness: they become copies of what it was copied from, or of the first among them.
        """
        row, readings = self._source(tree, key), []
        for claim in tree["claims"]:
            mine = [r for r in claim["evidence"] if r["source"] == key]
            if mine:
                claim["evidence"] = [r for r in claim["evidence"] if r["source"] != key]
                self._unsettle(db, claim)
                readings += [dict(r, claim=claim["id"]) for r in mine]
        copies = [s for s in tree["sources"] if s.get("copy_of") == key]
        for other in copies:
            del other["copy_of"]
            original = row.get("copy_of") or copies[0]["id"]
            if original != other["id"]:
                other["copy_of"] = original
        tree["sources"].remove(row)
        return dict(row, readings=readings)

    @staticmethod
    def _source(tree, key):
        row = next((s for s in tree["sources"] if s["id"] == key), None)
        require(row, f"No source {key}")
        return row

    @staticmethod
    def _reading(claim, place):
        count = len(claim["evidence"])
        require(1 <= place <= count, f"{claim['id']} has {count} reading{'' if count == 1 else 's'}, counted from 1")
        return claim["evidence"][place - 1]

    def bring_in(self, rows, citation, file, start=None, add=False):
        """Add everything a family tree file says, unreviewed, in one step."""

        def change(tree, db):
            mark = digest(self.case.document(file).read_bytes())
            work, before = merge.Import(tree, rows, start, add), self._kept(db, f"import {mark}")
            if before and start in (None, before["start"]):
                gone = next((w for w in tree.get("withdrawn", ()) if w["id"] == before["source"]), None)
                if gone:
                    raise Refused(
                        merge.was_withdrawn(gone, citation, file)
                    )  # all it says is in the tree, or was dealt with since
                known = dict(people=0, matched=len(rows["people"]), claims=0, leads=0, source=before["source"])
                return dict(known, skipped=list(rows.get("skipped", [])))
            result = work.run(citation, file, mark)
            self._keep(db, f"import {mark}", {"start": start, "source": result["source"]})
            self.note_answer(db, "tree-file", {"done": True})
            return result

        return self.edit(change)

    # What only the owner can do

    def add_need(self, kind, question, what, why, url="", save_as="", cost="", record=""):
        require(kind in NEEDS, f"A need is one of {', '.join(NEEDS)}")
        require(what.strip() and why.strip(), "Say what to look for and why it is needed")
        only = self.case.valid_tree().get("only")
        require(not only, "You said these are the only records. To look further, run ./kinsmith only --clear.")
        require(not url or re.match(r"https?://\S+$", url), "Give a full web address, starting with https://")
        require(
            not save_as or (save_as.startswith("documents/") and ".." not in save_as.split("/")),
            "Files are saved inside the case, such as documents/NAME",
        )
        need = dict(kind=kind, question=question, what=what.strip(), why=why.strip(), url=url, save_as=save_as)
        need.update(cost=cost, record=record, status="open", file="", note="", used=False)
        if url:
            privacy.refuse_living(self.case.valid_tree(), url, undone="kept")
        with self.tx() as db:
            self._sync(db)
            card = self._open_to(db, question)
            require(card["status"] not in ("done", "stale"), f"{question} is {card['status']} and needs nothing")
            waiting = [n for n in self._needs(db) if n["question"] == question and n["status"] == "open"]
            require(
                len(waiting) < MOST_NEEDS,
                "Three requests for this question are open already. Ask only for the ones most likely to settle it",
            )
            key = db.execute("INSERT INTO need (data) VALUES (?)", (compact(need),)).lastrowid
            self._sync(db)
        return dict(need, id=key)

    def _close(self, db, key, **changes):
        need = next((n for n in self._needs(db) if n["id"] == key), None)
        require(need, f"No need {key}. See: ./kinsmith needs")
        require(need["status"] == "open", f"Need {key} is already {need['status']}")
        need.update(changes)
        db.execute("UPDATE need SET data = ? WHERE id = ?", (compact(need), key))
        return need

    def need_done(self, key, file="", source="", note=""):
        require(file or not source, "Give the file to attach with --file")

        def change(tree, db):
            need = self._close(db, key, status="done", file=file, note=note)
            if file:
                path = self.case.document(file)
                if source:
                    row = self._source(tree, source)
                    require(row.get("file") in (None, file), f"{source} already has the file {row.get('file')}")
                    row.update(file=file, sha256=digest(path.read_bytes()))
            return need

        return self.edit(change)

    def need_skip(self, key, note=""):
        with self.tx() as db:
            need = self._close(db, key, status="skipped", note=note)
            self._sync(db)
            return need

    # Handing in, reviewing and accepting

    @staticmethod
    def _claims(tree, keys):
        by_id = {c["id"]: c for c in tree["claims"]}
        missing = [k for k in keys if k not in by_id]
        require(not missing, f"No longer in the tree: {', '.join(missing)}")
        return [by_id[k] for k in keys]

    def _sign(self, card, packet, claims, seen):
        """The fingerprint a reviewer approves: this question, these files, and these claims, people and sources."""
        return digest([card["id"], card["folder"], packet["files"], claims, seen])

    @staticmethod
    def _judged(tree, card, judgments, review):
        tree = copy.deepcopy(tree)
        for claim in tree["claims"]:
            if claim["id"] in card["claims"]:
                vote = judgments[claim["id"]]
                claim.update(rating=vote["rating"], reason=vote["reason"].strip(), review=review)
        return tree

    def submit(self, task, agent):
        agent = agent_name(agent)
        with self.tx() as db:
            card = self._mine(db, task, agent)
            tree = self.case.valid_tree()
            packet = self.case.packet(card["folder"])
            blank = []
            if not any(x.strip() and not x.startswith("#") for x in packet["notes"].splitlines()):
                blank.append(f"work/{card['folder']}/research.md has no notes yet")
            votes = packet["judgments"]
            require(
                isinstance(votes, dict) and set(votes) == set(card["claims"]),
                f"judgments.json must cover exactly: {', '.join(card['claims']) or 'nothing (use {})'}",
            )
            unrated = [
                key
                for key, vote in votes.items()
                if not (
                    isinstance(vote, dict)
                    and vote.get("rating") in T.RATINGS
                    and isinstance(vote.get("reason"), str)
                    and vote["reason"].strip()
                )
            ]
            if unrated:
                verb = "needs" if len(unrated) == 1 else "each need"
                ratings = ", ".join(T.RATINGS)
                blank.append(f"judgments.json: {', '.join(unrated)} {verb} a reason and a rating of {ratings}")
            blank += unfilled(packet["attempts"])
            require(not blank, "\n  ".join(blank))
            found = T.problems(self._judged(tree, card, votes, None))
            require(not found, "These judgments do not fit the tree:\n  " + "\n  ".join(found))
            for claim in self._claims(tree, card["claims"]):
                require(
                    votes[claim["id"]]["rating"] != "confirmed" or approval.was_read(claim),
                    f"{claim['id']} cannot be confirmed. Nobody has read a record that supports it: an index line, "
                    "a family tree and a compiled account only repeat one. To confirm it, find the record they come "
                    f"from and add what it says with: {COMMAND} add reading {claim['id']} SOURCE, with --access "
                    "original or copy",
                )
            date = datetime.fromtimestamp(self.clock()).date().isoformat()
            new_entries(self.case.log(), packet["attempts"], tree, task, "", date)
            self._known_records(card, packet["attempts"])
            claims = self._claims(tree, card["claims"])
            seen = approval.seen(tree, claims)
            rows = {r["key"]: {"countries": r["countries"], "years": r["years"]} for r in card["checklist"]}
            left = precheck.warnings(tree, claims, packet, self.case)
            warned = card.get("warned", {}).get(card["folder"], ())
            if all(precheck.told(line, warned) for line in left):
                card.update(
                    status="submitted",
                    covered=rows,
                    answered=self._pending(card, self._needs(db))["answers"],
                    expires=None,
                    submitted=date,
                    files=packet["files"],
                    before=claims,
                    seen=seen,
                    signature=self._sign(card, packet, claims, seen),
                    left=left,
                )
                self._save(db, card, "submit", agent)
                return card
            card["warned"] = {card["folder"]: left}
            self._save(db, card, "warn", agent)
        said = precheck.answer(privacy.cut(tree, left))
        if privacy.SOMEONE in said:
            said += f"\n{privacy.STANDS_FOR}"
        raise Refused(said)  # outside, so that what was shown is kept

    def _known_records(self, card, attempts):
        listed = [r["key"] for r in card["checklist"]]
        known = {*listed, *(r["key"] for r in self.data["records"]), "find-place", "other"}
        for place, row in enumerate(attempts, 1):
            require(
                untouched(row) or row["record"] in known,
                f"search {place}: record must be other or one of {', '.join(listed) or 'the record keys'}",
            )

    def _unchanged(self, card, tree):
        """The packet and claims must be exactly what was submitted. Returns the packet."""
        packet = self.case.packet(card["folder"])
        require(packet["files"] == card["files"], f"work/{card['folder']} changed after it was submitted")
        require(
            self._claims(tree, card["claims"]) == card["before"],
            f"{', '.join(card['claims'])} changed after {card['id']} was submitted",
        )
        other = approval.changes(card["seen"], approval.by_id(tree), self.data)
        require(not other, f"{'; '.join(other)}. That changed after {card['id']} was submitted")
        late = [
            c["id"]
            for claims in T.parents(tree).values()
            for c in claims
            if f"{c['person']}-{c['role']}" in card["covers"] and c["id"] not in card["claims"]
        ]
        require(not late, f"{', '.join(late)} is another candidate, added after {card['id']} was submitted")
        return packet

    def hold(self, task, agent, minutes=30):
        """Keep a packet for the reviewer who has opened it, so that `next` starts no second one on it."""
        agent = agent_name(agent)
        with self.tx() as db:
            self._sync(db)
            card = self._open_to(db, task)
            require(card["status"] == "submitted", f"{task} has nothing waiting for review")
            self._took_no_part(db, card, agent)
            self._not_held(card, agent)
            card["reviewer"] = {"owner": agent, "expires": int(self.clock()) + minutes * 60}
            self._save(db, card, "sync", agent)

    def _not_held(self, card, agent):
        held = card.get("reviewer")
        if held and held["owner"] != agent and held["expires"] > self.clock():
            until = time.strftime("%H:%M", time.localtime(held["expires"]))
            raise Refused(f"{held['owner']} is reviewing {card['id']} until {until}. Stop, and say so")

    def waiting_for(self, task, agent):
        """The question, or the survey, if there is something in it now for this agent, whom `next` named."""
        agent = agent_name(agent)
        role, _, number = agent.rpartition("-")
        with self.tx() as db:
            self._sync(db)
            card = self._survey(db) if task == SURVEY else self._open_to(db, task)
            last = db.execute("SELECT last FROM agent WHERE role = ?", (role,)).fetchone()
            named = last and re.fullmatch(r"[1-9]\d*", number) and int(number) <= last[0]
            require(named, f"`next` has named no {agent}. Stop, and say so")
            had = db.execute("SELECT task FROM history WHERE agent = ? AND task != ?", (agent, task)).fetchone()
            require(not had, f"{agent} was named for {had and had[0]}. Stop, and say so")
            now, first = card["status"], "surveyor" if task == SURVEY else "researcher"
            overtaken = now == "passed" and self._overtaken(card, self.case.valid_tree(), self.case.log())
            require(
                (now == "ready" and role == first)
                or (now == "active" and card["owner"] == agent)
                or ((now == "submitted" or overtaken) and role == "reviewer"),
                f"There is nothing for {agent} to do on {task}, which is {now}. Stop, and say so",
            )
            self._not_held(card, agent)
            return card

    def _took_no_part(self, db, card, agent):
        surveyed = db.execute("SELECT 1 FROM history WHERE task = ? AND agent = ?", (SURVEY, agent)).fetchone()
        require(
            agent not in self._worked_on(db, card) and agent != "coordinator" and not surveyed,
            f"{agent} worked on this or runs the board. A separate reviewer must decide",
        )

    def out(self):
        """Everyone at work now: the question, the packet or the survey each has, under `owner` and until `expires`."""
        with self.tx() as db:
            cards = self._all(db).values()
            found = [c for c in cards if c["status"] == "active"]
            found += [dict(c, **c["reviewer"]) for c in cards if c.get("reviewer")]
            if db.execute("SELECT 1 FROM history WHERE task = ?", (SURVEY,)).fetchone():
                found += [card for card in [self._survey(db)] if card["status"] == "active"]
            return [card for card in found if card["expires"] > self.clock()]

    def review(self, task, agent, decision, signature, checked, note):
        agent = agent_name(agent)
        require(decision in ("pass", "return"), "Decide pass or return")
        require(decision == "return" or checked.strip(), "Say which sources you opened yourself: --opened S1 S3")
        require(note.strip(), "Say why")
        with self.tx() as db:
            self._sync(db)
            card = self._open_to(db, task)
            require(
                card["status"] == "submitted" or (card["status"], decision) == ("passed", "return"),
                f"{task} has nothing waiting for review",
            )
            self._took_no_part(db, card, agent)
            require(
                signature == card["signature"],
                "That is not the fingerprint of this packet. See: ./kinsmith packet " + task,
            )
            if decision == "return":  # always possible, so that overtaken work cannot stay locked
                self._free(card, "ready", f"{agent}: returned. {note.strip()}")
                card.update(reason=note.strip(), sent_back=f"{agent}: {note.strip()}", put_down=0)
            else:
                tree = self.case.valid_tree()
                votes = self._unchanged(card, tree)["judgments"]
                behind = {source["id"] for source in card["seen"]["sources"]}
                found = [line for key, *lines in self.case.document_problems(tree) if key in behind for line in lines]
                require(not found, f"Put this right before {task} can pass:\n  " + "\n  ".join(found))
                _was_opened(tree, votes, checked)
                date = datetime.fromtimestamp(self.clock()).date().isoformat()
                card.update(status="passed", reviewer=None)
                card["review"] = dict(
                    checked=checked.strip(),
                    note=note.strip(),
                    signature=signature,
                    stamp=dict(task=task, reviewer=agent, date=date, packet=signature[:12]),
                    rated=[key for key, vote in votes.items() if vote["rating"] in T.REVIEWED],  # what it approves
                )
            self._save(db, card, decision, agent)
            self._sync(db)
            return self._one(db, task)

    def overtaken(self, task):
        """Why a handed-in packet could no longer be accepted, or nothing if it still could."""
        with self.tx() as db:
            return self._overtaken(self._one(db, task), self.case.valid_tree(), self.case.log())

    def _overtaken(self, card, tree, log):
        try:
            packet = self._unchanged(card, tree)
            new_entries(log, packet["attempts"], tree, card["id"], card["signature"], card["submitted"])
        except Refused as error:
            return str(error)
        return ""

    def accept(self, task):
        """Apply a passed review: add its searches to the log and its ratings to the tree."""
        with self.tx() as db:
            self._sync(db)
            card = self._open_to(db, task)
            require(card["status"] in ("submitted", "passed"), f"{task} has nothing submitted")
            require(card["status"] == "passed", f"{task} needs a separate review first")
            tree = self.case.valid_tree()
            packet = self._unchanged(card, tree)
            log = self.case.log()
            found = self._moved(db, tree) + self._log_problems(db, log)
            found += [line for _, *lines in self._parts(db, tree) for line in lines]
            require(not found, "Fix this before accepting anything:\n  " + "\n  ".join(found))
            stamp = card["review"]["stamp"]
            added = new_entries(
                log, packet["attempts"], tree, task, card["signature"], card["submitted"], card.get("named", "")
            )
            log += added
            tree = self._judged(tree, card, packet["judgments"], stamp)
            taken = self._fall_with(db, tree, self._ruled_out(tree, card), T.PROVED, card["claims"])
            self._write(db, tree, log)
            self._remember(db, card, added)
            rests = approval.resting(tree)
            for claim in self._claims(tree, card["claims"]):
                seen = dict(approval.seen(card["seen"], [claim]), rests=_listed(rests.get(claim["id"])))
                db.execute("INSERT OR REPLACE INTO decision VALUES (?, ?, ?)", (claim["id"], task, digest(claim)))
                db.execute("INSERT OR REPLACE INTO seen VALUES (?, ?)", (claim["id"], compact(seen)))
            db.execute(
                "INSERT INTO packet VALUES (?, ?, ?, ?, ?, ?)",
                (card["folder"], task, card["signature"], card["files"], stamp["reviewer"], int(self.clock())),
            )
            db.execute("UPDATE log SET entries = ?, head = ?", (len(log), log[-1]["hash"]))
            self._keep_sound(db, tree, log)
            judged, others = set(card["claims"]), [k for k in card["covers"] if k != task]
            self._after(db, card, tree, added[-1]["next"], f"{stamp['reviewer']}: passed. {card['review']['note']}")
            self._save(db, card, "accept", "coordinator")
            self._sync(db)
            for other in others:
                self._judged_here_too(db, tree, other, judged)
            return dict(self._one(db, task), **({"taken_back": _told(tree, taken)} if taken else {}))

    @staticmethod
    def _ruled_out(tree, card):
        """Links this packet turned down, or no longer thinks likely, with the records they rested on."""
        was = {c["id"]: c["rating"] for c in card["before"]}
        now = {c["id"]: c["rating"] for c in tree["claims"]}
        down = {k for k in was if now[k] == "rejected" or (was[k] in T.PROVED and now[k] not in T.PROVED)}
        return {k: v for k, v in approval.resting(tree, T.RATINGS).items() if k in down}

    def _remember(self, db, card, added):
        for entry in added:
            seen = card["covered"].get(entry["record"])
            if seen:
                db.execute("INSERT OR REPLACE INTO covered VALUES (?, ?)", (entry["id"], compact(seen)))
        for need in self._needs(db):
            if need["id"] in card["answered"]:
                db.execute("UPDATE need SET data = ? WHERE id = ?", (compact(dict(need, used=True)), need["id"]))

    def _after(self, db, card, tree, following, note):
        """Where an accepted question goes: done, back on the list, or stopped."""
        judged, task = list(card["claims"]), card["id"]
        needs = self._needs(db)
        still = next((q for q in self._questions(db, tree, needs) if q["id"] == task), None)
        self._free(card, "ready", note)
        card.update(authors=[], earlier=[], reason="", reopened=False, next=following)
        card.update(sent_back="", unfinished=0)
        if not still:
            card.update(status="done", basis=digest(self._claims(tree, judged)))
            return
        card.update(still)
        card["judged"] = still["basis"] if set(still["claims"]) <= set(judged) else None
        card["idle"] = 0 if self._progress(tree, card) != card.get("taken_on") else card.get("idle", 0) + 1
        self._settle(card, needs)

    def _judged_here_too(self, db, tree, key, judged):
        """The other parent was judged in the same packet, so its own question starts from that."""
        card = self._all(db).get(key)
        if not card:
            return
        child, _, role = key.partition("-")
        claims = [c for c in tree["claims"] if (c["kind"], c["person"], c.get("role")) == ("parent", child, role)]
        if card["status"] == "stale" and any(c["rating"] == "confirmed" for c in claims):
            card.update(status="done", reason="", claims=[c["id"] for c in claims])
        elif card["status"] in ("ready", "blocked") and set(card["claims"]) <= judged:
            card.update(status="ready", judged=card["basis"])
            self._settle(card, self._needs(db))
        else:
            return
        self._save(db, card, "sync", "board")

    # Checking

    def problems(self):
        """Everything that no longer matches an accepted review. Under each is how to put it right."""
        whole, parts = self.trouble()
        return whole + [line for _, *lines in parts for line in lines]

    def sound_tree(self):
        """The tree for whatever leaves the case, and for the page: none while there is a problem.

        Every way out takes the tree from here, so that no link goes out that nobody checked as it stands now.
        """
        found = self.problems()
        require(not found, "Put this right first. Nothing leaves the case until then:\n  " + "\n  ".join(found))
        return self.case.valid_tree()

    def trouble(self):
        """What does not add up: what stops everything, and what concerns one claim, source or question, given as
        (ID, what is wrong, how to put it right)."""
        with self.tx() as db:
            try:
                tree = self.case.tree()
                whole = T.problems(tree) or self._moved(db, tree)
            except Refused as error:
                whole = [str(error)]
            if whole:
                return [*whole, RESTORE], []
            try:
                log = self.case.log()
            except Refused as error:
                return [str(error), RESTORE], self._parts(db, tree)
            if log and self._accepted_nothing(db):
                return [
                    f"{self.path.name} was lost or replaced: it holds no review and no search, and this case has "
                    "some. Without it every rating is reviewed again, and the list of searches is set aside",
                    f"{A_COPY} {COMMAND} restore",
                ], []
            whole = self._log_problems(db, log)
            self._keep_sound(db, tree, log)
            return [*whole, RESTORE] if whole else [], self._parts(db, tree)

    @staticmethod
    def _accepted_nothing(db):
        return db.execute("SELECT entries FROM log").fetchone() == (0,)

    @staticmethod
    def _moved(db, tree):
        was = Board._kept(db, "root") or (Board._kept(db, "tree.json") or tree)["root"]
        return [f"tree.json: the starting person was {was} and is now {tree['root']}"] if was != tree["root"] else []

    @staticmethod
    def _log_problems(db, log):
        found = chain_problems(log)
        count, head = db.execute("SELECT entries, head FROM log").fetchone()
        if (len(log), log[-1].get("hash") if log else "") != (count, head):
            found.append(
                "searches.jsonl: does not match what the board accepted. An entry was edited, added or removed"
            )
        return found

    def _parts(self, db, tree):
        """What concerns one claim, source or question, as (ID, what is wrong, how to put it right)."""
        found, again = self.case.document_problems(tree), "have it reviewed again with:"
        there = {row["id"] for row in tree["claims"]}
        for key, why in self._unsound(db, tree).items():
            other = again if key in there else "take it out for good with:"
            way = f"Put it back with: {COMMAND} restore, or {other} {COMMAND} reopen {key} --note WHY"
            found.append((key, f"{key}: {why}", way))
        for key, search in _missing(self._named(db), tree).items():
            if key not in {k for k, *_ in found}:
                way = f"Put it back with: {COMMAND} restore, or say why it is out: {COMMAND} withdraw {key} --note WHY"
                found.append((key, f"{key}: search {search} names it and it is no longer in the tree", way))
        for folder, task, files in db.execute("SELECT folder, task, files FROM packet").fetchall():
            if not self._same_files(folder, files):
                way = f"H{again[1:]} {COMMAND} reopen {task} --note WHY"
                found.append((task, f"work/{folder}: changed after it was accepted", way))
        return found

    def restore(self):
        """Undo what was changed by hand and is wrong in tree.json and searches.jsonl, and say what that was.

        Nothing a command changed is undone, nor is anyone said to be living. The files as they were are set aside.
        """
        with self.tx() as db:
            held = self._kept(db, "tree.json") or NO_TREE
            tree, changed, taken, left = self._mended(db)
            log, entries = self._mended_log(db)
            files = [name for name, value in (("tree.json", tree), ("searches.jsonl", log)) if value is not None]
            require(files, "tree.json and searches.jsonl pass their checks, so there is nothing to put back")
            aside = [self._set_aside(name) for name in files]
            self._write(db, tree, log)
            if tree is not None and not left:  # what is left to do is not yet how the commands left the tree
                self._keep(db, "tree.json", tree)
            self._sync(db)
            found = {"restored": files, "changed": changed + entries, "set_aside": [name for name in aside if name]}
            taken = _told(tree, taken)
            gone = repair.stays_out(held, tree) if tree is not None else []
            told = (("taken_back", taken), ("deleted_by_hand", gone), ("left_to_do", left))
            return dict(found, **{name: said for name, said in told if said})

    def _mended(self, db):
        """The tree with what is wrong undone, every value that changes, the approvals that no longer hold, and what
        is left to do.

        Something is left when an approval cannot be taken back before the owner has said which of two links is wrong.
        That is refused, with the commands that settle it. They run on a tree that passes its checks and on no other,
        so a file that does not is put back first, as far as it goes, and the same words are what is left to do.
        """
        try:
            was = self.case.tree()
            if self._sound(db, was):
                return None, [], [], ""
        except Refused:
            was = None
        tree, taken = self._kept(db, "tree.json"), []
        if not tree and self._accepted_nothing(db) and was and not T.problems(was):
            tree = copy.deepcopy(was)  # the board was lost, and what this tree says without a review can stay
        require(
            tree,
            "There is no earlier version of tree.json to put back. Look for a copy of the whole case folder, in a "
            "backup for example, and put that in its place",
        )
        readable = repair.readable(was)
        if readable:
            tree = self._by_command(db, was, tree)
        alive, claims = repair.said_living(was), {c["id"]: c for c in tree["claims"]}
        for person in tree["people"]:
            person["life"] = "living" if person["id"] in alive else person["life"]
        judged, ruled_out = self._settled(db, tree), [k for k, c in claims.items() if c["rating"] == "rejected"]
        first, left = copy.deepcopy(tree), ""
        db.execute("SAVEPOINT approvals")
        try:
            for key, why in self._unsound(db, tree).items():
                self._forget(db, key)
                taken.append(self._take_back(db, claims[key], why) if key in claims else f"{key}: {why}")
            taken += self._follow(db, tree, {}, judged)
            self._no_loop(tree, ruled_out)
        except Refused as loop:
            if readable and not T.problems(was):
                raise
            db.execute("ROLLBACK TO approvals")
            tree, taken, left = first, [], str(loop)
        for key, search in () if left else _missing(self._named(db), tree).items():
            self._gone(db, tree, key, f"It was deleted by hand and could not be put back. Search {search} names it")
        if readable:
            return tree, repair.differences(was, tree), taken, left
        unread = {"id": "tree.json", "was": "could not be read", "now": "as the commands left it"}
        return tree, [unread], taken, left

    def _mended_log(self, db):
        try:
            was = self.case.log()
            if not self._log_problems(db, was):
                return None, []
        except Refused:
            was = None
        empty = db.execute("SELECT entries FROM log").fetchone() == (0,)
        log = [] if empty else self._kept(db, "searches.jsonl")
        whole = log is not None and not self._log_problems(db, log)
        require(whole, "There is no earlier version of searches.jsonl to put back")
        if was is None:
            return log, [{"id": "searches.jsonl", "was": "could not be read", "now": "as the commands left it"}]
        pairs = enumerate(zip_longest(was, log), 1)
        return log, [{"id": f"R{place}", "was": old, "now": new} for place, (old, new) in pairs if old != new]

    def _set_aside(self, name):
        """Copy a file before it is replaced. Returns the name of the copy, or nothing if there is no file."""
        path, place = self.case.folder / name, 1
        if path.is_symlink() or not path.is_file():
            return ""
        while (self.case.folder / f"{name}.set-aside-{place}").exists():
            place += 1
        copied = path.with_name(f"{name}.set-aside-{place}")
        shutil.copyfile(path, copied)
        copied.chmod(0o600)
        return copied.name

    def _unsound(self, db, tree):
        """Claims whose rating no review stands behind, and why."""
        signed = {claim for (claim,) in db.execute("SELECT claim FROM decision")}
        found = self._lapsed(db, tree)
        for claim in tree["claims"]:
            if claim["rating"] in T.REVIEWED and claim["id"] not in signed:
                found[claim["id"]] = f"rated {claim['rating']} without a signed review"
        return found
