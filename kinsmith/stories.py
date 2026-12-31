"""Short accounts of a person or a moment, in which every sentence rests on a record.

One agent writes a story, this program holds each sentence against what it rests on, and a second agent who did not
write it opens the records and decides.

`stories.json` holds the words of every approved story, for the owner to read. Who wrote and approved it, and what it
rested on then, is on the board. A story is shown only while the two say the same and nothing under it has changed. So
neither an edit of the file nor a command that was killed can put a word on the page that nobody approved.
"""

import functools
import json
import re
import time
from datetime import datetime

from . import approval, dates, grounds, pictures, precheck, privacy
from . import tree as T
from .board import agent_name
from .case import COMMAND, Refused, digest, require, write
from .privacy import joined as _and

FILE = "stories.json"
TABLE = "CREATE TABLE IF NOT EXISTS story (id TEXT PRIMARY KEY, data TEXT NOT NULL)"
WRITING, READING = 60, 30  # minutes that a writer and a reviewer have
EVERY = 5  # accepted questions for each story that may come before research
TRIES = 3  # rounds before a story that keeps coming back is left alone
PARTS = ("title", "people", "place", "opening", "paragraphs", "unknown")
TITLE, WORDS, UNKNOWN = 80, 250, 5  # the most characters, words in the paragraphs, and sentences under `unknown`
SENTENCE = '{"text": "...", "claims": ["C3"], "readings": [{"source": "S4", "says": "the record\'s own words"}]}'
EMPTY = {"text": "", "claims": [], "readings": []}
PICTURES, LONGEST = 4, 300  # the most pictures in a story, and characters in what is written beside one
KINDS = ("family", "record", "place")
PICTURE = ("source", "kind", "after", "caption", "credit", "words")
NOT_THEM = re.compile(r"\s*\bnot the family\b\W*$", re.I)  # the page says it of every picture of a place
LOOK = (
    "Open its file. Does the caption say only what is to be seen and what stands under it? Is it of the family, or "
    "only of the place or the time? The page says so under it by its kind. May somebody on it be living?"
)
OPEN = 'under "What the records do not say"'
STILL = "It made somebody in this story family. Does the title, a sentence or a caption still say so? Then send it back"
BEGUN = ("free", "writing", "written")
MARKS = str.maketrans("\u2018\u2019\u201c\u201d", "''\"\"")


class LookAgain(Refused):
    """Not handed in yet: this names what a reviewer may send back. The same story submitted again goes in."""


def _when(at):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(at))


def _flat(text):
    return " ".join(text.translate(MARKS).split())


def _words(text):
    """What a record says, to compare one copy of it with another. A remark in brackets is no part of it."""
    return _flat(grounds.spoken(text))


# What a story is made of


def _sentence(given, place, wrong):
    """One sentence with what it rests on, or None if it is not written as one."""
    if isinstance(given, dict) and isinstance(given.get("text"), str) and not given.keys() - EMPTY.keys():
        claims, readings = given.get("claims") or [], given.get("readings") or []
        if (
            isinstance(claims, list)
            and all(isinstance(key, str) for key in claims)
            and isinstance(readings, list)
            and all(isinstance(row, dict) and row.keys() == {"source", "says"} for row in readings)
            and all(isinstance(value, str) for row in readings for value in row.values())
        ):
            why = grounds.not_one(given["text"])
            if why:
                wrong.append(f"{place} {why}")
            return {"text": given["text"].strip(), "claims": list(dict.fromkeys(claims)), "readings": readings}
    wrong.append(f"{place} has to be written like this: {SENTENCE}")
    return None


def _form(given):
    """The story as it is kept, and whatever is missing, too long or no part of one."""
    if not isinstance(given, dict):
        return None, [f"It has to hold {', '.join(PARTS)}"]
    wrong = [f"{key} is no part of a story" for key in given if key not in (*PARTS, "pictures")]
    wrong += [f"{key} is missing" for key in PARTS if key not in given]
    story = {key: " ".join(given[key].split()) if isinstance(given.get(key), str) else "" for key in ("title", "place")}
    if not 0 < len(story["title"]) <= TITLE:
        wrong.append(f"title has to be 1 to {TITLE} characters")
    people = given.get("people")
    if not (isinstance(people, list) and people and all(isinstance(key, str) for key in people)):
        wrong.append('people has to list who the story is about, such as ["P2"]')
        people = []
    opening = _sentence(given["opening"], "opening", wrong) if "opening" in given else None
    paragraphs, unknown = given.get("paragraphs"), given.get("unknown")
    if not (isinstance(paragraphs, list) and 2 <= len(paragraphs) <= 5 and all(map(_filled, paragraphs))):
        wrong.append("paragraphs has to hold two to five paragraphs, each a list of sentences")
        paragraphs = []
    if not (_filled(unknown) and len(unknown) <= UNKNOWN):
        wrong.append(f"unknown has to hold 1 to {UNKNOWN} sentences: what the records do not say")
        unknown = []
    paragraphs = [
        [_sentence(row, f"{n}.{m}", wrong) for m, row in enumerate(rows, 1)] for n, rows in enumerate(paragraphs, 1)
    ]
    count = sum(len(row["text"].split()) for rows in paragraphs for row in rows if row)
    if count > WORDS:
        wrong.append(f"The paragraphs hold {count} words, and {WORDS} is the most")
    unknown = [_sentence(row, f"unknown.{n}", wrong) for n, row in enumerate(unknown, 1)]
    story.update(people=list(dict.fromkeys(people)), opening=opening, paragraphs=paragraphs, unknown=unknown)
    shown = _shown(given.get("pictures") or [], len(paragraphs), wrong)
    return dict(story, pictures=shown) if shown else story, wrong


def _filled(rows):
    return isinstance(rows, list) and bool(rows)


def _shown(given, paragraphs, wrong):
    """The pictures of a story as they are kept. None of them while one is not written as it should be."""
    if not isinstance(given, list) or len(given) > PICTURES or not all(isinstance(row, dict) for row in given):
        wrong.append(f"pictures has to be a list of at most four, each with {', '.join(PICTURE)}")
        return []
    found = [_picture(row, f"picture.{n}", paragraphs) for n, row in enumerate(given, 1)]
    lines = [line for _, why in found for line in why]
    rows = [row for row, _ in found]
    if not lines and sum(row["after"] == 0 for row in rows) > 1:
        lines.append("pictures: only one picture can be the large one, with 0 as its after")
    if not lines and len({row["source"] for row in rows}) < len(rows):
        lines.append("pictures: the same one stands there twice")
    wrong += lines
    return [] if lines else rows


def _picture(given, place, paragraphs):
    """One picture with its caption, and whatever is missing or wrong in how it is written."""
    why = [f"{place}: {key} is missing" for key in PICTURE if key not in given]
    why += [f"{place}: {key} is no part of a picture" for key in given if key not in PICTURE]
    if why:
        return given, why
    row = {key: " ".join(text.split()) if isinstance(text, str) else text for key, text in given.items()}
    if row["kind"] not in KINDS:
        why.append(f"{place}: kind has to be one of {', '.join(KINDS)}")
    if type(row["after"]) is not int or not 0 <= row["after"] <= paragraphs:
        why.append(f"{place}: after has to be the number of a paragraph, or 0 for a large one under the opening")
    for key, what in (
        ("source", "which source it is the saved file of, such as S7"),
        ("credit", "who made or keeps it, and why it may be shown"),
        ("words", "what is to be seen on it"),
    ):
        if not (isinstance(row[key], str) and 0 < len(row[key]) <= LONGEST):
            why.append(f"{place}: {key} has to say {what}, in at most {LONGEST} characters")
    caption = row["caption"]
    if row["kind"] == "place" and isinstance(caption, dict) and isinstance(caption.get("text"), str):
        caption = dict(caption, text=NOT_THEM.sub("", caption["text"]))
    return dict(row, caption=_sentence(caption, f"{place}: caption", why)), why


def _told(story):
    """(its place, the sentence) for each sentence that tells the story."""
    rows = [("opening", story["opening"])]
    rows += [(f"{n}.{m}", row) for n, part in enumerate(story["paragraphs"], 1) for m, row in enumerate(part, 1)]
    return [(place, row) for place, row in rows if row]


def _untold(story):
    """(its place, the sentence) for each one that says what is not known."""
    return [(f"unknown.{n}", row) for n, row in enumerate(story["unknown"], 1) if row]


def _pictures(story):
    """(its place, the picture) for each one in a story."""
    return [(f"picture.{n}", row) for n, row in enumerate(story.get("pictures", ()), 1)]


def _captions(story):
    """(its place, the caption) for each picture, with the source whose name says what the picture is."""
    return [(place, dict(row["caption"], picture=row["source"])) for place, row in _pictures(story)]


def _sentences(story):
    return _told(story) + _captions(story) + _untold(story)


def _all_under(rows):
    """What several sentences rest on, as if they were one."""
    readings = {(r["source"], r["says"]): r for _, row in rows for r in row["readings"]}
    return {"claims": [key for _, row in rows for key in row["claims"]], "readings": [*readings.values()]}


# Whether it may be told


class _World:
    """The tree as it is now, to hold a story against. `wrong` has what no longer matches its own review."""

    def __init__(self, case, tree, wrong=()):
        self.case, self.tree, self.wrong, self.pages, self.pictures = case, tree, wrong, {}, {}
        self.people, self.sources, self.claims = (
            {row["id"]: row for row in tree[group]} for group in ("people", "sources", "claims")
        )
        self.living, self.hidden = T.living(tree), privacy.for_brief(tree)
        self.ways = functools.cache(lambda: approval.ways(tree))

    def alive(self, claim):
        return not self.living.isdisjoint((claim["person"], claim.get("other")))

    def names_living(self, text):
        return self.hidden.text(text) != text

    def holders(self, reading):
        """The claims for which these words were read in this source."""
        words = _words(reading["says"])
        return [
            (claim, row)
            for claim in self.claims.values()
            for row in claim["evidence"]
            if words and row["source"] == reading["source"] and words in _words(row["says"])
        ]

    def points_at_living(self, reading):
        """Whether these words name anybody who may be living, or were read only for them."""
        return self.names_living(reading["says"]) or all(self.alive(claim) for claim, _ in self.holders(reading))

    def is_of_the_living(self, key):
        """Whether a source has the name of somebody who may be living, or was read only for them."""
        read = [self.alive(c) for c in self.claims.values() if any(row["source"] == key for row in c["evidence"])]
        return self.names_living(self.sources.get(key, {}).get("citation", "")) or (bool(read) and all(read))

    def under(self, story):
        """All that a story stands on, as it is now, to be kept with its approval."""
        every = _all_under(_sentences(story))
        shown = [{"source": row["source"]} for _, row in _pictures(story)]
        claims = [self.claims[key] for key in every["claims"] if key in self.claims]
        about = [{"person": key, "evidence": []} for key in story["people"]]
        seen = approval.seen(self.tree, [*claims, *about, {"person": None, "evidence": every["readings"] + shown}])
        return {
            "claims": {claim["id"]: _judged(claim) for claim in claims},
            "readings": {
                f"{row['source']} {row['says']}": {
                    c["id"]: [c["rating"], digest(read)] for c, read in self.holders(row)
                }
                for row in every["readings"]
            },
            "people": {person["id"]: person for person in seen["people"]},
            "sources": {source["id"]: [digest(source), self._page(source.get("file"))] for source in seen["sources"]},
            "links": self.links(story),
        }

    def links(self, story):
        """{link: how sure it is} for all that make family of those a story is about or has a record of."""
        every = _all_under(_sentences(story))
        claims = [self.claims[key] for key in every["claims"] if key in self.claims]
        claims += [claim for row in every["readings"] for claim, _ in self.holders(row)]
        people = [*story["people"], *(key for claim in claims for key in (claim["person"], claim.get("other")))]
        return {key: self.claims[key]["rating"] for one in people for key in self.ways().get(one, ())}

    def fell(self, links):
        """{link: its rating now} for each that is less sure than it was. One that is surer takes nothing away."""
        now, sure = {key: self.claims.get(key, {"rating": "rejected"})["rating"] for key in links}, T.RATINGS.index
        return {key: now[key] for key, was in links.items() if now[key] == "rejected" or sure(now[key]) < sure(was)}

    def _page(self, name):
        """The fingerprint of a saved page as it is on the disk now, or "" where there is none."""
        if name and name not in self.pages:
            try:
                self.pages[name] = digest(self.case.document(name).read_bytes())
            except (Refused, OSError):
                self.pages[name] = ""
        return self.pages.get(name, "")

    def kind(self, picture):
        """What a picture is of, as the page has it. A story alone cannot say that it is of the family."""
        counts = (claim for claim in self.claims.values() if claim["rating"] in (*T.PROVED, "family"))
        rests = any(row["source"] == picture["source"] for claim in counts for row in claim["evidence"])
        return "place" if picture["kind"] == "family" and not rests else picture["kind"]

    def picture(self, key):
        """The picture in the saved file of a source as a page may have it, or None, and why there is none."""
        if key not in self.pictures:
            source, found, why = self.sources.get(key), None, ""
            if not source:
                why = f"{key} is not in the tree"
            elif not source.get("file"):
                why = f"{key} has no saved file"
            else:
                try:
                    found = pictures.clean(self.case.document(source["file"]).read_bytes())
                except (Refused, OSError) as error:
                    why = f"{key} cannot be shown: {error}"
            self.pictures[key] = found, why
        return self.pictures[key]

    def _beside(self, story):
        """(its place, the words) for all that is written beside the pictures of a story."""
        return [(place, text) for place, row in _pictures(story) for text in (row["credit"], row["words"])]

    def changed(self, story, before):
        """The IDs of what changed under a story since. Another spelling of a name changes nobody."""
        now, found = self.under(story), []
        for part in ("claims", "sources", "people"):
            for key in dict.fromkeys([*before[part], *now[part]]):
                old, new = before[part].get(key), now[part].get(key)
                if not (old and new and _same_person(old, new) if part == "people" else old == new):
                    found.append(key)
        for key, old in before["readings"].items():
            new = now["readings"].get(key, {})
            found += [claim for claim, value in old.items() if new.get(claim) != value]
        # An approval from before 0.1.0 does not say which links it rests on, so it is given once more.
        return list(
            dict.fromkeys([*found, *(self.fell(before["links"]) if "links" in before else ["What it rests on"])])
        )

    def touches_living(self, story):
        """Whether a story is about, names or rests on anybody who may be living, as the tree has it now."""
        rows = _sentences(story)
        every = _all_under(rows)
        texts = [story["title"], story["place"], *(row["text"] for _, row in rows)]
        texts += [text for _, text in self._beside(story)]
        return (
            not self.living.isdisjoint(story["people"])
            or any(self.alive(self.claims[key]) for key in every["claims"])
            or any(map(self.points_at_living, every["readings"]))
            or any(map(self.names_living, texts))
            or any(self.is_of_the_living(row["source"]) for _, row in _pictures(story))
        )

    def family(self, sentence):
        """Whether any of it is only what the family said."""
        held = [[claim["rating"] for claim, _ in self.holders(row)] for row in sentence["readings"]]
        return any(self.claims[key]["rating"] == "family" for key in sentence["claims"] if key in self.claims) or any(
            ratings and set(ratings) == {"family"} for ratings in held
        )

    def refuses(self, person, story):
        """Everything that keeps this story from being handed in, each with its place in the story."""
        story, found = _form(story)
        if story is None:
            return found
        told, rows = _told(story), _sentences(story)
        found += self._people(person, story, _all_under(told + _untold(story)))
        whys = [(place, self.picture(row["source"])[1]) for place, row in _pictures(story)]
        found += [f"{place}: {why}" for place, why in whys if why]
        for place, row in rows:
            lines = self._carried(row, place.startswith("unknown"))
            found += [f"{place}: {line}" for line in lines or grounds.refused(row["text"], self._under(row))]
        whole = self._under(_all_under(told))
        found += [f"place: {line}" for line in grounds.refused(story["place"], whole)]
        for line in grounds.refused(story["title"], whole):  # a title has no field for what is under it
            line = line.replace("under it", "in the story")
            number = line.endswith(("that number", "in that time"))
            found.append(f"title: {line}{', so leave the number out of the title' if number else ''}")
        texts = [("title", story["title"]), ("place", story["place"]), *((place, row["text"]) for place, row in rows)]
        named = [place for place, text in texts + self._beside(story) if self.names_living(text)]
        named += [place for place, row in _pictures(story) if self.is_of_the_living(row["source"])]
        return found + [
            f"{place}: this names or points to somebody who may be living. Leave them out"
            for place in dict.fromkeys(named)
        ]

    def _under(self, sentence):
        return grounds.under(self.tree, sentence)

    def sources_of(self, sentence):
        """The sources that a sentence rests on."""
        claims = (self.claims[key] for key in sentence["claims"])
        return {r["source"] for claim in claims for r in claim["evidence"]} | {
            r["source"] for r in sentence["readings"]
        }

    def sure(self, sentence):
        """How sure the weakest thing under a sentence is. What a record says is as sure as how it was read."""
        found = [self.claims[key]["rating"] for key in sentence["claims"]]
        for reading in sentence["readings"]:
            holders = self.holders(reading)
            read = any(row["access"] in ("original", "copy") for _, row in holders)
            family = all(claim["rating"] == "family" for claim, _ in holders)
            found.append("family" if family else "confirmed" if read else "probable")
        return min(found, key=T.RATINGS.index)

    def _people(self, person, story, under):
        found = [] if person in story["people"] else [f"people: {person} has to be one of those it is about"]
        names, cited = (
            self._under(under).names,
            {self.claims[key]["person"] for key in under["claims"] if key in self.claims},
        )
        cited |= {self.claims[key].get("other") for key in under["claims"] if key in self.claims}
        for key in story["people"]:
            if key not in self.people:
                found.append(f"people: {key} is not in the tree")
            elif key in self.living:
                found.append(f"people: {key} may be living, and no story is about anybody living")
            elif key not in cited and not names.intersection(grounds.fold(self.people[key]["name"]).split()):
                found.append(f"people: nothing in this story is about {key}")
        return found

    def _carried(self, sentence, unknown):
        """What is wrong with what a sentence rests on."""
        if not sentence["claims"] and not sentence["readings"]:
            return ["it rests on nothing. Name what carries it, or take it out"]
        found = []
        for key in sentence["claims"]:
            claim = self.claims.get(key)
            if not claim:
                found.append(f"{key} is not in the tree")
            elif self.alive(claim):
                found.append(f"{key} is about somebody who may be living")
            elif key in self.wrong:
                found.append(f"{key} does not match its review. See: {COMMAND} check")
            elif not unknown and claim["rating"] not in (*T.PROVED, "family"):
                state = "was ruled out" if claim["rating"] == "rejected" else "is uncertain"
                found.append(f"{key} {state}, so it can stand only {OPEN}")
        for row in sentence["readings"]:
            key, holders = row["source"], self.holders(row)
            sound = [claim for claim, _ in holders if claim["id"] not in self.wrong]
            if key not in self.sources:
                found.append(f"{key} is not in the tree")
            elif not holders:
                found.append(f"{key} was not read as '{row['says']}'. Copy the words as known.json has them")
            elif self.points_at_living(row):
                found.append(f"the words from {key} are about somebody who may be living, or name them")
            elif key in self.wrong or not sound:
                found.append(f"what was read in {key} does not match its review. See: {COMMAND} check")
            elif not unknown and not any(claim["review"] or claim["rating"] == "family" for claim in sound):
                found.append(f"nobody has judged what was read in {key}, so it can stand only {OPEN}")
        if not found and self.family(sentence) and not grounds.FAMILY.search(sentence["text"]):
            found.append('it rests on what the family said. Say so in it, such as "The family says that ..."')
        return found

    def doubts(self, story):
        """What a reviewer may send back, for the writer to put right first. What is left is shown to the reviewer."""
        told, sentences = _told(story) + _captions(story), _sentences(story)
        screen, whole = privacy.Screen(self.tree), self._under(_all_under(_told(story) + _untold(story)))
        texts = [story["title"], *(row["text"] for _, row in sentences)]
        small = {word for text in (*texts, *whole.told) for word in text.split() if word[:1].islower()}
        small = {grounds.fold(word) for word in small}
        rows = [("title", story["title"], whole, ()), ("place", story["place"], whole, ())]
        rows += [(place, row["text"], self._under(row), ()) for place, row in sentences]
        credit = []
        kin = {word for p in self.tree["people"] for word in grounds.fold(" ".join([p["name"], *p["aliases"]])).split()}
        for place, row in _pictures(story):
            called = self._under(dict(row["caption"], picture=row["source"]))
            for text in (row["credit"], row["words"]):
                # What is to be seen needs no record, and a word that only opens a sentence is no name but one of theirs
                rows.append((place, text, called, set(grounds.fold(text).split()) - kin))
            credit += [f"{place}: credit: {line}" for line in grounds.refused(row["credit"], called)]
        found = credit + ([] if story["place"] else ["place: it is empty. Give the place as the records have it"])
        for place, text, ground, seen in rows:
            names = grounds.unnamed(text, ground, small.union(seen))
            if names:
                found.append(f"{place}: nothing under it has the name {_and(names)}. Add what does, or take it out")
            added = [] if seen or place.startswith("unknown") else grounds.added(text, ground)
            if added:
                found.append(f"{place}: {_and(added)}: no record under it says so. Take it out, unless one does")
            related = [] if seen or place.startswith("unknown") else grounds.kinship(text, ground)
            if related:
                found.append(
                    f"{place}: {_and(related)}: no link under it says so. Name the claim that does, or take it out"
                )
            today = grounds.of_today(text)
            if today:
                found.append(f"{place}: {_and(today)}: somebody who may be living could be meant. Leave them out")
            if screen.said(text) != text:
                found.append(
                    f"{place}: a name in it is also that of somebody who may be living, so a copy for relatives would "
                    "leave this story out"
                )
        for place, row in _pictures(story):
            if self.kind(row) != row["kind"]:
                found.append(
                    f"{place}: no claim that counts rests on {row['source']}, so the case does not say who is on it. "
                    'The page will say "Not the family" under it'
                )
        for place, row in told:
            unsure = [key for key in row["claims"] if self.claims[key]["rating"] == "probable"]
            if unsure and not grounds.DOUBT.search(row["text"]):
                found.append(f"{place}: {_and(unsure)} is only probable. Say so in the sentence")
        return found


def _judged(claim):
    """A claim without the words of its review, which may be given again and say the same."""
    return digest(
        [{key: value for key, value in claim.items() if key not in ("review", "reason")}, bool(claim["review"])]
    )


def _same_person(old, new):
    names = {new["name"], *new.get("aliases", ())}
    return names.issuperset(old.get("aliases", ())) and all(
        old.get(key) == new.get(key) for key in ("name", "born", "died")
    )


# The stories of a case


def _blank(key, person):
    return dict(
        id=key,
        person=person,
        status="free",  # free, writing, written, approved or skipped
        owner=None,  # who is writing it now, until `expires`
        expires=None,
        hold=None,  # the reviewer who has it open
        folder="",
        writers=[],
        text=None,  # as it was handed in
        left=[],  # what the writer was shown and left as it was
        warned=[],
        sent_back="",
        approval=None,
        notes=[],
        tries=0,
        accepted=0,  # questions accepted when it was last begun
    )


def _in_file(case):
    """{ID: the words of the story} in stories.json, or None where there is no such file."""
    if not (case.folder / FILE).exists():
        return None
    try:
        found = case.json(FILE)
        rows = found.get("stories") if isinstance(found, dict) else None
        require(isinstance(rows, list) and all(isinstance(row, dict) for row in rows), f"{FILE}: holds no stories")
        keys = [row.get("id") for row in rows]
        good = all(isinstance(key, str) and re.fullmatch("T[1-9][0-9]{0,8}", key) for key in keys)
        require(good and len({*keys}) == len(keys), f"{FILE}: each story needs an ID of its own, such as T1")
    except Refused as error:
        raise Refused(
            f"{error}. No story is shown until it can be read. Put a good copy in its place, or set it aside, and the "
            f"stories come back as they were approved: mv {FILE} {FILE}.damaged"
        ) from None
    return {row["id"]: {key: value for key, value in row.items() if key != "id"} for row in rows}


def _wrong(board):
    whole, parts = board.trouble()
    require(not whole, f"Something in the case has to be put right first. See: {COMMAND} check")
    return {key for key, *_ in parts}


class _Shelf:
    """Every story of a case inside one transaction, which other writers wait for."""

    def __init__(self, board, db, wrong=()):
        db.execute(TABLE)
        self.board, self.case, self.db = board, board.case, db
        self.world = _World(board.case, board.case.valid_tree(), wrong)
        found = {key: json.loads(data) for key, data in db.execute("SELECT id, data FROM story")}
        self.off = found.pop("off", False)  # the owner wants none
        self.rows, self.file, self.damage = found, None, ""
        try:
            self.file = _in_file(board.case)
        except Refused as error:
            self.damage = str(error)
        for key in (self.file or {}).keys() - found.keys():  # put there by hand, or the board was lost
            self.rows[key] = dict(_blank(key, self._somebody(self.file[key])), status="approved")

    def _somebody(self, story):
        """Who a story that the board knows nothing of is about, if that can be told."""
        people = story.get("people")
        found = [key for key in people if isinstance(key, str)] if isinstance(people, list) else []
        return next((key for key in found if key in self.world.people and key not in self.world.living), "")

    def words(self, row):
        """A story as the owner can read it: in the file, or on the board where there is no file. None if it is gone."""
        if self.file is None:
            return row["approval"] and row["approval"]["story"]
        return self.file.get(row["id"])

    def shown(self, row):
        """Whether the words, and all they stand on, are still what a second agent approved."""
        given = row["approval"]
        return bool(
            given
            and row["status"] != "skipped"
            and self.words(row) == given["story"]
            and not self.world.changed(given["story"], given["under"])
            and not self.world.touches_living(given["story"])
        )

    def state(self, row):
        now, status = self.board.clock(), row["status"]
        if status == "skipped":
            return "skipped"
        if status == "writing" and row["expires"] > now:
            return "writing"
        if status == "written" and not self.world.refuses(row["person"], row["text"]):
            return "in review" if row["hold"] and row["hold"]["expires"] > now else "to review"
        if status != "approved":
            return "to write"
        if self.shown(row):
            return "shown"
        if self.words(row) is None:
            return "taken out"
        return "to write again" if self.world.refuses(row["person"], self.words(row)) else "to review again"

    def begins(self, row):
        """Note how far research was, so that the next story waits for as much again."""
        row["accepted"] = self.accepted()

    def accepted(self):
        return self.db.execute("SELECT count(*) FROM history WHERE action = 'accept'").fetchone()[0]

    def why(self, row):
        """What the next writer has to put right."""
        text = self.words(row) if row["status"] == "approved" and not self.shown(row) else row["text"]
        return row["sent_back"] or "\n".join(self.world.refuses(row["person"], text) if text else ())

    def changed(self, row):
        """What a second agent has to look at again."""
        given = row["approval"]
        same = given and self.words(row) == given["story"]
        found = self.world.changed(given["story"], given["under"]) if same else [FILE]
        return f"{_and(found)} changed since it was approved" if found else ""

    def save(self, row, action="", agent=""):
        self.db.execute("INSERT OR REPLACE INTO story VALUES (?, ?)", (row["id"], json.dumps(row, ensure_ascii=False)))
        if action:
            title = (row["text"] or {}).get("title") or self.about(row["person"])
            self.board._history(self.db, dict(id=row["id"], title=title, notes=row["notes"]), action, agent)

    def about(self, person):
        return f"A story about {self.world.hidden.name(self.world.people[person]['name'])}"

    def row(self, key):
        require(key in self.rows, f"There is no story {key}. See: {COMMAND} story list")
        return self.rows[key]

    def new(self, person):
        row = self.world.people.get(person)
        require(row, f"There is nobody {person} in the tree")
        require(person not in self.world.living, f"{person} may be living, and no story is about anybody living")
        numbers = [int(key[1:]) for key in (*self.rows, *(self.file or ()))]
        return _blank(f"T{1 + max(numbers, default=0)}", person)

    def named(self, person):
        return {"person": person, "title": self.about(person)}

    def step(self, row):
        """What can be done for this story now, or None. One that was begun is finished before anything new."""
        state = self.state(row)
        again, writes = state.endswith("again"), state.startswith("to write")
        if not row["person"] or not state.startswith("to ") or (writes and row["tries"] >= TRIES):
            return None
        do = "story" if writes else "story-review"
        return dict(self.named(row["person"]), do=do, story=row["id"], early=not again, first=False)

    def folder(self, row):
        """A new work folder, with what may be used and the file to fill in."""
        number = 1
        while (self.case.folder / "work" / f"{row['id']}-{number}").exists():
            number += 1
        row["folder"] = f"{row['id']}-{number}"
        path = self.case.folder / "work" / row["folder"]
        path.mkdir(mode=0o700)
        text = self.words(row) if row["status"] == "approved" else row["text"]
        text = text or dict(
            title="", people=[row["person"]], place="", opening=EMPTY, paragraphs=[[EMPTY], [EMPTY]], unknown=[EMPTY]
        )
        known = privacy.unworded(self.known(row["person"]), self.world.hidden.part)
        write(path / "known.json", _lines(known))
        write(path / "story.json", json.dumps(text, indent=1, ensure_ascii=False) + "\n")

    def known(self, person):
        """What may be told about somebody and those next to them: each claim, how sure it is, and what was read."""
        world, near = self.world, {person}
        for _ in range(2):
            claims = [c for c in world.claims.values() if not world.alive(c) and near & {c["person"], c.get("other")}]
            near = near | {key for c in claims for key in (c["person"], c.get("other")) if key}
        rows = []
        for claim in claims:
            readings = [_read(r) for r in claim["evidence"] if not world.names_living(r["says"])]
            words = {key: claim[key] for key in ("summary", "date", "place") if claim.get(key)}
            words = {key: text for key, text in words.items() if not world.names_living(text)}
            rows.append(dict(id=claim["id"], rating=claim["rating"], use=_use(claim), **words, readings=readings))
        used = {row["source"] for claim in rows for row in claim["readings"]}
        people = [world.people[key] for key in sorted(near, key=T.number)]
        return {
            "people": [
                {key: row[key] for key in ("id", "name", "aliases", "born", "died") if row.get(key)} for row in people
            ],
            "claims": rows,
            "pictures": [
                {key: row[key] for key in ("id", "citation", "file")}
                for row in world.tree["sources"]
                if row.get("file", "").lower().endswith((".jpg", ".jpeg", ".png"))
                and not world.is_of_the_living(row["id"])
            ],
            "sources": [
                {key: row[key] for key in ("id", "citation", "file", "url") if row.get(key)}
                for row in world.tree["sources"]
                if row["id"] in used and not world.names_living(row["citation"])
            ],
        }

    def wanted_again(self, rows, agent, key):
        """Undo a `skip`: a story comes back as it was, and a person can be written about."""
        for row in rows:
            row["status"] = "approved" if row["approval"] else "free"
            self.save(row, "story-wanted", agent)
            if not row["text"] and not row["approval"]:  # nothing was ever written
                self.db.execute("DELETE FROM story WHERE id = ?", (row["id"],))
        if not key:
            self.db.execute("DELETE FROM story WHERE id = 'off'")
        return {"wanted": key or "all", "next": f"{COMMAND} next"}

    def reply(self, row):
        """What a command about a story answers with: where it stands and what comes next."""
        key, work = row["id"], f"work/{row['folder']}"
        found = {"story": key, "about": row["person"], "status": row["status"]}
        if row["status"] == "writing":
            found.update(file=f"{work}/story.json", known=f"{work}/known.json", until=_when(row["expires"]))
            if row["sent_back"]:
                found["sent_back"] = row["sent_back"]
            found["next"] = f"Fill in the file, then: {COMMAND} story submit {key} --agent {row['owner']}"
        else:
            found["next"] = f"{COMMAND} next"
        return found


def _read(reading):
    """A reading as a writer gets it: the record's words, and apart from them what an agent remarked."""
    remarks = "; ".join(grounds.REMARK.findall(reading["says"]))
    found = {"source": reading["source"], "says": grounds.spoken(reading["says"])}
    return dict(found, remark=remarks) if remarks else found


def _use(claim):
    """Where in a story a claim can stand."""
    if claim["rating"] in T.PROVED:
        return "anywhere" + (", said as probable" if claim["rating"] == "probable" else "")
    if claim["rating"] == "family":
        return "anywhere, said as what the family says"
    also = ". The words of its readings can stand anywhere, for what the record says" if claim["review"] else ""
    return f"only {OPEN}{also}"


def _lines(found):
    """JSON with one line for each row."""
    parts = [
        f'"{key}": [\n' + ",\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n]"
        for key, rows in found.items()
    ]
    return "{\n" + ",\n".join(parts) + "\n}\n"


def _open(board, db, wrong=()):
    shelf = _Shelf(board, db, wrong)
    require(not shelf.damage, shelf.damage)
    return shelf


def start(board, key, agent):
    """Take a story under this name: a new one about a person, or one that has to be written again."""
    agent, wrong = agent_name(agent), _wrong(board)
    with board.tx() as db:
        shelf, until = _open(board, db, wrong), int(board.clock()) + WRITING * 60
        begun = [row for row in shelf.rows.values() if row["person"] == key and row["status"] in BEGUN]
        row = shelf.row(key) if key[:1] == "T" else begun[0] if begun else shelf.new(key)
        state = shelf.state(row)
        if state == "writing" and row["owner"] == agent:
            row["expires"] = until
            shelf.save(row)
            return shelf.reply(row)
        require(
            state != "writing",
            f"{row['owner']} is writing {row['id']} until {_when(row['expires'] or 0)}. Stop, and say so",
        )
        require(state in ("to write", "to write again", "shown"), f"{row['id']} is {state}. Stop, and say so")
        require(row["person"], f"{row['id']} names nobody it is about, so it cannot be written again")
        row["sent_back"] = shelf.why(row)
        if state != "to write" or not row["tries"]:
            shelf.begins(row)
        shelf.folder(row)
        row.update(status="writing", owner=agent, expires=until, hold=None, warned=[], tries=row["tries"] + 1)
        row["writers"] = sorted({*row["writers"], agent})
        shelf.save(row, "story-start", agent)
        return shelf.reply(row)


def submit(board, key, agent):
    """Hand a story in for review, once each sentence says no more than what stands under it."""
    agent, wrong = agent_name(agent), _wrong(board)
    with board.tx() as db:
        shelf = _open(board, db, wrong)
        row = shelf.row(key)
        require(row["status"] == "writing" and row["owner"] == agent, f"{agent} is not writing {key}. Stop, and say so")
        name = f"work/{row['folder']}/story.json"
        given = board.case.json(name)
        found = shelf.world.refuses(row["person"], given)
        require(not found, f"Not handed in. Put this right in {name} and submit again:\n  " + "\n  ".join(found))
        story, _ = _form(given)
        left = shelf.world.doubts(story)
        fresh = [line for line in left if line not in row["warned"]]
        if fresh:
            row["warned"] += fresh
            shelf.save(row)
        else:
            row.update(status="written", owner=None, expires=None, text=story, left=left, sent_back="")
            shelf.save(row, "story-submit", agent)
            return shelf.reply(row)
    raise LookAgain(  # outside, so that what was shown is kept
        "Not handed in yet. A reviewer may send this back:\n  " + "\n  ".join(left) + f"\nPut right what is wrong in "
        f"{name}. Then run the same submit again: what is left goes in, and the reviewer sees it."
    )


def stop(board, key, agent):
    """Hand a story back for an agent that is gone, whether it was writing or reviewing."""
    agent = agent_name(agent)
    with board.tx() as db:
        shelf = _open(board, db)
        row = shelf.row(key)
        reading = row["hold"] and row["hold"]["owner"] == agent
        require(reading or (row["status"] == "writing" and row["owner"] == agent), f"{agent} does not have {key}")
        row.update(hold=None) if reading else row.update(status="free", owner=None, expires=None)
        shelf.save(row, "story-stop", agent)
        return shelf.reply(row)


def skip(board, key="", note="", agent="owner", undo=False):
    """No story about somebody, not this one, or none at all: the owner's word, or a writer's with nothing to tell."""
    agent = agent_name(agent)
    with board.tx() as db:
        shelf = _open(board, db)
        if key[:1] == "T":
            rows = [shelf.row(key)]
        elif key:
            rows = [row for row in shelf.rows.values() if row["person"] == key]
        else:
            rows = [row for row in shelf.rows.values() if row["status"] in BEGUN]
        if undo:
            return shelf.wanted_again([row for row in rows if key and row["status"] == "skipped"], agent, key)
        rows = rows or ([shelf.new(key)] if key else [])
        if not key:
            db.execute("INSERT OR REPLACE INTO story VALUES ('off', 'true')")
        if agent != "owner":
            mine = key and all(row["status"] == "writing" and row["owner"] == agent for row in rows)
            require(mine, f"{agent} is not writing {key or 'any of them'}")
            require(note.strip(), "Say why there is nothing to tell, with --note")
        for row in rows:
            row.update(status="skipped", owner=None, expires=None, hold=None)
            row["notes"].append(f"{agent}: {note.strip() or 'not wanted'}")
            shelf.save(row, "story-skip", agent)
        left = [row["id"] for row in shelf.rows.values() if shelf.shown(row)]
        also = {"still_shown": left, "take_away": f"{COMMAND} story skip {left[0]}"} if left and not key else {}
        return dict({"skipped": [row["id"] for row in rows] if key else "all"}, **also, next=f"{COMMAND} next")


# The review


def review(board, key, agent, decision="", opened="", note="", sentences=()):
    """Open a story to judge it, or decide on the one this agent has open."""
    agent, wrong = agent_name(agent), _wrong(board)
    with board.tx() as db:
        shelf = _open(board, db, wrong)
        row = shelf.row(key)
        require(
            agent not in row["writers"] and agent != "coordinator",
            f"{agent} wrote {key} or runs the board. A separate reviewer must decide",
        )
        if not decision:
            return privacy.unworded(_laid_out(shelf, row, agent), shelf.world.hidden.part)
        mine = row["status"] == "written" and row["hold"] and row["hold"]["owner"] == agent
        require(mine, f"Open it first, to see what you decide on: {COMMAND} story review {key} --agent {agent}")
        require(note.strip(), "Say why, with --note")
        if decision == "return":
            _send_back(shelf, row, agent, note.strip(), sentences)
        else:
            _pass(shelf, row, agent, opened)
        return shelf.reply(row)


def _mark(shelf, row):
    """What a reviewer has before them: the words, all they stand on and what the file holds."""
    return digest([row["text"], shelf.world.under(row["text"]), shelf.file and shelf.file.get(row["id"])])


def _laid_out(shelf, row, agent):
    """Everything a reviewer needs, kept for this one for a while."""
    key, state, world = row["id"], shelf.state(row), shelf.world
    mine = state == "in review" and row["hold"]["owner"] == agent
    if state == "in review" and not mine:
        raise Refused(
            f"{row['hold']['owner']} is reviewing {key} until {_when(row['hold']['expires'])}. Stop, and say so"
        )
    require(
        mine or state in ("to review", "to review again"),
        f"{key} is {state}. There is nothing to review. Stop, and say so",
    )
    if state == "to review again":
        story, given = _form(shelf.words(row))[0], row["approval"]
        fell = world.fell(given["under"].get("links", {})) if given else {}
        fell = [
            f"whole: {key} {'was ruled out or withdrawn' if now == 'rejected' else 'is now rated ' + now}. {STILL}"
            for key, now in fell.items()
        ]
        row.update(status="written", text=story, left=fell + world.doubts(story), sent_back="")
        shelf.begins(row)
    row["hold"] = {"owner": agent, "expires": int(shelf.board.clock()) + READING * 60, "mark": _mark(shelf, row)}
    shelf.save(row)
    story, command = row["text"], f"{COMMAND} story review {key} --agent {agent}"
    rows = _told(story) + _untold(story)
    used = {source for _, sentence in _sentences(story) for source in world.sources_of(sentence)}
    used |= {row["source"] for _, row in _pictures(story)}
    shown = [
        dict(
            _beside(world, place, row["caption"]),
            **{key: row[key] for key in PICTURE if key != "caption"},
            file=world.sources[row["source"]]["file"],
        )
        for place, row in _pictures(story)
    ]
    return {
        "story": key,
        "title": story["title"],
        "about": [world.hidden.name(world.people[person]["name"]) for person in story["people"]],
        "place": story["place"],
        "sentences": [_beside(world, place, sentence) for place, sentence in rows],
        **({"pictures": shown, "of_each_picture": LOOK} if shown else {}),
        "sources": [
            {part: source[part] for part in ("id", "citation", "file", "url") if source.get(part)}
            for source in world.tree["sources"]
            if source["id"] in used
        ],
        "look_at": _once(
            [*_read_for_another(world, story), *_only_counted(world, story), *_not_in_the_file(shelf, story)]
        )
        + row["left"],
        "pass": f"{command} --pass --opened 'IDS OF THE SOURCES YOU OPENED' --note 'WHERE IN EACH, AND WHY'",
        "return": f"{command} --return --sentence 1.2 --note 'WHAT IT SAYS THAT THE RECORD DOES NOT'",
    }


def _beside(world, place, sentence):
    """A sentence with what it rests on next to it."""
    claims = [{part: world.claims[key][part] for part in ("id", "rating", "summary")} for key in sentence["claims"]]
    return {"n": place, "text": sentence["text"], "claims": claims, "readings": sentence["readings"]}


def _once(found):
    """The same thing said of several sentences, said once with the place of each."""
    places = {}
    for place, said in found:
        places.setdefault(said, []).append(place)
    return [f"{_and(list(dict.fromkeys(where)))}: {said}" for said, where in places.items()]


def _read_for_another(world, story):
    """Sentences on the words of a record that was read only for what was ruled out or left open."""
    found = []
    for place, sentence in _told(story) + _captions(story):
        for row in sentence["readings"]:
            claims = [claim for claim, _ in world.holders(row)]
            if all(claim["rating"] in ("rejected", "uncertain") for claim in claims):
                keys = _and(sorted({claim["id"] for claim in claims}, key=T.number))
                said = f"{row['source']} was read only for {keys}, which was ruled out or is uncertain"
                found.append((place, f"{said}. It carries what the record says, and not who that was"))
    return found


def _only_counted(world, story):
    """Numbers that no record gives. The program can count between two years, and not tell whether they are the right
    ones."""
    title = {"text": story["title"], **_all_under(_told(story))}
    asked = "Are those what it is said to lie between, such as the birth of this person and what the sentence tells?"
    rows = [("title", title), *_sentences(story)]
    return [
        (place, f"{line}. {asked}") for place, row in rows for line in grounds.counted(row["text"], world._under(row))
    ]


def _not_in_the_file(shelf, story):
    """Words of a record that its saved file does not hold, as far as this program can read it."""
    found = []
    for place, sentence in _sentences(story):
        for row in sentence["readings"]:
            text = precheck._saved(shelf.world.sources[row["source"]], shelf.case)
            words = grounds.spoken(row["says"])
            held = not text or grounds._joined(words) in grounds._joined(text)
            if not held and not precheck._translated(words, text):
                found.append((place, f"the saved file of {row['source']} does not hold '{words}'"))
    return found


def _send_back(shelf, row, agent, note, sentences):
    story = row["text"]
    places = ["title", "place", *(place for place, _ in _sentences(story)), "whole"]
    known = bool(sentences) and all(place in places for place in sentences)
    require(known, f"Name the sentence with --sentence. It is one of: {', '.join(places)}")
    said = f"{agent}: {_and(sentences)}: {note}"
    row.update(status="free", hold=None, sent_back=said, notes=[*row["notes"], said])
    shelf.save(row, "story-return", agent)


def _pass(shelf, row, agent, opened):
    key, story, world = row["id"], row["text"], shelf.world
    require(
        row["hold"]["mark"] == _mark(shelf, row),
        f"{key} or something under it changed since you opened it. Open it again",
    )
    found = world.refuses(row["person"], story)
    require(not found, f"{key} can no longer be passed:\n  " + "\n  ".join(found))
    said = re.split(r"[\s,;]+", opened.strip())
    read = {*said} if all(re.fullmatch(r"S\d+", word) for word in said) else set()
    left = [
        f"{place} ({' or '.join(sorted(world.sources_of(sentence), key=T.number))})"
        for place, sentence in _sentences(story)
        if read.isdisjoint(world.sources_of(sentence))
    ]
    left += [f"{place} ({row['source']})" for place, row in _pictures(story) if row["source"] not in read]
    require(
        not left,
        f"--opened names no source for {', '.join(left)}. Open one for each sentence, and give the IDs with no other "
        "word, such as: --opened S1 S3. If you cannot open one, use --return",
    )
    now = int(shelf.board.clock())
    date = datetime.fromtimestamp(now).date().isoformat()
    row["approval"] = dict(story=story, under=world.under(story), reviewer=agent, date=date, at=now)
    held = {other["id"]: shelf.words(other) for other in shelf.rows.values()}
    held = {**{other: words for other, words in held.items() if words}, key: story}
    rows = [dict(id=other, **held[other]) for other in sorted(held, key=T.number)]
    write(shelf.case.folder / FILE, json.dumps({"stories": rows}, indent=1, ensure_ascii=False) + "\n")
    row.update(status="approved", hold=None, sent_back="", tries=0)
    shelf.save(row, "story-pass", agent)


# What comes next


def out(board):
    """Everyone at work on a story now, as the board names those at work on a question."""
    with board.tx() as db:
        db.execute(TABLE)
        rows = [json.loads(data) for key, data in db.execute("SELECT id, data FROM story") if key != "off"]
    held = [
        dict(id=row["id"], owner=row["owner"], expires=row["expires"]) for row in rows if row["status"] == "writing"
    ]
    held += [dict(row["hold"], id=row["id"]) for row in rows if row["hold"]]
    return [row for row in held if row["expires"] > board.clock()]


def due(board, wrong=()):
    """What can be done for a story now, likeliest first. `early` says that it may come before research.

    A story that was begun is finished first, then one that lost its approval is looked at again, then a new one is
    written. Of the last two kinds one is early, once enough questions were accepted since the one before.
    """
    with board.tx() as db:
        shelf = _Shelf(board, db, wrong)
        if shelf.damage:
            return []
        rows = sorted(shelf.rows.values(), key=lambda row: T.number(row["id"]))
        found = [step for row in rows for step in [shelf.step(row)] if step and (step["early"] or not shelf.off)]
        found.sort(key=lambda step: (not step["early"], step["do"] == "story"))
        taken = {key for row in rows for key in (row["person"], *((row["text"] or {}).get("people") or ()))}
        new = [] if shelf.off else [key for key in _worth(shelf.world) if key not in taken]
        found += [dict(shelf.named(key), do="story", early=False, first=not rows) for key in new]
        waited = shelf.accepted() - max((row["accepted"] for row in rows), default=0) >= EVERY
        if waited and not any(step["early"] for step in found) and found:
            found[0]["early"] = True
        return found


def wanted(board, person):
    """The step for a story that the owner asks for, whatever else there is to do."""
    with board.tx() as db:
        shelf = _open(board, db)
        rows = [row for row in shelf.rows.values() if row["person"] == person]
        begun = [row for row in rows if row["status"] in BEGUN or shelf.state(row).endswith("again")]
        if not begun:
            shelf.new(person)
            judged = (*T.PROVED, "family")
            told = [c for c in shelf.known(person)["claims"] if c["rating"] in judged]
            require(told, f"Nothing about {person} is settled yet, so a story would rest on nothing")
            return dict(shelf.named(person), do="story", first=False)
        row, state = begun[0], shelf.state(begun[0])
        if state in ("writing", "in review"):
            who = row["hold"] if state == "in review" else row
            raise Refused(f"{who['owner']} has {row['id']} about {person} until {_when(who['expires'])}")
        do = "story" if state.startswith("to write") else "story-review"
        return dict(shelf.named(person), do=do, story=row["id"])


def _worth(world):
    """The dead of whom at least three dated things are known, from two separate records. Most things first."""
    origin, things, records = T.origins(world.tree), {}, {}
    for claim in world.claims.values():
        if claim["rating"] not in T.PROVED or world.alive(claim):
            continue
        read = {
            origin[r["source"]] for r in claim["evidence"] if r["stance"] == "supports" and r["access"] != "testimony"
        }
        given = dates.first_year(claim.get("date"))
        named = _years(grounds._dating(world.sources[key]["citation"]) for key in read)
        for key in filter(None, (claim["person"], claim.get("other"))):
            things.setdefault(key, set()).update([given] if given else named)
            records.setdefault(key, set()).update(read)
    worth = [key for key, years in things.items() if len(years) >= 3 and len(records[key]) >= 2]
    return sorted(worth, key=lambda key: (-len(things[key]), T.number(key)))


def brief(board, key, agent):
    """All that the writer or the reviewer whom `next` named has to know."""
    agent, folder = agent_name(agent), board.case.folder
    role, _, number = agent.rpartition("-")
    with board.tx() as db:
        shelf = _open(board, db)
        last = db.execute("SELECT last FROM agent WHERE role = ?", (role,)).fetchone()
        named = last and number.isdecimal() and int(number) <= last[0]
        require(named, f"`next` has named no {agent}. Stop, and say so")
        begun = [row for row in shelf.rows.values() if row["person"] == key and row["status"] in BEGUN]
        row = shelf.row(key) if key[:1] == "T" else begun[0] if begun else shelf.new(key)
        had = db.execute("SELECT task FROM history WHERE agent = ? AND task != ?", (agent, row["id"])).fetchone()
        require(not had, f"{agent} was named for {had and had[0]}. Stop, and say so")
        state, person = shelf.state(row), shelf.world.people.get(row["person"], {})
        writes = role == "writer" and (state in ("to write", "to write again") or row["owner"] == agent)
        reads = role == "reviewer" and state in ("to review", "to review again", "in review")
        require(
            writes or reads, f"There is nothing for {agent} to do on {row['id']}, which is {state}. Stop, and say so"
        )
        text = [f"You are {agent}. Work only in the case folder {folder}. Run the commands below from there."]
        if reads:
            return "\n".join(text + _reviewers_brief(row, agent))
        who = ", ".join([shelf.world.hidden.name(person["name"]), *T.dates(person)])
        return "\n".join(text + _writers_brief(key, who, agent, shelf.why(row)))


def _skill(name):
    return f"Use the {name} skill. If your tool has not loaded it, read .agents/skills/{name}/SKILL.md first."


def _writers_brief(key, who, agent, sent_back):
    again = f"Write story {key} again. It is about {who}."
    text = [again if key[:1] == "T" else f"Write one short story about {key} {who}."]
    text += [_skill("family-stories"), "Use only what this case holds. Search for nothing new."]
    if sent_back:
        text += ["", "Sent back. Put this right first, and leave the rest as it is:"]
        text += [f"- {line}" for line in sent_back.splitlines()]
    return [
        *text,
        "",
        f"1. {COMMAND} story start {key} --agent {agent}",
        "2. Read the known.json it names, and open the records you mean to use.",
        "3. Fill in the story.json beside it. Every sentence names the claims or the words of a record it rests on.",
        f"4. {COMMAND} story submit STORY --agent {agent}",
        "If there is nothing to tell but dates, write nothing:",
        f'   {COMMAND} story skip STORY --agent {agent} --note "WHY"',
        "STORY is the ID that the first command answers with. Finish with one sentence: what the story tells.",
    ]


def _reviewers_brief(row, agent):
    command = f"{COMMAND} story review {row['id']} --agent {agent}"
    return [
        f"Check story {row['id']}, word by word, against the records.",
        f"{_skill('evidence-review')} Its last part is about stories.",
        "You did not write it. If you did, stop and say so.",
        "",
        f"1. {command}",
        "2. Open every source it lists, and hold each sentence against what you read there.",
        f"3. {command} --pass --opened 'IDS OF THE SOURCES YOU OPENED' --note 'WHERE IN EACH, AND WHY'",
        f"   or {command} --return --sentence 1.2 --note 'WHAT IT SAYS THAT THE RECORD DOES NOT'",
    ]


# What is read from them


def listing(board):
    """Every story and where it stands."""
    with board.tx() as db:
        shelf = _open(board, db)
        rows = sorted(shelf.rows.values(), key=lambda row: T.number(row["id"]))
        found = []
        for row in rows:
            text = row["text"] or (row["approval"] or {}).get("story") or {}
            state = shelf.state(row)
            why = shelf.why(row) if state.startswith("to write") else ""
            why = shelf.changed(row) if state == "to review again" else why
            found.append(dict(story=row["id"], about=row["person"], title=text.get("title", ""), state=state, why=why))
        return {"offered": not shelf.off, "stories": found}


def trouble(case):
    """Why stories.json cannot be read, for `check`. A story that lost its approval is no trouble."""
    try:
        _in_file(case)
    except Refused as error:
        return [str(error)]
    return []


def told(case, board, branch=None):
    """The stories the page may show, newest first, how many it does not, and why.

    `places` are the sources that a story, shown or not, has as the picture of a place.
    """
    with board.tx() as db:
        db.execute(TABLE)
        if not (case.folder / FILE).exists() and not db.execute("SELECT 1 FROM story").fetchone():
            return dict(stories=[], stories_out=0, stories_why="", places=[])
        shelf = _Shelf(board, db)
        once = [row for row in shelf.rows.values() if row["approval"] and row["status"] != "skipped"]
        places = _places(shelf.rows.values())
        if shelf.damage:
            why = f"No story is shown, because {FILE} cannot be read."
            return dict(stories=[], stories_out=len(once), stories_why=why, places=places)
        shown = sorted(filter(shelf.shown, once), key=lambda row: (-row["approval"]["at"], -T.number(row["id"])))
        out = sum(1 for row in once if row not in shown and shelf.words(row) is not None)
        those = "1 story is" if out == 1 else f"{out} stories are"
        why = f"{those} not shown now: something changed, so a second agent has to look again." if out else ""
        told = [_page(shelf.world, row, branch or {}) for row in shown]
        return dict(stories=told, stories_out=out, stories_why=why, places=places)


def _places(rows):
    """The sources that stories have as pictures of a place, and none as one of the family or of a record."""
    every = [row["approval"]["story"] for row in rows if row["approval"]] + [row["text"] for row in rows if row["text"]]
    kinds = {}
    for _, picture in (pair for story in every for pair in _pictures(story)):
        kinds.setdefault(picture["source"], set()).add(picture["kind"])
    return sorted(source for source, found in kinds.items() if found == {"place"})


def shared(found, claims, screen, seen=()):
    """The stories for relatives. One that the filter would cut anywhere, or whose ground it cut, is left out whole.

    `claims` are those of the copy, with what may not be said already taken out. `seen` are the sources whose picture
    the owner looked at and found nobody living on. No program can tell, so every other picture stays at home.
    """
    whole = {claim["id"] for claim in claims if not claim["less"]}

    def clear(story):
        rows = _sentences(story)
        under = _all_under(rows)
        beside = [row[key] for _, row in _pictures(story) for key in ("credit", "words")]
        return (
            all(
                screen.said(text) == text
                for text in (story["title"], story["place"], *(r["text"] for _, r in rows), *beside)
            )
            and whole.issuperset(under["claims"])
            and not _unread(under, claims)
        )

    def cut(story):
        story = dict(story, review=dict(story["review"], reviewer=""))
        shown = [row for row in story.pop("pictures", ()) if row["source"] in seen]
        return dict(story, pictures=shown) if shown else story

    stories = [cut(story) for story in found if clear(story)]
    out = len(found) - len(stories)
    those = "1 story is" if out == 1 else f"{out} stories are"
    why = f"{those} left out of this copy, because somebody living may be named or meant." if out else ""
    return dict(stories=stories, stories_out=out, stories_why=why)


def _unread(under, claims):
    """The sources of the readings under a story whose words the copy with these claims does not have."""
    read = [(row["source"], _words(row["says"])) for claim in claims for row in claim["evidence"]]
    return {
        r["source"]
        for r in under["readings"]
        if not any(r["source"] == key and _words(r["says"]) in says for key, says in read)
    }


def needed(story, claims, screen):
    """Every source to let through before a story that the copy with these claims left out can go along. Where somebody
    living is named, letting these through is not enough."""
    under = _all_under(_sentences(story))
    held = (sources for (key, _), sources in screen.passages.items() if key in under["claims"])
    return _unread(under, claims).union(*held)


def picture_files(case, found):
    """{its name in the site: its bytes} for each picture of these stories. Only what was approved has that name."""
    files, sources = {}, {}
    for _, row in (pair for story in found for pair in _pictures(story)):
        sources = sources or {source["id"]: source for source in case.tree()["sources"]}
        picture = pictures.clean(case.document(sources[row["source"]]["file"]).read_bytes())
        require(pictures.name(picture) == row["file"], f"{row['source']} changed just now. Run the same command again")
        files[row["file"]] = picture.data
    return files


def _page(world, row, branch):
    """A story as the page has it. Its years, its side and how sure it is are read from it and from the tree."""
    given = row["approval"]
    story, told = given["story"], _told(given["story"])
    years = _years(row["text"] for _, row in told) or _years(world._under(_all_under(told)).told)
    shown = [(row, world.picture(row["source"])[0]) for _, row in _pictures(story)]
    shown = [
        dict(row, kind=world.kind(row), file=pictures.name(found), width=found.width, height=found.height)
        for row, found in shown
        if found
    ]
    return dict(
        {key: value for key, value in story.items() if key != "pictures"},
        **({"pictures": shown} if shown else {}),
        id=row["id"],
        branch=branch.get(story["people"][0]),
        first=min(years, default=None),
        last=max(years, default=None),
        rating=min((world.sure(sentence) for _, sentence in told), key=T.RATINGS.index),
        review={"reviewer": given["reviewer"], "date": given["date"]},
    )


def _years(texts):
    return [int(year) for text in texts for year in dates.ANY_YEAR.findall(grounds._whole_years(text))]
