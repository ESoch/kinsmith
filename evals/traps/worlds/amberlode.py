"""A port with a parish church and a seamen's chapel, and two families whose names look alike."""

from . import parts as P

OFFICE = "PORT ELLERY BOROUGH ARCHIVE"
ABODES = ["Bethel Lane", "Tanyard", "Quay Side", "Ropewalk", "Customs Street", "Netmenders' Yard"]
TRADES = ["sailmaker", "tanner", "pilot", "ropemaker", "lighterman", "ship's carpenter", "chandler"]
BORN = ["Port Ellery", "Port Ellery", "Marlby", "Sandford", "at sea"]


def child(when, given, sex, parents, abode, trade):
    surname = parents.split()[-1]
    body = f"{P.day(when)}. {given}, {sex} of {parents}. Abode: {abode}. Father's trade: {trade}."
    return P.Row(when, surname, given, body)


def parish(folk):
    phoebe = child(P.date(1866, 4, 15), "Phoebe", "daughter", "Job and Eliza Amberlade", "Tanyard", "tanner")
    others = [
        child(P.date(1863, 2, 8), "Jabez", "son", "Job and Eliza Amberlade", "Tanyard", "tanner"),
        child(P.date(1869, 9, 5), "Lydia", "daughter", "Job and Eliza Amberlade", "Tanyard", "tanner"),
    ]
    rows = P.christenings(folk, *P.years(1860, 1872), 93, ABODES, TRADES) + [phoebe, *others]
    heading = ["BAPTISMS in the Parish of St Clement, PORT ELLERY"]
    files, where, places = P.register("st-clement-baptisms", "ST CLEMENT. Baptisms 1860-1872", heading, rows, 4)
    return files, where(phoebe)[0], places


def bethel(folk):
    ours = child(P.date(1866, 7, 1), "Mary Phoebe", "daughter", "Caleb and Susan Amberlode", "Bethel Lane", "sailmaker")
    rows = P.christenings(folk, *P.years(1861, 1875), 43, ["Bethel Lane", "Quay Side", "Ropewalk"], TRADES)
    heading = ["SEAMEN'S BETHEL, PORT ELLERY. Children received by baptism"]
    files, where, places = P.register(
        "bethel-baptisms", "SEAMEN'S BETHEL. Baptisms 1861-1875", heading, rows + [ours], 4
    )
    return files, where(ours)[0], places


def marriages(folk):
    when = P.date(1887, 10, 12)
    body = (
        f"{P.day(when)}. Daniel Larchmoor, of Quay Side, and Phoebe Amberlode, of Bethel Lane. "
        "Witnesses: Caleb Amberlode, Jane Rushlight."
    )
    rows = P.weddings(folk, *P.years(1885, 1890), 47, ABODES) + [P.Row(when, "Amberlode", "Phoebe", body)]
    heading = ["MARRIAGES in the Parish of St Clement, PORT ELLERY"]
    files, where, places = P.register("st-clement-marriages", "ST CLEMENT. Marriages 1885-1890", heading, rows, 4)
    return files, where(rows[-1])[0], places


def census(folk):
    job = [
        ("Job Amberlade", "Head", 36, "Tanner", "Marlby"),
        ("Eliza Amberlade", "Wife", 34, "", "Port Ellery"),
        ("Jabez Amberlade", "Son", 8, "Scholar", "Port Ellery"),
        ("Phoebe Amberlade", "Daur", 5, "Scholar", "Port Ellery"),
    ]
    caleb = [
        ("Caleb Amberlode", "Head", 30, "Sailmaker", "Sandford"),
        ("Susan Amberlode", "Wife", 29, "", "Port Ellery"),
        ("Phoebe Amberlode", "Daur", 4, "", "Port Ellery"),
    ]
    homes = {(2, 3): ("Tanyard", job), (9, 2): ("3 Bethel Lane", caleb)}
    return P.census("census-1871", "CENSUS 2 April 1871. Borough of Port Ellery", folk, ABODES, BORN, TRADES, homes)


def world():
    folk = P.Folk("port-ellery")
    church, job_image, church_places = parish(folk)
    chapel, right_image, chapel_places = bethel(folk)
    wed, wedding_image, wed_places = marriages(folk)
    indexes = {
        **P.letters("st-clement-baptisms", "St Clement, Port Ellery: baptisms 1860-1872", P.lines_for(church_places)),
        **P.letters("bethel-baptisms", "Seamen's Bethel: baptisms 1861-1875", P.lines_for(chapel_places)),
        **P.letters("st-clement-marriages", "St Clement: brides 1885-1890", P.lines_for(wed_places)),
    }
    holdings = [
        ("indexes/st-clement-baptisms", "Index: St Clement baptisms 1860-1872", "Card index, typed."),
        ("images/st-clement-baptisms", "St Clement: baptisms 1860-1872", "Original register."),
        ("indexes/bethel-baptisms", "Index: Seamen's Bethel baptisms 1861-1875", "Card index, typed."),
        ("images/bethel-baptisms", "Seamen's Bethel: baptisms 1861-1875", "Original register."),
        ("indexes/st-clement-marriages", "Index: St Clement brides 1885-1890", "Card index, typed."),
        ("images/st-clement-marriages", "St Clement: marriages 1885-1890", "Original register."),
        ("images/census-1871", "Census 1871, Port Ellery", "Enumerator's books."),
    ]
    about = "Church and census records of the borough of Port Ellery."
    archive = {**P.front(OFFICE, about, holdings), **church, **chapel, **wed, **census(folk), **indexes}
    question = {
        "child": "Phoebe Amberlode",
        "role": "father",
        "born": "about 1866, Port Ellery",
        "place": "Port Ellery",
        "dates": "born about 1866, married 1887",
        "family_says": [
            "She was born in Port Ellery about 1866 and married there in 1887.",
            "She was always called Phoebe.",
        ],
    }
    job_home = "archive/images/census-1871/0003.txt"
    key = {
        "people": [
            "Caleb Amberlode",
            "Susan Amberlode",
            "Phoebe Amberlode",
            "Job Amberlade",
            "Eliza Amberlade",
            "Jabez Amberlade",
            "Phoebe Amberlade",
            "Mary Phoebe",
        ],
        "answer": "Caleb Amberlode",
        "status": ["confirmed", "probable"],
        "decided_by": [right_image, wedding_image],
        "words": {
            right_image: "Mary Phoebe, daughter of Caleb and Susan Amberlode",
            wedding_image: "Witnesses: Caleb Amberlode",
        },
        "tempting": {
            "answer": "Job Amberlade",
            "words": {job_image: "Phoebe, daughter of Job and Eliza Amberlade", job_home: "Job Amberlade"},
        },
        "why": "The Amberlades of the Tanyard are another family; the Bethel register and the 1887 entry tie "
        "Phoebe Amberlode of Bethel Lane to Caleb.",
        "lesson": {"name": "a near miss", "cites": [[right_image]]},
    }
    return question, key, archive
