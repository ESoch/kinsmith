"""What people and programs write where a death or a birth belongs. Every way into a tree is tried with these."""

from datetime import date

THIS_YEAR = date.today().year

# The lines of a family tree file about somebody born in 1960: these say that they have died, and these do not.
ENDED = (
    ("1 DEAT Y",),
    ("1 DEAT", "2 DATE 1999"),
    ("1 DEAT", "2 DATE ABT 1999"),
    ("1 DEAT", "2 DATE 12 MAY 1999", "2 PLAC Leeds"),
    ("1 DEAT", "2 DATE 12 May 1999"),
    ("1 DEAT", "2 DATE May 12, 1999"),
    ("1 DEAT", "2 DATE 12th May 1999"),
    ("1 DEAT", "2 DATE SEPT 1999"),
    ("1 DEAT", "2 DATE 1999-05-12"),
    ("1 DEAT", "2 DATE 12/05/1999"),
    ("1 DEAT", "2 DATE 05/28/1999"),
    ("1 DEAT", "2 DATE 11 FEB 1999/00"),
    ("1 DEAT", "2 DATE BEF 2005"),
    ("1 DEAT", "2 DATE BET 1999 AND 3 MAR 2001"),
    ("1 DEAT", "2 DATE FROM 1999 TO 2001"),
    ("1 DEAT", "2 DATE TO 2001"),
    ("1 DEAT", "2 DATE @#DJULIAN@ 1 JAN 1999"),
    ("1 DEAT", "2 DATE EST 1999", "3 PHRASE about 1999"),
    ("1 DEAT", "2 DATE 1999?"),
    ("1 DEAT 12 MAY 1999",),
    ("1 DEAT", "2 DATE spring 1999"),
    ("1 DEAT", "2 DATE 1999", "2 CAUS Unknown"),
    ("1 DEAT", "2 DATE 1999", "2 CAUS Not certain"),  # the doubt is about the cause
    ("1 DEAT", f"2 DATE {THIS_YEAR}"),
    ("1 DEAT Y", "2 PLAC Leeds"),
    ("1 DEAT y",),
    ("1 DEAT Y", "2 DATE shortly before the wedding"),
    ("1 DEAT", "1 BURI", "2 DATE 1999"),
    ("1 BURI Y",),
    ("1 CREM", "2 DATE 1999"),
)

LEFT_OPEN = (
    ("1 DEAT",),
    ("1 DEAT N",),
    ("1 DEAT Living",),
    ("1 DEAT", "2 DATE Living"),
    ("1 DEAT", "2 DATE Alive"),
    ("1 DEAT", "2 DATE Private"),
    ("1 DEAT", "2 DATE Unknown"),
    ("1 DEAT", "2 DATE (Living)"),
    ("1 DEAT", "2 DATE", "2 PLAC"),
    ("1 DEAT", "2 PLAC Living"),
    ("1 DEAT", "2 CAUS Unknown"),
    # A place or a cause alone, or words where a date belongs, whatever they say
    ("1 DEAT", "2 PLAC Leeds"),
    ("1 DEAT", "2 PLAC N/A"),
    ("1 DEAT", "2 PLAC -"),
    ("1 DEAT", "2 PLAC Not deceased"),
    ("1 DEAT", "2 PLAC Living, England"),
    ("1 DEAT", "2 CAUS fever"),
    ("1 DEAT", "2 CAUS none"),
    ("1 DEAT", "2 DATE Still living in 2019"),
    ("1 DEAT", "2 DATE not before 2018"),
    ("1 DEAT", "2 DATE (alive 2020)"),
    ("1 DEAT", "2 DATE (spring 1999)"),
    ("1 DEAT", "2 DATE (1999)"),
    ("1 DEAT", "2 DATE", "3 PHRASE the winter of 1999"),
    ("1 DEAT", "2 DATE", "3 PHRASE 1999"),
    ("1 DEAT Still with us in 2019",),
    ("1 BURI", "2 PLAC Leeds"),
    ("1 BURI", "2 PLAC Elm Grove, plot 12", "2 DATE (plot bought 1998)"),
    ("1 DEAT Living", "1 BURI", "2 PLAC Leeds"),
    # A date that may still be to come, or only says when they were last known to be alive
    ("1 DEAT", "2 DATE BEF 2099"),
    ("1 DEAT", "2 DATE 31 DEC 2099"),
    ("1 DEAT", "2 DATE BET 2019 AND 2099"),
    ("1 DEAT", "2 DATE AFT 2019"),
    ("1 DEAT", "2 DATE AFT 1980"),
    ("1 DEAT", "2 DATE FROM 2015"),
    ("1 DEAT", "2 DATE since 2015"),
    # What cannot be a date
    ("1 DEAT", "2 DATE 0000"),
    ("1 DEAT", "2 DATE 31 FEB 1999"),
    ("1 DEAT", "2 DATE 5/99"),
    ("1 DEAT", "2 DATE 3 MAR"),  # with no year it cannot be shown to be past
    ("1 DEAT", "2 DATE @#DHEBREW@ 5 TSH 5759"),
    # A date before the birth, and entries that say two things
    ("1 DEAT", "2 DATE 1950"),
    ("1 BURI", "2 DATE BEF 1950"),
    ("1 DEAT Y", "2 PLAC Living"),
    ("1 DEAT Living", "2 DATE 2019"),
    ("1 DEAT N", "2 DATE 1999"),
    ("1 DEAT", "2 DATE 2019", "3 PHRASE still living in 2019"),
    ("1 DEAT", "2 DATE INT 2019 (seen at the wedding)"),
    ("1 DEAT Living", "1 BURI", "2 DATE 1999"),
    ("1 BURI",),
    ("1 CREM", "2 DATE Unknown"),
)


# The same, typed after --died by the owner or an agent.
TYPED_ENDED = (
    "died 1999",
    "bur. 14 Mar 1999",
    "buried 3 March 1999, Leeds, England",
    "about 1999",
    "abt 1999",
    "c1999",
    "in 1999",
    "between 1998 and 1999",
    "1998-1999",
    "the 1990s",
    "1999, Leeds, England",
    "14 March 1999 in Leeds",
    "1999 (aged 39)",
    "yes",
)
TYPED_LEFT_OPEN = (
    "unknown",
    "not known",
    "n/a",
    "?",
    "no",
    "still living in 2019",
    "alive in 2019",
    "living in Leeds",
    "1999, still living",
    "2019, living in Leeds",
    "seen 2019",
    "last seen in 2019",
    "in 2019 he was well",
    "2019 census",
    "2019 or later",
    "maybe 2019, maybe not",
    "2019, not sure",
    "aged 69 at last sight 2019",
    "moved to Leeds 2003",
    "vers 1999",  # only a year of birth is read in other languages
    "gestorben 1999",
    "not before 2018",
    "after 1999",
    "since 2015",
    "1950",
    "2099",
    "before 2099",
    "2019-35",
    "recently",
    "the war",
    "Leeds, England",
    "1425 Elm Street, Leeds",
    "1999 Elm Street, Leeds",
    "the family moved in 1999",
    # Words after a date are a place only when they are written as one
    "2019, still going strong",
    "2019, seen at the wedding",
    "2019 at the wedding",
    "1999, or so they say",
    "yes, he is fine",
)
# Typed after --born, with four figures in it that are no year of birth.
NOT_BORN = (
    "1425 Elm Street, Cleveland, Ohio",
    "1850 Broadway, New York, United States",
    "Flat 1850, Mill Road, Leeds",
    "Route 1900, Ohio",
    "census 1850",
    "1850 census",
    "as in the 1850 census",
    "see 1850 deed",
    "named after an aunt, born in Leeds before the 1850 census",
    "in the family since 1890",
    "3 March, 1850 Mill Road, Leeds",
    "1425, Elm Street, Cleveland, Ohio",
    "1850, Mill Rd., Leeds",
    "1850 in Mill Road, Leeds",
    "named after her aunt, born 1850",
    "Leeds, England, 1850",  # a year at the end can belong to anything said before it
    "1850, 12 Mill Road, Leeds",  # a part that begins with a figure: either number may be the house
)
BORN_LONG_AGO = (
    "1850",
    "about 1830",
    "between 1861 and 1871",
    "1861-1871",
    "1861-71",
    "12 May 1850, Leeds, England",
    "May 12, 1850, Leeds",
    "1850 in Leeds",
    "1850, Ward 3, Leeds",
    "about 1850, Mill Road, Leeds",
    "born 1850",
    "b. 3 Mar 1850",
    "bapt. 14 Mar 1850",
    "c1850",
    "ca. 1850",
    "1850?",
    "the 1850s",
    "mid 1800s",
    "1731/2",
    "Q2 1871",
    "12.05.1850",
    "from 1850 to 1860",
    "before 1850",
    "vers 1850",
    "um 1850",
    "le 12 mai 1850",
    "März 1850",
)


# As a family tree file writes a date of birth that is long ago.
FILED_LONG_AGO = (
    "ABT 1850",
    "BEF 1850",
    "BET 1861 AND 1871",
    "FROM 1850 TO 1860",
    "TO 1850",
    "CAL 1850",
    "EST 1850",
    "INT 1850 (about 1850)",
    "@#DJULIAN@ 1 JAN 1850",
    "11 FEB 1731/32",
    "3 MAR 1850",
    "MAR 1850",
)
# The same forms where the latest year they can mean is in living memory. Nobody they are said of is named anywhere.
OLD = THIS_YEAR - 110  # the last year of birth that is too long ago
DECADE = (OLD + 1) // 10 * 10
MAY_BE_RECENT = (
    "mid 1900s",
    "late 1900s",
    "the late 1900s",
    "early 1900s",
    "the 1900s",
    "1900s",
    "1900's",
    "Mid 1900s",
    "1900-50",
    "1900/50",
    "1900 - 50",
    f"{DECADE}s",
    f"the {DECADE}s",
    f"early {DECADE}s",
    f"{OLD - 6}-{(OLD + 4) % 100:02d}",
    f"{OLD}/{(OLD + 1) % 100:02d}",  # a year written twice over: the later one
    f"winter {OLD}/{(OLD + 1) % 100:02d}",
    f"about {OLD}",  # "about" is not exact
    f"abt {OLD - 3}",
    f"c{OLD}",
    f"circa {OLD - 2}",
    f"{OLD}?",
    f"probably {OLD}",
    f"{OLD} or thereabouts",
    f"estimated {OLD - 4}",
    f"before {OLD + 30}",
    f"by {OLD + 30}",
    f"between {OLD - 20} and {OLD + 20}",
    f"{OLD - 20} or {OLD + 20}",
    f"um {OLD}",
    f"vers {OLD - 1}",
)
# These give no latest year at all, or are not understood. The command says so and what would settle it.
NO_LATEST_YEAR = (
    "sometime after 1900",
    "some time after 1900",
    "born after 1900",
    "probably after 1900",
    "in or after 1900",
    "on or after 1 January 1900",
    "1900 or after",
    ">1900",
    "1900+",
    "after 1850",
    "aft. 1850",
    "since 1850",
    "from 1850",
    "from about 1850",
    "1850 or later",
    "1850 onwards",
    "1850 and after",
    "1850 at the earliest",
    "not before 1850",
    "no earlier than 1850",
    "at least 1850",
    "post 1850",
    "1850-",
    "1850 to date",
    "1850ish",
    "1850 give or take a lifetime",
    "1850, though some say 1950",
    "1850, or was it 1950",
    "1850 x 1950",
    "nach 1850",
    "depuis 1850",
)

# A figure of the year is missing, or a "?" stands for it. That is no year: they may have been born in any. The
# command says that it read none, and what would settle it.
FIGURE_MISSING = (
    "195?",
    "195?, Ohio",
    "c. 195?",
    "May 195?",
    "12 May 195?",
    "192?, Leeds, England",
    "200?",
    "19??",
    "about 19??",
    "195-",
    "195x",
    "195_",
    "19--",
    "195",
    "May 195",
    "born 195",
    "the 195s",
    "190s",
    "between 195? and 196?",
    "195? or 196?",
    "195?-196?",
    "425, Elm Grove, Cleveland, Ohio",
    "100",
    "0195",
    "'58",
    "5/58",
)
# A number in front and, behind a comma, a year that can be recent or a part that begins with a figure. The number
# may be a house, a time of day or a postcode, so nothing here gives a year. The command says so.
RECENT_BEHIND = tuple(
    f"{front}, {behind}"
    for front in ("1425, Elm Grove, Cleveland", "1530", "1010, Vienna", "1850", "about 1850", "3 Mar 1850, Leeds")
    for behind in (
        "4 May 1955",
        "(born 1955)",
        "Ohio (born 1955)",
        "1955 Leeds",
        "1950s",
        "(1950)",
        "Leeds 1955",
        "Born In 1955",
        "12 Mill Lane, Leeds",
        "4 May",
    )
)
# The same as a family tree file writes them.
FILED_FIGURE_MISSING = (
    "195?",
    "ABT 195?",
    "MAY 195?",
    "12 MAY 195?",
    "BET 195? AND 196?",
    "EST 19??",
    "195",
    "MAY 195",
    "INT 195? (in the fifties)",
    "(195?)",
)
# Words in brackets behind a year in a file are weighed as they are when typed: (the date, whether it is understood).
FILED_IN_BRACKETS = (
    (f"{OLD - 4} (or {OLD + 6})", True),
    (f"{OLD - 4} (?)", True),  # about: five years either way
    ("1900 (guess, may be 1940)", False),
    ("1900 (not 1940)", False),
    ("ABT 1900 (or later)", False),
    ("1900 (from the family Bible)", False),
)


def typed(lines):
    """The same words as somebody would type them after --died, or None if only a file can say it that way."""
    if any(line.startswith("1 ") for line in lines[1:]):
        return None  # a death and a burial that say two things
    if any(mark in " ".join(lines) for mark in ("PHRASE", "CAUS", "@#")):
        return None
    if lines[0].upper().endswith(" Y") and any(line.startswith("2 DATE") for line in lines[1:]):
        return None  # a yes with words where its date belongs: typed, those could as well be news of the living
    parts = [lines[0][len("1 DEAT") :].strip(), *(line[len("2 DATE") :].strip() for line in lines[1:])]
    return ", ".join(filter(None, parts)) or None
