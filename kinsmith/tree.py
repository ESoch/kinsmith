"""The family tree: what a valid tree looks like, and who descends from whom."""

import re
from collections import defaultdict, deque
from datetime import date
from functools import cached_property

from . import dates as when

KINDS = ("parent", "marriage", "sibling", "fact")
ROLES = ("father", "mother")
RATINGS = ("rejected", "uncertain", "family", "probable", "confirmed")
WRITTEN = (("birth", "born"), ("death", "died"))  # the dates written on a person
REVIEWED = ("rejected", "probable", "confirmed")  # ratings only a separate review can give
PROVED = ("probable", "confirmed")
STANCES = ("supports", "contradicts", "context")
ACCESS = ("original", "copy", "index", "testimony")
LIFE = ("living", "deceased", "unknown")
EVENTS = (
    "birth",
    "baptism",
    "marriage",
    "death",
    "burial",
    "residence",
    "migration",
    "occupation",
    "military",
    "other",
)

FIELDS = {
    "people": ("id", "name", "aliases", "life"),
    "sources": ("id", "citation"),
    "claims": ("id", "kind", "person", "rating", "review", "summary", "reason", "evidence"),
}
READING = ("source", "where", "says", "stance", "access")
MAX_DEPTH = 15
MAX_LINES = 5000  # the most lines back that are written out one by one
OLDEST = 110  # nobody lives longer, near enough


def empty(title, person):
    return {
        "format": 1,
        "title": title,
        "root": "P1",
        "people": [{"id": "P1", "name": person, "aliases": [], "life": "unknown"}],
        "sources": [],
        "claims": [],
    }


def dates(person):
    return [f"{word} {person[word]}" for word in ("born", "died") if person.get(word)]


def number(key):
    return int(re.sub(r"\D", "", key) or 0)


def next_number(tree, group):
    """One more than the highest number used in this group. What was withdrawn keeps its own.

    `taken` holds the last ID the board gave in each group, for what was deleted by hand. It is there only while a
    command runs.
    """
    letter = group[0].upper()
    gone = [x for x in (*tree.get("withdrawn", ()), *tree.get("taken", ())) if x["id"].startswith(letter)]
    return 1 + max((number(x["id"]) for x in [*tree.get(group, ()), *gone]), default=0)


def unlinked(tree):
    """Everyone who is nobody's parent, child, spouse or sibling yet, apart from the starting person."""
    linked = {key for c in tree["claims"] if c["kind"] != "fact" for key in (c["person"], c["other"])}
    return [p for p in tree["people"] if p["id"] not in linked | {tree["root"]}]


def origins(tree):
    """Map every source to the record it was ultimately copied from."""
    parent = {s["id"]: s.get("copy_of") for s in tree["sources"]}
    result = {}
    for key in parent:
        seen, top = {key}, key
        while parent.get(top):
            top = parent[top]
            if top in seen:
                raise ValueError(f"{key}: copies form a loop")
            seen.add(top)
        result[key] = top
    return result


def parents(tree):
    """Parent claims still in play, grouped by child. Rejected ones are kept in the tree but not followed."""
    found = defaultdict(list)
    for claim in tree["claims"]:
        if claim["kind"] == "parent" and claim["rating"] != "rejected":
            found[claim["person"]].append(claim)
    return found


def latest_births(own, links):
    """The latest year each person can have been born, from their own dates and their relatives.

    own: {key: year or None}. links: (one, two, years), where `two` was born at most that many years after `one`.
    """
    near, found = defaultdict(list), {k: y for k, y in own.items() if y is not None}
    for one, two, years in links:
        near[one].append((two, years))
    queue, turns = deque(found), len(own) * (len(links) + 1)  # a family that loops back on itself would never end
    while queue and turns:
        key, turns = queue.popleft(), turns - 1
        for other, years in near[key]:
            if other in own and found[key] + years < found.get(other, 9999):
                found[other] = found[key] + years
                queue.append(other)
    return found


def related(kind, one, two):
    """How far apart two relatives can have been born. For a parent claim, `one` is the child."""
    if kind == "parent":
        return [(one, two, -18), (two, one, 75)]
    return [(one, two, 40), (two, one, 40)]


def recent(year, this_year=None):
    return year > (this_year or date.today().year) - OLDEST


def ended(person, born=None):
    """Whether what is written as somebody's death says that they have died."""
    last = when.ends(person.get("died"))
    first = when.first_year(person.get("born")) or born
    return bool(last) and (not first or last.year >= first)


def shows_death(claim, born=None):
    """Whether a death or a burial in the tree says that somebody has died.

    A review has judged it, or its own date is past. A year in a record of it, in the citation or in where it stands
    dates the record and not the death: a stone is cut for two when the first one dies, and a plot is bought in good
    time. The family's word that there was a death at some time is not enough either.
    """
    if claim["rating"] in PROVED:
        return True
    said = claim.get("date") or ""
    if when.alive(said, claim.get("place") or "") or when.speaks_against(claim.get("summary")):
        return False
    last = when.ends(said)
    return bool(last) and (not born or last.year >= born)


def standing(tree):
    """The people, each without a birth or a death that is written on them and was ruled out.

    It was that of somebody else, so nothing may be told or concluded from it. It is ruled out where a rejected claim
    has that very date and no claim in play has it: of two entries of one year only one is that of another person.
    """
    said = {True: set(), False: set()}
    for claim in tree["claims"]:
        if claim["kind"] == "fact" and claim.get("date"):
            key = claim["person"], claim.get("event"), when.meaning(claim["date"])
            said[claim["rating"] == "rejected"].add(key)
    out = said[True] - said[False]
    people = []
    for person in tree["people"]:
        less = []
        for event, field in WRITTEN:
            said = person.get(field)
            if said and (person["id"], event, when.meaning(when.date_and_place(said)[0] or said)) in out:
                less.append(field)
        people.append({key: value for key, value in person.items() if key not in less})
    return people


def _known(tree):
    """(who has died, the latest year in which each person can have been born), as the dates written on people show it
    and again without those that were ruled out. What only one of the two shows is not known.

    A birth of 1890 that was ruled out makes nobody long dead. One of 1950 that was ruled out proves nothing either,
    but it must not leave the way open to an older one that nobody has proved.
    """
    claims = [c for c in tree["claims"] if c["rating"] != "rejected"]
    (dead, born), (still, other) = (_shown(people, claims) for people in (tree["people"], standing(tree)))
    return dead & still, {key: max(year, other[key]) for key, year in born.items() if key in other}


def _shown(people, claims):
    """Who has died, and the latest year in which each person can have been born, by these dates and claims.

    Every way into the tree ends here, so this is where it is decided who has died.
    """
    first = {p["id"]: when.first_year(p.get("born")) for p in people}
    for claim in claims:
        if claim.get("event") == "birth" and not first.get(claim["person"]):
            first[claim["person"]] = when.first_year(claim.get("date"))
    dead = {p["id"] for p in people if p["life"] == "deceased" or ended(p, first[p["id"]])}
    # "Died after 1891": they were alive that year. Any other date that sets no latest year shows nothing.
    seen = {p["id"]: when.seen(p.get("died")) for p in people}
    for claim in claims:
        event = claim.get("event") if claim["kind"] == "fact" else None
        mortal = event in ("death", "burial")
        if mortal and shows_death(claim, first.get(claim["person"])):
            dead.add(claim["person"])
        said = claim.get("date")
        year = when.seen(said) if mortal else when.year(said, census=event != "birth")
        for key in (claim["person"], claim.get("other")) if year else ():
            if key in seen:
                seen[key] = min(year, seen[key] or year)
    links = [(c["kind"], c["person"], c["other"]) for c in claims if c["kind"] != "fact"]
    born = {p["id"]: when.year(p.get("born")) for p in people}
    for person in people:
        if person["life"] == "living" and not first[person["id"]]:
            first[person["id"]] = date.today().year - OLDEST  # at the earliest
    own = {key: year for key, year in _possible(born, first, links).items() if year}
    bound = [row for link in links for row in related(*link)]
    return dead, {**latest_births({**_possible(seen, first, links), **own}, bound), **own}


def _possible(years, first, links):
    """The years given, without any that is too long before the birth of a child or a child's child.

    1850 for the father of somebody born in 1978 is a slip for 1950 or the number of a house, as a birth and as the
    year of a marriage or any other record. It shows nothing, so the owner is asked whether he is still living.
    """
    up = [(child, parent, 75) for kind, child, parent in links if kind == "parent"]
    earliest = latest_births({key: year and -year for key, year in first.items()}, up)  # counted backwards
    return {key: year if year and year >= -earliest.get(key, -year) else None for key, year in years.items()}


def died(tree):
    """Everyone who is said or shown to have died, apart from those born too long ago to be living."""
    return _known(tree)[0]


def births(tree):
    """The latest year each person can have been born. Nobody is listed when no year in the family bears on them.

    Someone's own birth year stands. A record or a relative that would make them older is more likely wrong, and
    must not make somebody living look long dead.
    """
    return _known(tree)[1]


def living(tree, this_year=None):
    """Everyone who cannot be shown to be long dead: said to be living, or neither known to have died nor born too
    long ago by the latest year that their own dates, their records and their relatives allow.

    This is the one rule. Whoever it holds is never named to a website or to relatives, and never researched. It
    takes in people about whom nothing at all is known: that is no reason to think that they have died.
    """
    dead, born = _known(tree)
    old = {key for key, year in born.items() if not recent(year, this_year)}
    said = {p["id"] for p in tree["people"] if p["life"] == "living"}
    return said | ({p["id"] for p in tree["people"]} - dead - old)


def forget_cited(tree):
    """What an imported file cited about someone is not kept once they may be living."""
    if any("cited" in person for person in tree["people"]):
        alive = living(tree)
        for person in tree["people"]:
            if person["id"] in alive:
                person.pop("cited", None)


def settled(claim, alive):
    """Proved, or the family's word about a living child. Nobody living is researched."""
    return claim["rating"] == "confirmed" or (claim["rating"] == "family" and claim["person"] in alive)


class Descent:
    """Who the starting person descends from, and by how many lines, counted and not listed.

    Cousins marry, and a file can give a child two sets of parents. The lines back then grow as 4 to the power of
    the generations while the people and links do not, so nothing here grows faster than those.
    """

    def __init__(self, tree, depth=MAX_DEPTH, alive=None):
        self.root, self.depth, self.above = tree["root"], depth, parents(tree)
        self.alive = living(tree) if alive is None else alive
        # {person: their nearest line}, in the order those lines come. Father of n is 2n, mother is 2n+1.
        start = {"number": 1, "generation": 0, "person": self.root, "trail": [], "gaps": []}
        self.nearest = {self.root: start}
        queue = [self.root]
        for person in queue:  # breadth first: the list grows while it is read
            for line in self.back(self.nearest[person]):
                if line["person"] not in self.nearest:
                    self.nearest[line["person"]] = line
                    queue.append(line["person"])

    def back(self, line):
        """The lines one step further back than this one: the father's, then the mother's."""
        if line["generation"] == self.depth:
            return
        for offset, role in enumerate(ROLES):
            for claim in self.above.get(line["person"], ()):
                if claim["role"] == role:
                    gap = [] if settled(claim, self.alive) else [claim["id"]]
                    yield {
                        "number": 2 * line["number"] + offset,
                        "generation": line["generation"] + 1,
                        "person": claim["other"],
                        "trail": [*line["trail"], claim["id"]],
                        "gaps": line["gaps"] + gap,
                    }

    def _steps(self, person, proved):
        claims = self.above.get(person, ())
        return [c for c in claims if c["role"] in ROLES and (not proved or settled(c, self.alive))]

    def _down(self, proved):
        """{person: how many lines of each length end with them}, by every link or by the settled ones only."""
        found, level = defaultdict(lambda: [0] * (self.depth + 1)), {self.root: 1}
        for generation in range(self.depth + 1):
            further = defaultdict(int)
            for person, count in level.items():
                found[person][generation] = count
                for claim in self._steps(person, proved):
                    further[claim["other"]] += count
            level = further
        return found

    def _up(self, proved):
        """For each length, {person: how many lines of at most that many steps go back from them}. Else one."""
        steps = {person: [c["other"] for c in self._steps(person, proved)] for person in self.above}
        found = [{}]
        for _ in range(1, self.depth):
            last = found[-1]
            found.append({p: 1 + sum(last.get(other, 1) for other in others) for p, others in steps.items()})
        return found

    @cached_property
    def _counted(self):
        return [(self._down(proved), self._up(proved)) for proved in (False, True)]

    def count(self, person):
        """How many lines end with this person."""
        return sum(self._counted[0][0].get(person, ()))

    def total(self):
        return sum(map(self.count, self.nearest))

    def through(self, claim):
        """(how many lines take this parent claim, on how many of those every other step is settled)."""
        child, other = claim["person"], claim["other"]
        return tuple(
            sum(count * up[self.depth - 1 - n].get(other, 1) for n, count in enumerate(down.get(child, ())[:-1]))
            for down, up in self._counted
        )


def lines(tree, depth=MAX_DEPTH, limit=MAX_LINES):
    """The lines from the starting person to an ancestor, nearest first.

    Every one of them, up to `limit`. Past that, only the nearest line to each ancestor not yet reached, so that
    nobody is missing. Descent counts what is left out.
    """
    walk = Descent(tree, depth)
    found = [walk.nearest[walk.root]]
    passed = [{walk.root}]  # who is on each line already, so that a tree that loops back on itself ends
    for line, people in zip(found, passed):  # both grow while they are read
        if len(found) >= limit:
            break
        for further in walk.back(line):
            if further["person"] not in people and len(found) < limit:
                found.append(further)
                passed.append(people | {further["person"]})
    listed = {line["person"] for line in found}
    return found + [line for person, line in walk.nearest.items() if person not in listed]


def _shape(tree):
    """Missing fields and repeated IDs. Later checks rely on these holding."""
    if not isinstance(tree, dict) or tree.get("format") != 1:
        return ["tree.json: this version reads format 1"]
    found = []
    for group, prefix in (("people", "P"), ("sources", "S"), ("claims", "C")):
        rows = tree.get(group)
        if not isinstance(rows, list):
            found.append(f"tree.json: {group} must be a list")
            continue
        seen = set()
        for place, row in enumerate(rows, 1):
            if not isinstance(row, dict) or not re.fullmatch(prefix + r"[1-9]\d*", str(row.get("id"))):
                found.append(f"{group} row {place}: needs an ID such as {prefix}{place}")
                continue
            key = row["id"]
            if key in seen:
                found.append(f"{key}: repeated ID")
            seen.add(key)
            missing = [f for f in FIELDS[group] if f not in row]
            if missing:
                found.append(f"{key}: missing {', '.join(missing)}")
    gone = tree.get("withdrawn", [])
    if not isinstance(gone, list) or not all(isinstance(x, dict) and isinstance(x.get("id"), str) for x in gone):
        found.append("tree.json: withdrawn must be a list, each with the ID it had")
    return found


def _extras(key, claim, claims):
    """The optional fields: what happened, when, where, and which question judges it."""
    found = []
    if claim.get("event") and claim["event"] not in EVENTS:
        found.append(f"{key}: event must be one of {', '.join(EVENTS)}")
    found += [f"{key}: {f} must be text" for f in ("date", "place") if not isinstance(claim.get(f, ""), str)]
    target = claim.get("with")
    if target is None:
        return found
    if claim["kind"] == "parent":
        if target not in {f"{claim['person']}-{r}" for r in ROLES if r != claim.get("role")}:
            found.append(f"{key}: a parent claim can only be judged with the other parent of the same child")
        return found
    person, _, role = str(target).partition("-")
    other = claims.get(str(target))
    about_parent = role in ROLES and re.fullmatch(r"P[1-9]\d*", person)
    about_claim = other and target != key and other.get("kind") != "parent" and not other.get("with")
    if not (about_parent or about_claim):
        found.append(f"{key}: with must name a question, such as P1-father")
    return found


def _allowed(rows):
    """Whether this can be the list of sites the owner lets an agent read in their own browser."""
    if not isinstance(rows, list) or not all(isinstance(row, dict) and set(row) == {"site", "date"} for row in rows):
        return False
    if not all(isinstance(row["site"], str) and row["site"].strip() for row in rows):
        return False
    try:
        days = [date.fromisoformat(row["date"]) for row in rows]
    except (TypeError, ValueError):
        return False
    return len({row["site"] for row in rows}) == len(days)


def _claim(claim, people, sources):
    key, found = claim["id"], []
    for field, allowed in (("kind", KINDS), ("rating", RATINGS)):
        if claim[field] not in allowed:
            found.append(f"{key}: {field} must be one of {', '.join(allowed)}")
    for person in [claim["person"]] + ([claim.get("other")] if claim["kind"] != "fact" else []):
        if person not in people:
            found.append(f"{key}: unknown person {person}")
    if claim.get("other") == claim["person"]:
        found.append(f"{key}: a person cannot be related to themselves")
    if claim["kind"] == "parent" and claim.get("role") not in ROLES:
        found.append(f"{key}: a parent claim needs the role father or mother")
    if not str(claim["summary"]).strip():
        found.append(f"{key}: needs a summary")
    if not isinstance(claim["evidence"], list):
        return found + [f"{key}: evidence must be a list"]
    for place, reading in enumerate(claim["evidence"], 1):
        label = f"{key} reading {place}"
        if not isinstance(reading, dict) or any(not str(reading.get(f) or "").strip() for f in READING):
            found.append(f"{label}: needs {', '.join(READING)}")
            continue
        if reading["source"] not in sources:
            found.append(f"{label}: unknown source {reading['source']}")
        for field, allowed in (("stance", STANCES), ("access", ACCESS)):
            if reading[field] not in allowed:
                found.append(f"{label}: {field} must be one of {', '.join(allowed)}")
    if claim["rating"] in PROVED:
        if not any(isinstance(r, dict) and r.get("stance") == "supports" for r in claim["evidence"]):
            found.append(f"{key}: {claim['rating']} needs a supporting reading")
        if not str(claim["reason"]).strip():
            found.append(f"{key}: {claim['rating']} needs a reason")
    return found


def problems(tree):
    """Everything wrong with the tree, in plain words. An empty list means it is valid."""
    try:
        return _problems(tree)
    except (AttributeError, KeyError, TypeError, ValueError):  # edited by hand into something no command writes
        return ["tree.json: holds the wrong kind of thing somewhere, such as a list where an ID belongs"]


def _problems(tree):
    found = _shape(tree)
    if found:
        return found
    people = {p["id"] for p in tree["people"]}
    sources = {s["id"] for s in tree["sources"]}
    if tree.get("root") not in people:
        found.append(f"tree.json: the starting person {tree.get('root')} is not in people")
    for person in tree["people"]:
        if not str(person["name"]).strip() or not isinstance(person["aliases"], list) or person["life"] not in LIFE:
            found.append(f"{person['id']}: needs a name, a list of aliases, and life as {', '.join(LIFE)}")
        found += [
            f"{person['id']}: {f} must be text" for f in ("born", "died") if not isinstance(person.get(f, ""), str)
        ]
        cited = person.get("cited", [])
        if not (isinstance(cited, list) and all(isinstance(x, str) for x in cited)):
            found.append(f"{person['id']}: cited must be a list of texts")
    for source in tree["sources"]:
        if not str(source["citation"]).strip():
            found.append(f"{source['id']}: needs a citation")
        if source.get("copy_of") and source["copy_of"] not in sources:
            found.append(f"{source['id']}: copy of unknown source {source['copy_of']}")
        if "sha256" in source and not re.fullmatch(r"[0-9a-f]{64}", str(source["sha256"])):
            found.append(f"{source['id']}: sha256 must be the 64 characters the file had when it was saved")
        texts = ("file", "opened")
        found += [f"{source['id']}: {f} must be text" for f in texts if not isinstance(source.get(f, ""), str)]
    claims = {c["id"]: c for c in tree["claims"]}
    for claim in tree["claims"]:
        found.extend(_claim(claim, people, sources))
        found.extend(_extras(claim["id"], claim, claims))
        person, dash, _ = str(claim.get("with", "")).partition("-")
        if dash and re.fullmatch(r"P[1-9]\d*", person) and person not in people:
            found.append(f"{claim['id']}: with must name a question about someone in the tree")
    if "only" in tree and not (isinstance(tree["only"], str) and tree["only"].strip()):
        found.append("tree.json: only must say which records")
    if "allowed" in tree and not _allowed(tree["allowed"]):
        found.append("tree.json: allowed must list each site once, with the day it was allowed")
    if found:
        return found
    try:
        origins(tree)
    except ValueError as error:
        found.append(str(error))
    return found + _family(tree)


def _family(tree):
    found = []
    above = parents(tree)
    for child, claims in sorted(above.items()):
        for role in ROLES:
            if len({c["other"] for c in claims if c["role"] == role and c["rating"] == "confirmed"}) > 1:
                found.append(f"{child}: two confirmed {role}s")
    done = set()
    for start in sorted(above):
        # Depth-first walk. Meeting a person who is still open on this walk is a loop.
        stack, open_now = [(start, False)], set()
        while stack:
            person, leaving = stack.pop()
            if leaving:
                open_now.discard(person)
                done.add(person)
            elif person in open_now:
                found.append(f"{person}: is their own ancestor")
                return found
            elif person not in done:
                open_now.add(person)
                stack.append((person, True))
                stack.extend((c["other"], False) for c in above.get(person, ()))
    return found
