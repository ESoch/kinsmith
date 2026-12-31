"""What was said of a birth, a death or a place that the program could not use, and the command that would settle it."""

import re
import shlex
from collections import defaultdict
from functools import lru_cache

from . import coverage, dates
from . import tree as T
from .case import COMMAND, fold
from .gedcom import NOT_SAID

# Kept in one piece: an import finds these sentences by it, and lists them with what else it did not use
NO_COUNTRY = "no country with its own list of records was read in"


def not_taken(tree, rows, old=None):
    """What was said of a birth or a death in these people and claims and does not count as one, and what would."""
    alive, found = T.living(tree), []
    born = {p["id"]: dates.first_year(p.get("born")) for p in tree["people"]}
    for row in rows:
        key = row.get("person", row["id"])
        counts = f"{key} counts as somebody who may be living. If they have died: {COMMAND} set {key}"
        if "person" not in row:
            year, words = dates.unread(row.get("born")), dates.split(row.get("born"))[0]
            if year and words:
                found.append(
                    f'{key}: "{words}" sets no latest year of birth, so it does not show that they were born long '
                    f'ago. If you know one: {COMMAND} set {key} --born "between {year} and YEAR, TOWN, COUNTRY". '
                    f"If they have died: {COMMAND} set {key} --life deceased"
                )
            elif year and dates.ANY_YEAR.fullmatch(year):
                said = dates.as_said(row["born"], year)
                found.append(
                    f'{key}: {year} in "{row["born"]}" was not read as a year of birth, because other words stand '
                    f'with it. If it is one: {COMMAND} set {key} --born "{said}, TOWN, COUNTRY". A place behind it '
                    "begins with a capital letter and holds no year, and no part of it begins with a figure"
                )
            elif year:
                found.append(
                    f'{key}: no year of birth was read in "{row["born"]}", because a year has four figures, from 1000 '
                    f'to 2099. If you know it: {COMMAND} set {key} --born "YEAR, TOWN, COUNTRY". If you know only the '
                    f'ten years: {COMMAND} set {key} --born "the 1950s, TOWN, COUNTRY"'
                )
            if row.get("died") and row["life"] == "unknown" and key in alive and not T.ended(row):
                found.append(f'"{row["died"]}" was not taken as a death, so {counts} --died YEAR, or --life deceased')
        elif row["rating"] == "rejected":
            continue
        elif row.get("event") not in ("death", "burial"):
            census = row.get("event") != "birth"
            year, words = dates.unread(row.get("date"), census), dates.split(row.get("date"), census)[0]
            if year and words:
                found.append(
                    f'{row["id"]}: "{words}" sets no latest year, so it does not show how long ago this was. If you '
                    f'know one: {COMMAND} correct {row["id"]} --date "between {year} and YEAR"'
                )
            elif year and dates.ANY_YEAR.fullmatch(year):
                found.append(
                    f'{row["id"]}: {year} in "{row["date"]}" was not read as a year, because other words stand with '
                    f"it. If it is one: {COMMAND} correct {row['id']} --date "
                    f"{shlex.quote(dates.as_said(row['date'], year))}"
                )
            elif year:
                found.append(
                    f'{row["id"]}: no year was read in "{row["date"]}", because a year has four figures, from 1000 '
                    f"to 2099. If you know it: {COMMAND} correct {row['id']} --date YEAR. If you know only the ten "
                    f'years: {COMMAND} correct {row["id"]} --date "the 1950s"'
                )
        elif key in alive and not T.shows_death(row, born[key]):
            found.append(
                f"{row['id']} gives no date that is past, so it was not taken as a death and {counts} "
                f"--life deceased, or: {COMMAND} correct {row['id']} --date YEAR"
            )
    return found + _no_country(tree, rows, old or {})


def _said_places(row):
    """(the field, its date, its place) for each place a person or a claim names."""
    if "person" in row:
        yield "place", "", row.get("place", "")
        return
    for field in ("born", "died"):
        date, place = dates.split(row.get(field))
        yield field, date, place


def _parts(place):
    """The names in a place, the last being the town or county that would say which country."""
    return [re.sub(dates.IN_FRONT, "", fold(part).strip(" .?!")) for part in place.split(",")]


def _no_country(tree, rows, old):
    """What is said of the places just given that no list of records covers.

    Records are chosen by country. A country that is known is said, once in a case, to have no list of its own.
    Georgia read as the American state is said once for a town, and not for a town that the tree puts in the United
    States in other words. A place whose country cannot be told is asked about once for each town, with the command
    that would add it: nothing is filled in, though others may put the same town in one. A town that the same person
    already has with its country needs no sentence, and neither does one that was just given more names: that answers
    the question, whatever they are.
    """

    if not rows:
        return []
    data, known = coverage.load(), coverage.Known(tree)
    names = known.names_in(data)
    country = lru_cache(maxsize=None)(lambda place: coverage.country(place, data, names))
    people = {p["id"]: p for p in tree["people"]}

    def placed(places):
        found = defaultdict(set)
        for place in places:
            land = country(place) or coverage.abroad(place)
            if land:
                for part in _parts(place):
                    found[part].add(land)
        return found

    def spoken_of(row, among):
        """The person whose places this row gives, where something may be said of them."""
        who = among.get(row.get("person", row["id"]))
        if who and who["life"] != "living" and row.get("rating") != "rejected" and row.get("kind") != "parent":
            return who
        return None

    def before_georgia(place):
        parts = _parts(place)
        return parts[-2] if len(parts) > 1 and parts[-1] == "georgia" else parts[-1]

    every = [place for key in people for place in known.places(key)]
    # What the tree said before this change was told then
    heard = [place for row in old.values() if spoken_of(row, old) for _, _, place in _said_places(row) if place]
    told = {coverage.abroad(place) for place in heard if not country(place)}
    states = [p for p in every if not coverage.said_georgia(p) and country(p) == "United States"]
    american = {part for place in states for part in _parts(place)} - {"georgia"}
    american |= {before_georgia(place) for place in heard if coverage.said_georgia(place)}
    georgia = []
    unlisted, towns = {}, defaultdict(dict)  # {country: None}, {town: {person: the first of theirs that names it}}
    for row in rows:
        who = spoken_of(row, people)
        if not who:
            continue
        own = placed(known.places(who["id"]))
        was = old.get(row["id"], {})
        # What was said when these places were last given. A living person was not asked about
        before = {f: _parts(p) for f, _, p in _said_places(was)} if was and was.get("life") != "living" else {}
        for field, date, place in _said_places(row):
            # A death may only be said, as "yes" or "unknown". A place that still holds a year was not told apart
            # from its date, which is said above
            parts = _parts(place)
            said = [p for p in parts if p not in NOT_SAID | {"y", "yes"}]
            had = before.get(field, [""])
            land = country(place)
            if land == "United States" and coverage.said_georgia(place) and before_georgia(place) not in american:
                georgia.append(place)
            if not said or dates.ANY_YEAR.search(place) or land:
                continue
            if land := coverage.abroad(place):
                if land not in told:
                    unlisted[land] = None
                continue
            asked = had != [""] and parts[: len(had)] == had  # before, or now answered with more names
            if said[-1] in own or asked:
                continue
            if field == "place" and place in [at for _, _, at in _said_places(who)]:
                continue  # said of the person already
            towns[said[-1]].setdefault(who["id"], (row["id"], field, date, place))

    found = []
    for town, named in towns.items():
        key, field, date, place = next(iter(named.values()))
        written = re.sub(dates.IN_FRONT, "", place.split(",")[-1], flags=re.I).strip()
        others = sorted(placed(every).get(town, ()))
        hint = f" Others in the tree put {written} in {' or '.join(others)}." if others else ""
        value = shlex.quote(", ".join(filter(None, (date, place, "COUNTRY"))))
        command = f"{COMMAND} {'correct' if field == 'place' else 'set'} {key} --{field} {value}"
        cannot = f"so the records of its country cannot be chosen.{hint} If the country is missing there"
        if len(named) == 1:
            found.append(f'{key}: {NO_COUNTRY} "{place}", {cannot}: {command}')
        else:
            found.append(
                f"{NO_COUNTRY} {written} ({len(named)} people), {cannot}, add it for each. For the first: {command}"
            )
    found += [
        f'"{place}" was taken as the US state of Georgia. For the country, write "Republic of Georgia".'
        for place in georgia[:1]  # one line says how, however many there are
    ]
    return found + [f"{land} has no list of its own, so general advice is used." for land in unlisted]
