"""The family site: a page that opens from disk, and a copy that is safe to send to relatives.

Everything the page shows is in `data.js`, one object called `window.KIN`. The page itself is a few fixed files.
"""

import json
import re
import time
from pathlib import Path

from . import chronicle, interview, stories
from . import tree as T
from .case import digest, no_link, require, write
from .dates import ANY_YEAR, short
from .plan import family_only, only_probable
from .privacy import PARTLY, Screen

ASSETS = Path(__file__).parent / "site"
PAGES = ("index.html", "app.css", "timeline.js", "stories.js", "stats.js", "app.js")
FILES = PAGES + ("data.js",)
BEGINS = "window.KIN = "  # how data.js begins
LIVING = "Living person"
UNTITLED = "Family history"
RECENT = 60  # how many of the latest doings the page lists
ASKING = "Your agent is still asking you the first questions about the family. What you say decides where to look."
VOUCHED = "vouched"  # the page calls it "From the family"
SIGNED = re.compile(r"([a-z0-9][a-z0-9_-]*): (?:(?:passed|returned)\. )?")
# The first pattern that fits names the group, so the narrower ones come first.
KINDS = (
    ("Indexes and copies", r"\b(index|transcript|abstract|contents list|search list)"),
    ("Census", r"\bcensus"),
    ("Newspapers", r"\b(newspaper|gazette|chronicle|advertiser|obituar)"),
    (
        "Births, marriages and deaths",
        r"\b(civil|certificate|registration|registrar|vital records|births, marriages"
        r"|register of (births|deaths|marr))",
    ),
    ("Wills and probate", r"\b(wills?\b|probate|administration|estate of)"),
    # Before what was written later: a family bible may hold a page headed "Genealogy"
    (
        "Family papers and memories",
        r"\b(letter|bible|diar(y|ies)\b|photograph|told by|statement of|interview|memoir|family (papers|tradition))",
    ),
    ("Graves", r"\b(grave\b|gravestone|graveyard|headstone|tombstone|monument|cemetery)"),
    (
        "Town, court and government records",
        r"\b(records of the town|town (records|papers|charters)|state papers|provincial papers|court (records|minutes)"
        r"|land records|deeds?\b|tax (list|roll))",
    ),
    (
        "Later books and websites",
        r"\b(genealog|descendants|ancestors?\b|family trees?\b|member trees|famil(y|ies) (of|in)\b|histor(y|ies) of"
        r"|history and|early history|biograph|encyclop|wikipedia|blog)",
    ),
    ("Church registers", r"\b(parish|baptism|banns|burial|vestry|church|chapel)"),
)
# Where something was read says nothing about what it is, and the names of these would.
READ_AT = re.compile(
    r"https?://\S+|\b(family ?search|find ?a ?grave|my ?heritage|american ancestors|ancestry\.\w[\w.]*"
    r"|genealogical society)",
    re.I,
)
# The one site whose name still counts, when nothing else says what the page is: there a page is a grave
MEMORIAL = re.compile(r"\bfind ?a ?grave\b", re.I)
OTHER = "Other records"
PLACES = "Pictures of places"  # not a kind of record: nothing about the family is in one
SCRIPTED = (".html", ".htm", ".xhtml", ".svg", ".xml")
ASKS_FOR = re.compile(r"^look for\b:?\s*", re.I)  # the page says "Look for" itself
PICTURE = re.compile(r"[0-9a-f]{16}\.(?:jpg|png)")  # what `pictures.name` calls one
TURNS = re.compile("[\u202a-\u202e\u2066-\u2069]")  # they make the words around them read backwards


def year(text):
    found = ANY_YEAR.search(str(text or ""))
    return int(found.group(1)) if found else None


def web(url):
    return url if str(url or "").startswith("https://") else ""


def saved(case, source):
    """The saved copy of a source, only if it is a file inside the case. A web page is shown as its words."""
    if not source.get("file"):
        return ""
    path = (case.folder / source["file"]).resolve()
    if path.suffix.lower() in SCRIPTED:  # a browser would run the scripts in it
        path = path.with_suffix(".txt")
    if case.folder not in path.parents or not path.is_file():
        return ""
    return path.relative_to(case.folder).as_posix()


# The private site


def _rating(claim, alive):
    """The claim's rating, telling apart the family's word about a living child: no record is searched for that."""
    return VOUCHED if claim["rating"] == "family" and T.settled(claim, alive) else claim["rating"]


def _weakest(ratings):
    """The least certain link that a record could have proved, or else the family's word."""
    provable = [r for r in ratings if r != VOUCHED]
    return min(provable, key=T.RATINGS.index, default=VOUCHED if ratings else None)


def _lines(tree):
    claims = {c["id"]: c for c in tree["claims"]}
    alive = T.living(tree)
    rows = []
    for line in T.lines(tree):
        ratings = [_rating(claims[key], alive) for key in line["trail"]]
        rows.append(
            {
                "number": line["number"],
                "generation": line["generation"],
                "person": line["person"],
                "claim": line["trail"][-1] if ratings else None,
                "rating": ratings[-1] if ratings else None,
                "weakest": _weakest(ratings),
            }
        )
    return rows


def _family(tree):
    """Parents, children, spouses and siblings of everyone, from claims that are still in play."""
    family = {p["id"]: {"parents": [], "children": [], "spouses": [], "siblings": []} for p in tree["people"]}
    children, related = {}, set()
    alive = T.living(tree)
    for claim in tree["claims"]:
        if claim["rating"] == "rejected" or claim["kind"] == "fact":
            continue
        one, two, key, rating = claim["person"], claim["other"], claim["id"], _rating(claim, alive)
        if claim["kind"] == "parent":
            family[one]["parents"].append({"id": two, "role": claim["role"], "claim": key, "rating": rating})
            family[two]["children"].append({"id": one, "claim": key, "rating": rating})
            children.setdefault(two, []).append((one, rating))
        else:
            group = "spouses" if claim["kind"] == "marriage" else "siblings"
            family[one][group].append({"id": two, "claim": key, "rating": rating})
            family[two][group].append({"id": one, "claim": key, "rating": rating})
            if group == "siblings":
                related.update({(one, two), (two, one)})
    for rows in children.values():
        for one, rating in rows:
            for two, other in rows:
                if one != two and (one, two) not in related:
                    related.add((one, two))
                    family[one]["siblings"].append({"id": two, "claim": None, "rating": _weakest([rating, other])})
    return family


def _branches(lines, family):
    """1 to 4 for the grandparents' sides. Relatives outside the line take the side of whoever they hang from."""
    branch = {}
    for line in sorted(lines, key=lambda x: x["number"]):
        n = line["number"]
        branch.setdefault(line["person"], (n >> (n.bit_length() - 3)) - 3 if n >= 4 else 0)
    queue = list(branch)
    for person in queue:  # the list grows as relatives are reached
        for group in ("spouses", "siblings", "children", "parents"):
            for row in family[person][group]:
                if row["id"] not in branch:
                    branch[row["id"]] = branch[person]
                    queue.append(row["id"])
    return branch


def _life_dates(born, died, facts, alive):
    """Each date as it was written, as the page shows it where there is room for a few words, and the years that stand
    beside the name: see `chronicle.life_years`.
    """
    written = {"born": born, "died": died, "born_short": short(born), "died_short": short(died)}
    return dict(written, years=chronicle.life_years(written, facts, alive))


def _people(tree, lines, claims):
    unsure = T.living(tree)
    family = _family(tree)
    branch = _branches(lines, family)
    generation = {}
    for line in lines:
        generation.setdefault(line["person"], line["generation"])
    facts = {}
    for claim in claims:
        if claim["kind"] == "fact":
            facts.setdefault(claim["person"], []).append(claim)
    return [
        dict(
            id=p["id"],
            name=p["name"],
            aliases=p["aliases"],
            life="living" if p["life"] == "living" else "unknown" if p["id"] in unsure else "deceased",
            **_life_dates(
                str(p.get("born") or ""), str(p.get("died") or ""), facts.get(p["id"], []), p["id"] in unsure
            ),
            branch=branch.get(p["id"]),
            generation=generation.get(p["id"]),
            facts=[claim["id"] for claim in facts.get(p["id"], [])],
            **family[p["id"]],
        )
        for p in T.standing(tree)
    ]


def _claim(claim, sources, alive):
    evidence = []
    for row in claim["evidence"]:
        where = str(row["where"])
        if sources[row["source"]]["citation"].endswith(where):
            where = ""
        evidence.append({k: row[k] for k in ("source", "says", "stance", "access")} | {"where": where})
    review = claim["review"]
    return {
        "id": claim["id"],
        "kind": claim["kind"],
        "person": claim["person"],
        "other": claim.get("other"),
        "role": claim.get("role"),
        "event": str(claim.get("event") or ""),
        "date": str(claim.get("date") or ""),
        "date_short": short(claim.get("date") or ""),
        "place": str(claim.get("place") or ""),
        "rating": _rating(claim, alive),
        "summary": claim["summary"],
        "reason": claim["reason"],
        "review": {"reviewer": review.get("reviewer", ""), "date": review.get("date", "")} if review else None,
        "evidence": evidence,
    }


def _kind(citation):
    """What sort of record a citation names, for grouping. The answer is always one of a fixed few."""
    cited = READ_AT.sub(" ", citation)
    found = next((name for name, words in KINDS if re.search(words, cited, re.I)), None)
    return found or ("Graves" if MEMORIAL.search(citation) else OTHER)


def _sources(tree, case, claims, places):
    """`places` are the sources that a story shows as a picture of a place. One that a claim rests on is a record."""
    origin = T.origins(tree)
    used = {}
    for claim in claims:
        for key in dict.fromkeys(r["source"] for r in claim["evidence"]):
            used.setdefault(key, []).append(claim["id"])
    pictures = set(places) - set(used)
    return [
        {
            "id": s["id"],
            "citation": s["citation"],
            "kind": PLACES if s["id"] in pictures else _kind(s["citation"]),
            "picture": s["id"] in pictures,
            "url": web(s.get("url")),
            "file": saved(case, s),
            "record": origin[s["id"]],
            "claims": used.get(s["id"], []),
        }
        for s in tree["sources"]
    ]


def _row(row):
    searches = row.get("searches", [])
    return {
        "key": str(row.get("key", "")),
        "name": str(row.get("name", "")),
        "status": str(row.get("status", "")),
        "tip": str(row.get("tip") or ""),
        "searches": searches if isinstance(searches, list) else [],
    }


def _question(card, claims):
    person, role = card["place"] or (None, None)
    if not person and card["claims"]:
        person = claims.get(card["claims"][0], {}).get("person")
    return {
        "id": card["id"],
        "title": card["title"],
        "status": card["status"],
        "person": person,
        "role": role,
        "covers": card["covers"],
        "claims": card["claims"],
        "generation": card["generation"],
        "lines": card["lines"],
        "reason": card["reason"],
        "sent_back": _said(card.get("sent_back")),  # by a reviewer, until a round of work on it is accepted
        "owner": card["owner"] or "",
        "family": bool(card.get("family")),  # a parent nobody looks for
        "checklist": [_row(r) for r in card.get("checklist", [])],
    }


def _needs(board):
    keys = ("id", "kind", "question", "what", "why", "save_as", "cost", "status")
    rows = [dict({k: row.get(k) or "" for k in keys}, url=web(row.get("url"))) for row in board.needs()]
    for row in rows:
        if row["kind"] in ("open", "order"):
            row["what"] = ASKS_FOR.sub("", row["what"])
    return rows


def _searches(log, titles):
    keys = ("record", "result", "read", "query", "scope", "finding", "check", "next")
    return [
        dict(
            {k: str(e.get(k) or "") for k in keys},
            id=e["id"],
            date=e["date"],
            question=e.get("task", ""),
            title=titles.get(e.get("task", ""), e.get("question", "")),
        )
        for e in log
    ]


def _said(note, by=""):
    """What an agent noted, with the name that the board puts in front of it moved to its own field."""
    signed = SIGNED.match(note or "")
    return ({"by": signed[1], "note": note[signed.end() :]} if signed else {"by": by, "note": note}) if note else None


def _step(row):
    """One thing an agent did, and what it noted."""
    step = {k: row.get(k, "") for k in ("at", "action", "question", "title", "agent", "note")}
    return dict(step, **(_said(step["note"], step["agent"]) or {"by": step["agent"]}))


def _activity(board):
    """What anyone did, newest first."""
    return [_step(row) for row in reversed(board.activity())]


def _counts(data):
    lives, sources = [p["life"] for p in data["people"]], chronicle.evidence(data)
    return {
        "sources": len(sources),
        "records": len({s["record"] for s in sources}),
        "living": lives.count("living"),
        "unsure": lives.count("unknown"),
    }


def _earliest(data):
    """The oldest year in a date of somebody or of a claim, and whether it is settled: only where a confirmed or
    probable claim has that date and such links lead to that person. Of a birth and a death, only what stands beside the
    name counts. The years in a citation are not the family's: a collection covers some, and images have numbers."""
    kin = {p["id"]: p for p in data["people"] if p["id"] == data["root"] or p["branch"] is not None}
    linked, beside = chronicle.linked(data), {y["claim"] for p in kin.values() for y in p["years"]}
    claims = [c for c in data["claims"] if c["rating"] != "rejected" and c["person"] in kin]
    claims = [c for c in claims if c["id"] in beside or c["event"] not in ("birth", "death")]
    found = [(y["date"], False) for p in kin.values() for y in p["years"] if not y["claim"]]
    found += [(c["date_short"], c["rating"] in T.PROVED and c["person"] in linked) for c in claims]
    dated = [(year(words), not sure, len(words), words) for words, sure in found if year(words)]
    if not dated:
        return None
    _, unproved, _, words = min(dated)
    return {"year": words, "proved": not unproved}


def _sealed(data, history=()):
    data["earliest"] = _earliest(data)
    data["counts"] = _counts(data)
    data.update(chronicle.events(data))
    data["stats"] = chronicle.stats(data, history)
    data["revision"] = digest(data)[:16]
    data["built"] = time.strftime("%Y-%m-%d %H:%M")
    return data


def _plain(value):
    """Text as it can safely be shown: nothing that reorders it, and line ends the page understands."""
    if isinstance(value, str):
        return TURNS.sub("", value).replace("\u2028", "\n").replace("\u2029", "\n")
    if isinstance(value, list):
        return [_plain(x) for x in value]
    if isinstance(value, dict):
        return {key: _plain(x) for key, x in value.items()}
    return value


def _read(case, board):
    tree = case.valid_tree()
    lines = _lines(tree)
    cut = len(lines) < T.Descent(tree).total()
    by_id = {s["id"]: s for s in tree["sources"]}
    alive = T.living(tree)
    claims = [_claim(c, by_id, alive) for c in tree["claims"]]
    cards = board.cards() + _with_the_family(tree, board.answers())
    found = {x["id"]: x for x in claims}
    questions = [_question(c, found) for c in cards]
    for card, question in zip(cards, questions):
        if question["status"] == "blocked" and only_probable(card, tree):
            question["status"] = "probable"
    titles = {q["id"]: q["title"] for q in questions}
    activity = _activity(board)
    # A second agent may have checked a search that found nothing, which leaves no claim to show for it.
    people = _people(tree, lines, claims)
    told = stories.told(case, board, {p["id"]: p["branch"] for p in people})
    checked = any(c["review"] for c in claims) or any(a["action"] in ("pass", "return", "accept") for a in activity)
    read = {
        "title": tree["title"],
        "root": tree["root"],
        "share": False,
        "people": people,
        "lines": lines,
        "cut": cut,  # not every line back is listed
        "claims": claims,
        "sources": _sources(tree, case, claims, told.pop("places")),
        "questions": questions,
        "needs": _needs(board),
        "searches": _searches(case.log(), titles),
        "activity": activity,
        "checked": checked,
        **told,
    }
    return _plain(read)


def _with_the_family(tree, answers):
    """The parents nobody looks for. None has stopped while the owner has yet to be asked about them."""
    asking = interview.next_question(tree, answers)
    rows = [dict(dict(status="blocked", claims=[], owner="", family=True), **row) for row in family_only(tree)]
    for row in rows:
        if asking and row["id"] not in answers:
            row.update(status="asking", reason=ASKING)
    return rows


def data(case, board):
    """Everything the private site shows."""
    found = _read(case, board)
    found["activity"] = found["activity"][:RECENT]
    return _sealed(found, board.activity())  # all of it, for the counts


# The copy for relatives. It is put together from a list of what may go in, never by taking things out.


def _shared_person(person, screen, kept):
    def relation(row):
        claim = row["claim"] if row["claim"] in kept else None
        role = {"role": row["role"]} if "role" in row else {}
        return dict(role, id=row["id"], claim=claim, rating=row["rating"])

    alive = person["id"] in screen.living
    said = {"name": LIVING, "aliases": [], "less": False} if alive else screen.person(person)
    facts = [] if alive else [f for f in person["facts"] if f in kept]
    return {
        "id": person["id"],
        "name": said["name"],
        "aliases": said["aliases"],
        "life": "living" if alive else "deceased",
        **_life_dates(said.get("born", ""), said.get("died", ""), [kept[f] for f in facts], alive),
        "less": said["less"],
        "branch": person["branch"],
        "generation": person["generation"],
        "facts": facts,
        **{group: [relation(r) for r in person[group]] for group in ("parents", "children", "spouses", "siblings")},
    }


def _shared_claim(claim, screen, people):
    hidden, claim = screen.hidden, screen.claim(claim)
    event = claim["event"]
    words = {key: claim[key] for key in ("date", "place", "summary", "reason")}
    less = claim["less"]
    return {
        "id": claim["id"],
        "kind": claim["kind"],
        "person": claim["person"],
        "other": claim["other"] if claim["other"] in people else None,
        "role": claim["role"] if claim["role"] in T.ROLES else None,
        "event": event if event in T.EVENTS or not event else "other",
        **words,
        "date_short": short(words["date"]),
        "rating": claim["rating"],
        "less": less,
        # Nothing of its own is left to show. A link between parent and child can still be told from the two names.
        "bare": less
        and claim["kind"] != "parent"
        and not (words["summary"] or words["reason"] or any(r["says"] for r in claim["evidence"])),
        "review": {"reviewer": "", "date": hidden.text(claim["review"]["date"])} if claim["review"] else None,
        "evidence": [
            {
                "source": r["source"],
                "where": r["where"],
                "says": r["says"],
                "stance": r["stance"],
                "access": r["access"],
            }
            for r in claim["evidence"]
        ],
    }


def _shared_sources(sources, claims, screen):
    """Only the sources that a shared claim quotes, and the records they were copied from."""
    used = {}
    for claim in claims:
        for key in dict.fromkeys(r["source"] for r in claim["evidence"]):
            used.setdefault(key, []).append(claim["id"])
    wanted = set(used) | {s["record"] for s in sources if s["id"] in used}
    said = {s["id"]: screen.citation(s) for s in sources if s["id"] in wanted}
    return [
        {
            "id": s["id"],
            "citation": said[s["id"]][0],
            "kind": s["kind"],
            "picture": False,
            "url": said[s["id"]][1],
            "file": "",
            "record": s["record"],
            "claims": used.get(s["id"], []),
        }
        for s in sources
        if s["id"] in wanted
    ]


def share_data(case, board, screen=None, seen=()):
    """What relatives may see. Living people keep their place in the tree and nothing else."""
    full = _read(case, board)
    screen = screen or Screen(case.valid_tree())
    living, hidden = screen.living, screen.hidden
    hidden.hide_agents({a[who] for a in full["activity"] for who in ("agent", "by")})
    people = {p["id"] for p in full["people"]}
    claims = [
        _shared_claim(c, screen, people)
        for c in full["claims"]
        if c["person"] not in living and c["other"] not in living
    ]
    kept = {c["id"]: c for c in claims}
    people = [_shared_person(p, screen, kept) for p in full["people"]]
    sources = _shared_sources(full["sources"], claims, screen)
    less = any(x["less"] for x in [*claims, *people]) or not all(s["citation"] for s in sources)
    return _sealed(
        {
            "title": screen.said(full["title"]) or UNTITLED,
            "root": full["root"],
            "share": True,
            "people": people,
            "lines": [dict(x, claim=x["claim"] if x["claim"] in kept else None) for x in full["lines"]],
            "cut": full["cut"],
            "claims": claims,
            "sources": sources,
            "left_out": PARTLY if less else "",
            "checked": full["checked"],
            **stories.shared(full["stories"], claims, screen, seen),
            "questions": [],
            "needs": [],
            "searches": [],
            "activity": [],
        }
    )


# Writing the files


def script(value):
    """The data as a script that cannot end its own tag or break a line."""
    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    for char in "<>&\u2028\u2029":
        text = text.replace(char, f"\\u{ord(char):04x}")
    return BEGINS + text.encode("utf-8", "replace").decode("utf-8") + ";\n"


def _put_data(case, folder, value):
    """The data, after the pictures it names. One that it no longer names is taken away."""
    files, place = stories.picture_files(case, value["stories"]), no_link(folder / "pictures")
    if files:
        place.mkdir(mode=0o700, exist_ok=True)
    for name, data in files.items():
        write(folder / name, data)
    write(folder / "data.js", script(value))
    for old in place.iterdir() if place.is_dir() else ():
        if PICTURE.fullmatch(old.name) and f"pictures/{old.name}" not in files:
            old.unlink()


def _put(case, folder, value):
    """The data goes first, so that the page never opens without it."""
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    _put_data(case, folder, value)
    for name in PAGES:
        write(folder / name, (ASSETS / name).read_text(encoding="utf-8"))
    return folder / "index.html"


def build(case, board):
    """Write the private site into the case and return the page to open."""
    board.sound_tree()
    return _put(case, no_link(case.folder / "site"), data(case, board))


def refresh(case, board):
    """Bring an open page up to date. Does nothing until the site has been built once."""
    folder = no_link(case.folder / "site")
    if (folder / "data.js").is_file():
        board.sound_tree()
        _put_data(case, folder, data(case, board))


def _holds_a_copy(folder):
    """Whether a copy for relatives was written here before. Only its data can say so: `index.html` and `data.js` are
    names that anybody's page may have."""
    try:
        text = (folder / "data.js").read_text(encoding="utf-8")
        return text.startswith(BEGINS) and json.loads(text[len(BEGINS) :].rstrip(" ;\n"))["share"] is True
    except (OSError, ValueError, KeyError, TypeError):
        return False


def share(case, board, folder, screen=None, seen=()):
    """Write a copy for relatives outside the case, into a new or empty folder or over an earlier copy."""
    folder = Path(folder).expanduser().resolve()
    require(folder != case.folder and case.folder not in folder.parents, "Choose a folder outside your family's folder")
    require(not folder.exists() or folder.is_dir(), f"{folder} is a file")
    inside = [*folder.iterdir(), *(folder / "pictures").glob("*")] if folder.exists() else []
    inside = [p for p in inside if p.name != ".DS_Store"]  # the Finder leaves one in each folder that it has shown
    others = [p.name for p in inside if p.name not in (*FILES, "pictures") and not PICTURE.fullmatch(p.name)]
    ours = not inside or (_holds_a_copy(folder) and not others)
    require(ours, f"{folder} is not empty. Choose a new folder")
    board.sound_tree()
    return _put(case, folder, share_data(case, board, screen, seen))
