"""Whether a sentence of a story says more than what stands under it.

A year, a number, a month and words in quotation marks can be looked up, so one that nothing under the sentence holds
is refused. A name can be a slip of this program, so it is only pointed at. What a sentence means, no program can tell:
a reviewer reads it beside the records.
"""

import re
from collections import namedtuple

from . import dates
from . import tree as T
from .alphabets import foreign, same
from .case import fold
from .privacy import _dates as days_in

# says: the records' own words. told: those, with what was judged from them. cited: the names of the records.
# names: every word that may name somebody or somewhere. things, records: how many claims and readings, and sources.
# kinds: what sort of claims.
Ground = namedtuple("Ground", "says told cited names things records kinds")

SMALL = (
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen"
)
SMALL = {word: n for n, word in enumerate(f"{SMALL} eighteen nineteen".split())}
TENS = {word: 10 * n for n, word in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
MANY = {"dozen": 12, "hundred": 100, "thousand": 1000}
ORDINAL = "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth"
ORDINAL = {w: n for n, w in enumerate(f"{ORDINAL} fifteenth sixteenth seventeenth eighteenth nineteenth".split(), 1)}
_COUNTED = re.compile(r"\d{1,3}(?:,\d{3})+(?!\d)|\d+|[^\W\d_]+")
_JOINED = re.compile(r"(?:\s|-|\band\b)+")
_SHORT_YEAR = re.compile(r"(?<!\d)((?:1\d|20)\d)(\d)([-\u2013\u2014/])(\d{1,2})(?!\d)")  # 1861-71, 1731/2
_DECADE = re.compile(rf"(?<!\d)({dates.FIGURES})s\b")
_ENTRY = re.compile(r"\b(?:pp?|page|entry|no|number|folio|item|certificate|line|clause|ref)\b\.?\s*\d+", re.I)
# A library's own number for what it keeps, such as LC-DIG-det-4a27498 or RG11/2345: a name, and no amount
_MARK = re.compile(r"\b[A-Z][\w/-]*\d\w*")
_SPAN = re.compile(rf"(?<!\d){dates.FIGURES}\s*[-\u2013\u2014]\s*\d{{2,4}}(?!\d)")
_MONTHS = "|".join(name.title() for name in dates.MONTH_NAMES)
_MONTH = re.compile(rf"\b({_MONTHS})\b")
# "May" and "March" are ordinary words too, unless a day, a year or one of these stands beside them
_DATING = re.compile(
    r"(?:\d(?:st|nd|rd|th)?|\b(?:in|of|by|since|until|from|to|early|late|mid|and|or|on|last|next))[ -]$"
)
_DAY = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?(?: day)?(?: of)? ({_MONTHS})\b|\b({_MONTHS}) (\d{{1,2}})(?!\d)")
_QUOTED = re.compile(r"\u201c([^\u201d]+)\u201d|\"([^\"]+)\"|\u2018(.+?)\u2019(?!\w)|(?<!\w)'([^']+)'(?!\w)")
REMARK = re.compile(r"(?<!\w)\[([^\]]*)\](?!\w)")  # an agent's own, unlike the letters an editor adds in "Sam[ue]ll"
_OPENS = re.compile(r"(?:^|[.!?:]\s+|[\u201c\"\u2018(])\s*$")
_RECORDS = re.compile(r"\s+(?:\w+\s+)?(?:records?|sources?|documents?|papers|entries|registers|accounts|books|pages)\b")
_YEARS = re.compile(r"[\s-]+years?\b")
_AGED = re.compile(r"\b(?:aged?|at|was|turned)\s+(?:(?:about|only|just|some|perhaps)\s+)?$", re.I)

# Words that begin a sentence, or stand in one with a capital, and name nobody
ORDINARY = set(
    """a about above according across after again against all almost alone along already also although always among an
    and another any anybody anyone anything around as at away back because before behind below beside between beyond
    both but by can clearly could did do does down during each earlier either elsewhere even eventually ever every
    everybody everyone everything few finally for four from further had half has have he her here hers him his how
    however i if in indeed instead into is it its itself just last late later least less like many may maybe me might
    more most mr mrs miss ms dr much my near nearly neither never nevertheless next no nobody none nor not nothing now
    of off often old on once only or other others our out over own perhaps possibly probably rather same several shall
    she should since so some somebody someone something sometimes somewhere soon still such than that the their theirs
    them then there these they this those though three through throughout thus to today together too toward towards
    twice two under unless until up upon us very was we were what whatever when whenever where wherever whether which
    while who whoever whom whose why will with within without would yes yet you your
    birth birthplace baptism burial census child children clerk county court daughter death entry family father husband
    marriage men man mother parish people record records register registers relatives river son sons street town village
    widow wife will witnesses woman women year years""".split()
)
ORDINARY |= {*SMALL, *TENS, *MANY, *ORDINAL}
# What a writer adds without noticing: a feeling, a reason, the weather, a certainty, a child's rank, health or money,
# and what became of the family.
# Any of them can be in a record
ADDED = set(
    """proud proudly pride happy happily happiness sad sadly sadness grief grieved grieving sorrow mourned loved beloved
    love loving hope hoped hoping fear feared afraid worried anxious lonely loneliness brave bravely courage courageous
    determined stubborn kind kindly gentle gently angry anger bitter bitterly joy joyful joyous heartbroken tragic
    tragically tragedy cherished adored devoted delighted excited dream dreamed dreamt longed yearned
    because wanted wished decided chose intended sought therefore hardship struggled
    rain rainy snow snowy storm stormy cold warm wind windy sunny sunshine fog foggy mist misty frost bleak
    whispered shouted smiled laughed wept cried sighed surely undoubtedly certainly obviously
    eldest oldest youngest firstborn favourite favorite
    ill illness sick sickness sickly healthy frail poor poverty penniless rich wealth wealthy prosperous respected
    famous popular hardworking devout descendant descendants today nowadays""".split()
)
_BLOOD = (
    "father mother parent son daughter child children brother sister sibling uncle aunt nephew niece cousin ancestor"
)
_WED = "husband wife widow widower spouse"
_KIN = rf"\b(?:(?:great|grand|step|half)[ -]?)*(?:{'|'.join(f'{_BLOOD} {_WED}'.split())})s?\b"
_KIN = re.compile(_KIN, re.I)
_TODAY = re.compile(r"\b(?:lives|still (?:has|have|keeps?|owns?|lives?|wears?|uses?)|today|nowadays)\b", re.I)
FAMILY = re.compile(r"\b(?:famil|relativ|remember|recall|handed down|tradition)", re.I)  # says whose word it is
DOUBT = "probabl likely perhaps possibl may might could seem appear suggest point apparent uncertain thought".split()
DOUBT = re.compile(rf"\b(?:{'|'.join(DOUBT)}|not certain)", re.I)
ABBREVIATED = set(
    """abt approx b bros c ca capt chas co col corp d dec dr esq etc feb fr ft gen geo gov hon jan jas jno jr lt m maj
    messrs mr mrs ms mt no nov oct p pp pres prof pvt rev robt saml sen sept sgt sq sr st supt thos vol wm""".split()
)


def spoken(text):
    """The words of a reading that the record itself has, without what an agent remarked in square brackets."""
    return re.sub(r" (?=[,.;:])", "", " ".join(REMARK.sub(" ", text).split()))


def under(tree, sentence):
    """What a sentence rests on, as words to look in."""
    claims = [claim for claim in tree["claims"] if claim["id"] in set(sentence["claims"])]
    read = [dict(row, where="") for row in sentence["readings"]]
    rows = [row for claim in claims for row in claim["evidence"]] + read
    sources = {source["id"]: source for source in tree["sources"]}
    people = {key for claim in claims for key in (claim["person"], claim.get("other"))}
    called = [name for p in tree["people"] if p["id"] in people for name in (p["name"], *p["aliases"])]
    says = [row["says"] for row in rows]
    judged = [claim.get(field) or "" for claim in claims for field in ("summary", "date", "place")]
    keys = [*(row["source"] for row in rows), sentence.get("picture")]  # a caption has the name of its picture too
    cited = [sources[key]["citation"] for key in dict.fromkeys(keys) if key in sources]
    where = [row["where"] for row in rows]
    return Ground(
        says=[spoken(words) for words in says],
        told=[*says, *judged],
        cited=[*cited, *where],
        names=set(fold(" ".join([*says, *judged, *cited, *where, *called])).split()),
        things={len(claims), len(read), len(claims) + len(read), len(people) if len(claims) > 1 else 0},
        records=len({T.origins(tree).get(row["source"]) for row in rows}),
        kinds={claim["kind"] for claim in claims},
    )


def _whole_years(text):
    """1861-71 as 1861-1871, and 1731/2 as 1731/1732."""

    def whole(found):
        start, last, mark, end = found.groups()
        return f"{start}{last}{mark}{(start + last)[: 4 - len(end)]}{end}"

    return _SHORT_YEAR.sub(whole, text)


def numbers(text):
    """Every number in the words, in figures or not: (its start, its end, what it is, whether it only gives a place in
    an order)."""
    found, parts, start, end = [], [], 0, 0

    def close():
        if parts:
            found.append((start, end, _value(parts), parts[-1] in ORDINAL))
            parts.clear()

    for word in _COUNTED.finditer(text):
        said = word[0].casefold()
        if said[0].isdigit():
            close()
            found.append((*word.span(), int(said.replace(",", "")), False))
            continue
        if said not in SMALL and said not in TENS and said not in MANY and said not in ORDINAL:
            continue
        between = text[end : word.start()]
        if parts and not (_JOINED.fullmatch(between) and _goes_on(parts, said, between)):
            close()
        start, end = (start if parts else word.start()), word.end()
        parts.append(said)
    close()
    return found


def _goes_on(parts, word, between):
    """Whether this word belongs to the number that has begun: "sixty five", "two hundred and ten", not "two three"."""
    last = parts[-1]
    if word in MANY:
        return last not in ORDINAL
    unit = SMALL.get(word, ORDINAL.get(word, 99)) < 10
    return last in ("hundred", "thousand") or (last in TENS and unit and "and" not in between)


def _value(parts):
    total, part = 0, 0
    for word in parts:
        if word == "thousand":
            total, part = total + (part or 1) * 1000, 0
        elif word in MANY:
            part = (part or 1) * MANY[word]
        else:
            part += SMALL.get(word, TENS.get(word, ORDINAL.get(word, 0)))
    return total + part


def _values(texts):
    return {value for text in texts for *_, value, _ in numbers(_whole_years(text))}


def _dating(citation):
    """The name of a record without what does not date it: a page, the day of a visit and the years it covers."""
    return _SPAN.sub(" ", _ENTRY.sub(" ", dates.unvisited(citation)))


def _exactly(text, year):
    """Whether these words give the year itself, and not "about" it or a time that only begins or ends with it."""
    found = dates.read(dates.split(text)[0])
    if found:
        return found.first == found.last == year
    return dates.as_said(text, str(year)) == str(year)


def _rough(text, year):
    near = rf"\b(?:before|after|by|until|since|between|early|late)\b[^.;]{{0,24}}{year}|{year}s? or\b|\bor {year}"
    return dates.as_said(text, str(year)) != str(year) or bool(re.search(near, text, re.I))


def refused(text, ground):
    """What the sentence says that nothing under it holds, one line for each, the words themselves first."""
    return _looked_up(text, ground)[0]


def counted(text, ground):
    """The numbers in it that no record gives and that are right only as the years between two dates."""
    return _looked_up(text, ground)[1]


def _looked_up(text, ground):
    whole = " ".join([*ground.cited, *ground.says]).casefold()
    for called in (_ENTRY, _MARK):  # letter for letter, and not as the start of a longer one
        text = called.sub(
            lambda m: " " * len(m[0]) if re.search(rf"\b{re.escape(m[0].casefold())}\b", whole) else m[0], text
        )
    text = _whole_years(text)
    held, named = _values(ground.told), list(map(_dating, ground.cited))
    years = {n for n in (*held, *_values(named)) if 1000 <= n < 2100}
    found, plain, between = _days(text, ground), text, []
    for decade in _DECADE.finditer(text):
        span = dates.read(decade[0])
        if not any(span.first <= year <= span.last for year in years):
            found.append(f"'{decade[0]}': nothing under it has a year in that time")
        plain = plain.replace(decade[0], " " * len(decade[0]))
    known = set().union(*(_written(_in_english(name)) for name in named))  # a newspaper is known by its day
    plain = _DAY.sub(lambda day: " " * len(day[0]) if _written(day[0]) <= known else day[0], plain)
    for start, end, value, order in numbers(plain):
        said = plain[start:end]
        if 1000 <= value < 2100 and value in years:
            texts = [words for words in map(_whole_years, (*ground.told, *named)) if str(value) in words]
            if not any(_exactly(words, value) for words in texts) and not _rough(text, value):
                found.append(
                    f"'{said}': the record is not that exact. Write it as it stands there, such as about {said}"
                )
        elif value not in held and not _counts(plain, start, end, value, order, years, ground):
            pairs = _between(plain, start, end, value, years)
            if pairs:
                between.append(f"'{said}': no record gives this number. It was counted from {' or '.join(pairs)}")
            else:
                found.append(f"'{said}': nothing under it has that number")
    return found + _quotations(text, ground), between


def _counts(text, start, end, value, order, years, ground):
    """Whether a number that no record gives counts what is cited."""
    said, rest = text[start:end].casefold(), text[end:]
    if said in ("one", "first"):
        return True
    if order and re.match(r"[\s-]+century\b", rest):
        return any((year - 1) // 100 + 1 == value for year in years)
    if value > 1 and (value in ground.things or (order and value <= max(ground.things))):
        return True
    if _RECORDS.match(rest):
        return value == ground.records
    return False


def _between(text, start, end, value, years):
    """The dates that lie as many years apart as this number says, where it is one of years or an age."""
    if not (_YEARS.match(text[end:]) or _AGED.search(text[:start])):
        return []
    years = sorted(years)
    return [f"{early} and {late}" for early in years for late in years if late - early in (value, value + 1)]


def _in_english(text):
    """The words with every month as its English name in full, whichever way it is written."""
    words = []
    for word in re.findall(r"\w+|\W+", dates._spaced(text)):
        word = dates._ELSEWHERE.get(word, word)
        full = next((name for name in dates.MONTH_NAMES if name.startswith(word)), "") if word in dates.MONTHS else ""
        words.append(full.title() or word)
    return re.sub(r"(?<=[a-z])\.(?= )", "", "".join(words))


def _written(text):
    """(day, month) for every day that is written out in the words."""
    pairs = ((m[1] or m[4], m[2] or m[3]) for m in _DAY.finditer(text))
    return {(int(day), month) for day, month in pairs}


def _days(text, ground):
    """Months, and days of a month, that nothing under the sentence gives."""
    texts = [_in_english(held) for held in (*ground.told, *ground.cited)]
    figures = [found for held in (*ground.told, *ground.cited) for found in days_in(held)]
    names = [name.title() for name in dates.MONTH_NAMES]
    months = {m for held in texts for m in _MONTH.findall(held)} | {names[month - 1] for _, month, _ in figures}
    pairs = set().union(*map(_written, texts)) | {(day, names[month - 1]) for _, month, day in figures if day}
    found = []
    for month in _MONTH.finditer(text):
        plain = month[0] in ("May", "March") and not (
            _DATING.search(text[: month.start()]) or re.match(r",? \d", text[month.end() :])
        )
        if month[0] not in months and not plain and month[0].casefold() not in ground.names:
            found.append(f"'{month[0]}': nothing under it has that month")
    held = _values(ground.told)
    for day, month in sorted(_written(text) - pairs):
        if month in months and day in held:
            found.append(f"'{day} {month}': the day and the month are of two dates under it")
    return found


def _joined(text):
    return fold(text).replace(" ", "")


def _quotations(text, ground):
    """Words in quotation marks that no record under the sentence has. Left out words are shown with dots."""
    held, found = [_joined(words) for words in (*ground.says, *ground.cited)], []
    for quote in _QUOTED.finditer(text):
        words = next(filter(None, quote.groups()))
        parts = [part for part in map(_joined, re.split(r"\.{3}|\u2026|\[[^]]*\]", words)) if part]
        if not all(any(part in record for record in held) for part in parts):
            found.append(f"'{words}': no record under it has these words. Copy them as they stand there")
    return found


def _bears(word, held):
    """Whether a name stands under the sentence, as it is, as "the Quills", or in another alphabet."""
    if word in held or (word[-1:] == "s" and (word[:-1] in held or word[:-2] in held)):
        return True
    others = [other for other in held if foreign(other)] if not foreign(word) else held
    return any(same(word, other[: len(other) - cut]) for other in others for cut in (0, 1, 2) if len(other) - cut > 2)


def unnamed(text, ground, ordinary=frozenset()):
    """The names in a sentence that nothing under it holds. `ordinary` has words that are written small elsewhere."""
    found = []
    text = _QUOTED.sub(lambda m: "\u201c" + " " * (len(m[0]) - 1), text)
    for word in re.finditer(r"[^\W\d_]+", text):
        bare = fold(word[0])
        if not word[0][0].isupper() or bare in ORDINARY or _MONTH.fullmatch(word[0]) or _bears(bare, ground.names):
            continue
        if bare in ordinary and _OPENS.search(text[: word.start()]):
            continue
        found.append(word[0])
    return list(dict.fromkeys(found))


def added(text, ground):
    """Words for a feeling, a reason, the weather or somebody's condition that nothing under the sentence has."""
    plain = _QUOTED.sub(" ", text)
    return [word for word in dict.fromkeys(fold(plain).split()) if word in ADDED and word not in ground.names]


def kinship(text, ground):
    """Words such as "great-grandfather" that no link under the sentence carries, nor the record's own words."""
    held = {fold(word).rstrip("s") for words in (*ground.says, *ground.cited) for word in _KIN.findall(words)}
    if ground.kinds & {"parent", "sibling"}:
        return []
    wed = _WED.split() if "marriage" in ground.kinds else ()
    found = dict.fromkeys(_KIN.findall(_QUOTED.sub(" ", text)))
    return [word for word in found if fold(word).rstrip("s") not in held.union(wed)]


def of_today(text):
    """The words by which a sentence may speak of a relative who is living, such as "granddaughter" and "still has"."""
    text = _QUOTED.sub(" ", text)
    kin, today = _KIN.search(text), _TODAY.search(text)
    return [kin[0], today[0]] if kin and today else []


def not_one(text):
    """Why this is not one sentence, or "" where it is."""
    if not text.strip():
        return "is empty"
    if "\n" in text.strip():
        return "holds a line break"
    plain = _QUOTED.sub(lambda m: "\u201c" + "x" * (len(m[0]) - 2) + "\u201d", text.strip())
    if not re.search(r"[.!?][\u201d\u2019)]*$", plain) and not re.search(r"[.!?]['\"\u2019\u201d)]*$", text.strip()):
        return "does not end as a sentence does"
    for end in re.finditer(r"(\w*)[.!?][\u201d\u2019)]*\s+(?=[\u201c(]?[^\W\d_a-z])", plain):
        if not (len(end[1]) == 1 or end[1].casefold() in ABBREVIATED):
            return "is more than one sentence. Give each its own place, with what it rests on"
    return ""
