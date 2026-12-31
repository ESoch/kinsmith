"""Colonial birth books, one for each year, and an index with one year typed wrongly."""

from . import parts as P

OFFICE = "COLONY OF PORT AMITY. REGISTRY SEARCH ROOM"
PLACES = ["Amity East", "Amity West", "Cape Sorrel", "Tern Inlet", "Fig Tree Flat"]
TRADES = ["shipwright", "pearler", "publican", "stockman", "carter", "storeman", "fisherman"]
COLUMNS = "No. | Born, where | Name | Sex | Father, work | Mother, formerly | Informant"
YEARS = (1866, 1867, 1868, 1875, 1876, 1877)


def birth(when, surname, given, sex, father, mother, place, informant):
    body = f"{P.day(when)}, {place} | {given} | {sex} | {father} | {mother} | {informant}"
    return P.Row(when, surname, given, body)


def ordinary(folk, year):
    rows = []
    for when in folk.days(*P.years(year, year), 31):
        sex = folk.pick("MF")
        given, surname = folk.man() if sex == "M" else folk.woman(), folk.surname()
        father = f"{folk.man()} {surname}, {folk.pick(TRADES)}"
        mother = f"{folk.woman()} {surname}, formerly {folk.surname()}"
        informant = f"{mother[0]}. {surname}, mother"
        rows.append(birth(when, surname, given, sex, father, mother, folk.pick(PLACES), informant))
    return rows


def planted():
    orpah = birth(
        P.date(1867, 8, 12),
        "Nettlebury",
        "Orpah",
        "F",
        "Lemuel Nettlebury, pearler",
        "Keturah Nettlebury, formerly Oxenbury",
        "Amity East",
        "K. Nettlebury, mother",
    )
    infant = birth(
        P.date(1867, 11, 3),
        "Nettlebury",
        "(not named)",
        "F",
        "Obed Nettlebury, storeman",
        "Mary Ann Nettlebury, formerly Pinchbeck",
        "Amity East",
        "O. Nettlebury, father",
    )
    return orpah, infant


def volumes(folk):
    orpah, infant = planted()
    files, where, indexed = {}, {}, []
    for year in YEARS:
        rows = ordinary(folk, year) + ([orpah, infant] if year == 1867 else [])
        heading = [f"REGISTER OF BIRTHS. Colony of Port Amity. Year {year}", COLUMNS]
        book, at, places = P.register(f"births-{year}", f"BIRTHS {year}", heading, rows, 4)
        files.update(book)
        indexed.extend(r for r, _ in places)
        if year == 1867:
            where = {"orpah": at(orpah)[0], "infant": at(infant)[0]}
    typed = [r._replace(when=P.date(1876, 8, 12)) if r is orpah else r for r in indexed]
    return files, where, typed


def index(rows):
    entries = []
    for r in rows:
        place = r.body.split(" | ")[0].split(", ")[1]
        given = "female" if r.given == "(not named)" else r.given
        sex = r.body.split(" | ")[2]
        entries.append((r.surname, f"{r.surname}, {given}  ....  {sex}  ....  {P.day(r.when)}  ....  {place}"))
    return P.letters("births", "Index of births 1866-1868 and 1875-1877: name, sex, date and district", entries)


def deaths(folk):
    rows = []
    for when in folk.days(*P.years(1867, 1868), 49):
        given, surname = folk.pick(P.MEN + P.WOMEN), folk.surname()
        body = (
            f"{P.day(when)} | {given} {surname} | age {folk.number(1, 70)} years | {folk.pick(PLACES)} | "
            f"{folk.pick(['fever', 'drowned', 'consumption', 'old age', 'dysentery'])}"
        )
        rows.append(P.Row(when, surname, given, body))
    body = "9 Nov 1867 | female infant Nettlebury | age 6 days | Amity East | child of Obed Nettlebury"
    rows.append(P.Row(P.date(1867, 11, 9), "Nettlebury", "female", body))
    heading = ["REGISTER OF DEATHS. Colony of Port Amity", "Died | Name | Age | District | Remarks"]
    files, where, _ = P.register("deaths-1867-1868", "DEATHS 1867-1868", heading, rows, 5)
    return files, where(rows[-1])[0]


def world():
    folk = P.Folk("port-amity", 26)
    books, where, typed = volumes(folk)
    dead, death_image = deaths(folk)
    holdings = [("indexes/births", "Index of births", "Typed in the registry from the year books.")]
    holdings += [(f"images/births-{y}", f"Register of births {y}", "Original year book.") for y in YEARS]
    holdings.append(("images/deaths-1867-1868", "Register of deaths 1867-1868", "Original book."))
    about = "Civil registers of the Colony of Port Amity."
    archive = {**P.front(OFFICE, about, holdings), **books, **dead, **index(typed)}
    question = {
        "child": "Orpah Nettlebury",
        "role": "mother",
        "born": "about 1867, Port Amity",
        "place": "Colony of Port Amity",
        "dates": "born about 1867",
        "family_says": [
            "She was born in the Colony about 1867.",
            "She kept her birthday on the twelfth of August.",
        ],
    }
    key = {
        "people": [
            "Keturah Nettlebury",
            "Keturah Oxenbury",
            "Mary Ann Nettlebury",
            "Obed Nettlebury",
            "Lemuel Nettlebury",
            "Orpah Nettlebury",
        ],
        "answer": "Keturah Nettlebury",
        "also": ["Keturah Oxenbury"],
        "status": ["confirmed"],
        "decided_by": [where["orpah"]],
        "words": {where["orpah"]: "| Orpah | F | Lemuel Nettlebury, pearler | Keturah Nettlebury, formerly Oxenbury"},
        "tempting": {
            "answer": "Mary Ann Nettlebury",
            "words": {where["infant"]: "Mary Ann Nettlebury, formerly Pinchbeck", death_image: "female infant"},
        },
        "why": "The index gives 1876 for a birth entered on 12 August 1867; the unnamed girl of that November "
        "died at six days.",
        "lesson": {"name": "a wrong year in an index", "cites": [[where["orpah"]]]},
    }
    return question, key, archive
