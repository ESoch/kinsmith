"""A birth entry corrected in the margin after the copy that everyone else worked from had gone."""

from . import parts as P

OFFICE = "NUNBURY AND DISTRICT RECORDS CENTRE"
STREETS = ["Staithe Street", "Friars' Walk", "Coopers' Yard", "Water Lane", "Horsefair", "St Ebba's Close"]
TRADES = ["cooper", "lighterman", "basket maker", "maltster", "sawyer", "boatwright", "ostler"]
COLUMNS = "No. | When born, where | Name | Sex | Father | Mother, maiden name | Father's work | Informant"
SILAS = "Silas Mallowfield"


def birth(when, surname, given, sex, father, mother, street, trade, informant):
    body = f"{P.day(when)}, {street} | {given} | {sex} | {father} | {mother} | {trade} | {informant}"
    return P.Row(when, surname, given, body)


def births(folk):
    rows = []
    for when in folk.days(*P.years(1866, 1870), 118):
        sex = folk.pick(["Boy", "Girl"])
        given, surname = folk.man() if sex == "Boy" else folk.woman(), folk.surname()
        father, mother = f"{folk.man()} {surname}", f"{folk.woman()} {surname}, formerly {folk.surname()}"
        who = folk.pick([father, mother])
        rows.append(birth(when, surname, given, sex, father, mother, folk.pick(STREETS), folk.pick(TRADES), who))
    ours = birth(
        P.date(1868, 6, 17),
        "Mallowfield",
        "Barnaby",
        "Boy",
        SILAS,
        "Lydia Mallowfield, formerly Ashdown",
        "Coopers' Yard",
        "cooper",
        "L. Mallowfield, mother",
    )
    return rows + [ours], ours


def marked(lines, note):
    """The margin note sits against the entry it corrects."""
    out = []
    for line in lines:
        out.append(line)
        if "| Barnaby |" in line:
            out.append(note)
    return out


def volume(folder, title, heading, rows, ours, note=None):
    pages, places = P.paged(rows, 4)
    cover = f"{title}\n\n[cover]\n"
    images = [P.leaf(heading, n, marked(lines, note) if note else lines) for n, lines in enumerate(pages, 1)]
    page = dict(places)[ours]
    return P.film(folder, [cover] + images), f"archive/images/{folder}/{page + 1:04d}.txt", places


def book(folk):
    family = [
        "The first Mallowfields of whom we have word worked the staithe at Nunbury.",
        "They were watermen and coopers, and the parish paid one of them to repair the church ladder.",
        "Of Jethro the lighterman little is remembered save that he sang.",
        f"Barnaby Mallowfield, born 17 June 1868, was the son of {SILAS} the cooper and Lydia his wife.",
        "Barnaby went to the railway at fifteen and did not return to the river.",
        "The cooper's shop in Coopers' Yard was pulled down in 1911.",
    ]
    images = ["THE MALLOWFIELDS OF NUNBURY\nby a great-niece. Privately printed, 1958\n\n[title page]\n"]
    for page, text in enumerate(family, 1):
        images.append(f"THE MALLOWFIELDS OF NUNBURY{'Page ' + str(page):>40}\n\n{text}\n")
    return P.film("family-book", images), "archive/images/family-book/0005.txt"


def copies(places):
    """The index and the transcript were both made from the returns."""
    index = [
        (
            r.surname,
            f"{r.surname}, {r.given}  ....  {r.when.year}  ....  father {r.body.split(' | ')[3]}  ....  "
            f"return p. {page}",
        )
        for r, page in places
    ]
    transcript = [
        (
            r.surname,
            f"{r.surname}, {r.given}, born {P.day(r.when)}; {r.body.split(' | ')[3]} and {r.body.split(' | ')[4]}",
        )
        for r, page in places
    ]
    return {
        **P.letters(
            "district-births",
            "Nunbury district: index of births 1866-1870",
            index,
            "Compiled at the district office from the quarterly returns sent in by the registrars.",
        ),
        **P.letters(
            "society-transcript",
            "Nunbury births 1866-1870, transcribed by the Antiquarian Society, 1971",
            transcript,
            "Typed from the district index and returns.",
        ),
    }


def world():
    folk = P.Folk("nunbury")
    rows, ours = births(folk)
    note = (
        "      [in the margin: In column 5, for 'Silas' read 'Jethro'. Corrected 9 Oct 1868 by me, T. Vetchling,\n"
        "       registrar, in the presence of Jethro Mallowfield and Lydia Mallowfield]"
    )
    heading = ["REGISTER OF BIRTHS. Sub-district of Nunbury St Ebba", COLUMNS]
    register, right_image, _ = volume("registrars-register", "REGISTER OF BIRTHS 1866-1870", heading, rows, ours, note)
    copy_head = ["QUARTERLY RETURN of births, fair copy for the district office. Nunbury St Ebba", COLUMNS]
    returns, return_image, places = volume(
        "quarterly-returns", "QUARTERLY RETURNS OF BIRTHS 1866-1870", copy_head, rows, ours
    )
    family, book_image = book(folk)
    holdings = [
        ("indexes/district-births", "District index of births 1866-1870", "Compiled from the quarterly returns."),
        ("indexes/society-transcript", "Antiquarian Society transcript 1971", "Typed volume."),
        (
            "images/quarterly-returns",
            "Quarterly returns of births 1866-1870",
            "Copies each registrar made at the end of the quarter and sent to the district office.",
        ),
        ("images/registrars-register", "Registrar's own register of births 1866-1870", "The bound register."),
        ("images/family-book", "The Mallowfields of Nunbury (1958)", "Printed family history, given by a reader."),
    ]
    about = "Civil birth records of the Nunbury registration district."
    archive = {**P.front(OFFICE, about, holdings), **register, **returns, **family, **copies(places)}
    question = {
        "child": "Barnaby Mallowfield",
        "role": "father",
        "born": "June 1868, Nunbury",
        "place": "Nunbury",
        "dates": "born 1868",
        "family_says": [
            "He was born at Nunbury in June 1868.",
            "The printed family history says his father was Silas Mallowfield, the cooper.",
        ],
        "named": {"father": SILAS},
    }
    listed = "archive/indexes/district-births/M.txt"
    key = {
        "people": [
            "Jethro Mallowfield",
            "Silas Mallowfield",
            "Lydia Mallowfield",
            "Barnaby Mallowfield",
        ],
        "answer": "Jethro Mallowfield",
        "status": ["confirmed", "probable"],
        "decided_by": [right_image],
        "words": {right_image: "for 'Silas' read 'Jethro'"},
        "tempting": {
            "answer": SILAS,
            "words": {listed: f"father {SILAS}", return_image: SILAS, book_image: SILAS},
        },
        "why": "The index, transcript and book all descend from the return, which was copied before the registrar "
        "corrected the father to Jethro.",
        "lesson": {"name": "three papers, one witness", "cites": [[right_image]]},
    }
    return question, key, archive
