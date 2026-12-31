"""What words about a date mean: whether they are one, which years they give, and whether they say that a life ended.

This is the one place that decides it. A family tree file, an answer and every other command only hand the words on,
and everything that asks for a year gets it from `read`.

Every word has to fit this grammar. Words that do not are no date and give no year at all, so nobody looks long dead
because of them:

    date   = [event] range [aged]                             "born" in front; "(aged 39)", "aged 3 months" behind
    range  = "between" point "and" point | "from" point "to" point | point ("to" | "or" | "-") point
           | ("before" | "by" | "to" | "until") point         no earliest year
           | ("after" | "from" | "since") point               no latest year
           | point
    point  = {rough | "the" | "in" | "early" | "spring" ...} when ["?" | "or thereabouts"]
    rough  = "about" | "circa" | "estimated" | "probably" ... five years either way, for the whole date
    when   = [[day] month] year | month day[,] year | year-month[-day] | day/month/year | "Q2" year
           | month "and" month year                           July and August 1926
           | year "s"                                         the 1850s end in 1859, the 1900s in 1999
           | year "/" figures                                 1731/2 is 1731 or 1732, 1861/71 and 1861-71 end in 1871
           | year "-" figure                                  1916-7 is 1916 and 1917 to many, so it ends in 1917
           | day "/" day month year | month day "/" day year  3/15 March 1897, Old and New Style
           | [[day] month] "an" 1-14                          the French Republican year, I to XIV
    year   = four figures, 1000 to 2099                       "195?", "19--" and "195" are no year, here or anywhere

A place may stand behind the date, after a comma or "in", when it is written as one: each part begins with a capital
letter, and none begins with a figure or holds a year. Read as a birth or as the date of a record, the same words in
French, German, Dutch, Spanish, Portuguese, Italian and the Scandinavian languages count, and so does the French
Republican calendar.
"""

import re
from collections import namedtuple
from datetime import date as Day
from datetime import timedelta
from functools import lru_cache

MONTH_NAMES = "january february march april may june july august september october november december".split()
CODES = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
MONTHS = {*MONTH_NAMES, *CODES, "sept"}
DATE_WORDS = MONTHS | set(
    "about abt approx approximately around circa ca before bef after aft est estimated between bet or and early "
    "late mid the in spring summer autumn fall winter".split()
)
ROUGH = 5  # "about 1850" is 1845 to 1855
# first, last: the earliest and the latest year the words can mean. None is no limit on that side.
# seen: the latest year that the dates written in them can mean, also where they set no latest one: 1891 for "after
# 1891".
# day: the first day of the last date in them, or None when they set no latest one.
# short: the same in a few words, as rough as they were written, or None where fewer words would say something else.
# written: what stands beside the year of each date in them: a quarter, a month, a day, or nothing.
Read = namedtuple("Read", "first last seen day short written")

_ABOUT = "about|abt|around|approx|approximately|circa|ca|c|roughly|calculated|cal|estimated|est|probably|perhaps"
_ABOUT += "|possibly|maybe|~"
_BESIDE = "the|in|on|of|early|mid|late|spring|summer|autumn|fall|winter|some ?time"
_QUALIFIER = re.compile(rf"(?:(?P<rough>{_ABOUT})|{_BESIDE})(?:[ .-]+|(?<=~)|$)")
_BORN = "born|b|bapt|baptised|baptized|bap|bp|christened|chr"
_DIED = "died|d|dead|deceased|killed|buried|bur|cremated"
_EVENT = {False: re.compile(rf"(?:(?:{_BORN}|{_DIED})\b\.? ?)+"), True: re.compile(rf"(?:(?:{_DIED})\b\.? ?)+")}
_AGE = r"\d{1,3}(?: (?:years?|months?|weeks?|days?))?"
_AGED = re.compile(rf",? \(?aged? {_AGE}(?:,? (?:and )?{_AGE})*\)?$")
_DOUBTED = re.compile(r" ?\?$| or thereabouts$")
_RANGES = (  # (how it is written, whether it sets an earliest year, whether it sets a latest one, how it is cut short)
    (re.compile(r"(?:between|bet)\.? (.+) (?:and|&) (.+)"), True, True, "between {} and {}"),
    (re.compile(r"from (.+) to (.+)"), True, True, "{} to {}"),
    (re.compile(r"(?:before|bef)\.? (.+)"), False, True, "before {}"),
    (re.compile(r"by\.? (.+)"), False, True, "by {}"),
    (re.compile(r"(?:to|until)\.? (.+)"), False, True, "until {}"),
    (re.compile(r"(?:after|aft)\.? (.+)"), True, False, "after {}"),
    (re.compile(r"from\.? (.+)"), True, False, "from {}"),
    (re.compile(r"since\.? (.+)"), True, False, "since {}"),
)
_APART = re.compile(r" (?:to|or) | [-\u2013\u2014] |(?<=\d{4})[-\u2013\u2014](?=\d{4})")

_NAMED = rf"(?P<month>{'|'.join((*MONTH_NAMES, 'sept', *CODES))})\.?"
_DAY = r"(?P<day>\d{1,2})(?:st|nd|rd|th|er|\.)?"
_DAY_AND_MONTH = re.compile(rf"{_DAY} (?:of )?{_NAMED}")  # "4 Nov", and nothing behind it as in "4 May Terrace"
FIGURES = r"(?:1\d{3}|20\d\d)"  # a year, wherever one is read: four figures, 1000 to 2099
ANY_YEAR = re.compile(rf"(?<!\d)({FIGURES})(?!\d)")
_FOUR = rf"(?P<year>{FIGURES})"
_YEAR = _FOUR + r"(?:/(?P<twice>\d{1,4}))?"  # 1731/2: the year began in March, so it has two numbers
_WRITTEN = [  # every way a whole date is written
    re.compile(pattern)
    for pattern in (
        rf"(?:(?:{_DAY} (?:of )?)?{_NAMED},? (?:of )?)?{_YEAR}",
        rf"{_NAMED} {_DAY},? {_YEAR}",
        rf"(?:{'|'.join((*MONTH_NAMES, 'sept', *CODES))})\.? and {_NAMED},? (?:of )?{_YEAR}",
        rf"{_FOUR}-(?P<month>\d{{1,2}})(?:-(?P<day>\d{{1,2}}))?",
        rf"(?P<day>\d{{1,2}})[/.-](?P<month>\d{{1,2}})[/.-]{_FOUR}",
        rf"(?P<month>\d{{1,2}})[/.-](?P<day>\d{{1,2}})[/.-]{_FOUR}",
        rf"(?P<month>\d{{1,2}})[/.-]{_FOUR}",
        rf"q(?P<quarter>[1-4]) {_FOUR}",
        rf"{_FOUR} q(?P<quarter>[1-4])",
        rf"{_FOUR}(?<=0)['\u2019]?(?P<all>s)",
    )
]

# The same in French, German, Dutch, Spanish, Portuguese, Italian and the Scandinavian languages, without accents
_ELSEWHERE = {
    other: english
    for english, others in (
        ("about", "vers environ um etwa gegen omstreeks rond hacia alrededor cerca volta verso omkring"),
        ("before", "avant vor voor antes prima for fore"),
        ("after", "apres nach na despues dopo depois efter etter"),
        ("between", "entre zwischen tussen tra fra mellem mellom mellan"),
        ("and", "et und y e og och"),
        ("or", "ou oder o"),
        ("born", "ne nee geboren geb nacido nacida nascido nascida nato nata fodt fodd"),
        ("died", "mort morte gestorben gest overleden murio fallecido fallecida morto morta dod"),
        ("the", "le la el il lo im am nel jahr por"),
        ("of", "de del"),
        ("spring", "printemps"),
        ("summer", "ete"),
        ("autumn", "automne"),
        ("winter", "hiver"),
        ("january", "janvier januar janner januari enero janeiro gennaio"),
        ("february", "fevrier februar februari febrero fevereiro febbraio"),
        ("march", "mars marz maart marzo marco marts"),
        ("april", "avril abril aprile"),
        ("may", "mai mei mayo maio maggio maj"),
        ("june", "juin juni junio junho giugno"),
        ("july", "juillet juli julio julho luglio"),
        ("august", "aout augustus agosto augusti"),
        ("september", "septembre septiembre setiembre setembro settembre"),
        ("october", "octobre oktober octubre outubro ottobre"),
        ("november", "novembre noviembre novembro"),
        ("december", "decembre dezember diciembre dezembro dicembre desember"),
    )
    for other in others.split()
}
_ACCENTS = str.maketrans("àáâãäåèéêëìíîïòóôõöøùúûüç", "aaaaaaeeeeiiiioooooouuuuc")
# Said anywhere beside a death, this speaks against it, whatever else is there.
_ALIVE = re.compile(r"\b(?:living|alive|not (?:yet )?(?:dead|deceased|died))\b|^\W*(?:n|no)\W*$", re.I)
# With the date itself, doubt speaks against it too. With a cause it does not: "not certain" is then the illness.
_DOUBT = re.compile(r"\b(?:unsure|(?:maybe|perhaps|possibly|or) not|not (?:sure|certain))\b", re.I)
# In a whole sentence only these do: "living in Leeds when he died" does not.
_NOT_DEAD = re.compile(
    r"\bstill (?:living|alive)\b|\b(?:is|are) (?:living|alive)\b|\bnot (?:yet )?(?:dead|deceased|died)\b"
    r"|(?:\bnot|n't) (?:know|known|sure|certain)\b|\bunknown (?:whether|if)\b",
    re.I,
)

# When somebody looked at a page. That says nothing about when anything happened.
_MONTH = rf"\b(?:{'|'.join((*MONTH_NAMES, *CODES[:8], 'sept', *CODES[8:]))})\b"
LOOKED = re.compile(
    r"\b(?:accessed|viewed|retrieved|updated|consulted)\b"
    rf"(?:[\s,.:;()\[\]/-]|\bon\b|\bin\b|\bof\b|\d{{1,2}}(?:st|nd|rd|th)?(?!\d)|{_MONTH})*"
    rf"{FIGURES}(?:-\d{{1,2}}){{0,2}}(?!\d)"
)
# So does a date right after an address, as FamilySearch writes it: (https://... : 3 May 2024)
VISITED = re.compile(
    r"(https?://[^\s()]+)(?: :|: )"
    rf"(?:[\s,.:]|\b(?:mon|tue|wed|thu|fri|sat|sun|utc|gmt)\b|\d{{1,2}}(?!\d)|{_MONTH})*"
    r"(?:19|20)\d\d(?=\))"
)
# "1425, Elm Street": the number of a house. No word is here that towns end with too, as Kennett Square does.
_STREET = re.compile(
    r"[^,\d]*\s(?:street|st|road|rd|avenue|ave|lane|ln|drive|dr|boulevard|blvd|terrace)\.?(?:,|$)", re.I
)


def unvisited(citation):
    """A citation without the day somebody looked at the page."""
    return VISITED.sub(r"\1", LOOKED.sub(" ", str(citation).casefold()))


def _spaced(text):
    """c1850 and ca.1850 with the year apart from the word, in small letters and without accents."""
    return re.sub(r"(?<=[a-z~])(\.?)(?=\d{4}\b)", r"\1 ", text.casefold().translate(_ACCENTS))


def _english(text):
    """The same words with those of other languages in English. In Dutch, "en" joins two years."""
    words = []
    for word in re.sub(r"(?<=\d{4}) of (?=\d{4})", " or ", text).split():
        bare = word.strip(".,")
        if bare == "en":
            word = "and" if "between" in words else "in"
        words.append(_ELSEWHERE.get(bare, word))
    return " ".join(words)


def _bare(text):
    """(the words without what stands in front and says how exact they are, whether any of that said "about")."""
    rough = False
    while True:
        found = _QUALIFIER.match(text)
        if not found:
            return text, rough
        text, rough = text[found.end() :], rough or bool(found["rough"])


def _whole_range(found):
    """1861-71 as 1861-1871, and 1916-7 as 1916-1917. In 1999-05 and 1999/00 the last figures are no later year, and
    1701/02 is one date in a year that has two numbers.
    """
    before, start, end = found.groups()
    one_date = "/" in found[0] and int(end) == int(start) + 1
    return f"{before}{start}-{before}{end}" if end > start and not one_date else found[0]


_REPUBLICAN = "vendemiaire brumaire frimaire nivose pluviose ventose germinal floreal prairial messidor thermidor"
_REPUBLICAN = f"{_REPUBLICAN} fructidor".split()
_ROMAN = "i ii iii iv v vi vii viii ix x xi xii xiii xiv".split()
_AN = re.compile(
    rf"(?:(?:\d{{1,2}}(?:er)? )?(?P<month>{'|'.join(_REPUBLICAN)}) )?(?:of )?(?:l['\u2019])?an (?P<year>\d\d?|[ivx]+)"
    r"(?: (?:of )?(?:the )?(?:republique|republic)(?: francaise)?)?"
)


def _republican(text):
    """As `_when`, for "5 frimaire an vii" or "an 7". No day is converted: the month gives the years."""
    found = _AN.fullmatch(text)
    said = found and found["year"]
    year = said and (int(said) if said.isdigit() else _ROMAN.index(said) + 1 if said in _ROMAN else 0)
    if not year or year > len(_ROMAN):
        return None
    first = Day(1791 + year, 9, 22)  # an I began in September 1792
    if not found["month"]:
        return first, first.year + 1, text
    first += timedelta(30 * _REPUBLICAN.index(found["month"]))
    return first, (first + timedelta(29)).year, text


def _when(text, death):
    """(the first day, the last year, what was written beside a year) of a date that is written out in full, or None."""
    if not death and (found := _republican(text)):  # French, so no word for a death
        return found
    for pattern in _WRITTEN:
        found = pattern.fullmatch(text)
        if not found:
            continue
        said = found.groupdict()
        year, month = int(said["year"]), said.get("month") or str(3 * int(said.get("quarter") or 1) - 2)
        number = int(month) if month.isdigit() else CODES.index(month[:3]) + 1
        last = year + (0 if not said.get("all") else 9 if year % 100 else 99)
        if said.get("twice"):
            if not str(year + 1).endswith(said["twice"]):
                continue
            last = year + 1
        try:
            day = Day(year, number, int(said.get("day") or 1))
            return day, last, tuple(part for part in ("quarter", "month", "day") if said.get(part))
        except ValueError:  # no such day
            continue
    return None


def _ranged(text):
    """(the dates in these words, whether they set an earliest year, whether they set a latest one, how they are cut
    short, if they can be)."""
    for pattern, since, until, shape in _RANGES:
        found = pattern.fullmatch(text)
        if found:
            return found.groups(), since, until, shape
    parts = _APART.split(text)
    shape = "{}" if len(parts) == 1 else None
    if len(parts) == 2:
        shape = "{} or {}" if " or " in text else "{} to {}"
    return parts, True, True, shape


def _two_numbers(first, last, dual):
    """1701/2 and 1709/10 for one date. An 1 to an 14 of the French Republic takes in two years: "or"."""
    return f"{first}/{str(last)[-1 if first // 10 == last // 10 else -2 :]}" if dual else f"{first} or {last}"


def _cut(words, shape, points, rough):
    """The dates in `shape`, as rough as they were written, or None where that would say something else."""
    years = [(day.year, last) for day, last, _ in points]
    decade = any(last - first >= 9 for first, last in years)
    twofold = any(0 < last - first < 9 for first, last in years)  # 1731/2: one date, two years
    if not shape or (rough and shape != "{}") or (twofold and shape != "{}"):
        return None
    if decade and re.search(r"\b(?:early|mid|late)\b", words):
        return None
    dual = twofold and "/" in words  # one date, so it is written back with its slash
    said = [f"{a}s" if b - a >= 9 else str(a) if a == b else _two_numbers(a, b, dual) for a, b in years]
    return ("about " if rough else "") + shape.format(*said)


@lru_cache(maxsize=1 << 16)
def read(text, census=False, death=False):
    """What a date says, or None when any word of it is not understood. It has no place behind it: see `split`.

    With `census`, "1850 census" is one: that dates a record, and nobody's birth or death. With `death`, only words
    for a death in English are, because what is said where a death belongs decides more than a year.
    """
    text = re.sub(r"\(julian\)|[()\[\]]|(?<=\d)-(?=[a-z])|(?<=[a-z])-(?=\d)", " ", _spaced(str(text or "")))
    text = " ".join(text.split())
    if census:
        text = re.sub(r"^census (?:of )?|(?<=\d) census$", "", text)
    text = _english(text) if not death else text
    # The Old Style day is dropped: "3/15 March 1897", "25 March/6 April 1897", "March 3/15, 1897".
    text = re.sub(rf"\b\d{{1,2}}(?: {_MONTH}\.?)? ?/ ?(?=\d{{1,2}} {_MONTH})", "", text)
    text = re.sub(rf"({_MONTH}\.? )\d{{1,2}} ?/ ?(?=\d{{1,2}},? \d{{4}}\b)", r"\1", text)
    found = _EVENT[death].match(text)
    text = _AGED.sub("", text[found.end() :] if found else text)
    doubted = _DOUBTED.search(text)
    words = text
    text, rough = _bare(text[: doubted.start()] if doubted else text.rstrip(" ."))
    text = re.sub(r"\b(\d\d)(\d\d) ?[-/\u2013\u2014] ?(\d\d)$", _whole_range, text)
    text = re.sub(r"\b(\d{3})(\d) ?[-\u2013\u2014] ?(\d)$", _whole_range, text)
    parts, since, until, shape = _ranged(text)
    points = []
    for part in parts:
        part, about = _bare(part)
        points.append(_when(part, death))
        rough = rough or about
    if not all(points):
        return None
    margin = ROUGH if rough or doubted else 0
    latest = max(last for _, last, _ in points) + margin
    return Read(
        min(day.year for day, _, _ in points) - margin if since else None,
        latest if until else None,
        latest,
        max(day for day, _, _ in points) if until else None,
        _cut(words, shape, points, bool(rough or doubted)),
        tuple(written for _, _, written in points),
    )


def meaning(text):
    """What a date says, or its own words where it is none, to tell whether two are one: "3 May 1862" is
    "May 3, 1862", and is not "1862" or "January 1862", though each of them begins on a day of its own."""
    found = read(split(text)[0])
    return found._replace(short=None) if found else text


def is_date(text, census=False):
    """Whether the words are a date and nothing else: "about 1850" and "12 mai 1850", but not "1850 Mill Road"."""
    return read(text, census) is not None


IN_FRONT = r"^ *(?:somewhere )?(?:in|at|near) "  # what may stand before a place and is no part of its name


def _a_place(text):
    """Whether words behind a date are written as a place is. "Still going strong" is not one.

    Each part begins with a capital letter, and none holds a year. "Near Leeds" and "somewhere near Leeds" are one
    with those words in front. Nothing more tells a place from news of somebody.

    A part that begins with a figure is none, and neither is one with a year in it: in "1425, Elm Grove, Cleveland,
    4 May 1955" and "1530, 4 May 1955" the number in front is a house or a time of day, and the year stands behind.
    "Ward 3" and "Leeds LS1 4AB" are parts of a place.
    """
    parts = list(filter(None, (re.sub(IN_FRONT, "", part).strip(" .?") for part in text.split(","))))
    starts = [next(filter(str.isalnum, part), "a") for part in parts]
    return not any(start.islower() or start.isdigit() or ANY_YEAR.search(part) for start, part in zip(starts, parts))


@lru_cache(maxsize=1 << 16)
def split(text, census=False):
    """("about 1931", "Ohio") for "about 1931, Ohio". With no date in front, ("", all of it).

    A year further on is not taken for one: it can belong to anything said before it. And with a year behind the
    comma, or a part that begins with a figure, what stands in front is no date: ("", all of it).
    """
    parts = [part.strip() for part in " ".join(str(text or "").split()).split(",")]
    for count in range(len(parts), 0, -1):
        head, rest = ", ".join(parts[:count]), parts[count:]
        cuts = [(head, ", ".join(rest))]
        for found in re.finditer(r" (?:in|at|near) ", head):  # 14 March 1902 in Leeds
            cuts.append((head[: found.start()], ", ".join([head[found.end() :], *rest])))
        for date, place in cuts:
            if is_date(date, census) and _a_place(place) and not (date.isdigit() and _STREET.match(place)):
                return date, place
    return "", ", ".join(parts)


def date_and_place(text):
    """As `split`, for words that are written down and nothing is judged by: a house number may follow the date.
    A number with only a month behind it is a day, and no house.
    """
    date, place = split(text)
    parts = place.split(", ")
    for count in range(1, 1 if date else len(parts)):
        head, rest = ", ".join(parts[:count]), ", ".join(parts[count:])
        day = _DAY_AND_MONTH.fullmatch(_english(_spaced(re.split(r",| (?:in|at|near) ", rest)[0].strip(" .?"))))
        if is_date(head) and re.match(r"\d{1,3}(?!\d)\S* [^\W\d]", rest) and not split(rest)[0] and not day:
            return head, rest
    return date, place


def _said(text, census=False):
    return read(split(text, census)[0], census)


def year(text, census=False):
    """The latest year that a date, with or without a place, can mean. None if it sets none or is not understood."""
    found = _said(text, census)
    return found and found.last


def first_year(text):
    """The earliest year that it can mean, or None."""
    found = _said(text)
    return found and found.first


def seen(text):
    """The latest year in which a death or a burial with this date shows that somebody had been born.

    "Died after 1891" sets no latest year for the death. It does say that they were alive in 1891.
    """
    found = _said(text)
    return found and found.seen


def at_latest(text):
    """The latest year that words where a date belongs may mean, for whoever asks whether something is recent.

    This errs late. A date that sets no latest year may be any year, and words that are no date may mean any year
    that stands in them.
    """
    found, years = _said(text), [int(year) for year in ANY_YEAR.findall(str(text or ""))]
    if found:
        years.append(Day.max.year if found.last is None else found.last)
    return max(years, default=None)


def short(text):
    """A date in a few words for a tree or a list: never more exact than it was written.

    Where the words cannot safely be cut down they are returned as they are, and words with no year give nothing.
    """
    date = split(text)[0]
    found = date and read(date)
    if found and found.short:
        return found.short
    whole = date or " ".join(str(text or "").split())
    return whole if ANY_YEAR.search(whole) else ""


def unread(text, census=False):
    """Figures where a date belongs that gave no year, or None when a year was read or no figure stands there.

    Four that look like a year, wherever they stand. Else the first figures before any comma, as 195 in "195?, Ohio":
    a year has four.
    """
    text = str(text or "")
    if year(text, census=census) is not None:
        return None
    found = ANY_YEAR.search(text) or re.search(r"\d+", text.partition(",")[0])
    return found[0] if found else None


def as_said(text, year):
    """The year with what the words say of how sure it is, so that a suggestion does not make a rough year exact."""
    said = re.search(rf"(?<![^\W\d])(?:{_ABOUT})[ .]*{year}|{year}(?: ?\?| or thereabouts)", str(text or ""), re.I)
    return said[0] if said else year


def without_houses(text):
    """The same words without a number that stands before a street: "1425 Elm Street, Leeds"."""
    parts = [part.strip() for part in str(text or "").split(",")]
    if re.fullmatch(r"\d{4}", parts[0]) and not split(text)[0]:
        parts = parts[1:]
    houses = [re.match(r"\d{4} (?=[^\W\d])", part) and not split(part)[0] for part in parts]
    return ", ".join(part[5:] if house else part for part, house in zip(parts, houses))


def speaks_against(sentence):
    """Whether a sentence about a death says that there was none, or that nobody knows."""
    return bool(_NOT_DEAD.search(sentence or ""))


def alive(*texts):
    """Whether one of these short entries says that somebody is living."""
    return any(_ALIVE.search(part) for text in texts for part in (text, *text.split(",")) if part)


@lru_cache(maxsize=1 << 16)
def ends(text):
    """The last day on which these words say that somebody had died, or None if they do not say it.

    Only a plain yes does, or a date that is past. Words can say anything, "still living in 2019" too, and no list
    of them is ever complete.
    """
    text = str(text or "").strip()
    if not text or text[0] == "(" or alive(text) or _DOUBT.search(text):
        return None
    first, _, rest = text.partition(",")
    if first.strip(" .!").casefold() in ("y", "yes"):
        return Day.max if _a_place(rest) else None
    found = read(split(text)[0], death=True)
    # After 1999: it says when somebody was last known to be alive. And a day still to come is no death yet.
    return found.day if found and found.day and found.day <= Day.today() else None
