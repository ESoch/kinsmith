"""Which kinds of record could name a parent, where and when each exists, and what the log says about each."""

import json
import math
import re
from functools import lru_cache
from pathlib import Path

from . import tree as T
from .case import Refused, fold, looked_for
from .dates import DATE_WORDS, FIGURES, MONTHS, read, split, without_houses

DEFAULT = Path(__file__).parent / "data" / "records.json"
COUNTRIES = Path(__file__).parent / "data" / "countries.json"  # every country's names, with records listed or not
ODDS = {"strong": 0.5, "fair": 0.2, "weak": 0.05}
RANK = ("found", "absent", "unreadable", "blocked", "index-only", "partial", "untried")  # most settled first
LEFT = ("untried", "partial", "index-only")
GIVEN = dict(  # the one row while the owner says which records there are
    key="given",
    name="The records given",
    parent="strong",
    holds="Whatever the owner handed over",
    lacks="",
    tip="Read all of it before calling it absent",
)
FIND_PLACE = {
    "key": "find-place",
    "name": "Find out where they lived",
    "parent": "fair",
    "holds": "A town or country, so that the right records can be chosen",
    "lacks": "Records for a country Kinsmith has no list for. Search those as 'other'",
    "tip": "Look for anything that places them, such as family papers or a relative's record. Then record it with "
    "./kinsmith add claim fact ID --event residence --place 'Town, Country' --summary 'WHAT SHOWS IT' --with QUESTION",
}
YEAR = re.compile(rf"\b({FIGURES})(s?)\b")
RANGE = re.compile(rf"\b({FIGURES})\s*(?:-|\u2013|to)\s*({FIGURES})\b")
VAGUE = re.compile(r"\b(about|abt|approx\w*|around|circa|ca|c|before|bef|after|aft|est\w*|between|bet|or)\b|\?", re.I)
EVENT = {"birth": "birth", "baptism": "birth", "death": "death", "burial": "death", "marriage": "marriage"}
MARGIN = 5
ROOM = 4 * MARGIN  # how many years are looked through where nothing says when to stop
# The fewest and the most years from a birth to a marriage or a death, then the usual ones
AGES = {"birth": (0, 0, 0, 0), "marriage": (12, 90, 16, 40), "death": (0, 110, 20, 80)}
APART = {1: (12, 80), 0: (-60, 60), -1: (-80, -12)}  # born after a parent, a spouse or sibling, and a child
WHOLE = {"us", "usa", "uk", "united kingdom", "great britain"}  # other names for a country, not for a part of one
NOT_THE_STATE = re.compile(r"\b(republic of|soviet) georgia\b", re.I)  # the country, not the American state
ELSEWHERE = "Elsewhere"  # the rows for a place that is known but whose country is not on the list


def load(path=None):
    """The list of record kinds. With no file the program still runs and asks only where people lived."""
    path = Path(path or DEFAULT)
    if not path.is_file():
        return {"countries": {}, "records": []}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        raise Refused(f"{path.name}: the list of records is not valid JSON") from None


def span(text):
    """The first and last year a free-text date could mean, or None."""
    found = YEAR.findall(str(text or ""))
    if not found:
        return None
    low = min(int(y) for y, _ in found)
    high = max(int(y) + (9 if decade else 0) for y, decade in found)
    if low != high or VAGUE.search(text):
        return low - MARGIN, high + MARGIN
    return low, high


def _open(text):
    """The same, but without end on the side where the words set none: "after 1830", "before 1870"."""
    found, years = read(split(str(text or ""))[0]), span(text)
    if not (found and years):
        return years
    return -math.inf if found.first is None else years[0], math.inf if found.last is None else years[1]


def _closed(years):
    """The part of these years to look through first."""
    low, high = years
    return max(low, high - ROOM) if low == -math.inf else low, min(high, low + ROOM) if high == math.inf else high


@lru_cache(maxsize=4096)  # the same country names are compared for every person
def _plain(text):
    return fold(str(text).replace(".", ""))  # so that U.S.A. reads as one word


def _names(data):
    return [(_plain(a), key) for key, others in data["countries"].items() for a in (key, *others)]


def _words(text):
    return " ".join(w for w in _plain(text).split() if not w.isdigit() and w not in MONTHS)


def country(text, data, names=None):
    """The country a place is in: the longest name found at the end of the text, else anywhere in it.

    A region named first says nothing when an unknown name comes last: Vic, Spain is not in Victoria.
    """
    names = _names(data) if names is None else names
    text = NOT_THE_STATE.sub("Sakartvelo", str(text))
    first, *rest = text.split(",")
    joined, start, after = (f" {_words(x)} " for x in (text, first, ",".join(rest)))
    found = [x for x in names if joined.endswith(f" {x[0]} ")] or [
        x
        for x in names
        if f" {x[0]} " in after or f" {x[0]} " in start and (not after.strip() or x[0] in WHOLE or x[0] == _plain(x[1]))
    ]
    return max(found, key=lambda x: len(x[0]))[1] if found else None


@lru_cache(maxsize=1)
def _world():
    found = json.loads(COUNTRIES.read_text(encoding="utf-8"))
    return {_plain(said): name for name, others in found.items() for said in (name, *others)}


def abroad(place):
    """The country a place names, out of every country there is, or None. For a place that no list of records covers.

    The name stands at the end of the place, or alone between two later commas: Jersey City is not in Jersey.
    """
    world, place = _world(), split(place)[1]  # a date in front is no part of it
    parts = [_words(part.replace("(", " ").replace(")", " ")).strip(" ?!") for part in place.split(",")]
    ends = [said for said in world if f" {parts[-1]}".endswith(f" {said}")]
    if ends:
        return world[max(ends, key=len)]
    return next((world[part] for part in reversed(parts[1:]) if part in world), None)


def said_georgia(place):
    """Whether the last name is Georgia and nothing says which one. `country` takes that for the American state."""
    last = _words(split(place)[1].split(",")[-1]).strip(" .?!()")
    return f" {last}".endswith(" georgia") and not NOT_THE_STATE.search(place)


def _is_place(text):
    """Whether anything but a date is left."""
    return any(len(w) > 1 and w not in DATE_WORDS and not re.search(r"\d", w) for w in _plain(text).split())


def _best(spans):
    """Exact years beat vague ones. Several of the same kind are all allowed for."""
    spans = [s for s in spans if s]
    spans = [s for s in spans if s[0] == s[1]] or spans
    return (min(s[0] for s in spans), max(s[1] for s in spans)) if spans else None


class Known:
    """What the tree says about when and where each person was."""

    def __init__(self, tree):
        self.sources = {s["id"] for s in tree["sources"]}
        self.events = {p["id"]: [] for p in tree["people"]}  # (event, date text, place text)
        self.people = {p["id"]: p for p in tree["people"]}
        self.near = {p["id"]: [] for p in tree["people"]}  # (relative, generations they are above)
        self.names, self.placed = None, {}  # country names and places already looked up, against one list of records
        for person in tree["people"]:
            for field, event in (("born", "birth"), ("died", "death")):
                if person.get(field):
                    self.events[person["id"]].append((event, without_houses(person[field]), person[field]))
        # Each place's parent claims, ruled out or not: a large tree is asked about thousands of places
        self.claimed = {}
        for claim in tree["claims"]:
            if claim["rating"] != "rejected":
                self._claim(claim)
            if claim["kind"] == "parent":
                self.claimed.setdefault((claim["person"], claim.get("role")), []).append(claim)

    def _claim(self, claim):
        kind, person, other = claim["kind"], claim["person"], claim.get("other")
        said = claim.get("date", ""), claim.get("place", "")
        if kind == "fact":
            self.events[person].append((EVENT.get(claim.get("event"), "life"), *said))
            return
        above = 1 if kind == "parent" else 0
        self.near[person].append((other, above))
        self.near[other].append((person, -above))
        if kind == "marriage":
            for one in (person, other):
                self.events[one].append(("marriage", *said))

    def dated(self, person, event):
        return _best(span(date) for kind, date, _ in self.events[person] if kind == event)

    def limits(self, person, event):
        """The years in which it can have been, by the dates that the case holds."""
        found = _best(_open(date) for kind, date, _ in self.events[person] if kind == event)
        return self.dated(person, event) if found == (-math.inf, math.inf) else found

    def places(self, person, event=None):
        return [place for kind, _, place in self.events[person] if place and event in (None, kind)]

    def anchored(self, person):
        """A year or a place to start searching from."""
        return any(str(date).strip() or str(place).strip() for _, date, place in self.events[person])

    def names_in(self, data):
        """Every name of a country, once for each list of records."""
        self.names = _names(data) if self.names is None else self.names
        return self.names

    def countries(self, person, event, data):
        """Where that event happened. An unknown place falls back to every country the person is known in."""
        every = self.places(person)
        named = self._located(self.places(person, None if event == "life" else event), data)
        named = named or self._located(every, data)
        if not named and ELSEWHERE in data["countries"] and any(map(_is_place, every)):
            return [ELSEWHERE]
        return sorted(named)

    def _located(self, places, data):
        for place in places:
            if place not in self.placed:
                self.placed[place] = country(place, data, self.names_in(data))
        return {self.placed[p] for p in places} - {None}

    def _own_birth(self, person):
        for event, (least, most, young, old) in AGES.items():
            then = self.limits(person, event)
            if then:
                likely = _closed(then)
                return (then[0] - most, then[1] - least), (likely[0] - old, likely[1] - young)
        return None

    def birth(self, person):
        """The years they can have been born in, and the likely ones. None where nothing says.

        Both are by their own dates, or else by those of the nearest relative who has some. Only the first may leave a
        record out. The second is a guess, at thirty years a generation.
        """
        own = self._own_birth(person)
        if own:
            return own
        seen, queue = {person}, [(person, 0, 0, 0)]
        for current, above, least, most in queue:  # breadth first: the list grows while it is read
            for relative, step in self.near[current]:
                if relative in seen:
                    continue
                seen.add(relative)
                theirs, low, high = self._own_birth(relative), least + APART[step][0], most + APART[step][1]
                if theirs:
                    (first, last), (start, end), shift = *theirs, 30 * (above + step)
                    return (first + low, last + high), (start + shift - MARGIN, end + shift + MARGIN)
                queue.append((relative, above + step, low, high))
        return None


def _window(record, when):
    """The first and last year in which this record would have been made, and the last in which what it records can have
    happened: a birth is sometimes written down years later. `when` has the years of each event in the child's life.
    None when nothing dates the child.
    """
    event, born, died = record["event"], when["birth"], when["death"]
    if event in ("marriage", "death") and when[event]:
        return when[event][0], when[event][1] + (2 if event == "death" else 1), when[event][1]
    if not born:
        return None
    low, high = born[0] + record["years"][0], born[1] + record["years"][1]
    if event == "birth":
        return low, high, born[1]
    high = min(high, died[1] + 2) if died else high
    return low, high, high


def _kept(place, window):
    """Those of the years in which a country kept this record, or None. What happened before it began is not in it."""
    low, high, happened = window
    start, end = place.get("from") or low, place.get("to") or high
    first, last = max(low, start), min(high, end)
    return [first, last] if first <= last and happened >= start else None


def _to_look_in(place, able, likely):
    """The likely years in which this country kept the record, or else the nearest that can be, or None."""
    years, others = _kept(place, likely), _kept(place, able)
    if years or not others:
        return years
    first, last = others
    return [first, min(last, first + ROOM)] if likely[0] < first else [max(first, last - ROOM), last]


def _row(record, when=None):
    """One kind of record. `when` has the years to look in for each country, or None for one where nothing says."""
    when = when or {}
    countries, spans = list(when), [years for years in when.values() if years]
    cells = [record["where"][c] for c in countries if c in record.get("where", {})]
    notes = [cell.get("note", "") for cell in cells]
    tips = [record.get("tip", ""), *(cell.get("tip", "") for cell in cells)]  # what is true of one country only
    return {
        **{k: record.get(k, "") for k in ("key", "name", "parent", "holds", "lacks")},
        "tip": " ".join(dict.fromkeys(filter(None, tips))),
        "note": " ".join(filter(None, notes)),
        "countries": countries,
        "years": [min(first for first, _ in spans), max(last for _, last in spans)] if spans else None,
        "when": when,
    }


def where_and_when(row):
    """The countries and years of a row in words. Years that differ stand beside their country."""
    said = {country: _years(years) for country, years in row.get("when", {}).items() if years}
    if len(set(said.values())) > 1:
        return " and ".join(f"{country} {years}" for country, years in said.items())
    return ", ".join(filter(None, (" and ".join(row["countries"]), _years(row["years"]))))


def _years(years):
    return "-".join(map(str, dict.fromkeys(years or ())))


def _applicable(known, child, role, data):
    born, guess = known.birth(child) or (None, None)
    dates = {event: known.limits(child, event) for event in ("marriage", "death")}
    likely = {event: years and _closed(years) for event, years in dict(dates, birth=guess).items()}
    found = []
    for record in data["records"]:
        able, window = _window(record, dict(dates, birth=born)), _window(record, likely)
        when = {
            country: _to_look_in(record["where"][country], able, window) if window else None
            for country in known.countries(child, record["event"], data)
            if country in record["where"]
            and not (role == "mother" and record["where"][country].get("names") == "father")
        }
        when = {country: years for country, years in when.items() if years or not window}
        if when:
            doubtful = bool(window) and not any(_kept(record["where"][country], window) for country in when)
            found.append((doubtful, _row(record, when)))
    # What only a guess speaks against comes last, and is never left out
    return [row for _, row in sorted(found, key=lambda pair: (pair[0], -ODDS[pair[1]["parent"]]))]


def _named(scope, names):
    """Every country a search's scope names. The longest name wins, so New South Wales is not also Wales."""
    joined, found = f" {_plain(scope)} ", set()
    for name, key in sorted(names, key=lambda x: -len(x[0])):
        if len(name) > 2 and f" {name} " in joined:  # "us" and two-letter codes are too often something else
            joined = joined.replace(f" {name} ", " | ")
            found.add(key)
    return found


def _cells(row):
    """One cell for each country in each year that its record is looked for."""
    return {
        (country, year)
        for country, years in (row["when"] or {None: None}).items()
        for year in (range(years[0], years[1] + 1) if years else [None])
    }


def _searched(entry, row, names):
    """What one search covered: what the row stood for then, narrowed by what its scope says."""
    then = entry.get("covered") or row
    scope = str(entry.get("scope", ""))
    countries, named = set(row["countries"]) & set(then["countries"]), _named(scope, names)
    countries = countries & named if named else countries
    seen, ranges = then["years"], [(int(a), int(b)) for a, b in RANGE.findall(scope)]

    def read(year):
        return (not seen or seen[0] <= year <= seen[1]) and (not ranges or any(a <= year <= b for a, b in ranges))

    return {
        (country, year)
        for country, year in _cells(row)
        if (country is None or country in countries) and (year is None or read(year))
    }


def _mark(entry):
    if entry["result"] != "absent":
        return entry["result"]
    return {"index": "index-only", "catalogue": "partial"}.get(entry["read"], "absent")


def _from_log(row, entries, answered, names):
    """The most settled mark for each place and year, then the least settled of those."""
    best = {}
    for entry in entries:
        mark = _mark(entry)
        if mark == "found" or (mark == "blocked" and answered):
            continue
        for cell in _searched(entry, row, names):
            old = best.get(cell, "untried")
            # A later read of any kind shows that the way is no longer blocked.
            best[cell] = mark if old == "blocked" else min(old, mark, key=RANK.index)
    if not best:
        return "untried"
    worst = max((best.get(cell, "untried") for cell in _cells(row)), key=RANK.index)
    return "partial" if worst == "untried" else worst


def _status(row, entries, needs, question, claims, names):
    mine = [n for n in needs if n["question"] == question]
    answered = any(n["status"] == "done" and not n.get("used") and n["record"] in ("", row["key"]) for n in mine)
    found = [e for e in entries if e["result"] == "found"]
    # Found for the other parent alone: it still has to be read for this one. Where they lived serves both.
    if any(e["task"] == question or claims & set(e["claims"]) or row["key"] == FIND_PLACE["key"] for e in found):
        return "found"
    status = _from_log(row, entries, answered, names)
    status = "partial" if found and status == "untried" else status
    waiting = any(n["status"] == "open" and n["record"] == row["key"] for n in mine)
    return "blocked" if waiting and status in LEFT else status


def standing(log, sources):
    """The searches that still count, given the sources there are. One that found only withdrawn ones does not."""
    return [e for e in log if e.get("result") != "found" or not e.get("sources") or sources & set(e["sources"])]


def checklist(tree, log, needs, child, role, data, known=None):
    """The rows for one parent question, strongest first, each with what the log says about it."""
    known = known or Known(tree)
    only = tree.get("only")
    if only:
        found = [_row(dict(GIVEN, name=f"{GIVEN['name']}: {only}"))]
    elif any(known.countries(child, "life", data)):
        found = _applicable(known, child, role, data)
    else:
        found = [_row(FIND_PLACE)]
    names = known.names_in(data)
    both = {f"{child}-{r}" for r in T.ROLES}  # one record names both parents, so their searches are shared
    claimed = known.claimed.get((child, role), [])
    claims = {c["id"] for c in claimed}
    person = known.people[child]
    mine = [e for e in log if e.get("task") in both]
    for row in found:
        entries = [e for e in mine if e.get("record") == row["key"]]
        earlier = [e for e in entries if not looked_for(e, person)]
        if earlier:  # searched for under another name: open again, and the branch says so
            entries = [e for e in entries if e not in earlier]
            row["name_now"] = person["name"]
            row["names_before"] = sorted({e.get("named") or person["was"][0] for e in earlier})
        row["status"] = _status(row, standing(entries, known.sources), needs, f"{child}-{role}", claims, names)
        row["searches"] = [e["id"] for e in entries]
        if only:
            row["answer"] = _answer(claimed, entries)
    return found


def _answer(claimed, entries):
    """The likeliest answer still short of proof: how sure, why no surer, and what might make it so."""
    for rating in ("probable", "uncertain"):
        for claim in claimed:
            if claim["rating"] == rating:
                again = next((e["next"] for e in reversed(entries) if str(e.get("next", "")).strip()), "")
                return [rating, str(claim.get("reason", "")), str(again)]
    return None


def _given(row):
    """Why a question stops when only the records given may be read."""
    if row.get("answer"):
        rating, why, again = row["answer"]
        words = [f"The records given leave the answer only {rating}."]
        words += [f"{why.rstrip('.')}."] if why.strip() else []
        words += [f"What might make it firmer: {again.rstrip('.')}."] if again.strip() else []
        return " ".join(words)
    return {
        "index-only": "Only an index of the records given was checked, and it does not name them.",
        "unreadable": "What might name them in the records given could not be read.",
        "blocked": "The records given could not be opened.",
    }.get(row["status"], "Nothing in the records given names them.")


def left(rows):
    """The rows worth another sitting.

    An index already searched is not searched again for its own sake. Its pages can be read while something else
    brings a researcher back.
    """
    if not any(row["status"] in ("untried", "partial") for row in rows):
        return []
    return [row for row in rows if row["status"] in LEFT]


def chance(rows, log, data):
    """The chance that one of the three likeliest rows left names the parent, moved by how this case has gone.

    Three is about one sitting. Counting every row would call any well-documented country a near certainty.
    """
    odds_left = []
    for row in left(rows):
        tries = [e for e in log if e.get("record") == row["key"] and e.get("result") != "blocked"]
        found = sum(e["result"] == "found" for e in tries)
        odds = (found + 4 * ODDS[row["parent"]]) / (len(tries) + 4)
        odds_left.append(odds / 2 if row["status"] == "index-only" else odds)
    return round(1 - math.prod(1 - odds for odds in sorted(odds_left)[-3:]), 4)


def _nowhere(row, waiting):
    """Why the search for where they lived went no further."""
    if row["status"] == "found":
        ids = " and ".join(row["searches"])
        return (
            f"Search {ids} found where they lived, but no place is recorded in the tree, so no records can be chosen. "
            "Record it with ./kinsmith add claim fact."
        )
    if row["status"] == "blocked":
        how = "needs you" if waiting else "could not be opened"
        return f"What might say where they lived {how}, so there is nowhere left to look."
    return "Nothing read so far says where they lived, so there is nowhere left to look."


def reason(rows, needs):
    """Why a branch stopped, counted from its rows, and under which names they do not count."""
    before = sorted({name for row in rows for name in row.get("names_before", ())})
    if not before:
        return _counted(rows, needs)
    now = next(row["name_now"] for row in rows if "name_now" in row)
    return f"{_counted(rows, needs)} Searches made under the name {' and '.join(before)} do not count for {now}."


def _counted(rows, needs):
    if not rows:
        return "No kind of record on the list covers this place and time."
    asked = {n["record"] for n in needs if n["status"] == "open"}
    waiting = [r for r in rows if r["status"] == "blocked" and ("" in asked or r["key"] in asked)]
    if [r["key"] for r in rows] == [GIVEN["key"]] and not left(rows):
        return _given(rows[0])
    if [r["key"] for r in rows] == [FIND_PLACE["key"]] and not left(rows):
        return _nowhere(rows[0], waiting)
    tried = [r for r in rows if r["status"] != "untried"]
    closed = [r for r in tried if r["status"] == "blocked" and r not in waiting]
    parts = []
    for status, one, many in (
        ("found", "was found but did not settle it", "were found but did not settle it"),
        ("absent", "had nothing", "had nothing"),
        ("unreadable", "is unreadable", "are unreadable"),
        ("partial", "was only partly read", "were only partly read"),
        ("index-only", "was checked in an index only", "were checked in an index only"),
        ("blocked", "needs you", "need you"),
    ):
        count = sum(r["status"] == status and r not in closed for r in tried)
        parts += [f"{count} {one if count == 1 else many}"] if count else []
    parts += [f"{len(closed)} could not be opened"] if closed else []
    kinds = f"Searched {len(tried)} {'kind' if len(tried) == 1 else 'kinds'} of record."
    return f"{kinds} {', '.join(parts)}." if parts else kinds
