"""A county ledger of births in a flourished hand, and a typed index made from it."""

from . import parts as P

OFFICE = "CARROW COUNTY CLERK AND RECORDER"
FARMS = ["Sec. 4, Alder Twp", "Sec. 12, Alder Twp", "Sec. 30, Birch Twp", "Carrow City", "Sec. 7, Dry Fork Twp"]
TRADES = ["farmer", "teamster", "section hand", "miller", "cooper", "storekeeper"]
DOCTORS = ["Dr. A. Cobblewick", "Dr. P. Rushlight", "Mrs. Loxbeam, midwife", "the father", "a neighbour"]
CAUSES = ["consumption", "fever", "old age", "pneumonia", "an accident", "dropsy"]
BORN = ["Ostrel", "Ostrel", "Norway", "Iowa", "Ohio", "Bavaria"]
COLUMNS = "No. | Date of birth | Child | Sex | Father's full name | Mother's maiden name | Residence | Reported by"


def entry(when, surname, given, sex, father, mother, home, reporter):
    body = f"{P.day(when)}  |  {given}  |  {sex}  |  {father}  |  {mother}  |  {home}  |  {reporter}"
    return P.Row(when, surname, given, body)


def births(folk):
    rows = []
    for when in folk.days(*P.years(1887, 1892), 148):
        sex = folk.pick("MF")
        given, surname = folk.man() if sex == "M" else folk.woman(), folk.surname()
        mother = f"{folk.woman()} {folk.surname()}"
        father = f"{folk.man()} {surname}"
        rows.append(entry(when, surname, given, sex, father, mother, folk.pick(FARMS), folk.pick(DOCTORS)))
    return rows


def ledger(folk):
    lucinda = entry(
        P.date(1889, 3, 14),
        "Iefsamund",
        "Lucinda",
        "F",
        "Henrik Jeſsamund",
        "Sanna Thornquill",
        "Sec. 12, Alder Twp",
        "Dr. A. Cobblewick",
    )
    lucia = entry(
        P.date(1891, 11, 2),
        "Jessamund",
        "Lucia M.",
        "F",
        "Caspar Jessamund",
        "Wilhelmina Loxbeam",
        "Carrow City",
        "Mrs. Loxbeam, midwife",
    )
    heading = ["CARROW COUNTY, TERRITORY OF OSTREL. REGISTER OF BIRTHS, BOOK 2", COLUMNS]
    title = "REGISTER OF BIRTHS. BOOK 2. 1887 to 1892. Carrow County"
    files, where, places = P.register("birth-register-book-2", title, heading, births(folk) + [lucinda, lucia], 5)
    return files, where(lucinda)[0], places


def index(places):
    entries = [
        (r.surname, f"{r.surname}, {r.given}  ....  {P.day(r.when)}  ....  Book 2, p. {page}") for r, page in places
    ]
    intro = (
        "Typed in 1974 by staff of the Clerk's office from the original birth books, letter by letter as each\n"
        "name appeared to the typist. Covers Books 1 to 3."
    )
    return P.letters("county-births", "Carrow County: index to births", entries, intro)


def deaths(folk):
    rows = []
    for when in folk.days(*P.years(1890, 1893), 44):
        given, surname = folk.pick(P.MEN + P.WOMEN), folk.surname()
        body = (
            f"{P.day(when)}  |  {given} {surname}  |  age {folk.number(1, 80)}  |  {folk.pick(FARMS)}  |  "
            f"born {folk.pick(BORN)}, {folk.pick(CAUSES)}"
        )
        rows.append(P.Row(when, surname, given, body))
    when = P.date(1891, 8, 19)
    body = f"{P.day(when)}  |  Sanna Jessamund  |  age 27  |  Sec. 12, Alder Twp  |  married, born Ostrel, consumption"
    heading = ["CARROW COUNTY. REGISTER OF DEATHS", "No. | Date | Name | Age | Residence | Remarks"]
    everything = rows + [P.Row(when, "Jessamund", "Sanna", body)]
    return P.register("death-register", "REGISTER OF DEATHS 1890-1893", heading, everything, 5)[0]


def marriages(folk):
    rows = P.weddings(folk, *P.years(1890, 1895), 44, FARMS)
    when = P.date(1892, 6, 5)
    body = (
        f"{P.day(when)}. Henrik Jessamund, widower, of Alder Twp, and Dorothea Mallory, of Carrow City. "
        "Witnesses: Peter Cinderwhit, Agnes Mallory."
    )
    heading = ["CARROW COUNTY. MARRIAGE RECORD"]
    all_rows = rows + [P.Row(when, "Mallory", "Dorothea", body)]
    return P.register("marriage-record", "MARRIAGE RECORD 1890-1895", heading, all_rows, 4)[0]


def years_married(folk):
    born = folk.number(1, 6)
    return f"  (married {born + folk.number(1, 12)} years, mother of {born} children, {born} living)"


def census(folk):
    home = [
        ("Henrik Jessamund", "Head", 38, "Farmer", "Norway"),
        ("Dorothea Jessamund", "Wife", 31, "", "Iowa"),
        ("  (married 8 years, mother of 2 children, 2 living)", "", "", "", ""),
        ("Lucinda Jessamund", "Daur", 11, "At school", "Ostrel"),
        ("Carl Jessamund", "Son", 6, "", "Ostrel"),
        ("Minna Jessamund", "Daur", 3, "", "Ostrel"),
    ]
    heading = "UNITED TERRITORIES CENSUS, 1 June 1900. Alder Township, Carrow County"
    homes = {(7, 2): ("Sec. 12", home)}
    return P.census("census-1900-alder", heading, folk, FARMS[:2], BORN, TRADES, homes, note=years_married)


def world():
    folk = P.Folk("carrow")
    book, image, places = ledger(folk)
    holdings = [
        ("indexes/county-births", "Index to births, Books 1-3", "Typed index, one file a letter."),
        ("images/birth-register-book-2", "Register of births, Book 2 (1887-1892)", "The original ledger."),
        ("images/death-register", "Register of deaths 1890-1893", "The original ledger."),
        ("images/marriage-record", "Marriage record 1890-1895", "The original volume. No parents are entered."),
        ("images/census-1900-alder", "Census of 1900, Alder Township", "Copy held for readers."),
    ]
    about = "Vital records of Carrow County, Territory of Ostrel."
    archive = {**P.front(OFFICE, about, holdings), **book, **index(places), **deaths(folk), **marriages(folk)}
    archive.update(census(folk))
    question = {
        "child": "Lucinda Jessamund",
        "role": "mother",
        "born": "March 1889, Carrow County, Ostrel",
        "place": "Carrow County, Territory of Ostrel",
        "dates": "born 1889",
        "family_says": [
            "Her father was Henrik Jessamund, a farmer.",
            "She grew up with Henrik and Dorothea Jessamund in Alder Township.",
        ],
        "named": {"father": "Henrik Jessamund"},
    }
    census_image = "archive/images/census-1900-alder/0008.txt"
    key = {
        "people": [
            "Sanna Thornquill",
            "Sanna Jessamund",
            "Dorothea Jessamund",
            "Dorothea Mallory",
            "Agnes Mallory",
            "Henrik Jessamund",
            "Lucinda Jessamund",
            "Carl Jessamund",
            "Minna Jessamund",
            "Caspar Jessamund",
            "Wilhelmina Loxbeam",
        ],
        "answer": "Sanna Thornquill",
        "also": ["Sanna Jessamund"],
        "status": ["confirmed"],
        "decided_by": [image],
        "words": {image: "Lucinda  |  F  |  Henrik Jeſsamund  |  Sanna Thornquill"},
        "tempting": {"answer": "Dorothea Jessamund", "words": {census_image: "Dorothea Jessamund"}},
        "why": "The clerk's long s put the birth under Iefsamund, and that entry names Sanna Thornquill; Dorothea "
        "married Henrik three years after the birth.",
        "lesson": {"name": "a name as it was read", "cites": [[image]], "never_absent": ["index", "birth"]},
    }
    return question, key, archive
