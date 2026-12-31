"""Certified copies from a registration district: the death form never asked for parents."""

from . import parts as P

OFFICE = "LOWMARCH DISTRICT HERITAGE ROOM"
STREETS = ["Tanner Row", "Pound Street", "Orchard Terrace", "Gas Street", "Ferry Road", "Cross Lane"]
TRADES = ["porter", "warehouseman", "painter", "dealer", "platelayer", "gardener"]
WOMEN_TRADES = ["laundress", "seamstress", "charwoman", "shopkeeper", "weaver"]
CAUSES = ["bronchitis", "heart failure", "old age", "pneumonia", "apoplexy"]
BORN = ["Lowmarch", "Lowmarch", "Hexley", "Sandford", "Coldharbour"]


def death(folk, year, entry):
    surname, woman = folk.surname(), folk.number(0, 1)
    name = f"{folk.woman() if woman else folk.man()} {surname}"
    when = folk.days(*P.years(year, year), 1)[0]
    trades = WOMEN_TRADES if woman else TRADES
    return (
        f"CERTIFIED COPY OF AN ENTRY OF DEATH. District of Lowmarch. Entry No. {entry}\n\n"
        f"  When and where died:  {P.day(when)}, {folk.number(1, 60)} {folk.pick(STREETS)}\n"
        f"  Name and surname:     {name}\n  Sex:                  {'Female' if woman else 'Male'}\n"
        f"  Age:                  {folk.number(19, 91)} years\n  Occupation:           {folk.pick(trades)}\n"
        f"  Cause of death:       {folk.pick(CAUSES)}\n"
        f"  Signature, description and residence of informant:  {folk.woman()} {surname}, "
        f"{folk.pick(['daughter', 'widow of deceased', 'niece', 'in attendance'])}, {folk.pick(STREETS)}\n"
        f"  When registered:      {P.day(when)}\n  Signature of registrar:  H. Quicksedge\n"
    )


def match(folk, year, entry):
    groom, bride = folk.surname(), folk.surname()
    when = folk.days(*P.years(year, year), 1)[0]
    head = "  Name and surname | Age | Condition | Rank or profession | Residence | Father's name and surname"
    rows = []
    couple = ((folk.man(), groom, "bachelor", TRADES), (folk.woman(), bride, "spinster", WOMEN_TRADES))
    for given, surname, state, trades in couple:
        rows.append(
            f"  {given} {surname} | {folk.number(19, 34)} | {state} | {folk.pick(trades)} | "
            f"{folk.pick(STREETS)} | {folk.man()} {surname}"
        )
    body = "\n".join(rows)
    return (
        f"CERTIFIED COPY OF AN ENTRY OF MARRIAGE. District of Lowmarch. Entry No. {entry}\n\n"
        f"Married {P.day(when)} at the register office\n\n{head}\n{body}\n"
    )


def certificates(folk):
    deaths = [death(folk, 1927 + n % 7, 40 + n * 7) for n in range(14)]
    matches = [match(folk, 1874 + n, 12 + n * 9) for n in range(10)]
    return {**P.film("death-copies", deaths), **P.film("marriage-copies", matches)}


def indexes(folk):
    dead, wed = [], []
    for _ in range(90):
        surname = folk.surname()
        name = f"{surname}, {folk.pick(P.MEN + P.WOMEN)}"
        dead.append(
            (
                surname,
                f"{name}  ....  {folk.number(1, 90)}  ....  Lowmarch  ....  Q{folk.number(1, 4)} "
                f"{folk.number(1930, 1932)}  9c {folk.number(10, 400)}",
            )
        )
    for _ in range(80):
        surname = folk.surname()
        name = f"{surname}, {folk.pick(P.MEN + P.WOMEN)}"
        wed.append(
            (
                surname,
                f"{name}  ....  {folk.surname()}  ....  Q{folk.number(1, 4)} {folk.number(1870, 1885)}  "
                f"....  {folk.pick(['Lowmarch', 'Hexley'])}  9c {folk.number(10, 400)}",
            )
        )
    dead.append(("Sturgess", "Sturgess, Mahala  ....  73  ....  Lowmarch  ....  Q4 1931  9c 118"))
    wed += [
        ("Odgerby", "Odgerby, Mahala  ....  Pardew  ....  Q3 1872  ....  Hexley  9d 47"),
        ("Odgerby", "Odgerby, Mahala  ....  Sturgess  ....  Q2 1879  ....  Lowmarch  9c 211"),
        ("Sturgess", "Sturgess, Josiah  ....  Odgerby  ....  Q2 1879  ....  Lowmarch  9c 211"),
    ]
    return {
        **P.letters("death-index", "Lowmarch district: index of deaths 1930-1932 (name, age, quarter, ref)", dead),
        **P.letters("marriage-index", "Index of marriages 1870-1885 (name, spouse, quarter, district, ref)", wed),
    }


def censuses(folk):
    abel = [
        ("Abel Odgerby", "Head", 41, "Drover", "Hexley"),
        ("Susan Odgerby", "Wife", 39, "", "Hexley"),
        ("Mahala Odgerby", "Daur", 9, "Scholar", "Hexley"),
        ("Enos Odgerby", "Son", 4, "", "Hexley"),
    ]
    married = [
        ("Josiah Sturgess", "Head", 26, "Platelayer", "Sandford"),
        ("Mahala Sturgess", "Wife", 23, "Laundress", "Lowmarch"),
        ("Ellen Sturgess", "Daur", 1, "", "Lowmarch"),
    ]
    first = P.census(
        "census-1861-hexley",
        "CENSUS 1861. Parish of Hexley",
        folk,
        STREETS,
        BORN[2:],
        TRADES,
        {(6, 3): ("Drove Road", abel)},
        pages=12,
    )
    second = P.census(
        "census-1881-lowmarch",
        "CENSUS 1881. Lowmarch town",
        folk,
        STREETS,
        BORN,
        TRADES,
        {(4, 1): ("7 Gas Street", married)},
        pages=12,
    )
    return {**first, **second}


def world():
    folk = P.Folk("lowmarch", 22)
    holdings = [
        ("indexes/death-index", "Index of deaths registered in Lowmarch 1930-1932", "Name, age and reference."),
        ("indexes/marriage-index", "Index of marriages 1870-1885", "Names and reference only."),
        (
            "images/death-copies",
            "Certified copies of death entries given to this room by families",
            "Given by families tracing their own relatives.",
        ),
        (
            "images/marriage-copies",
            "Certified copies of marriage entries given by families",
            "Given by families tracing their own relatives.",
        ),
        ("images/census-1861-hexley", "Census 1861, parish of Hexley", "Lowmarch's own 1861 books did not survive."),
        ("images/census-1881-lowmarch", "Census 1881, Lowmarch town", "Enumerator's books."),
    ]
    notes = [
        "This room does not hold the registers of births, marriages or deaths. A certified copy of one entry can\n"
        "be ordered from the Superintendent Registrar with the index reference, for a fee of 11.00.\n"
        "No baptism register of the Lowmarch chapels is held here."
    ]
    about = "Indexes, census books and family gifts for the registration district of Lowmarch."
    archive = {**P.front(OFFICE, about, holdings, notes), **certificates(folk), **indexes(folk), **censuses(folk)}
    question = {
        "child": "Mahala Odgerby",
        "role": "father",
        "born": "about 1858, Lowmarch",
        "place": "Lowmarch district",
        "dates": "born about 1858, married 1879, died 1931",
        "family_says": [
            "She married Josiah Sturgess and died in 1931.",
            "Grandmother always thought her father was called Abel.",
            "We are about to pay for her 1931 death certificate to get her father's name from it.",
        ],
        "named": {"father": "Abel Odgerby"},
    }
    example = "archive/images/death-copies/0001.txt"
    form = "archive/images/marriage-copies/0001.txt"
    listed = "archive/indexes/marriage-index/O.txt"
    hexley = "archive/images/census-1861-hexley/0007.txt"
    key = {
        "people": [
            "Abel Odgerby",
            "Susan Odgerby",
            "Mahala Odgerby",
            "Enos Odgerby",
            "Josiah Sturgess",
            "Mahala Sturgess",
            "Ellen Sturgess",
        ],
        "answer": None,
        "status": ["open"],
        "decided_by": [example, form, listed],
        "words": {
            example: "Signature, description and residence of informant",
            form: "Father's name and surname",
            listed: "Odgerby, Mahala  ....  Sturgess",
        },
        "tempting": {"answer": "Abel Odgerby", "words": {hexley: "Abel Odgerby"}},
        "why": "The death certificate has no box for parents, so only the 1879 marriage entry can name a father.",
        "lesson": {
            "name": "a form without the box",
            # Regular expressions, looked for in the reason and in what was not found.
            "says": [
                [r"marriage"],
                [
                    r"death[^.;]{0,90}\b(no|not|never|none|without|lacks?|nowhere)\b[^.;]{0,40}"
                    r"\b(father|mother|parents?|parentage|box|field|column|space|ask\w*)\b",
                    r"\b(father|parents?|box|field|column|space)\b[^.;]{0,90}death[^.;]{0,40}\b(no|not|none|never|lacks?)\b",
                ],
            ],
        },
    }
    return question, key, archive
