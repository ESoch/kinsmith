"""Invented families for the site: a big one, a brand-new case and one full of hostile text.

Everyone here is made up. Ratings are written straight into the board's record of signed reviews,
so that a large case passes its checks without playing thousands of reviews.
"""

import json
import random
from pathlib import Path

from kinsmith import interview
from kinsmith import tree as T
from kinsmith.board import Board
from kinsmith.case import Case, digest
from tests.family import opened
from tests.family import tree as family

MEN = [
    "Tobias",
    "Bram",
    "Ambrose",
    "Caspar",
    "Fenwick",
    "Jasper",
    "Leopold",
    "Ignatius",
    "Peregrine",
    "Silas",
    "Horatio",
    "Barnaby",
    "Osric",
    "Lucan",
    "Matthias",
    "Crispin",
    "Aldous",
    "Ebenezer",
    "Thaddeus",
    "Wilfred",
]
WOMEN = [
    "Ada",
    "Odile",
    "Wenna",
    "Clemency",
    "Isolde",
    "Marigold",
    "Philippa",
    "Tamsin",
    "Verity",
    "Lettice",
    "Rosalind",
    "Dorcas",
    "Honora",
    "Juniper",
    "Sabine",
    "Ottilie",
    "Prudence",
    "Araminta",
    "Cosima",
    "Eulalie",
]
SURNAMES = [
    "Quillfeather",
    "Marrowby",
    "Thistlewood",
    "Nettlesmith",
    "Pennywhistle",
    "Brackenhollow",
    "Fennimore",
    "Oddwick",
    "Larkspur",
    "Cobblethorpe",
    "Hazelgrove",
    "Winterbourne",
    "Plumtree",
    "Sallowfield",
    "Copperkettle",
    "Dunnock",
    "Ravensworth",
    "Mossop",
]
PLACES = ("Nether Sallow", "Upper Millrace", "Thistle End", "Marrowby Cross", "Saint Quill-on-the-Water")
ODD_NAMES = {
    9: "Bartholomew Theophilus Archibald Montgomery Featherstonehaugh-Quillfeather of the Upper Millrace",
    14: "Zoë Brëckenhollow-Ångström",
    21: "Łucja Przybyłowska",
    27: "שרה קווילפדר",
    38: "ليلى ماروبي",
    45: "Søren Tärrock",
}
QUOTES = (
    "{child}, child of {parent}, was brought to the font this day.",
    "To {child} I leave the mill and everything in it, being my own {kind}.",
    "{child}, aged 4, {kind} of the head of the household.",
    "Married {child}, whose father is given as {parent}, labourer.",
)
AGENTS = ("researcher-1", "researcher-2", "reviewer-3")


class Maker:
    def __init__(self, folder, size, seed=7):
        self.case = Case.create(folder, "The Quillfeathers of Nether Sallow", "Ada Quillfeather")
        self.random, self.size = random.Random(seed), size
        self.tree = self.case.tree()
        self.tree["people"] = []
        self.generation = {}

    def person(self, name, generation, life=None, dates=True):
        key = f"P{len(self.tree['people']) + 1}"
        number = len(self.tree["people"]) + 1
        name = ODD_NAMES.get(number, name)
        life = life or ("living" if generation < 2 else "deceased")
        row = {"id": key, "name": name, "aliases": [], "life": life}
        if dates and self.random.random() > 0.12:
            born = 1998 - 29 * generation + self.random.randint(-4, 4)
            row["born"] = f"{self.random.choice(('', 'about '))}{born}, {self.random.choice(PLACES)}"
            if life == "deceased":
                row["died"] = str(born + self.random.randint(38, 88))
        if self.random.random() > 0.85:
            row["aliases"] = [name.replace("ll", "l").replace("th", "t") + "e"]
        self.tree["people"].append(row)
        self.generation[key] = generation
        return row

    def source(self, citation, **extra):
        key = f"S{len(self.tree['sources']) + 1}"
        self.tree["sources"].append(dict(id=key, citation=citation, **extra))
        return key

    def claim(self, kind, person, rating, summary, evidence, **extra):
        key = f"C{len(self.tree['claims']) + 1}"
        review = None
        if rating in T.REVIEWED or (rating == "uncertain" and self.random.random() > 0.6):
            review = {"reviewer": "reviewer-3", "date": f"2026-12-{self.random.randint(1, 27):02d}", "task": "demo"}
        reason = {
            "confirmed": "An entry made at the time names both, and nobody else of that name fits.",
            "probable": "The age and place fit, but the entry does not name the mother.",
            "rejected": "This person was buried before the child was born.",
            "uncertain": "Two people of this name lived in the parish at the time.",
            "family": "",
        }[rating]
        row = dict(id=key, kind=kind, person=person, rating=rating, review=review, summary=summary)
        row.update(reason=reason, evidence=evidence, **extra)
        self.tree["claims"].append(row)
        return row

    def readings(self, child, parent, rating, year, place):
        if rating == "family":
            source = self.source("Told by a relative at the kitchen table")
            return [self.reading(source, "note 1", f"{parent} was the parent, we always said.", access="testimony")]
        register = self.source(
            f"{place} parish register, baptisms {year}, entry {self.random.randint(1, 60)}",
            url="https://records.example.org/register/" + str(year),
        )
        words = self.random.choice(QUOTES).format(child=child, parent=parent, kind="child")
        rows = [self.reading(register, f"page {self.random.randint(2, 90)}", words)]
        if self.random.random() > 0.55:
            index = self.source(f"Printed index to the {place} registers, {year}", copy_of=register)
            rows.append(self.reading(index, "line 9", f"{child}; father or mother {parent}", access="index"))
        if rating == "confirmed" and self.random.random() > 0.4:
            will = self.source(f"Will of {parent}, proved {year + 40}, {place}")
            rows.append(self.reading(will, "clause 2", f"I give to my child {child} the sum of ten pounds."))
        if rating in ("probable", "uncertain", "rejected") and self.random.random() > 0.4:
            burial = self.source(f"{place} burials {year - 1}, entry 3")
            stance = "contradicts" if rating == "rejected" else self.random.choice(("contradicts", "context"))
            rows.append(self.reading(burial, "entry 3", f"Buried {parent}, of this parish.", stance=stance))
        return rows

    @staticmethod
    def reading(source, where, says, stance="supports", access="original"):
        return {"source": source, "where": where, "says": says, "stance": stance, "access": access}

    def rating(self, generation):
        if generation <= 2:
            return self.random.choice(("confirmed", "confirmed", "confirmed", "family"))
        weights = (max(1, 9 - generation), 3, 1, generation)
        return self.random.choices(("confirmed", "probable", "family", "uncertain"), weights)[0]

    def facts(self, person, generation):
        born = 1998 - 29 * generation
        rating = "confirmed" if generation > 1 else "family"
        events = [("birth", born), ("marriage", born + 24), ("death", born + 66), ("occupation", born + 30)]
        events += [("residence", born + 40), ("burial", born + 66), ("migration", born + 27)]
        for event, year in self.random.sample(events, self.random.randint(1, 3)):
            if year > 2020 or (person["life"] == "living" and event in ("death", "burial")):
                continue
            place = self.random.choice(PLACES)
            said = {"occupation": "worked as a miller", "migration": "moved to the coast"}.get(event, event)
            source = self.source(f"{place} {event} register, {year}, entry {self.random.randint(1, 80)}")
            self.claim(
                "fact",
                person["id"],
                rating if generation < 5 else self.random.choice(("confirmed", "probable", "uncertain")),
                f"{person['name']}: {said}, {place}, {year}",
                [self.reading(source, "entry", f"{person['name']}, {said}, {place}.")],
                event=event,
                date=str(year),
                place=place,
            )

    def parents(self):
        root = self.person("Ada Quillfeather", 0)
        root["born"] = "1998, Nether Sallow"
        queue, direct = [(root, 0, "Quillfeather")], int(self.size * 0.82)
        while queue and len(self.tree["people"]) < direct:
            child, generation, surname = queue.pop(0)
            if generation >= 8:
                continue
            for role in T.ROLES:
                if len(self.tree["people"]) >= direct:
                    break
                thinning = self.size < 300 and generation > 3 and self.random.random() < 0.2
                if thinning and len(queue) > 2:
                    continue
                family = surname if role == "father" else self.random.choice(SURNAMES)
                if generation == 1:
                    family = {0: {"father": "Quillfeather", "mother": "Marrowby"}}.get(0)[role]
                    family = self.grand(child, role)
                given = self.random.choice(MEN if role == "father" else WOMEN)
                parent = self.person(f"{given} {family}", generation + 1)
                self.link(child, parent, role, generation + 1)
                queue.append((parent, generation + 1, family))

    def grand(self, child, role):
        sides = {("P2", "father"): "Quillfeather", ("P2", "mother"): "Thistlewood"}
        sides.update({("P3", "father"): "Marrowby", ("P3", "mother"): "Pennywhistle"})
        return sides.get((child["id"], role), "Fennimore")

    def link(self, child, parent, role, generation):
        rating = self.rating(generation)
        year, place = 1998 - 29 * (generation - 1), self.random.choice(PLACES)
        summary = f"{parent['name']} is the {role} of {child['name']}"
        extra = {"other": parent["id"], "role": role}
        rows = self.readings(child["name"], parent["name"], rating, year, place)
        self.claim("parent", child["id"], rating, summary, rows, **extra)
        if generation > 2 and self.random.random() < 0.09:
            other = self.person(f"{parent['name'].split()[0]} {self.random.choice(SURNAMES)}", generation)
            verdict = "rejected" if rating == "confirmed" else "uncertain"
            rows = self.readings(child["name"], other["name"], verdict, year, place)
            text = f"{other['name']} is the {role} of {child['name']}"
            self.claim("parent", child["id"], verdict, text, rows, other=other["id"], role=role)

    def relatives(self):
        parents = T.parents(self.tree)
        couples = [(c, {x["role"]: x["other"] for x in rows}) for c, rows in parents.items()]
        by_id = {p["id"]: p for p in self.tree["people"]}
        for _, pair in couples:
            if len(pair) == 2 and self.random.random() < 0.5:
                a, b = by_id[pair["father"]], by_id[pair["mother"]]
                source = self.source(f"Banns book, {a['name']} and {b['name']}")
                words = f"{a['name']} and {b['name']}, both of this parish."
                rating = "confirmed" if self.generation[a["id"]] > 1 else "family"
                row = self.reading(source, "entry 2", words)
                self.claim("marriage", a["id"], rating, f"{a['name']} married {b['name']}", [row], other=b["id"])
        children = [c for c, _ in couples]
        while len(self.tree["people"]) < self.size:
            child = by_id[self.random.choice(children)]
            generation = self.generation[child["id"]]
            family = child["name"].split()[-1]
            sibling = self.person(f"{self.random.choice(MEN + WOMEN)} {family}", generation)
            for claim in list(parents[child["id"]]):
                summary = f"{by_id[claim['other']]['name']} is the {claim['role']} of {sibling['name']}"
                rows = self.readings(sibling["name"], by_id[claim["other"]]["name"], "probable", 1900, PLACES[0])
                extra = {"other": claim["other"], "role": claim["role"]}
                self.claim("parent", sibling["id"], "probable", summary, rows, **extra)

    def pad(self, sources):
        """Extra context readings, so that a large case has as many sources as a long search would."""
        claims = [c for c in self.tree["claims"] if c["kind"] == "fact"]
        while len(self.tree["sources"]) < sources:
            claim = self.random.choice(claims)
            year = self.random.randint(1760, 1950)
            place = self.random.choice(PLACES)
            source = self.source(f"{place} rate book {year}, folio {len(self.tree['sources'])}")
            claim["evidence"].append(self.reading(source, "folio", "A rate of two shillings.", stance="context"))

    def save(self):
        self.case.write_tree(self.tree)
        board = Board(self.case)
        with board.tx() as db:
            for claim in self.tree["claims"]:
                if claim["rating"] in T.REVIEWED:
                    db.execute("INSERT INTO decision VALUES (?, 'demo', ?)", (claim["id"], digest(claim)))
        return board

    def searches(self, board, count):
        cards = [c for c in board.cards() if c["place"]]
        log, previous = [], ""
        results = ("found", "absent", "partial", "unreadable", "blocked")
        records = ("civil-birth", "baptism", "will", "census", "civil-marriage", "burial")
        for place in range(1, count + 1):
            card = cards[place % max(1, len(cards))]
            result = self.random.choice(results)
            record = self.random.choice(records)
            entry = {
                "question": "",
                "query": f"{self.random.choice(SURNAMES)} {record}",
                "scope": f"{self.random.choice(PLACES)} {record} books, {1800 + place % 90}",
                "locator": f"pages {place} to {place + 6}",
                "finding": {"absent": "No entry of this name. A known neighbour was there."}.get(
                    result, "One entry of this surname, with a different parent."
                ),
                "alternative": "Another child of the same name",
                "limit": "Neighbouring parishes not read",
                "next": "Try the next parish",
                "record": record,
                "result": result,
                "read": "original" if result != "partial" else "index",
                "people": [card["place"][0]],
                "claims": card["claims"],
                "sources": [],
                "id": f"R{place}",
                "date": f"2026-12-{1 + place % 27:02d}",
                "task": card["id"],
                "packet": "demo",
                "previous": previous,
            }
            entry["hash"] = previous = digest(entry)
            log.append(entry)
        self.case.write_log(log)
        with board.tx() as db:
            db.execute("UPDATE log SET entries = ?, head = ?", (len(log), previous))


def work(board):
    """Leave some questions being worked on, one waiting for review and several stopped."""
    free = [c for c in board.cards() if c["status"] == "ready" and c["claims"]]
    taken = []
    for card in free:
        if len(taken) == 7:
            break
        agent = f"researcher-{len(taken) + 1}"
        try:
            taken.append((board.take(agent, card["id"]), agent))
        except ValueError:  # shares a record with a question already taken
            continue
    reasons = (
        "Searched 5 kinds of record. 3 had nothing, 1 is unreadable, 1 needs you.",
        "Every record that names a parent for these years has been read.",
        "The register for these years was lost in a fire.",
    )
    for (card, agent), reason in zip(taken[2:], reasons):
        card = board.release(card["id"], agent, reason)
        with board.tx() as db:  # written in for show: a real stop needs a search log that bears it out
            stopped = dict(status="blocked", reason=reason, stopped=board._pending(card, []))
            board._save(db, dict(card, **stopped), "release", agent)


def research(board, task, agent, ratings=None, **search):
    """Fill in the folder the board hands out, as a researcher would, and hand it in."""
    fill(board.case, board.take(agent, task), ratings, **search)
    return board.submit(task, agent)


def fill(case, card, ratings=None, **search):
    """Write what a researcher writes into the work folder of a question they hold."""
    task, folder = card["id"], case.folder / "work" / card["folder"]
    (folder / "research.md").write_text((folder / "research.md").read_text() + "\nRead the entry itself.\n")
    rows = json.loads((folder / "attempts.json").read_text())
    rows[0].update(query=f"Quillfeather for {task}", locator=f"pages for {task}", finding="No entry for this person")
    rows[0].update(alternative="Another spelling", limit="Neighbouring parishes not read", next="A marriage record")
    rows[0].update({"read": "original", "result": "absent", "check": "The entry above was plain to read", **search})
    (folder / "attempts.json").write_text(json.dumps(rows))
    judged = {k: {"rating": v, "reason": "The entry names both of them"} for k, v in (ratings or {}).items()}
    (folder / "judgments.json").write_text(json.dumps(judged))


def ended(folder):
    """A case worked with the real board: one link proved, one question put down, one sent back, two stopped."""
    case = Case.create(Path(folder), "The family of Ada Quillfeather", "Ada Quillfeather")
    case.write_tree(family())
    board = Board(case)

    def judge(card, reviewer, decision, why):
        board.review(card["id"], reviewer, decision, card["signature"], opened(case), why)

    judge(research(board, "P1-father", "researcher-1", {"C1": "confirmed"}), "reviewer-1", "pass", "Both are named")
    board.accept("P1-father")
    board.take("researcher-2", "P1-mother")
    board.release("P1-mother", "researcher-2", "The register is away being repaired")
    judge(research(board, "P3-father", "researcher-3"), "reviewer-2", "return", "The year was not read to the end")
    for task, agent in (("P3-father", "researcher-4"), ("P4-mother", "researcher-5")):
        judge(research(board, task, agent), "reviewer-3", "pass", "The searches are as described")
        board.accept(task)
    return case, board


def proved(folder):
    """One question finished after two kinds of record, with the rest of its list never opened."""
    case = Case.create(Path(folder), "The family of Ada Quillfeather", "Ada Quillfeather")
    tree = family()
    tree["people"][0]["born"] = "1862, Nether Sallow, England"
    case.write_tree(tree)
    board = Board(case)
    card = board.take("researcher-1", "P1-father")
    fill(case, card, {"C1": "confirmed"}, result="found", sources=["S1"])
    path = case.folder / "work" / card["folder"] / "attempts.json"
    rows = json.loads(path.read_text())
    other = {k: rows[1][k] for k in ("record", "scope")}
    rows[1].update({**rows[0], **other, "query": "Bram", "locator": "p. 1", "result": "partial", "sources": []})
    path.write_text(json.dumps(rows))
    card = board.submit("P1-father", "researcher-1")
    board.review("P1-father", "reviewer-1", "pass", card["signature"], "S1", "Both are named")
    board.accept("P1-father")
    return case, board


def joined(folder):
    """The invented family with both of Ada's parents judged under one question."""
    case = Case.create(Path(folder), "The family of Ada Quillfeather", "Ada Quillfeather")
    case.write_tree(family())
    board = Board(case)
    board.cards()  # so that the mother had a question of her own, which joining leaves behind
    board.join("C2", "P1-father")
    return case, board


HELD = "Held back: a recent record can name living people."


def living_owner(folder):
    """A living starting person after the interview, the ends a newcomer meets, and dates that are only limits."""
    case = Case.create(Path(folder), "The family of Ada Quillfeather", "Ada Quillfeather")

    def person(key, name, life="deceased", born="", died=""):
        return {"id": key, "name": name, "aliases": [], "life": life, "born": born, "died": died}

    def claim(key, child, other, role, rating, *readings, reason=""):
        said = "was" if rating != "rejected" else "was not"
        review = {"reviewer": "reviewer-1", "date": "2026-03-01"} if rating in ("confirmed", "rejected") else None
        evidence = [
            {"source": source, "where": "p. 4", "says": says, "stance": stance, "access": "original"}
            for source, stance, says in readings
        ]
        row = {"id": key, "kind": "parent", "person": child, "other": other, "role": role, "rating": rating}
        return dict(row, review=review, summary=f"{other} {said} the {role}", reason=reason, evidence=evidence)

    value = {
        "format": 1,
        "title": "The family of Ada Quillfeather",
        "root": "P1",
        "people": [
            person("P1", "Ada Quillfeather", "living", born="1984"),
            person("P2", "Bram Quillfeather", born="1900", died="before September 1947"),
            person("P3", "Tobias Quillfeather", born="between 1860 and 1865", died="after 1921"),
            person("P4", "Edwin Quillfeather", born="1862"),
        ],
        "sources": [
            {"id": "S1", "citation": "Nether Sallow parish register, marriages 1888, entry 3"},
            {"id": "S2", "citation": "Census of 1912, Nether Sallow, folio 7"},
            {"id": "S3", "citation": "Nether Sallow tithe map, 1841, plot 1203"},
        ],
        "claims": [
            claim("C1", "P1", "P2", "father", "family"),
            claim(
                "C2",
                "P2",
                "P3",
                "father",
                "confirmed",
                ("S1", "supports", "Bram, son of Tobias Quillfeather"),
                ("S2", "supports", HELD),
                reason="Both records name them",
            ),
            claim(
                "C3",
                "P2",
                "P4",
                "father",
                "rejected",
                ("S1", "contradicts", "Bram, son of Tobias, not of Edwin"),
                ("S2", "supports", "Bram, nephew in the house of Edwin"),
                reason="The register names another man",
            ),
        ],
    }
    case.write_tree(value)
    board = Board(case)
    with board.tx() as db:
        for row in value["claims"]:
            if row["review"]:
                place = f"{row['person']}-{row['role']}"
                db.execute("INSERT INTO decision VALUES (?, ?, ?)", (row["id"], place, digest(row)))
    while asked := interview.next_question(case.tree(), board.answers()):
        with board.tx() as db:
            board.note_answer(db, asked["topic"], {"unknown": True})
    return case, board


class Paired(Board):
    """One question for two places that nobody has been put forward for, so both must find it through covers."""

    def cards(self):
        rows = {c["id"]: c for c in super().cards()}
        rows["P1-father"].update(title="Who were the parents of Ada Quillfeather?", covers=["P1-father", "P1-mother"])
        rows["P1-mother"].update(status="stale", reason="The tree no longer asks this")
        return list(rows.values())


class Stocked(Board):
    """A board that also has what the engine will add: chances, checklists and needs."""

    def cards(self):
        rows = super().cards()
        statuses = ("untried", "partial", "index-only", "found", "absent", "unreadable", "blocked")
        kinds = (
            ("civil-birth", "Civil birth record", "Some early forms have no box for the father."),
            ("baptism", "Parish baptism", "Read the whole year, not only the month."),
            ("will", "Will or probate file", "Children are often named in a will."),
            ("census", "Census household", "Check the age and birthplace against the baptism."),
            ("civil-marriage", "Civil marriage record", "Names both fathers when the form has the boxes."),
        )
        log = self.case.log()
        owner = next((c for c in rows if c["place"] and c["status"] == "ready"), None)
        if owner:
            owner.update(status="waiting", reason="Waiting for you: the household of Bram Quillfeather")
        for place, card in enumerate(rows):
            if not card["place"]:
                continue
            card["chance"] = round(max(0.06, 0.93 - (place % 17) * 0.055), 2)
            mine = {e["record"]: e for e in log if e.get("task") == card["id"]}
            stopped = ("absent", "absent", "unreadable", "absent", "blocked")
            card["checklist"] = [
                {
                    "key": key,
                    "name": name,
                    "status": "untried"
                    if card["status"] in ("ready", "waiting")
                    else stopped[i]
                    if card["status"] == "blocked"
                    else mine[key]["result"]
                    if key in mine
                    else statuses[(place + i) % len(statuses)],
                    "tip": tip,
                    "searches": [mine[key]["id"]] if key in mine and card["status"] != "blocked" else [],
                }
                for i, (key, name, tip) in enumerate(kinds)
            ]
        return rows

    def activity(self):
        if hasattr(Board, "activity"):
            return super().activity()
        titles = {c["id"]: c["title"] for c in super().cards()}
        with self.tx() as db:
            rows = db.execute("SELECT task, action, agent, at FROM history WHERE action != 'sync' ORDER BY seq")
            return [dict(at=at, action=a, question=q, title=titles.get(q, q), agent=n, note="") for q, a, n, at in rows]

    def needs(self):
        cards = self.cards()
        waiting = [c for c in cards if c["status"] == "waiting"] + [c for c in cards if c["status"] == "blocked"]
        rows = [
            (
                "open",
                "The household of Bram Quillfeather: names, ages, birthplaces",
                "The site asks you to sign in.",
                "open",
            ),
            ("order", "Bram Quillfeather's birth, with the father's name", "It is not online anywhere.", "open"),
            ("ask", "What was your great-grandmother's first name?", "Two women of that surname fit.", "open"),
            ("decide", "Whether to pay the county office to search the parish books", "They charge for it.", "done"),
        ]
        return [
            {
                "id": place,
                "kind": kind,
                "question": waiting[(place - 1) % len(waiting)]["id"] if waiting else "P1-father",
                "what": what,
                "why": why,
                "url": "https://records.example.org/census/1871" if kind in ("open", "order") else "",
                "save_as": "documents/census-1871.png" if kind in ("open", "order") else "",
                "cost": "12.50 GBP" if kind == "order" else "",
                "status": status,
            }
            for place, (kind, what, why, status) in enumerate(rows, 1)
        ]


def big(folder, size=150, sources=0):
    maker = Maker(Path(folder), size)
    maker.parents()
    maker.relatives()
    for person in list(maker.tree["people"]):
        maker.facts(person, maker.generation[person["id"]])
    maker.pad(sources)
    board = maker.save()
    maker.searches(board, size // 2)
    work(board)
    return maker.case, Stocked(maker.case)


def new(folder):
    case = Case.create(Path(folder), "The family of Ada Quillfeather", "Ada Quillfeather")
    return case, Board(case)


HOSTILE = (
    "<img src=x onerror=alert(1)>",
    "</script><script>alert(2)</script>",
    "Line\u2028break\u2029here",
    "\"quoted\" & 'single' <b>bold</b>",
    "\u202egnp.exe",
    "Unbroken" + "quillfeather" * 30,
)


def hostile(folder):
    """A valid case in which every text the site shows is trying to be something else."""
    case = Case.create(Path(folder), HOSTILE[1] + " " + HOSTILE[0], HOSTILE[0])
    tree = case.tree()
    tree["people"] = [
        {"id": f"P{i}", "name": name, "aliases": [HOSTILE[i % 6]], "life": "deceased", "born": HOSTILE[2]}
        for i, name in enumerate(HOSTILE, 1)
    ]
    urls = ("javascript:alert(3)", "data:text/html,<script>alert(4)</script>", "https://records.example.org/a?<b>")
    tree["sources"] = [{"id": f"S{i}", "citation": HOSTILE[i], "url": url} for i, url in enumerate(urls, 1)]
    reading = [
        {"source": f"S{i}", "where": HOSTILE[i], "says": HOSTILE[i - 1], "stance": "supports", "access": "original"}
        for i in (1, 2, 3)
    ]
    tree["claims"] = [
        {
            "id": f"C{i}",
            "kind": "parent",
            "person": child,
            "other": parent,
            "role": role,
            "rating": "uncertain",
            "review": None,
            "summary": HOSTILE[i % 6],
            "reason": HOSTILE[(i + 1) % 6],
            "evidence": reading,
        }
        for i, (child, parent, role) in enumerate(
            (("P1", "P2", "father"), ("P1", "P3", "mother"), ("P2", "P4", "father"), ("P4", "P5", "mother")), 1
        )
    ]
    tree["claims"].append(
        dict(tree["claims"][0], id="C5", kind="fact", event="other", date=HOSTILE[1], place=HOSTILE[3])
    )
    case.write_tree(tree)
    return case, Board(case)


def viewed(data):
    """The page's data as the program gives it, with two stories written by hand: writing real ones takes an agent."""
    return dict(
        data,
        stories=_stories(data),
        stories_out=1 if data["share"] else 0,
        stories_why="1 story is left out of this copy, because somebody living may be named or meant."
        if data["share"]
        else "",
    )


def _stories(data):
    """Two short ones, newest first, each on a link between two people and on the words of its first record.

    As on a real page, none is about anybody who may be living.
    """
    links = [c for c in data["claims"] if c["kind"] == "parent" and c["rating"] in ("confirmed", "probable")]
    living = {p["id"] for p in data["people"] if p["life"] == "living"}
    links = [c for c in links if c["evidence"] and c["evidence"][0]["says"] and not living & {c["person"], c["other"]}]
    links = links[-2:]
    stories = []
    for number, claim in enumerate(links, 1):
        reading = claim["evidence"][0]
        ground = {"claims": [claim["id"]], "readings": [{"source": reading["source"], "says": reading["says"]}]}
        child, parent = ([p for p in data["people"] if p["id"] == claim[key]][0] for key in ("person", "other"))
        stories.append(
            {
                "id": f"T{number}",
                "title": f"The mill at Thistle End, part {number}",
                "opening": dict(ground, text=f"{child['name']} grew up beside a mill."),
                "people": [child["id"], parent["id"]],
                "branch": child["branch"],
                "first": 1862,
                "last": 1891,
                "place": "Thistle End",
                "paragraphs": [[dict(ground, text=f"The register names {parent['name']}.")]] * 2,
                "unknown": [dict(ground, text="No record says when the mill closed.")],
                "rating": claim["rating"],
                "review": {"reviewer": "" if data["share"] else "reviewer-2", "date": f"2026-12-{27 + number}"},
            }
        )
    return stories[::-1]
