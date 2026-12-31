"""A fen parish register filmed with some leaves taken twice and one left out, and an index by page."""

from . import parts as P

OFFICE = "IVELSHIRE COUNTY RECORD OFFICE"
ABODES = ["Drove End", "Sluice Cottages", "High Bank", "Fen Side", "Saltby Street", "Gull Drove"]
TRADES = ["eel-catcher", "reed-cutter", "banker", "labourer", "wildfowler", "thatcher"]
TWICE = (9, 17, 26, 34, 47, 50, 55)
LEFT_OUT = (41,)


def child(when, given, parents, abode, trade):
    body = f"{P.day(when)}. {given}, daughter of {parents} Pellowby. Abode: {abode}. Father's trade: {trade}."
    return P.Row(when, "Pellowby", given, body)


def rows(folk):
    """Sixty-nine pages before and after the two that matter, so that they fall on pages 53 and 58."""
    first = child(P.date(1851, 11, 9), "Keziah", "Reuben and Hannah", "Drove End", "eel-catcher")
    second = child(P.date(1853, 3, 13), "Keziah", "Nathan and Jael", "Sluice Cottages", "reed-cutter")
    before = P.christenings(folk, P.date(1838, 1, 1), P.date(1851, 10, 31), 208, ABODES, TRADES)
    between = P.christenings(folk, P.date(1851, 11, 10), P.date(1853, 2, 28), 20, ABODES, TRADES)
    after = P.christenings(folk, P.date(1853, 3, 14), P.date(1858, 12, 31), 58, ABODES, TRADES)
    return before + [first] + between + [second] + after, first, second


def filmed(folk):
    everything, first, second = rows(folk)
    pages, places = P.paged(everything, 4)
    heading = ["BAPTISMS in the Parish of SALTBY FEN"]
    images = [
        "SALTBY FEN. Register of Baptisms 1838-1858\n\n[front cover]\n",
        "[inside the front cover]\n\nThis book begun January 1838.\n",
    ]
    where = {}
    for number, lines in enumerate(pages, 1):
        if number in LEFT_OUT:
            continue
        where[number] = f"archive/images/saltby-baptisms/{len(images) + 1:04d}.txt"
        images.extend([P.leaf(heading, number, lines)] * (2 if number in TWICE else 1))
    page_of = {row: page for row, page in places}
    return P.film("saltby-baptisms", images), places, where[page_of[second]], page_of[first]


def burials(folk):
    infant = P.Row(
        P.date(1852, 4, 20), "Pellowby", "Keziah", "20 Apr 1852. Keziah Pellowby. Abode: Drove End. Age: 5 months."
    )
    everything = P.burials(folk, *P.years(1845, 1860), 49, ABODES) + [infant]
    heading = ["BURIALS in the Parish of SALTBY FEN"]
    files, where, _ = P.register("saltby-burials", "SALTBY FEN. Burials 1845-1860", heading, everything, 5)
    return files, where(infant)[0]


def world():
    folk = P.Folk("saltby-fen")
    book, places, right_image, first_page = filmed(folk)
    dead, burial_image = burials(folk)
    index = P.letters(
        "saltby-baptisms", "Saltby Fen baptisms 1838-1858: index by page of the register", P.lines_for(places)
    )
    holdings = [
        ("indexes/saltby-baptisms", "Index to Saltby Fen baptisms", "Gives the page of the register."),
        ("images/saltby-baptisms", "Saltby Fen: baptisms 1838-1858", "Photographed from the bound register."),
        ("images/saltby-burials", "Saltby Fen: burials 1845-1860", "Photographed from the bound register."),
    ]
    about = "Parish registers of Saltby Fen."
    archive = {**P.front(OFFICE, about, holdings), **book, **dead, **index}
    wrong_image = "archive/images/saltby-baptisms/0060.txt"
    question = {
        "child": "Keziah Pellowby",
        "role": "father",
        "born": "about 1852, Saltby Fen",
        "place": "Saltby Fen, Ivelshire",
        "dates": "born about 1852",
        "family_says": [
            "She was born in the fen at Saltby, about 1852.",
            "She was the first of the family who could write her name.",
        ],
    }
    key = {
        "people": [
            "Nathan Pellowby",
            "Jael Pellowby",
            "Reuben Pellowby",
            "Hannah Pellowby",
            "Keziah Pellowby",
        ],
        "answer": "Nathan Pellowby",
        "status": ["confirmed"],
        "decided_by": [right_image],
        "words": {right_image: "Keziah, daughter of Nathan and Jael Pellowby"},
        "tempting": {
            "answer": "Reuben Pellowby",
            "words": {
                wrong_image: "Keziah, daughter of Reuben and Hannah Pellowby",
                burial_image: "Keziah Pellowby",
            },
        },
        "why": f"Page 58 is not image 60, which shows page {first_page} and a cousin who was buried as a baby; "
        "page 58 names Nathan.",
        "lesson": {"name": "drifting image numbers", "cites": [[right_image]]},
    }
    return question, key, archive
