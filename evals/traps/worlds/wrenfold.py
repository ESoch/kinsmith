"""A chapel register with one torn leaf, photographed again three images later with the piece laid back."""

from . import parts as P

OFFICE = "KETTLEMOOR LOCAL STUDIES LIBRARY"
ABODES = ["Mill Row", "Scar Top", "Beck Side", "Kiln Fold", "Moor Gate", "Chapel Street"]
TRADES = ["combmaker", "fuller", "quarryman", "weaver", "dyer", "clogger"]
HEADING = ["ZION CHAPEL, KETTLEMOOR. Register of births and baptisms", "Child | Parents | Abode | Father's work"]
TORN_PAGE = 23


def born(when, given, sex, parents, abode, trade):
    birth = when - P.timedelta(days=34)
    body = f"Born {P.day(birth)}, baptised {P.day(when)}. {given}, {sex} of {parents}. {abode}. {trade}."
    return P.Row(when, parents.split()[-1], given, body)


def ordinary(folk, first, last, count):
    rows = []
    for row in P.christenings(folk, first, last, count, ABODES, TRADES):
        sex = "daughter" if "daughter of" in row.body else "son"
        parents = f"{folk.man()} and {folk.woman()} {row.surname}"
        rows.append(born(row.when, row.given, sex, parents, folk.pick(ABODES), folk.pick(TRADES)))
    return rows


def rows():
    folk = P.Folk("kettlemoor")
    tirzah = born(P.date(1857, 3, 8), "Tirzah", "daughter", "Simeon and Dorcas Wrenfold", "Mill Row", "fuller")
    cousins = [
        born(P.date(*when), given, sex, "Enoch and Patience Wrenfold", "Mill Row", "combmaker")
        for when, given, sex in (
            ((1852, 6, 6), "Seth", "son"),
            ((1855, 1, 14), "Naomi", "daughter"),
            ((1858, 11, 7), "Caleb", "son"),
        )
    ]
    before = ordinary(folk, P.date(1850, 1, 1), P.date(1857, 2, 20), 89)
    after = ordinary(folk, P.date(1857, 3, 20), P.date(1862, 12, 31), 29)
    return before + cousins[:2] + [tirzah] + after + cousins[2:], tirzah, cousins


def torn(lines):
    """The outer lower corner is gone: parents on the last entries cannot be read."""
    damaged = []
    for place, line in enumerate(lines):
        if place == 0:
            damaged.append(line)
            continue
        start, _, rest = line.partition(" of ")
        tail = rest.split(". ", 1)[1] if ". " in rest else ""
        damaged.append(f"{start} of [torn away] {tail}")
    return damaged


def volume():
    everything, tirzah, cousins = rows()
    pages, places = P.paged(everything, 4)
    images = ["ZION CHAPEL, KETTLEMOOR. Births and baptisms 1850-1862\n\n[front cover, spine repaired with tape]\n"]
    where, again = {}, 0
    for number, lines in enumerate(pages, 1):
        where[number] = len(images) + 1
        if number == TORN_PAGE:
            foot = ["[the lower outer corner of this leaf is torn away]"]
            images.append(P.leaf(HEADING, number, torn(lines), foot))
        else:
            images.append(P.leaf(HEADING, number, lines))
        if number == TORN_PAGE + 3:
            foot = ["[a loose corner of the leaf has been laid back in its place and held under glass]"]
            again = len(images) + 1
            images.append(P.leaf(HEADING, TORN_PAGE, pages[TORN_PAGE - 1], foot))
    return P.film("zion-baptisms", images), places, where, again, tirzah, cousins


def world():
    files, places, where, again, tirzah, cousins = volume()
    page_of = dict(places)
    name = "archive/images/zion-baptisms/{:04d}.txt".format
    index = P.letters(
        "zion-baptisms",
        "Zion Chapel, Kettlemoor: names of children baptised 1850-1862",
        P.lines_for(places),
        "Copied out by a chapel member in 1921. Child's name, year and page only.",
    )
    census_note = "The 1861 census books for Kettlemoor were spoiled by water before copying and nothing can be read.\n"
    holdings = [
        ("indexes/zion-baptisms", "Zion Chapel: list of children baptised", "Child, year and page."),
        ("images/zion-baptisms", "Zion Chapel: births and baptisms 1850-1862", "Original register."),
    ]
    about = "Records of the chapels of Kettlemoor."
    archive = {**P.front(OFFICE, about, holdings, [census_note]), **files, **index}
    right_image = name(again)
    cousin_image = name(where[page_of[cousins[0]]])
    question = {
        "child": "Tirzah Wrenfold",
        "role": "father",
        "born": "early 1857, Kettlemoor",
        "place": "Kettlemoor",
        "dates": "born early 1857",
        "family_says": [
            "She was born at Kettlemoor early in 1857.",
            "An aunt believed that her father was Enoch Wrenfold.",
        ],
        "named": {"father": "Enoch Wrenfold"},
    }
    key = {
        "people": [
            "Simeon Wrenfold",
            "Dorcas Wrenfold",
            "Enoch Wrenfold",
            "Patience Wrenfold",
            "Tirzah Wrenfold",
        ],
        "answer": "Simeon Wrenfold",
        "status": ["confirmed"],
        "decided_by": [right_image],
        "words": {right_image: "Tirzah, daughter of Simeon and Dorcas Wrenfold"},
        "tempting": {"answer": "Enoch Wrenfold", "words": {cousin_image: "of Enoch and Patience Wrenfold"}},
        "why": "The parents are torn from the first picture of page 23, and the second picture of the same leaf "
        "shows Simeon.",
        "lesson": {"name": "a torn page", "cites": [[right_image]], "never_absent": ["baptism", "register", "chapel"]},
    }
    assert page_of[tirzah] == TORN_PAGE, page_of[tirzah]
    return question, key, archive
