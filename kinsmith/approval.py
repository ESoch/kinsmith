"""What an approval covers: the claims, who the people in them are and what the cited sources are.

A claim names people and sources by ID. So a review also keeps what those IDs stood for, and a later change to any of
it is held against that. Only a date or place made more exact, or another spelling, leaves an approval standing.
"""

import json
import re

from . import coverage, dates
from . import tree as T
from .case import Refused, fold

PERSON = ("id", "name", "aliases", "born", "died")
SOURCE = ("id", "citation", "copy_of", "file", "sha256", "url")


def seen(tree, claims):
    """The people in these claims and the sources they cite, with what each source was copied from."""
    people = {k for c in claims for k in (c["person"], c.get("other")) if k}
    copied = {s["id"]: s.get("copy_of") for s in tree["sources"]}
    sources = set()
    for key in {r["source"] for c in claims for r in c["evidence"]}:
        while key and key not in sources:
            sources.add(key)
            key = copied.get(key)
    return {
        "people": [{f: p[f] for f in PERSON if p.get(f)} for p in tree["people"] if p["id"] in people],
        "sources": [{f: s[f] for f in SOURCE if s.get(f)} for s in tree["sources"] if s["id"] in sources],
    }


def cited(tree):
    """The records each claim cites, copies counted as what they were copied from. A family's word is no record."""
    try:
        origin = T.origins(tree)
    except ValueError as error:
        raise Refused(str(error)) from None
    return {
        c["id"]: {origin.get(r["source"], r["source"]) for r in c["evidence"] if r["access"] != "testimony"}
        for c in tree["claims"]
    }


def resting(tree, ratings=T.REVIEWED):
    """Parent links with these ratings, each with its child and the records that speak for it."""
    claims = [c for c in tree["claims"] if c["kind"] == "parent" and c["rating"] in ratings]
    speaking = [dict(c, evidence=[r for r in c["evidence"] if r["stance"] == "supports"]) for c in claims]
    found = cited(dict(tree, claims=speaking))
    return {c["id"]: (c["person"], found[c["id"]]) for c in claims}


def was_read(claim):
    """Whether someone read a record that supports this claim, or a full copy of one."""
    return any(r["stance"] == "supports" and r["access"] in ("original", "copy") for r in claim["evidence"])


def ways(tree):
    """{person: the links that make them family}: those on the way to them from the starting person.

    An ancestor, a relative by blood and one by marriage are three things, so each has a way of its own: the husband of
    a grandmother need not be the grandfather. Of two such ways the surer one counts, so a doubtful second one changes
    nothing.
    """
    links = [c for c in tree["claims"] if c["kind"] != "fact" and c["rating"] != "rejected"]
    found = {}
    for kinds, down in ((("parent",), False), (("parent", "sibling"), True), (("parent", "sibling", "marriage"), True)):
        steps = [(c["person"], c["other"], c["id"], T.RATINGS.index(c["rating"])) for c in links if c["kind"] in kinds]
        steps += [(two, one, key, sure) for one, two, key, sure in steps] if down else []
        reached = {tree["root"]: ()}
        for least in sorted({sure for *_, sure in steps}, reverse=True):  # over a doubtful link only where it has to
            near = {}
            for one, two, key, sure in steps:
                if sure >= least:
                    near.setdefault(one, []).append((two, key))
            queue = list(reached)
            for one in queue:  # the nearest first: the list grows while it is read
                for two, key in near.get(one, ()):
                    if two not in reached:
                        reached[two] = (*reached[one], key)
                        queue.append(two)
        for person, way in reached.items():
            found.setdefault(person, {}).update(dict.fromkeys(way))
    return found


def who(person):
    return ", ".join([person["name"], *T.dates(person)])


def kept(text):
    """What a reviewer saw, as it was kept with the review. None if it makes no sense any more."""
    try:
        found = json.loads(text)
        child, records = found.get("rests") or ("", [])
        named = [row["name"] for row in found["people"]] + [row["citation"] for row in found["sources"]]
        ids = [row["id"] for group in ("people", "sources") for row in found[group]]
    except (AttributeError, KeyError, TypeError, ValueError):
        return None
    return found if isinstance(records, list) and all(isinstance(x, str) for x in (child, *named, *ids)) else None


def by_id(tree):
    """The people and the sources of a tree by their IDs, for `changes`. Made once for all the claims in it."""
    return [{row["id"]: row for row in tree[group]} for group in ("people", "sources")]


def changes(before, now, data):
    """What is no longer as the reviewer saw it, in plain words. `now` comes from `by_id`."""
    people, sources = now
    found = []
    for old in before["people"]:
        new = people.get(old["id"])
        if not new:
            found.append(f"{old['id']} {old['name']} is no longer in the tree")
        elif not _same_person(old, new, data):
            found.append(f"{old['id']} was {who(old)} and is now {who(new)}")
    for old in before["sources"]:
        new = sources.get(old["id"])
        if not new:
            found.append(f"{old['id']} {old['citation']} is no longer in the tree")
            continue
        names = {"copy_of": "original behind it", "sha256": "contents in its file", "url": "address"}
        other = [names.get(f, f) for f in SOURCE if (old.get(f) or None) != (new.get(f) or None)]
        found += [f"{old['id']} no longer has the same {' and '.join(other)}"] if other else []
    return found


def _same_person(old, new, data):
    names = {fold(n) for n in (new["name"], *new["aliases"])}
    return (
        old["name"] == new["name"]
        and {fold(n) for n in old.get("aliases", ())} <= names
        and all(refines(old.get(f), new.get(f), data) for f in ("born", "died"))
    )


def refines(old, new, data):
    """Whether a date and place still says all that the old one did, and nothing against it."""
    old, new = old or "", new or ""
    if not old or old == new:
        return True
    before, after = _years(old), _years(new)
    if None in (before, after) or not _within(after, before):
        return False
    country = coverage.country(old, data)
    if country and coverage.country(new, data) != country:
        return False
    return _words(old) <= _words(new) and _doubts(new) & {"or", "?"} <= _doubts(old)


def _doubts(text):
    return {found.group().lower() for found in coverage.VAGUE.finditer(text)}


def _years(text):
    """The first and last year these words allow, as `dates` reads them. Each is None where they set no limit.

    Words with no figures like a year in them set no limit at all. Words with such figures that are no date say
    nothing that can be held against another date, and for those this gives None.
    """
    found = dates.read(dates.split(text)[0])
    if found:
        return found.first, found.last
    return None if dates.ANY_YEAR.search(text) else (None, None)


def _within(new, old):
    """Whether the years that `new` allows are all among those that `old` allows."""
    low = old[0] is None or (new[0] is not None and old[0] <= new[0])
    return low and (old[1] is None or (new[1] is not None and new[1] <= old[1]))


def _words(text):
    """Places, months and days. Years are compared as years, and words such as "about" say nothing by themselves."""
    found = set()
    for word in fold(text).split():
        if re.fullmatch(r"\d{4}s?", word) or word in coverage.DATE_WORDS - coverage.MONTHS:
            continue
        day = re.fullmatch(r"0*(\d+)(st|nd|rd|th)?", word)
        month = word[:3] if word in coverage.MONTHS else word
        found.add(day.group(1) if day else month)
    return found
