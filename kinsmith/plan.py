"""Turn the tree's gaps into questions, most useful first, from the tree and the search log."""

from collections import defaultdict

from . import coverage
from . import tree as T
from .case import COMMAND, digest


def questions(tree, log=(), needs=(), data=None, depth=T.MAX_DEPTH):
    """One question per unproved parent place, then one per open claim of any other kind."""
    data = coverage.load() if data is None else data
    known = coverage.Known(tree)
    counted = coverage.standing(log, known.sources)
    names = {p["id"]: p["name"] for p in tree["people"]}
    alive = T.living(tree)  # nobody living is researched
    origin = T.origins(tree)
    walk = T.Descent(tree, alive=alive)
    places = defaultdict(list)
    for claims in T.parents(tree).values():
        for claim in claims:
            places[claim["person"], claim["role"]].append(claim)
    for person, line in walk.nearest.items():
        if line["generation"] < depth:
            for role in T.ROLES:
                places[person, role]  # an empty place is a question too
    shared, alone = _open_claims(tree, alive)
    unproved = {
        place: claims
        for place, claims in places.items()
        if not _closed(claims) and not alive & {place[0], *(c["other"] for c in claims)}
    }
    joined = _joined(unproved)

    found = []
    for (child, role), claims in unproved.items():
        below = walk.nearest.get(child)
        extra = joined.get((child, role))
        worth = [_worth(group, walk, below) for group in ([claims] if extra is None else [claims, extra])]
        rows = coverage.checklist(tree, log, needs, child, role, data, known)
        key = f"{child}-{role}"
        title = _title(role, names[child], [names[c["other"]] for c in claims])
        found.append(
            _question(
                key,
                title if extra is None else f"Who were the parents of {names[child]}?",
                claims + (extra or []) + shared.pop(key, []),
                origin,
                covers=[key] if extra is None else [f"{child}-{r}" for r in T.ROLES],
                lines=sum(w[0] for w in worth),
                only_gap=sum(w[1] for w in worth),
                generation=below["generation"] + 1 if below else None,
                place=[child, role],
                checklist=rows,
                chance=coverage.chance(rows, counted, data),
            )
        )
    found += [_claim_question(c, shared.pop(c["id"], []), origin) for c in alone]
    # A claim whose question closed before anyone judged it is still owed a judgment.
    found += [_claim_question(c, [], origin) for claims in shared.values() for c in claims if unjudged(c)]
    return sorted(found, key=_order)


def unjudged(claim):
    return not claim["review"] and claim["rating"] not in T.REVIEWED


def _closed(claims):
    """One link is confirmed and no other candidate is still waiting to be judged against it."""
    return any(c["rating"] == "confirmed" for c in claims) and not any(map(unjudged, claims))


def only_probable(question, tree):
    """Whether every parent a question asks about is known, though by a link that is no more than probable. Once it
    has stopped, such a question is no gap: whatever counts gaps or lists what has no answer asks here."""
    links = [c for c in tree["claims"] if c["kind"] == "parent" and c["rating"] in T.PROVED]
    return set(question["covers"]) <= {f"{c['person']}-{c['role']}" for c in links}


def family_only(tree, depth=T.MAX_DEPTH):
    """Parents nobody looks for because someone concerned may be living, and why. The board does not hold these.

    That is every unsettled link to or from such a person, and each empty place above one on a line.
    """
    alive, above, found = T.living(tree), T.parents(tree), {}
    people = {p["id"]: p for p in tree["people"]}
    walk = T.Descent(tree, alive=alive)

    def add(child, role, claims, hidden):
        below = walk.nearest.get(child)
        found[child, role] = dict(
            lines=walk.count(child),
            generation=below["generation"] + 1 if below else None,
            claims=[c["id"] for c in claims],
            reason=_why_hidden(people[hidden]),
            title=_title(role, people[child]["name"], [people[c["other"]]["name"] for c in claims]),
        )

    for child, links in above.items():
        for role in T.ROLES:
            claims = [c for c in links if c["role"] == role]
            hidden = [k for k in (child, *(c["other"] for c in claims)) if k in alive]
            if claims and hidden and not _closed(claims) and not all(T.settled(c, alive) for c in claims):
                add(child, role, claims, hidden[0])
    for child, line in walk.nearest.items():
        if child not in alive or line["generation"] >= depth:
            continue
        for role in T.ROLES:
            if not any(c["role"] == role for c in above[child]):
                add(child, role, [], child)
    return [
        dict(row, id=f"{child}-{role}", place=[child, role], covers=[f"{child}-{role}"])
        for (child, role), row in found.items()
    ]


def _why_hidden(person):
    """Only what somebody said is stated as fact. Without that, the branch says what would open it."""
    if person["life"] == "living":
        return f"{person['name']} is living, so only the family can say."
    command = f"{COMMAND} set {person['id']}"
    return (
        f"{person['name']} may still be living, so nobody has looked. If they are living: {command} --life living. "
        f"If they have died, or were born more than {T.OLDEST} years ago: {command} --life deceased, or --born YEAR"
    )


def opens(tree, key):
    """Whether hearing that this person has died would give research something new to do."""
    people = [dict(p, life="deceased") if p["id"] == key else p for p in tree["people"]]
    alive, above = T.living(dict(tree, people=people)), T.parents(tree)
    if key in alive:
        return False
    if any(not any(c["role"] == role for c in above.get(key, [])) for role in T.ROLES):
        return True
    for child, links in above.items():
        for role in T.ROLES:
            claims = [c for c in links if c["role"] == role]
            about = {child, *(c["other"] for c in claims)}
            if claims and key in about and not _closed(claims) and not about & alive:
                return True
    return False


def _joined(unproved):
    """Take out each place whose claims are to be judged with the other parent, and say where they went."""
    joined = {}
    for child, role in list(unproved):
        other = next(r for r in T.ROLES if r != role)
        claims = unproved[child, role]
        together = all(c.get("with") == f"{child}-{other}" and c["rating"] not in T.REVIEWED for c in claims)
        if claims and together and (child, other) in unproved:
            joined[child, other] = unproved.pop((child, role))
    return joined


def _worth(claims, walk, below):
    """How many lines run through this place, and for how many of them it is the only gap."""
    if not claims:
        return 1, int(not below["gaps"])
    # The claims are all about one child's parents, and a line passes a child once: nothing is counted twice
    through, open_here = zip(*map(walk.through, claims))
    return sum(through), sum(open_here)


def _open_claims(tree, alive):
    """Claims other than parent links still to be judged: with a named question, or on their own."""
    shared, alone = defaultdict(list), []
    for claim in tree["claims"]:
        if claim["kind"] == "parent" or claim["rating"] in T.REVIEWED:
            continue
        if alive & {claim["person"], claim.get("other")}:
            continue
        (shared[claim["with"]] if claim.get("with") else alone).append(claim)
    return shared, alone


def _order(question):
    worth = (2 * question["only_gap"] + question["lines"]) * (question["chance"] or 0)
    return (
        -round(worth, 9),
        question["generation"] or 99,
        -question["only_gap"],
        -question["lines"],
        T.number(question["id"]),
        question["id"],
    )


def _title(role, child, candidates):
    if len(candidates) == 1:
        return f"Was {candidates[0]} the {role} of {child}?"
    rivals = ": " + " or ".join(candidates) if candidates else ""
    return f"Who was the {role} of {child}{rivals}?"


def _claim_question(claim, others, origin):
    return _question(
        claim["id"],
        "Check: " + claim["summary"],
        [claim, *others],
        origin,
        covers=[claim["id"]],
        lines=0,
        only_gap=0,
        generation=None,
        place=None,
        checklist=[],
        chance=None,
    )


def _question(key, title, claims, origin, **rest):
    # A family's say-so is not a record, so two agents may both start from it.
    records = {origin[r["source"]] for c in claims for r in c["evidence"] if r["access"] != "testimony"}
    return dict(
        id=key,
        title=title,
        claims=[c["id"] for c in claims],
        origins=sorted(records, key=T.number),
        basis=digest(claims),
        **rest,
    )
