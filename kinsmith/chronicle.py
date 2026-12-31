"""The events behind the timeline and the numbers behind the stats page.

Both are worked out from the finished page data, never from the tree. What the copy for relatives left out is not there
to be counted, so it cannot come back as a mark or a number.

A number on the page leads to what it counts. Where the page data has no plain field that gives that list, the list is
given here and the page counts it, so the two cannot differ and no rule is written a second time.
"""

import re
from collections import Counter, defaultdict

from . import dates
from . import tree as T
from .case import RESULTS

SHOWN = ("birth", "baptism", "marriage", "death", "burial", "residence", "migration", "occupation", "military")
NOTE = "other"  # told by its own summary, for its year. It can be about somebody long dead, so it is no sign of life.
ONCE = ("birth", "baptism", "death", "burial")  # these happen to somebody one time
LIVED = ("baptism", "marriage", "residence", "migration", "occupation", "military")  # only the living do these
NEVER = 9999  # later than any year
NOWHERE = "No web address"
HOST = re.compile(r"https://(?:[^/?#@]*@)?(?:www\.)?([\w.-]+)(?=[/?#:]|$)", re.I)


# The years beside a name

LIFE = (("birth", "baptism", "born"), ("death", "burial", "died"))  # each, what stands in where it is not known
SETTLED = ("confirmed", "vouched", "probable")  # the surest first
UNSETTLED = ("family", "uncertain")


def life_years(written, facts, alive):
    """The year their life began and the year it ended, as the page shows them beside their name. One of each at most.

    `written` is what stands on the person, `facts` are their own claims as the page data has them. Best first: a
    settled fact, then what was typed or imported, then a fact that is not settled. What was typed and a fact that says
    no less are one, as after an import. A baptism or a burial stands only where no birth or death is known, and under
    its own name. `mark` is the sign to draw beside a year that is not settled. Where somebody may be living, `alive`,
    the family's word is what there is.
    """
    found = []
    for event, instead, field in LIFE:
        told = []
        for claim in facts:
            rating = claim["rating"]
            if claim["event"] not in (event, instead) or rating == "rejected" or not claim["date_short"]:
                continue
            settled, other = rating in SETTLED, claim["event"] == instead
            rank = (2 if other else 0) if settled else (4 if other else 3)
            sure = (SETTLED + UNSETTLED).index(rating)
            row = {"event": claim["event"], "date": claim["date_short"], "mark": None if settled else rating}
            told.append(((rank, sure, T.number(claim["id"])), dict(row, claim=claim["id"])))
        if written[f"{field}_short"]:
            row = {"event": event, "date": written[f"{field}_short"], "mark": "uncertain", "claim": None}
            said, place = dates.date_and_place(written[field])
            for claim in facts:
                same = said == claim["date_short"] or dates.meaning(said) == dates.meaning(claim["date"])
                same = same and claim["event"] == event and place in ("", claim["place"])
                if same and claim["rating"] in UNSETTLED:
                    row.update(mark=claim["rating"], claim=claim["id"])
            told.append(((1,), dict(row, mark=None if alive else row["mark"])))
        if told:
            found.append(min(told, key=lambda pair: pair[0])[1])
    return found


# The timeline


def events(data):
    """{"events": one for each thing that happened and has a year, "undated": who in the family has none, "spans": the
    years in which each of them is shown to have been alive}."""
    family = {p["id"]: p for p in data["people"] if p["branch"] is not None}
    sure = linked(data)
    found = []
    for claim in data["claims"]:
        event = _claimed(claim, family, sure) if claim["rating"] != "rejected" else None
        if event:
            found.append((_trust(claim, event), event))
    kept = _one_each([event for _, event in sorted(found, key=lambda pair: pair[0])] + _written(family, sure))
    dated = {key for e in kept if e["what"] != NOTE for key in e["people"]}
    # The copy for relatives gives no date for the living. They have not been left undated by anyone.
    undated = [key for key, p in family.items() if key not in dated and not (data["share"] and p["life"] == "living")]
    kept.sort(key=_time)
    return {"events": kept, "undated": undated, "spans": spans(data, kept)}


def spans(data, events):
    """The years in which the case shows each of the family alive. It is worked out here and nowhere else.

    A sign of life is a stretch of years in some of which somebody was alive: a rough date is a long one. From the end
    of the first such stretch to the start of the last one they were alive for certain. That is "alive", and "settled"
    is the same from the settled signs alone. "first" and "last" are the years they may have lived in. A None in place
    of a last year is today. "open" says which ends no record sets, "children" which births of children are among the
    signs, and "sure" whether their link is shown as settled. Their dates can be unsettled all the same.
    """
    tied, own, births = linked(data), defaultdict(list), {}
    family = {p["id"]: p for p in data["people"] if p["branch"] is not None}
    for event in (e for e in events if e["what"] != NOTE):
        for key in event["people"]:
            own[key].append(event)
        if event["what"] == "birth" or (event["what"] == "baptism" and event["people"][0] not in births):
            births[event["people"][0]] = event
    children = defaultdict(list)
    for child in data["people"]:
        for row in child["parents"] if child["id"] in births else ():
            if row["role"] in T.ROLES:
                sure = row["rating"] in T.PROVED and row["id"] in tied
                sign = _begot(births[child["id"]], row["role"], sure)
                if sign["first"] or sign["last"]:  # "baptised after 1850" is neither
                    children[row["id"]].append(sign)
    found = []
    for key, person in family.items():
        living = person["life"] == "living"
        if (own[key] or children[key]) and not (living and data["share"]):
            typed = key in tied and any(e["id"] in (f"{key}-born", f"{key}-died") for e in own[key])
            found.append(dict(person=key, **_span(own[key], children[key], living, key in tied, typed)))
    return found


def _begot(birth, role, sure):
    """The birth of a child as a sign of life. The mother was there. The father was alive nine months before, so surely
    in the year before. A child can have been baptised long after it was born, so a baptism sets no first year.
    """
    back = 1 if role == "father" else 0
    first, last = birth["first"] if birth["what"] == "birth" else None, birth["last"]
    return {
        "first": first and first - back,
        "last": last and last - back,
        "sure": birth["sure"] and sure,
        "child": birth["id"],
    }


def _span(own, children, living, linked, typed):
    once = {what: next((e for e in own if e["what"] == what), None) for what in ONCE}
    born, died = once["birth"], _end(once["death"], once["burial"])
    signs = [e for e in own if e["what"] in LIVED] + children
    # Where two dates cannot both be true, the settled one stands. Where both are settled, or neither, neither stands.
    if born and died and _after(born, died):
        born, died = born if born["sure"] > died["sure"] else None, died if died["sure"] > born["sure"] else None
    if died and not died["sure"] and any(s["sure"] and _after(s, died) for s in signs):
        died = None
    if born and not born["sure"] and any(s["sure"] and _after(born, s) for s in signs):
        born = None
    signs = [s for s in signs if not (died and _after(s, died)) and not (born and _after(born, s))]
    shown = [s for s in signs if "child" in s]
    signs += [e for e in (born, died) if e]
    years = [y for s in signs or filter(None, once.values()) for y in (s["first"], s["last"]) if y]
    today = living and not died
    if today:
        signs.append({"first": NEVER, "last": None, "sure": linked})
    alive, settled = _certain(signs), _certain([s for s in signs if s["sure"]])
    begun = born or once["baptism"]
    return {
        "alive": alive,
        "settled": settled,
        "first": born["first"] if born and born["first"] else min(years),
        "last": None if today else died["last"] if died and died["last"] else max(years),
        "open": [
            not begun or begun["first"] is None or bool(alive and alive[0] < begun["first"]),
            not today and (not died or died["last"] is None),
        ],
        "sure": any(e["sure"] for e in own + shown) or (today and linked) or typed,
        "children": [s["child"] for s in shown],
    }


def _end(death, burial):
    """The death, no later than the burial. An unsettled burial does not shorten a settled death."""
    if not (death and burial) or (death["sure"] and not burial["sure"]):
        return death or burial
    last = min(death["last"] or NEVER, burial["last"] or NEVER)
    return dict(death, first=death["first"] and min(death["first"], last), last=last if last < NEVER else None)


def _after(one, two):
    """Whether all of the first stretch of years is later than all of the second."""
    return (one["first"] or 0) > (two["last"] or NEVER)


def _certain(signs):
    since = min((s["last"] or NEVER for s in signs), default=NEVER)
    until = max((s["first"] or 0 for s in signs), default=0)
    return [since, until if until < NEVER else None] if since < NEVER and since <= until else None


def linked(data):
    """Everyone whose link to the starting person is confirmed or probable, and the starting person.

    An ancestor is judged by the lines that lead to them, each no surer than its weakest step. A relative off those
    lines is reached through confirmed or probable links only, and never back onto a line: the father of a half brother
    is not thereby the father of the starting person.
    """
    ancestors = {x["person"] for x in data["lines"]}
    sure = {data["root"]} | {x["person"] for x in data["lines"] if x["weakest"] in T.PROVED}
    people = {p["id"]: p for p in data["people"]}
    queue = list(sure)
    for key in queue:  # the list grows as relatives are reached
        for group in ("parents", "children", "spouses", "siblings"):
            for row in people[key][group]:
                if row["rating"] in T.PROVED and row["id"] not in sure and row["id"] not in ancestors:
                    sure.add(row["id"])
                    queue.append(row["id"])
    return sure


def _event(key, what, people, family, date, place, claim):
    """One mark, or None where the words give no year or nobody in it is family."""
    found = dates.read(dates.split(date, census=True)[0], census=what not in ("birth", "death"))
    sides = [family[k]["branch"] for k in people if k in family]
    if not (found and sides):
        return None
    return {
        "id": key,
        "what": what,
        "people": people,
        "branch": sides[0],
        "first": found.first,  # None where the words set no earliest year, as "before 1850" does
        "last": found.last,
        "date": date,
        "place": place,
        "claim": claim,
    }


def _claimed(claim, family, sure):
    pair = claim["kind"] == "marriage"
    what = "marriage" if pair else claim["event"] if claim["kind"] == "fact" else ""
    if what not in SHOWN and not (what == NOTE and claim["summary"]):
        return None
    people = [claim["person"], claim["other"]] if pair else [claim["person"]]
    found = _event(claim["id"], what, people, family, claim["date"], claim["place"], claim["id"])
    # Drawn solid only where both hold: the person is surely family, and the event itself is not in doubt. A sure
    # record of somebody who may not be family says nothing sure about this family.
    if found and what == NOTE:
        found["summary"] = claim["summary"]
    return found and dict(found, sure=claim["rating"] != "uncertain" and all(key in sure for key in people))


def _written(family, sure):
    """The births and deaths written on the people themselves. No review rates them, so they are never settled: a
    settled date is one that a claim carries.
    """
    found = []
    for key, person in family.items():
        for what, field in T.WRITTEN:
            date, place = dates.date_and_place(person[field])
            event = _event(f"{key}-{field}", what, [key], family, date, place, None)
            if event:
                found.append(dict(event, sure=False))
    return found


def _trust(claim, event):
    """Which of two tellings of one thing to keep: the one with both spouses, the surer, the more exact, the first."""
    rating = "family" if claim["rating"] == "vouched" else claim["rating"]
    first, last = event["first"], event["last"]
    span = last - first if first and last else NEVER
    return (-len(event["people"]), -T.RATINGS.index(rating), span, T.number(claim["id"]))


def _one_each(found):
    """One mark for each thing that happened, the most trusted telling of it first in `found`.

    A birth, a baptism, a death or a burial happens once. A marriage is the same one where its years overlap.
    """
    kept, told = [], defaultdict(list)
    for new in found:
        what, people = new["what"], new["people"]
        same = any(
            set(people) <= set(old["people"]) and (what in ONCE or (what == "marriage" and _overlap(old, new)))
            for old in told[what, people[0]]
        )
        if not same:
            kept.append(new)
            for key in people:
                told[what, key].append(new)
    return kept


def _overlap(one, two):
    low = max(one["first"] or 0, two["first"] or 0)
    return low <= min(one["last"] or NEVER, two["last"] or NEVER)


def _time(event):
    first, last = event["first"], event["last"]
    return (first or last, last or first, T.number(event["id"]))


# The stats


def stats(data, history=()):
    """The numbers for the stats page. `history` is everything the board did, for the private page."""
    records = _records(data)
    found = {
        "links": _in_order(_links(data)),
        "reach": _reach(data),
        "kinds": _grouped((same[0]["kind"], same[0]["id"]) for same in records),
        "sites": _grouped((_site(same), same[0]["id"]) for same in records),
    }
    if not data["share"]:
        results = Counter(s["result"] for s in data["searches"])
        found["growth"] = _growth(data)
        found["searches"] = {result: results[result] for result in RESULTS}
        found["reviews"] = _reviews(data, history)
    return found


def _links(data):
    """The claims behind the links of the tree that are proved or probable. The copy for relatives gives no claim for a
    link to somebody living, so it has nothing to count there.
    """
    return {x["claim"] for x in data["lines"] if x["claim"] and x["rating"] in T.PROVED}


def _in_order(keys):
    return sorted(keys, key=T.number)


def _reach(data):
    """How the places of the pedigree are filled. Side 0 is the parents, 1 to 4 are the grandparents' sides. Each rating
    lists the numbers of its places, as `lines` has them, and "open" is how many nothing is known about.

    Places are counted and not people: cousins who married put one ancestor in two places. A place is as sure as the
    surest way to it, and a way is no surer than its weakest step.
    """
    places = {}
    for line in data["lines"]:
        if line["generation"]:
            rating = "family" if line["weakest"] == "vouched" else line["weakest"]
            number = line["number"]
            places[number] = max(places.get(number, 0), T.RATINGS.index(rating))
    filled = defaultdict(list)
    for number, rank in sorted(places.items()):
        generation = number.bit_length() - 1
        side = (number >> (generation - 2)) - 3 if generation > 1 else 0
        filled[side, generation, T.RATINGS[rank]].append(number)
    deepest = max(2, *(line["generation"] for line in data["lines"]))

    def row(side, generation):
        size = 2 if generation == 1 else 2 ** (generation - 2)
        counts = {r: filled[side, generation, r] for r in ("confirmed", "probable", "uncertain", "family")}
        return dict(generation=generation, places=size, **counts, open=size - sum(map(len, counts.values())))

    sides = [(0, [1])] + [(side, range(2, deepest + 1)) for side in (1, 2, 3, 4)]
    return [{"branch": side, "generations": [row(side, g) for g in depths]} for side, depths in sides]


def evidence(data):
    """The sources that can say something about the family. The picture of a place cannot."""
    return [source for source in data["sources"] if not source.get("picture")]


def _records(data):
    """The sources of each record together, the one that the others were copied from in front."""
    found = defaultdict(list)
    for source in sorted(evidence(data), key=lambda s: s["id"] != s["record"]):
        found[source["record"]].append(source)
    return list(found.values())


def _site(same):
    """The website a record was read at, or that a copy of it was."""
    hosts = (HOST.match(source["url"]) for source in same)
    return next((host[1].lower() for host in hosts if host), NOWHERE)


def _grouped(pairs):
    """[{"name", "sources"}], the largest group first."""
    found = defaultdict(list)
    for name, key in pairs:
        found[name].append(key)
    ordered = sorted(found.items(), key=lambda group: (-len(group[1]), group[0]))
    return [{"name": name, "sources": _in_order(keys)} for name, keys in ordered]


def _growth(data):
    """The links of the tree by the day they were established, by the reviews that still stand."""
    reviews = {c["id"]: c["review"] for c in data["claims"]}
    days = defaultdict(list)
    for key in _in_order(_links(data)):
        if reviews[key]:
            days[reviews[key]["date"]].append(key)
    return [{"day": day, "links": keys} for day, keys in sorted(days.items())]


def _reviews(data, history):
    """The question of each review passed and sent back, and approvals taken back: claims that an accepted review rated
    proved or ruled out, and that no review stands behind now. A doubt that is looked at again approved nothing.
    """
    done = defaultdict(list)
    for row in history:
        done[row["action"]].append(row["question"])
    approved, passed = set(), {}
    for row in history:
        if row["action"] == "pass":
            passed[row["question"]] = row["rated"]
        elif row["action"] == "accept":
            approved.update(passed.pop(row["question"], ()))
    stand = {c["id"] for c in data["claims"] if c["review"]}
    return {"passed": done["pass"], "returned": done["return"], "taken_back": _in_order(approved - stand)}
