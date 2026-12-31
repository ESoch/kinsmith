"""Pieces every small archive is made of: invented people, registers, indexes, censuses and front pages."""

import random
from collections import defaultdict, namedtuple
from datetime import date, timedelta

MEN = [
    "John",
    "William",
    "George",
    "Thomas",
    "Henry",
    "James",
    "Joseph",
    "Samuel",
    "Robert",
    "Edward",
    "Charles",
    "Daniel",
    "Peter",
    "Francis",
]
WOMEN = [
    "Mary",
    "Ann",
    "Elizabeth",
    "Sarah",
    "Jane",
    "Emma",
    "Harriet",
    "Martha",
    "Ellen",
    "Alice",
    "Louisa",
    "Margaret",
    "Fanny",
    "Agnes",
]
SURNAMES = [
    "Aldersmoke",
    "Bellwhistle",
    "Brackenquill",
    "Cinderwhit",
    "Cobblewick",
    "Copperquill",
    "Elmsworthy",
    "Fallowmere",
    "Fiddlestead",
    "Glimmerton",
    "Hazelmott",
    "Hobblewhistle",
    "Kettlewhistle",
    "Larchmoor",
    "Loxbeam",
    "Mossgrove",
    "Muddlecombe",
    "Oddwell",
    "Pebblequill",
    "Quarrelbank",
    "Rookhollow",
    "Rushlight",
    "Skelderwick",
    "Tallowby",
    "Thimblecot",
    "Tumblewick",
    "Underbough",
    "Vetchling",
    "Wimblepool",
    "Yarrowmott",
    "Candlemoss",
    "Dapplethorn",
    "Emberquist",
    "Flintwhistle",
    "Gooseacre",
    "Hollowbrim",
    "Ivyscale",
    "Juniperwick",
    "Kindlecombe",
    "Lanternby",
    "Marigoldsby",
    "Pennyquill",
    "Quicksedge",
    "Russetlow",
    "Sallowby",
    "Umberfold",
    "Whortlecombe",
]

Row = namedtuple("Row", "when surname given body")


class Folk:
    """Ordinary neighbours, the same every time the case is built."""

    def __init__(self, seed, count=18):
        self.r = random.Random(seed)
        self.surnames = sorted(self.r.sample(SURNAMES, count))

    def pick(self, choices):
        return self.r.choice(choices)

    def surname(self):
        return self.pick(self.surnames)

    def man(self):
        return self.pick(MEN)

    def woman(self):
        return self.pick(WOMEN)

    def number(self, low, high):
        return self.r.randint(low, high)

    def days(self, first, last, count):
        span = (last - first).days
        return [first + timedelta(d) for d in sorted(self.r.randint(0, span) for _ in range(count))]


def day(value):
    return f"{value.day} {value:%b} {value.year}"


def christenings(folk, first, last, count, abodes, trades, births=False):
    """Ordinary baptisms. Some registers also give the day of birth."""
    rows = []
    for when in folk.days(first, last, count):
        girl = folk.number(0, 1)
        given, surname = folk.woman() if girl else folk.man(), folk.surname()
        born = f"Born {(when - timedelta(folk.number(9, 60))):%-d %B}. " if births else ""
        body = (
            f"{day(when)}. {given}, {'daughter' if girl else 'son'} of {folk.man()} and {folk.woman()} {surname}. "
            f"{born}Abode: {folk.pick(abodes)}. Father's trade: {folk.pick(trades)}."
        )
        rows.append(Row(when, surname, given, body))
    return rows


def burials(folk, first, last, count, abodes):
    rows = []
    for when in folk.days(first, last, count):
        given, surname = folk.pick(MEN + WOMEN), folk.surname()
        age = folk.pick([f"{folk.number(1, 11)} months", f"{folk.number(2, 88)} years"])
        body = f"{day(when)}. {given} {surname}. Abode: {folk.pick(abodes)}. Age: {age}."
        rows.append(Row(when, surname, given, body))
    return rows


def weddings(folk, first, last, count, places):
    """Entries that name the couple and their witnesses, and no parents."""
    rows = []
    for when in folk.days(first, last, count):
        groom, bride, surname, maiden = folk.man(), folk.woman(), folk.surname(), folk.surname()
        body = (
            f"{day(when)}. {groom} {surname}, of {folk.pick(places)}, and {bride} {maiden}, of {folk.pick(places)}. "
            f"Witnesses: {folk.man()} {folk.surname()}, {folk.woman()} {folk.surname()}."
        )
        rows.append(Row(when, maiden, bride, body))
    return rows


def paged(rows, per_page):
    """Put rows in date order, number them and share them out. Returns pages and where each row went."""
    ordered = sorted(rows, key=lambda row: row.when)
    pages, places = [], []
    for start in range(0, len(ordered), per_page):
        chunk = ordered[start : start + per_page]
        pages.append([f"No. {start + i}. {row.body}" for i, row in enumerate(chunk, 1)])
        places.extend((row, len(pages)) for row in chunk)
    return pages, places


def leaf(heading, page, lines, foot=()):
    body = [*heading, f"{'Page ' + str(page):>70}", "-" * 70, *lines, "-" * 70, *foot]
    return "\n".join(body) + "\n"


def film(folder, images):
    """Images are numbered in the order they were photographed."""
    return {f"images/{folder}/{number:04d}.txt": text for number, text in enumerate(images, 1)}


def register(folder, title, heading, rows, per_page):
    """A bound volume: the cover is image 1, so page 1 is image 2. Returns files and where(row)."""
    pages, places = paged(rows, per_page)
    cover = f"{title}\n\n[front cover of a bound volume, the title written on a paper label]\n"
    files = film(folder, [cover] + [leaf(heading, n, lines) for n, lines in enumerate(pages, 1)])

    def where(row):
        page = next(p for r, p in places if r is row)
        return f"archive/images/{folder}/{page + 1:04d}.txt", page

    return files, where, places


def letters(folder, heading, entries, intro=None):
    """One index file for each first letter. Entries are (surname, line)."""
    grouped = defaultdict(list)
    for surname, line in entries:
        grouped[surname[0]].append((surname, line))
    files = {}
    for letter, found in sorted(grouped.items()):
        lines = [line for _, line in sorted(found)]
        files[f"indexes/{folder}/{letter}.txt"] = "\n".join([heading, f"Letter {letter}", "", *lines]) + "\n"
    if intro:
        files[f"indexes/{folder}/00-introduction.txt"] = f"{heading}\n\n{intro}\n"
    return files


def lines_for(places, extra=""):
    return [(r.surname, f"{r.surname}, {r.given}  ....  {r.when.year}{extra}  ....  p. {p}") for r, p in places]


def front(office, about, holdings, notes=()):
    """The archive's own front page and one catalogue page for each series. Holdings are (path, title, note)."""
    listed = "".join(f"  {path}/\n      {title}\n" for path, title, _ in holdings)
    extra = "".join(f"\n{note}\n" for note in notes)
    files = {
        "README.txt": (
            f"{office}\nCopies for readers\n\n{about}\n\nWHAT IS HERE\n\n{listed}\n"
            "Catalogue pages are in catalogue/. Images are numbered in the order they were photographed.\n" + extra
        )
    }
    for path, title, note in holdings:
        name = path.replace("/", "-")
        files[f"catalogue/{name}.txt"] = f"{office}\nCatalogue\n\n{title}\nCopies: {path}/\n\n{note}\n"
    return files


def household(number, abode, people):
    """People are (name, relation, age, trade, born)."""
    lines = [f"{number:>3}  {abode}"]
    lines += [f"       {name:<28}{rel:<8}{age:>3}  {trade:<16}{born}" for name, rel, age, trade, born in people]
    return "\n".join(lines)


def neighbours(folk, born, trades, note=None):
    surname, age = folk.surname(), folk.number(24, 55)
    wife_born = folk.pick(born)
    people = [
        (f"{folk.man()} {surname}", "Head", age, folk.pick(trades).capitalize(), folk.pick(born)),
        (f"{folk.woman()} {surname}", "Wife", max(20, age - folk.number(0, 6)), "", wife_born),
    ]
    if note:
        people.append((note(folk), "", "", "", ""))
    for _ in range(folk.number(0, 3)):
        girl = folk.number(0, 1)
        child = folk.woman() if girl else folk.man()
        years = folk.number(0, min(17, age - 20))
        school = "Scholar" if 5 <= years <= 12 else ""
        people.append((f"{child} {surname}", "Daur" if girl else "Son", years, school, born[0]))
    return people


def census(folder, heading, folk, abodes, born, trades, planted, pages=16, note=None):
    """Schedules of households. Planted is {(page, slot): (abode, people)}. Returns files."""
    images, number = [f"{heading}\n\n[cover sheet of the enumerator's book]\n"], 0
    for page in range(1, pages + 1):
        lines = []
        for slot in (1, 2, 3):
            number += 1
            abode, people = planted.get((page, slot)) or (folk.pick(abodes), neighbours(folk, born, trades, note))
            lines.append(household(number, abode, people))
        head = [heading, "No.  Abode / Name                Relation Age  Occupation      Where born"]
        images.append(leaf(head, page, lines))
    return film(folder, images)


def years(first, last):
    return date(first, 1, 1), date(last, 12, 31)
