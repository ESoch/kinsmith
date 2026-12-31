"""What to ask the owner next, and what to do with the answer. "I don't know" is an answer."""

import re
from datetime import date

from . import coverage, dates
from . import tree as T
from .approval import refines
from .case import COMMAND, Refused, require
from .plan import opens
from .privacy import _real, remember

TREE_FILE = "tree-file"  # the topic for papers at home: a family tree file is one of them
PAPERS = (
    "Which papers do you have at home? A birth certificate, a letter, the back of a photo, or a family tree file "
    "from another program. Send a picture of one, or say that you have none."
)
GRANDPARENTS = 2  # what an owner can be expected to know. Research takes it from there
FIELDS = ("name", "born", "died", "life")
ADOPTED = "If you were adopted, tell me. I can follow the family that raised you, the family you were born to, or both."


def _ancestor(person):
    """A starting person who died long ago: nobody living remembers who their parents were."""
    year = dates.year(person.get("born"))
    return person["life"] == "deceased" and year is not None and not T.recent(year)


def _topic(topic, ask, answer):
    command = f"{COMMAND} answer {topic}"
    return dict(topic=topic, ask=ask, answer=answer, unknown=f"{command} --unknown")


def next_question(tree, answers):
    """The next thing to ask, with the command that records the answer, or None."""
    people = {p["id"]: p for p in tree["people"]}
    known = coverage.Known(tree)
    root = people[tree["root"]]
    if root["id"] not in answers and not (root["life"] != "unknown" and known.anchored(root["id"])):
        return _about_root(root, known)
    asking = None if _ancestor(root) else _missing_parent(tree, answers, people, root["id"])
    first_names = asking and asking["topic"].startswith(f"{root['id']}-")
    if not (first_names or TREE_FILE in answers or tree["sources"]):
        return _about_papers()  # what one of them says may spare the questions that follow
    return asking or _unsure(tree, answers, people)


def _about_papers():
    asking = _topic(TREE_FILE, PAPERS, f'{COMMAND} add source "WHAT IT IS" --file documents/NAME')
    return dict(asking, tree_file=f"{COMMAND} import FILE")


def _called(person, of="", role=""):
    """A name, or who they are when the file or the family gave none, or gave a word such as "Living" for part of it.

    A file may call both parents "Living Quandary", and the name alone does not tell the owner which one is meant.
    """
    kept, stood_in = _real(person["name"])
    if kept and not (stood_in and of):
        return person["name"]
    return f"{of}'s {role}" if of else "your starting person"


def _about_root(root, known):
    """Only what is not known yet. A family tree file often gives a birth and says nothing of a death."""
    key, name = root["id"], _called(root)
    born = root.get("born") or known.dated(key, "birth") or known.places(key, "birth")
    if born and root["life"] == "unknown":
        return _still_living(key, f"Is {name} still living?")
    command = f'{COMMAND} answer {key} --born "ABOUT WHEN, TOWN, COUNTRY"'
    if root["life"] != "unknown":
        return _topic(key, f"Roughly when and where was {name} born?", command)
    ask = f"About {name}: roughly when and where were they born, and are they still living?"
    return _topic(key, ask, f"{command} --life LIFE")


def _still_living(key, ask):
    command = f"{COMMAND} answer {key} --life"
    return dict(_topic(key, ask, f"{command} LIFE"), living=f"{command} living", died=f"{command} deceased")


def _missing_parent(tree, answers, people, root):
    above = T.parents(tree)
    queue, seen = [(root, 0)], {root}
    called = {root: _called(people[root])}
    for key, generation in queue:  # breadth first: parents, then grandparents
        if generation >= GRANDPARENTS:
            continue
        for role in T.ROLES:
            claims = [c for c in above.get(key, []) if c["role"] == role]
            for claim in claims:
                if claim["other"] not in seen:
                    seen.add(claim["other"])
                    queue.append((claim["other"], generation + 1))
                    called[claim["other"]] = _called(people[claim["other"]], called[key], role)
            if not claims and f"{key}-{role}" not in answers:
                asking = _ask_parent(key, role, called[key])
                first = key == root and not above.get(root) and not any(f"{root}-{r}" in answers for r in T.ROLES)
                return _about_adoption(asking, root) if first else asking
    return None


def _unsure(tree, answers, people):
    """An ancestor nobody researches only because nobody knows whether they are living. Nearest first, once each."""
    alive, links, called = T.living(tree), {c["id"]: c for c in tree["claims"]}, {}
    for key, line in T.Descent(tree, alive=alive).nearest.items():  # nearest first, so a child is named already
        person = people[key]
        link = links[line["trail"][-1]] if line["trail"] else None
        called[key] = _called(person, called[link["person"]], link["role"]) if link else _called(person)
        unsure = line["generation"] and person["life"] == "unknown" and key in alive and key not in answers
        if unsure and opens(tree, key):
            when = dates.split(person.get("born"))[0]
            born = f", born {when}," if when else ""
            return _still_living(key, f"Is {called[key]}{born} still living?")
    return None


def _ask_parent(child, role, name):
    topic = f"{child}-{role}"
    they = {"father": "he", "mother": "she"}[role]
    ask = (
        f"Who is or was the {role} of {name}? A name, roughly when and where {they} was born, whether {they} is still "
        f'living, and if not, about when {they} died. "I don\'t know" is a fine answer.'
    )
    command = (
        f'{COMMAND} answer {topic} --name "FULL NAME" --born "ABOUT WHEN, TOWN, COUNTRY" --died "YEAR" --life LIFE'
    )
    return _topic(topic, ask, command)


def _about_adoption(asking, root):
    """Said once, before the first parent. A link in the tree always means a birth parent."""
    fact = f'{COMMAND} add claim fact {root} --event other --family --summary "WHAT THE FAMILY SAYS ABOUT THE ADOPTION"'
    return dict(asking, ask=f"{asking['ask']} {ADOPTED}", adopted=fact)


def answer(board, topic, given, unknown=False):
    """Record one answer. A new parent arrives as a person and a family claim together."""
    given = {k: v for k, v in given.items() if v}
    if topic == TREE_FILE:
        how = f"A paper goes in with: {COMMAND} add source. A family tree file with: {COMMAND} import FILE."
        require(unknown, f"{how} If there is none, say --unknown")
        board.edit(lambda tree, db: board.note_answer(db, topic, {"unknown": True}))
        return {"topic": topic}
    match = re.fullmatch(r"(P[1-9]\d*)(?:-(father|mother))?", topic)
    require(match, "Answer tree-file, a person such as P1, or a parent such as P1-father")
    require(given or unknown, "Say what the owner told you, or --unknown if they do not know")
    require(not (given and unknown), "--unknown means nothing is known. Leave the other options out")
    key, role = match.groups()
    previous = board.answers().get(topic, {})

    def change(tree, db):
        people = {p["id"]: p for p in tree["people"]}
        require(key in people, f"No person {key}")
        if not role:
            changed = _update(people[key], given)
            board.note_answer(db, topic, {"unknown": True} if unknown else {"done": True})
            return _said({"topic": topic, "person": people[key]}, changed)
        earlier = _earlier(tree, previous, key, role)
        if unknown:
            if earlier:
                _retract(tree, earlier, date.fromtimestamp(board.clock()).isoformat())
            board.note_answer(db, topic, {"unknown": True})
            return {"topic": topic}
        row, claim, changed = _correct(tree, earlier, given) if earlier else _new_parent(tree, key, role, given)
        claim["summary"] = f"{row['name']} is the {role} of {people[key]['name']}, as the family says"
        board.note_answer(db, topic, {"claim": claim["id"], "person": row["id"]})
        return _said({"topic": topic, "person": row, "claim": claim}, changed)

    return board.edit(change)


def _said(result, changed):
    return dict(result, changed=changed) if changed else result


def _merged(old, new, data):
    """The new answer, keeping whatever in the old one was more exact and is not spoken against."""
    if refines(old, new, data):
        return new
    if refines(new, old, data):
        return old
    pairs = zip(dates.date_and_place(old), dates.date_and_place(new))
    date, place = (was if refines(now, was, data) else now for was, now in pairs)
    return ", ".join(filter(None, (date, place)))


def _update(row, given):
    """Change only what was said, and return what that took away."""
    remember(row, given.get("name"))
    data, changed = coverage.load(), []
    for field in FIELDS:
        if given.get(field):
            old, new = row.get(field, ""), given[field]
            if field in ("born", "died") and old:
                new = _merged(old, new, data)
                if not refines(old, new, data):
                    changed.append(f"{field} was {old} and is now {new}")
            row[field] = new
    if given.get("died") and not given.get("life") and T.ended(row):
        row["life"] = "deceased"
    for alias in given.get("aliases", []):
        if alias not in row["aliases"]:
            row["aliases"].append(alias)
    return changed


def _earlier(tree, previous, child, role):
    """The claim the interview added for this topic, if it is still there."""
    for claim in tree["claims"]:
        same = (claim["person"], claim.get("role"), claim.get("other")) == (child, role, previous.get("person"))
        if same and claim["id"] == previous.get("claim") and claim["kind"] == "parent":
            return claim
    return None


def _open(claim):
    if claim["review"] or claim["rating"] not in ("family", "uncertain"):
        raise Refused(
            f"{claim['id']} has been reviewed, so the interview cannot change it. Correct the person with "
            "./kinsmith set, or add a claim for the other candidate"
        )


def _correct(tree, claim, given):
    _open(claim)
    row = next(p for p in tree["people"] if p["id"] == claim["other"])
    return row, claim, _update(row, given)


def _retract(tree, claim, today):
    _open(claim)
    person = claim["other"]
    others = [c for c in tree["claims"] if c is not claim and person in (c["person"], c.get("other"))]
    require(
        not claim["evidence"] and not others,
        f"{claim['id']} already has records or other links, so research will settle it",
    )
    tree["claims"].remove(claim)
    tree["people"] = [p for p in tree["people"] if p["id"] != person]
    note = "The owner no longer knows who this was"  # the numbers are kept, so that no search moves to someone else
    tree.setdefault("withdrawn", []).extend(dict(id=k, note=note, date=today, was={}) for k in (claim["id"], person))


def _new_parent(tree, child, role, given):
    people = {p["id"]: p for p in tree["people"]}
    taken = [c for c in T.parents(tree).get(child, []) if c["role"] == role]
    if taken:
        other = people[taken[0]["other"]]
        raise Refused(
            f"{child} already has a {role} on record: {other['name']} ({taken[0]['id']}). "
            f"To correct them use: ./kinsmith set {other['id']}"
        )
    require(given.get("name"), "Give --name, or --unknown if the owner does not know who it was")
    row = {"id": f"P{T.next_number(tree, 'people')}", "name": given["name"], "aliases": [], "life": "unknown"}
    _update(row, given)
    claim = dict(
        id=f"C{T.next_number(tree, 'claims')}", kind="parent", person=child, other=row["id"], role=role, rating="family"
    )
    claim.update(review=None, reason="", evidence=[])
    tree["people"].append(row)
    tree["claims"].append(claim)
    return row, claim, []
