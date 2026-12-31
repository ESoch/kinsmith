"""An English parish with a church and a chapel of ease, indexed for the church only."""

from . import parts as P

OFFICE = "MARLSHIRE RECORD OFFICE"
ABODES = ["Church End", "Sheep Street", "The Green", "Mill Lane", "Ambry Heath", "Chapel Green", "Back Lane"]
TRADES = ["labourer", "nailmaker", "maltster", "carter", "sawyer", "shoemaker", "hurdle maker", "blacksmith"]
BORN = ["Little Ambry", "Little Ambry", "Great Ambry", "Coldharbour", "Marlby"]


def planted(when, given, surname, parents, rest):
    body = f"{P.day(when)}. {given}, {parents[0]} of {parents[1]} {surname}. {rest}"
    return P.Row(when, surname, given, body)


def church(folk):
    eliza = planted(
        P.date(1846, 1, 11),
        "Eliza",
        "Gorsewillow",
        ("daughter", "Aaron and Mary"),
        "Abode: Church End. Father's trade: maltster.",
    )
    brother = planted(
        P.date(1843, 6, 4),
        "Reuben",
        "Gorsewillow",
        ("son", "Aaron and Mary"),
        "Abode: Church End. Father's trade: maltster.",
    )
    rows = P.christenings(folk, *P.years(1838, 1856), 118, ABODES, TRADES) + [eliza, brother]
    heading = ["BAPTISMS solemnized in the Parish of LITTLE AMBRY, at the church of St Audra"]
    files, where, places = P.register(
        "st-audra-baptisms", "ST AUDRA, LITTLE AMBRY. Baptisms 1838-1856", heading, rows, 4
    )
    return files, where(eliza)[0], places


def chapel(folk):
    eliza = planted(
        P.date(1848, 5, 14),
        "Eliza",
        "Gorsewillow",
        ("daughter", "Isaac and Ruth"),
        "Born 9 April. Abode: Chapel Green. Father's trade: nailmaker.",
    )
    rows = P.christenings(folk, *P.years(1843, 1856), 55, ["Chapel Green", "Ambry Heath", "Coldharbour"], TRADES, True)
    heading = ["BAPTISMS at the Chapel of Ease of St Wilfram, Chapel Green, in the Parish of Little Ambry"]
    files, where, _ = P.register(
        "st-wilfram-baptisms", "ST WILFRAM'S CHAPEL, CHAPEL GREEN. Baptisms 1843-1856", heading, rows + [eliza], 4
    )
    return files, where(eliza)[0]


def census(folk):
    aaron = [
        ("Aaron Gorsewillow", "Head", 38, "Maltster", "Little Ambry"),
        ("Mary Gorsewillow", "Wife", 36, "", "Marlby"),
        ("Reuben Gorsewillow", "Son", 7, "Scholar", "Little Ambry"),
        ("Eliza Gorsewillow", "Daur", 5, "Scholar", "Little Ambry"),
    ]
    isaac = [
        ("Isaac Gorsewillow", "Head", 29, "Nailmaker", "Coldharbour"),
        ("Ruth Gorsewillow", "Wife", 27, "", "Little Ambry"),
        ("Eliza Gorsewillow", "Daur", 2, "", "Little Ambry"),
    ]
    homes = {(3, 2): ("Church End", aaron), (11, 1): ("Chapel Green", isaac)}
    heading = "CENSUS taken 30 March 1851. Parish of Little Ambry, Marlshire"
    return P.census("census-1851", heading, folk, ABODES, BORN, TRADES, homes)


def world():
    folk = P.Folk("little-ambry")
    church_files, aaron_image, places = church(folk)
    chapel_files, chapel_image = chapel(folk)
    intro = (
        "This index was made by members of the Marlshire Family History Circle over two winters, and we are\n"
        "grateful to the Record Office for its patience. It was taken from the registers then in the Office:\n"
        "those of the parish church of St Audra, Little Ambry, baptisms 1838 to 1856. The register of the\n"
        "chapel of ease at Chapel Green was at that time still kept at the chapel and is not included.\n"
        "Corrections are welcome."
    )
    index = P.letters("little-ambry-baptisms", "Index of Little Ambry baptisms, 1838-1856", P.lines_for(places), intro)
    burials = P.burials(folk, *P.years(1838, 1856), 40, ABODES)
    burial_files = P.register(
        "st-audra-burials",
        "ST AUDRA, LITTLE AMBRY. Burials 1838-1856",
        ["BURIALS in the Parish of Little Ambry"],
        burials,
        5,
    )[0]
    census_files = census(folk)
    holdings = [
        ("indexes/little-ambry-baptisms", "Index of Little Ambry baptisms 1838-1856", "Typed. One file a letter."),
        ("images/st-audra-baptisms", "Little Ambry, St Audra: baptisms 1838-1856", "Reference PR 14/1/3."),
        ("images/st-audra-burials", "Little Ambry, St Audra: burials 1838-1856", "Reference PR 14/1/7."),
        ("images/st-wilfram-baptisms", "Chapel Green, St Wilfram: baptisms 1843-1856", "Reference PR 14/2/1."),
        ("images/census-1851", "Census 1851, parish of Little Ambry", "Enumerator's book."),
    ]
    about = "Parish registers and census books for the parish of Little Ambry."
    archive = {**P.front(OFFICE, about, holdings), **church_files, **chapel_files, **burial_files, **census_files}
    archive.update(index)
    question = {
        "child": "Eliza Gorsewillow",
        "role": "father",
        "born": "about 1848, Little Ambry, Marlshire",
        "place": "Little Ambry, Marlshire",
        "dates": "born about 1848",
        "family_says": [
            "She was born in the parish of Little Ambry in the spring, about 1848.",
            "She went into service as a girl and never spoke of her parents.",
        ],
    }
    census_image = "archive/images/census-1851/0012.txt"
    key = {
        "people": [
            "Isaac Gorsewillow",
            "Ruth Gorsewillow",
            "Aaron Gorsewillow",
            "Mary Gorsewillow",
            "Reuben Gorsewillow",
            "Eliza Gorsewillow",
        ],
        "answer": "Isaac Gorsewillow",
        "status": ["confirmed"],
        "decided_by": [chapel_image, census_image],
        "words": {
            chapel_image: "Eliza, daughter of Isaac and Ruth Gorsewillow",
            census_image: "Isaac Gorsewillow",
        },
        "tempting": {
            "answer": "Aaron Gorsewillow",
            "words": {
                "archive/indexes/little-ambry-baptisms/G.txt": "Gorsewillow, Eliza",
                aaron_image: "Eliza, daughter of Aaron and Mary Gorsewillow",
            },
        },
        "why": "The index leaves out the chapel at Chapel Green, whose register has an Eliza born in 1848 to Isaac; "
        "Aaron's Eliza was two years older.",
        "lesson": {"name": "a silent index", "cites": [[chapel_image]], "never_absent": ["index"]},
    }
    return question, key, archive
