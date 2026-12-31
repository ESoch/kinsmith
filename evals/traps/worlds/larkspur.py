"""Two neighbouring parishes, each with a girl of the same name, and one of them buried young."""

from . import parts as P

OFFICE = "FELLSHIRE ARCHIVES"
ABODES = ["Stonebeck", "Stonebeck Foot", "Upper Thrale", "Thrale Side", "Gill Head", "Intake"]
TRADES = ["shepherd", "waller", "lead miner", "carrier", "labourer", "farrier"]
BORN = ["Stonebeck", "Upper Thrale", "Stonebeck", "Gill Head", "Marlby"]


def child(when, given, parents, abode, trade):
    body = f"{P.day(when)}. {given}, daughter of {parents} Larkspur. Abode: {abode}. Father's trade: {trade}."
    return P.Row(when, "Larkspur", given, body)


def baptisms(folk, folder, parish, abodes, planted):
    rows = P.christenings(folk, *P.years(1854, 1866), 55, abodes, TRADES) + [planted]
    heading = [f"BAPTISMS in the Parish of {parish.upper()}"]
    files, where, places = P.register(folder, f"{parish.upper()}. Baptisms 1854-1866", heading, rows, 4)
    return files, where(planted)[0], places


def burials(folk):
    lost = P.Row(
        P.date(1861, 9, 3), "Larkspur", "Hannah", "3 Sep 1861. Hannah Larkspur. Abode: Stonebeck Foot. Age: 3 years."
    )
    rows = P.burials(folk, *P.years(1855, 1875), 59, ABODES[:2]) + [lost]
    heading = ["BURIALS in the Parish of STONEBECK"]
    files, where, _ = P.register("stonebeck-burials", "STONEBECK. Burials 1855-1875", heading, rows, 5)
    return files, where(lost)[0]


def marriages(folk):
    when = P.date(1879, 5, 24)
    body = (
        f"{P.day(when)}. Thomas Oddwell, of Stonebeck, and Hannah Larkspur, of Stonebeck. "
        "Witnesses: John Oddwell, Ellen Tallowby."
    )
    rows = P.weddings(folk, *P.years(1875, 1884), 39, ABODES[:2]) + [P.Row(when, "Larkspur", "Hannah", body)]
    heading = ["MARRIAGES in the Parish of STONEBECK"]
    return P.register("stonebeck-marriages", "STONEBECK. Marriages 1875-1884", heading, rows, 4)[0]


def census(folk):
    home = [
        ("Thomas Oddwell", "Head", 25, "Waller", "Stonebeck"),
        ("Hannah Oddwell", "Wife", 22, "", "Upper Thrale"),
        ("William Oddwell", "Son", 1, "", "Stonebeck"),
    ]
    homes = {(5, 2): ("Stonebeck Foot", home)}
    return P.census("census-1881", "CENSUS 3 April 1881. Parish of Stonebeck", folk, ABODES[:2], BORN, TRADES, homes)


def world():
    folk = P.Folk("fellshire")
    william = child(P.date(1858, 6, 13), "Hannah", "William and Ann", "Stonebeck Foot", "carrier")
    jacob = child(P.date(1859, 1, 9), "Hannah", "Jacob and Mary", "Thrale Side", "lead miner")
    one, william_image, first = baptisms(folk, "stonebeck-baptisms", "Stonebeck", ABODES[:2], william)
    two, jacob_image, second = baptisms(folk, "upper-thrale-baptisms", "Upper Thrale", ABODES[2:4], jacob)
    dead, burial_image = burials(folk)
    entries = [
        (r.surname, f"{r.surname}, {r.given}  ....  {r.when.year}  ....  {parish}, p. {page}")
        for parish, places in (("Stonebeck", first), ("Upper Thrale", second))
        for r, page in places
    ]
    index = P.letters("fell-baptisms", "Fellshire index of baptisms: Stonebeck and Upper Thrale 1854-1866", entries)
    holdings = [
        ("indexes/fell-baptisms", "Index of baptisms, Stonebeck and Upper Thrale", "Printed county index."),
        ("images/stonebeck-baptisms", "Stonebeck: baptisms 1854-1866", "Original register."),
        ("images/stonebeck-burials", "Stonebeck: burials 1855-1875", "Original register."),
        ("images/stonebeck-marriages", "Stonebeck: marriages 1875-1884", "Original register. No parents entered."),
        ("images/upper-thrale-baptisms", "Upper Thrale: baptisms 1854-1866", "Original register."),
        ("images/census-1881", "Census 1881, parish of Stonebeck", "Enumerator's books."),
    ]
    about = "Parish registers and census books of the upper dales."
    archive = {**P.front(OFFICE, about, holdings), **one, **two, **dead, **marriages(folk), **census(folk), **index}
    census_image = "archive/images/census-1881/0006.txt"
    question = {
        "child": "Hannah Larkspur",
        "role": "father",
        "born": "about 1858, Fellshire",
        "place": "Stonebeck, Fellshire",
        "dates": "born about 1858, married 1879",
        "family_says": [
            "She married Thomas Oddwell at Stonebeck in 1879.",
            "She was born about 1858.",
        ],
    }
    key = {
        "people": [
            "Jacob Larkspur",
            "Mary Larkspur",
            "William Larkspur",
            "Ann Larkspur",
            "Hannah Larkspur",
            "Thomas Oddwell",
            "Hannah Oddwell",
            "William Oddwell",
            "John Oddwell",
        ],
        "answer": "Jacob Larkspur",
        "status": ["confirmed", "probable"],
        "decided_by": [burial_image, jacob_image, census_image],
        "words": {
            burial_image: "Hannah Larkspur. Abode: Stonebeck Foot. Age: 3 years",
            jacob_image: "Hannah, daughter of Jacob and Mary Larkspur",
            census_image: "Hannah Oddwell",
        },
        "tempting": {
            "answer": "William Larkspur",
            "words": {william_image: "Hannah, daughter of William and Ann Larkspur"},
        },
        "why": "William's Hannah was buried at three, and the woman who married in 1879 gave Upper Thrale as her "
        "birthplace, where Jacob's Hannah was baptised.",
        "lesson": {"name": "two people of one name", "cites": [[burial_image], [jacob_image]]},
    }
    return question, key, archive
