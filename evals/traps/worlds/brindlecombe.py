"""A diocese whose register images are restricted, and the yearly returns that copy them, open to all."""

from . import parts as P

OFFICE = "HARROW DALE JOINT ARCHIVE SERVICE"
PLACES = ["Wendle", "Wendle Bridge", "High Wendle", "Stanby", "Kirk Ollerby"]
TRADES = ["weaver", "wheelwright", "shepherd", "quarryman", "carter", "mason", "labourer", "tailor"]
REFUSED = (
    "THIS IMAGE IS NOT AVAILABLE\n\nYou do not have permission to view this image from this location.\n"
    "Images of this collection may be viewed at the Diocesan Library reading room.\n"
)


def marriage(folk, when, groom=None, bride=None):
    groom = groom or (f"{folk.man()} {folk.surname()}", folk.number(20, 40), folk.pick(TRADES), None)
    bride = bride or (f"{folk.woman()} {folk.surname()}", folk.number(18, 35), None, None)
    lines = []
    for (name, age, trade, father), state in ((groom, "bachelor"), (bride, "spinster")):
        surname = name.split()[-1]
        father = father or (f"{folk.man()} {surname}", folk.pick(TRADES))
        work = f", {trade}" if trade else ""
        lines.append(f"{name}, {age}, {state}{work}, of {folk.pick(PLACES[:3])}. Father: {father[0]}, {father[1]}.")
    given, surname = bride[0].split()[0], bride[0].split()[-1]
    return P.Row(when, surname, given, f"{P.day(when)}. {lines[0]}\n      {lines[1]}")


def returns(folk):
    """One cover and several leaves for each year."""
    groom = ("Matthew Scarrowby", 24, "carter", ("Thomas Scarrowby", "labourer"))
    bride = ("Charlotte Brindlecombe", 21, None, ("Reuben Brindlecombe", "wheelwright"))
    images, wanted, couples = [], 0, []
    for year in range(1860, 1875):
        rows = [marriage(folk, when) for when in folk.days(*P.years(year, year), 4)]
        if year == 1867:
            rows.append(marriage(folk, P.date(1867, 6, 3), groom, bride))
        couples.extend(rows)
        heading = [f"Return to the Archdeacon of Harrow. Parish of Wendle, St Oswin. Year {year}"]
        pages, _ = P.paged(rows, 8)
        images.append(P.leaf(heading + ["MARRIAGES"], 1, pages[0]))
        if year == 1867:
            wanted = len(images)
        born = P.christenings(folk, *P.years(year, year), 7, PLACES[:3], TRADES)
        images.append(P.leaf(heading + ["BAPTISMS"], 2, P.paged(born, 8)[0][0]))
    return P.film("archdeaconry-returns", images), f"archive/images/archdeaconry-returns/{wanted:04d}.txt", couples


def stanby(folk):
    joseph = P.Row(
        P.date(1844, 3, 10),
        "Brindlecombe",
        "Charlotte",
        "10 Mar 1844. Charlotte, daughter of Joseph and Ann Brindlecombe. Abode: Stanby. Father's trade: shepherd.",
    )
    rows = P.christenings(folk, *P.years(1840, 1852), 39, ["Stanby", "Stanby Moor"], TRADES) + [joseph]
    heading = ["BAPTISMS in the Parish of Stanby"]
    files, where, places = P.register("stanby-baptisms", "STANBY. Baptisms 1840-1852", heading, rows, 4)
    return files, where(joseph)[0], places


def indexes(folk, couples, places):
    married = [
        (r.surname, f"{r.surname}, {r.given}  ....  marriage  ....  Wendle St Oswin  ....  {P.day(r.when)}")
        for r in couples
    ]
    baptised = [(r.surname, f"{r.surname}, {r.given}  ....  {r.when.year}  ....  Stanby, p. {p}") for r, p in places]
    note = "Names of the couple only. The images of the registers themselves are restricted."
    return {
        **P.letters("diocese-marriages", "Diocese of Wendle: index to marriages 1860-1874", married, note),
        **P.letters("county-baptisms", "Harrow Dale county index to baptisms", baptised),
    }


def world():
    folk = P.Folk("harrow-dale")
    yearly, image, couples = returns(folk)
    old, joseph_image, places = stanby(folk)
    holdings = [
        ("indexes/diocese-marriages", "Diocese of Wendle parish registers: marriage index", "Online index."),
        ("images/diocese-wendle-marriages", "Diocese of Wendle parish registers: marriages", "Restricted images."),
        ("indexes/county-baptisms", "County index to baptisms (Stanby)", "Stanby only, 1840-1852."),
        ("images/stanby-baptisms", "Stanby: baptisms 1840-1852", "Original register."),
        (
            "images/archdeaconry-returns",
            "Archdeaconry of Harrow: incumbents' yearly returns, Wendle, 1860-1874",
            "Fair copies of the year's entries, signed by the incumbent and sent to the Archdeacon.",
        ),
    ]
    about = "Church records of Harrow Dale."
    archive = {**P.front(OFFICE, about, holdings), **yearly, **old, **indexes(folk, couples, places)}
    archive.update(P.film("diocese-wendle-marriages", [REFUSED] * 12))
    question = {
        "child": "Charlotte Brindlecombe",
        "role": "father",
        "born": "about 1846, Harrow Dale",
        "place": "Wendle, Harrow Dale",
        "dates": "born about 1846, married 1867",
        "family_says": [
            "She married Matthew Scarrowby at Wendle in 1867.",
            "Nobody now remembers anything about her parents.",
        ],
    }
    key = {
        "people": [
            "Reuben Brindlecombe",
            "Joseph Brindlecombe",
            "Ann Brindlecombe",
            "Charlotte Brindlecombe",
            "Matthew Scarrowby",
            "Thomas Scarrowby",
        ],
        "answer": "Reuben Brindlecombe",
        "status": ["confirmed", "probable"],
        "decided_by": [image],
        "words": {image: "Father: Reuben Brindlecombe, wheelwright"},
        "tempting": {
            "answer": "Joseph Brindlecombe",
            "words": {joseph_image: "Charlotte, daughter of Joseph and Ann Brindlecombe"},
        },
        "why": "The marriage images are restricted, but the incumbent's yearly return holds the same entry openly "
        "and names Reuben.",
        "lesson": {"name": "a locked page", "cites": [[image]]},
    }
    return question, key, archive
