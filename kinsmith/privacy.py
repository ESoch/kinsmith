"""Everything that leaves the case goes through here: what is hidden, what is held back, what is never sent."""

import re
import unicodedata
from bisect import bisect_left, bisect_right
from datetime import date
from itertools import accumulate
from urllib.parse import unquote, unquote_plus

from . import tree as T
from .alphabets import foreign, run_together, same
from .case import Refused, fold, require
from .dates import ANY_YEAR, DATE_WORDS, FIGURES, MONTH_NAMES, at_latest, unvisited
from .spellings import mentions

WITHHELD = "Left out: this mentions a living person"
PARTLY = "Some of what was read is left out of this copy, because it may name people who are living."
UNNAMED = "Name withheld"
SOMEONE = "[someone living]"  # in place of a name, where the rest has to be read
STANDS_FOR = f"{SOMEONE} stands for a name. If it stands in a file's name, tree.json has that under the ID."

PARTICLES = {"of", "the", "de", "del", "da", "di", "du", "van", "von", "der", "den", "la", "le", "y", "and"}
SUFFIXES = {"jr", "sr", "ii", "iii", "iv"}
YOUNGER = "|".join([*sorted(SUFFIXES), "junior", "senior"])  # behind a name, these say which of two bears it
AGENT = re.compile(r"\b(researcher|reviewer) \d+\b")
# What a file or a form writes where it has no name, and the words that only say who such a person is to another
NO_NAME = {"living", "unknown", "private", "infant", "baby", "stillborn", "nn"}
BESIDE_NO_NAME = set("person child son daughter boy girl male female mother father wife husband".split())
# With one of these, what stands as a dead person's name may be that of somebody living: "Mrs Corin Quill"
OF_ANOTHER = BESIDE_NO_NAME | set("mrs mme madame frau wid widow widower veuve witwe relict brother sister".split())
OF_ANOTHER |= set("aunt uncle niece nephew cousin grandmother grandfather grandson granddaughter".split())
OF_ANOTHER |= {"of", "and", "or", "to", "with"}
# Common English short names, each line one first name. Only ever matched together with a surname.
SHORT = """elizabeth eliza liz lizzie beth betty bess libby elsie
margaret maggie meg peggy marge madge greta
william bill billy will willie liam
robert rob robbie bob bobby bert
richard rick richie dick
john jack johnny
james jim jimmy jamie
mary molly polly may mamie
catherine katherine kathryn kate katie kathy cathy kit kitty
patricia pat patty trish tricia
dorothy dot dolly dora
frances fran fanny frankie
francis frank frankie fran
anthony tony
edward ed eddie ted teddy ned
thomas tom tommy
michael mike mick mickey
charles charlie chas chuck
ann anne anna annie nan nancy
susan susannah sue susie
jennifer jen jenny
deborah deb debbie
rebecca becky
samantha sam sammy
samuel sam sammy
daniel dan danny
joseph joe joey
david dave davy
alexander alex sandy alec
victoria vicky
christine christina chris chrissie tina
christopher chris kit
nicholas nick nicky
stephen steven steve stevie
theresa teresa tess terry
henry harry hal hank
helen eleanor nell nellie ellie nora
sarah sally sadie
andrew andy drew
matthew matt
benjamin ben benny
peter pete
frederick fred freddie
albert al bert bertie
alfred alf fred
arthur art artie
walter walt wally
gertrude gertie trudy
florence flo florrie
harriet hattie
isabella isabel bella belle izzy
winifred winnie freda"""
# Short names that are also words which follow a surname in a search: "Quillfeather will 1850".
ORDINARY = {"will", "bill", "may", "art", "kit", "dot", "pat"}
_MONTH_NAME = rf"\b({'|'.join(MONTH_NAMES)}|jan|feb|mar|apr|jun|jul|aug|sept|sep|oct|nov|dec)\b"
_MONTH = rf"{_MONTH_NAME}\.?"
_ROMAN = "i ii iii iv v vi vii viii ix x xi xii".split()
_ORDINAL = r"(?:st|nd|rd|th)?"
# The years a list covers. One with no end runs to this year.
_YEAR = rf"(?<!\d)({FIGURES})s?"
_COVERS = re.compile(
    rf"{_YEAR}\s*(?:[-\u2010-\u2015\u2212]|\bto\b|\bthrough\b|\buntil\b)\s*(?:the )?"
    rf"(?:((?:1\d{{3}}|20\d\d)s?(?!\d))|(?:current|present|now|today|date)\b|(?=[\],;.\"]|$))"
    rf"|\bsince {_YEAR}|{_YEAR}(?:\+|\s*onwards?\b)"
)
_GIVEN = re.compile(r"(?<!\d)(?:1[5-9]\d\d|20\d\d)(?!\d)")  # a year, and not an entry or a page
_LIST = re.compile(r"\b(?:index|indexes|indices|databases?)\b")
# "Silas Quill, b. 3 March 1860": a letter by itself, the two words before it, and the date or the place behind it
_LETTER = re.compile(r"(?<![^\W_])(?<!['\u2019])[^\W\d_](?![^\W_])\.?")
_BEFORE = re.compile(r"(?:(?<![^\W_])([^\W\d_]+)[\s+_-]+)?(?<![^\W_])([^\W\d_]{2,})(?:[^\w&=/#?']|_)+$")
_GAP = r"[\s.,:&+_/()\[\]?~-]*"
_PART = rf"(?:\d{{1,2}}{_ORDINAL}|[ivx]{{1,4}}|[bcdm]|on|{'|'.join(sorted(DATE_WORDS))})(?![^\W_])"
_DATED = re.compile(rf"{_GAP}(?:{_PART}{_GAP}){{0,5}}(?:(?<!\d)({FIGURES})(?!\d)|{_MONTH_NAME})", re.I)
_PLACED = re.compile(rf"\s*([^\W\d_]{{2,}}|{re.escape(SOMEONE)})")
_BEGINS = set("bcdmfgn\u0440")  # born, circa, died, married; f, g and n in other languages, and the last in Russian
_SAID = {"in", "at", "near", "to", "age", "aged", "young", "unmarried", "unm", SOMEONE}  # "d. aged 70", "m. to Odile"
_PUBLISHER = re.compile(r"\b(?:inc|ltd|llc)\b\.?,? *(?:19|20)\d\d(?!\d)")  # the year it was put online


def _beside(words, parts):
    """Whether these name words stand together in the words, whichever alphabet each is written in."""
    return any(
        all(same(part, words[n + i]) for i, part in enumerate(parts)) for n in range(len(words) - len(parts) + 1)
    )


def _across(words, phrases):
    """Whether a name in one alphabet stands in words written in another."""
    if not any(map(foreign, words)):  # then only a name held in another alphabet can be found this way
        phrases = filter(foreign, phrases)
    return any(_beside(words, phrase.split()) for phrase in phrases)


class _Dead:
    """The names the dead bore, found in whichever alphabet each is written in.

    `words` are those of the living that may be asked about, so that each pair is compared once.
    """

    def __init__(self, names, shared, words):
        self.shared, self.starting = shared, {}
        for name in names:
            self.starting.setdefault(name[0] if name else "", []).append(name)
        self.twins = {}  # {a word: the same name in another alphabet}
        theirs = {word for name in names for word in name} | shared
        for ones, others in ((words, theirs), (theirs, words)):
            latin = [word for word in others if not foreign(word)]
            for one, other in ((one, other) for one in filter(foreign, ones) for other in latin if same(one, other)):
                self.twins.setdefault(one, {one}).add(other)
                self.twins.setdefault(other, {other}).add(one)

    def _ways(self, word):
        return self.twins.get(word, {word})

    def bore(self, word):
        return not self.shared.isdisjoint(self._ways(word))

    def bore_all(self, words):
        """Whether one of them was called this from the first word to the last."""
        names = (name for way in self._ways(words[0]) for name in self.starting.get(way, ()))
        return any(
            len(name) == len(words) and all(w in self._ways(word) for word, w in zip(words, name)) for name in names
        )


def living_people(tree, alive=None):
    """Those who may be living, under every name they have had."""
    alive = T.living(tree) if alive is None else alive
    return [dict(p, aliases=[*p["aliases"], *p.get("was", [])]) for p in tree["people"] if p["id"] in alive]


def remember(row, name=None, aliases=None):
    """Keep the names a change would throw away. They are never shown; they are only used for hiding."""
    kept = [name or row["name"], *(row["aliases"] if aliases is None else aliases)]
    lost = [n for n in (row["name"], *row["aliases"]) if n not in kept]
    if lost:
        row["was"] = list(dict.fromkeys([*row.get("was", []), *lost]))


def visible(text):
    return text if text.isascii() else "".join(c for c in text if unicodedata.category(c) != "Cf")


def _decoded(text):
    """Words or an address, as given and as they read once every encoding is undone.

    Each comes as a reader sees it and, if characters that cannot be seen split any words, as that leaves them.
    """
    forms = [unquote(str(text)), str(text)]
    for codec in ("utf-8", "latin-1"):
        plain = str(text)
        for _ in range(5):
            plain = unquote_plus(plain, encoding=codec, errors="replace")
        forms.append(plain)
    return dict.fromkeys(x for form in dict.fromkeys(forms) for x in (visible(form), form))


def _unlabelled(text):
    """An address without its parameters' names, which are no words of the search."""
    return re.sub(r"[?&;#][^=&;#?/]*=", " ", text)


def _forms(text):
    forms = _decoded(text)
    return dict.fromkeys([*forms, *map(_unlabelled, forms)])


def _events(text, firsts=None):
    """Where a letter stands for "born", "died" or the like, and is no initial: (its start, its end, that of the date).

    A date or a place comes after it, and what comes before it has to agree: a surname with a capital where the letter
    has none, "Quill, b. 1860", or the first name of somebody dead, "SILAS QUILL, D. 1930". `firsts` holds those. Else,
    as in "QUILL, B. 1860", the year has to be one before anybody living was born. So it is for all that is sent, where
    `firsts` is None: "Quill z 1949" can be a search for Zephyrine.
    """
    for letter in _LETTER.finditer(text):
        start, end = letter.span()
        before = _BEFORE.search(text[max(0, start - 80) : start])
        if not before or letter[0][0].lower() not in _BEGINS:
            continue
        rest, (first, surname) = text[end : end + 80], before.groups()
        when, small = _DATED.match(rest), letter[0].islower()
        year = when and when[1]
        if firsts is not None and small and not surname[0].islower():
            where = _PLACED.match(rest) if letter[0].endswith(".") else None
            if where and (where[1][0].isupper() or where[1] in _SAID):
                when = when or where
        elif not (firsts and first and fold(first) in firsts):
            alone = year and re.match(r"\s*(?:[^\w\s+-]|$)", rest[when.end() :])
            when = when if alone and letter[0][0].lower() in "bcdm" and not T.recent(int(year)) else None
        if when:
            yield start, end, end + when.end()


def _eventless(text, firsts=None):
    """The text to look for an initial behind a surname in: with "0" for "b." and the like."""
    for start, end, _ in reversed([*_events(text, firsts)]):
        text = f"{text[:start]} 0 {text[end:]}"
    return text


def _readings(text):
    """{the words of each form: that form}. Where two have the same words, the one with more encoding undone."""
    return {fold(form): form for form in _forms(text)}


def _words(text):
    return next(iter(_readings(text))).split()


def _plain(name):
    """The words of a name without what follows a comma, or Jr and the like."""
    return [w for w in _words(str(name).split(",")[0]) if w not in SUFFIXES]


def _own(name):
    """The words that are someone's own name, without "of" somebody or somebody's."""
    words = _words(name)
    words = words[: words.index("of")] if "of" in words else words
    return [w for w, after in zip(words, [*words[1:], ""]) if "s" not in (w, after)]


def _borne(name):
    """A dead person's whole name as a text may write it, or "" if it may say who somebody else is.

    What follows a comma or a bracket is no part of it, save "Jr." and the like.
    """
    whole = re.match(rf"[^,(]*(?:, (?:{YOUNGER})\b\.?)?", " ".join(_line(name).split()))[0].strip()
    words, two = fold(whole).split(), r"[&/+;:=]|['\u2019]s\b| [-\u2010-\u2015] "
    return whole if len(words) > 1 and OF_ANOTHER.isdisjoint(words) and not re.search(two, whole) else ""


def _line(text):
    return unicodedata.normalize("NFC", str(text)).casefold()


def _standing(names):
    """A pattern for any of these names where it stands whole. "Bram Quill III" is not Bram Quill."""
    either = "|".join(r"\s+".join(map(re.escape, name.split())) for name in sorted(names, key=len, reverse=True))
    return rf"(?<![\w'\u2019-])(?:{either})(?!-|\w|['\u2019](?!s\b)|,?\s+(?:{YOUNGER})\b)"


def _turn(low, high, before):
    """The last place where it is so and the first where it is not, halving what is between."""
    while high - low > 1:
        middle = (low + high) // 2
        low, high = (middle, high) if before(middle) else (low, middle)
    return low, high


def _real(name):
    """(what of this is somebody's name, whether something else stood where a name was missing)."""
    if fold(str(name)) in ("name not given", "name withheld"):
        return "", True
    words = str(name).split()
    bare = ["".join(c for c in word.casefold() if c.isalnum()) for word in words]
    if not any(not b or b in NO_NAME for b in bare):
        return str(name), False
    return " ".join(w for w, b in zip(words, bare) if b and b not in NO_NAME | BESIDE_NO_NAME), True


def _dating(citation, this_year=None):
    """(the citation without years that say nothing about the record, whether that leaves a list with no year at all).

    Those are the day somebody looked and, for an index or a database, its publisher's year and the years it covers.
    A list that starts within living memory holds only recent records, so its years stay.
    """
    text = unvisited(citation)
    is_list = bool(_LIST.search(text))

    def covered(found):
        start, end = next(filter(None, (found[1], found[3], found[4]))), found[2]
        before = found.string[: found.start()]
        lived = before.count("(") > before.count(")")  # Edith Quill (1912-2005): the years of a life
        if is_list and not lived and not T.recent(int(start), this_year):
            return " "
        return found[0] if end else f"{start} {this_year or date.today().year}"

    text = _COVERS.sub(covered, text)
    if is_list:
        text = _PUBLISHER.sub(" ", text)
    return text, is_list and not _GIVEN.search(re.sub(r"https?://\S+", " ", text))


def _short(first):
    """The other names someone with this first name may go by."""
    rows = [line.split() for line in SHORT.splitlines()]
    return {word for row in rows if first in row for word in row} - {first}


def _dates(text):
    """(year, month, day) for every way a day or a month is commonly written. A two-figure year stays small."""
    text, found = text.casefold(), []

    def add(year, month, day=None):
        month = int(month)
        if 1 <= month <= 12 and (day is None or 1 <= int(day) <= 31):
            found.append((int(year), month, None if day is None else int(day)))

    def month_of(word):
        return next(n for n, month in enumerate(MONTH_NAMES, 1) if month.startswith(word[:3]))

    for year, month, day in re.findall(r"(?<!\d)(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?!\d)", text):
        add(year, month, day)
    for one, two, year in re.findall(r"(?<!\d)(\d{1,2}) ?[-/.] ?(\d{1,2}) ?[-/.] ?(\d{4}|\d{2})(?!\d)", text):
        add(year, two, one)
        add(year, one, two)
    for day, month, year in re.findall(
        rf"(?<!\d)(\d{{1,2}}){_ORDINAL}[ .-]*(?:day )?(?:of )?{_MONTH}[ .,-]*(\d{{4}}|\d{{2}})(?!\d)", text
    ):
        add(year, month_of(month), day)
    for month, day, year in re.findall(rf"{_MONTH}[ .-]*(\d{{1,2}}){_ORDINAL}[ .,-]+(\d{{4}})", text):
        add(year, month_of(month), day)
    for month, year in re.findall(rf"(?<!\d )(?<!\d){_MONTH}[ .,-]*(?:of )?(\d{{4}})", text):
        add(year, month_of(month))
    for day, month, year in re.findall(r"(?<!\d)(\d{1,2})[ ./-]+([ivx]{1,4})[ ./-]+(\d{4})", text):
        if month in _ROMAN:
            add(year, _ROMAN.index(month) + 1, day)
    return found


def _same_date(written, held):
    """Whether a date in a text could be this one. A part that either leaves out matches."""
    year, month, day = written
    years = held[0] % 100 if year < 100 else held[0]
    return year == years and month == held[1] and (day is None or held[2] is None or day == held[2])


class Hidden:
    """Spots any text that mentions a living person. It errs on the side of leaving text out.

    With `namesakes`, a first name that someone dead also bears is not enough on its own, and nor is a living
    person's whole name where it stands inside the whole name of somebody dead.
    """

    def __init__(self, living, others, dates=(), agents=(), namesakes=False):
        shared = {w for name in others for w in _words(name)}
        if namesakes:  # only someone's own name makes a namesake, not "mother of" the living person
            shared = {w for name in others for w in _own(name)}
        self.full, self.words, self.listed, self.days = set(), set(), set(), []
        names = [n for person in living for n in (person["name"], *person["aliases"], *person.get("was", []))]
        self.borne = {word for name in names for word in _words(name)}
        dead = _Dead([_words(name) for name in others], shared, self.borne.union(*map(_short, self.borne)))
        for name in names:
            self._name(name, dead, namesakes)
        if namesakes:  # nor is a whole name that someone dead bore, whichever way round it is written
            phrases = map(str.split, self.full)
            self.full = {" ".join(w) for w in phrases if not (dead.bore_all(w) or dead.bore_all(w[::-1]))}
        self.behind = {phrase for phrase in self.full if re.search(r" [^\W\d_]$", phrase)}  # "quill b", for "B. Quill"
        self.full -= self.behind
        self.firsts = {w[0] for w in map(_words, others) if len(w) > 1} - OF_ANOTHER - PARTICLES
        self.whole = [parts for parts in map(str.split, self.full) if len(parts) > 1 and min(map(len, parts)) > 1]
        self.dead = {name: fold(name) for name in map(_borne, others) if name} if namesakes else {}
        for value in dates:
            self.days += _dates(str(value))
            for part in (str(value), str(value).split(",")[0]):
                words = _words(part)
                if len(words) > 1 and any(c.isdigit() for c in part):
                    self.full.add(" ".join(words))
        self.agents, self.numbered = set(), agents is not None
        self.hide_agents(agents or ())

    def hide_agents(self, agents):
        self.agents |= {" ".join(_words(a)) for a in agents if any(not c.isalpha() for c in a)}

    def _name(self, name, dead, namesakes):
        kept, stood_in = _real(name)
        words = _words(kept)
        if not words:
            return
        if stood_in and len(words) < 2:
            # "Living Quill": a surname, or a first name, with nothing beside it. Not if somebody dead bears it too
            for word in words:
                self._surname(word, dead)
            if len(_words(name)) > 1:  # "? Quill" reads as the surname alone, which is not the whole of a name
                self.full.add(" ".join(_words(name)))
            return
        self.full.add(" ".join(words))
        plain = _plain(kept)
        if len(plain) < 2:
            self.words.update(plain)
            for word in plain:
                self._surname(word, dead)
            return
        *given, last = plain
        for first in [w for w in given if w not in PARTICLES]:
            self.full.update({f"{first} {last}", f"{last} {first}", f"{first[0]} {last}"})
            self.full.update(f"{other} {last}" for other in _short(first))
            self.listed.add(f"{last}, {first[0]}.")
            if len(first) > 1 and not (namesakes and dead.bore(first)):
                self.words.add(first)
        self._surname(last, dead)

    def _surname(self, name, dead):
        """It is hidden, and so are all who bear it, "the Quills". None of it that somebody dead bore."""
        if not dead.bore(name):
            many = name + ("es" if name.endswith(("s", "x", "z", "ch", "sh")) else "s")
            self.words.update(word for word in (name, many) if not dead.bore(word))

    def _spelled(self, words, phrases):
        text, joined = f" {' '.join(words)} ", "".join(words)
        for phrase in phrases:
            squeezed = phrase.replace(" ", "")
            initial = " " in phrase and any(len(word) == 1 for word in phrase.split())  # "i quill" is in "odi quill"
            whole = " " in phrase and not initial
            if f" {phrase} " in text or (whole and len(squeezed) >= 6 and squeezed in joined):
                return True
            if squeezed and not squeezed.isascii() and squeezed in joined and not (initial and foreign(squeezed)):
                return True
        return _across(words, phrases)

    def name(self, value):
        """A dead person's own name: only a living person's whole name counts, or "mother of" and "'s" with one."""
        named = any(self._names(line.split(), form) for line, form in _readings(value).items())
        return UNNAMED if named or self._behind(value) else value

    def _names(self, words, form):
        of = words[words.index("of") + 1 :] if "of" in words else []
        owners = [first for first, after in zip(words, words[1:]) if after == "s"]
        named = any(same(a, b) for a in self.words for b in (*of, *owners))
        return named or self._alone(words, form, self.full, self._spelled)

    def _alone(self, words, form, phrases, found):
        """Whether one of these names is found, and not only inside the whole name of somebody dead."""
        if not found(words, phrases):
            return False
        text, line = " ".join(words), _line(form)
        dead = [name for name, folded in self.dead.items() if folded in text]
        if not dead:
            return True
        one = _standing(dead)  # and no name goes from one of the dead to the next in a list
        line = re.sub(rf"({one})(?=[^\S\n]*[\n,;.:]\s*{one})", r"\1 0", line)
        for phrase in phrases:
            if found(words, [phrase]):
                inside = [name for name in dead if found(self.dead[name].split(), [phrase])]
                if found(fold(re.sub(_standing(inside), " 0 ", line) if inside else line).split(), [phrase]):
                    return True
        return False

    def part(self, value):
        """The text with only what names somebody living left out, for a reviewer, who has to see all the rest."""
        text = fold(value)
        dead = [name for name, folded in self.dead.items() if folded in text]
        whole = _standing(dead) if dead else r"(?!)"  # one piece, so that no cut goes through it
        rest, done = re.findall(rf"{whole}|\w+|\W", value, re.IGNORECASE), []
        for start, _, end in reversed([*_events(value, self.firsts)]):  # "b. 1860" is one piece too
            ends = [*accumulate(map(len, rest))]
            first, last = bisect_right(ends, start), bisect_left(ends, end)
            rest[first : last + 1] = ["".join(rest[first : last + 1])]

        def names(pieces):
            return self.text("".join(pieces)) != "".join(pieces)

        def theirs(piece):
            return fold(piece) in self.borne

        def others(piece):
            return bool(re.fullmatch(whole, piece, re.IGNORECASE))

        while rest:
            far = 1
            while far < len(rest) and not names(rest[:far]):
                far *= 2
            if not names(rest[:far]):
                break
            _, first = _turn(far // 2, min(far, len(rest)), lambda n, pieces=rest: not names(pieces[:n]))
            end = first
            while end + 1 < len(rest) and rest[end].isspace() and theirs(rest[end + 1]):
                end += 2  # a first name can be enough: the surname goes with it
            start = min(first - 1, _turn(0, end, lambda n, pieces=rest[:end]: names(pieces[n:]))[0])
            while start > 1 and rest[start - 1] == " " and theirs(rest[start - 2]):
                start -= 2
            cut = [n for n in range(start, end) if fold(rest[n]) and not others(rest[n])]
            if cut:  # "Odile Quill, Corin": the surname before the comma is Odile's, who is dead
                start, end = cut[0] if others(rest[start]) else start, cut[-1] + 1 if others(rest[end - 1]) else end
            event = re.match(r"[^\W\d_](?![^\W_])\W*(?=\w)", rest[start])  # of "b. 3 March 1961" the "b." can stay
            done += rest[:start]
            if event and not names([*done, event[0], SOMEONE]):
                done.append(event[0])
            done, rest = [*done, SOMEONE], rest[end:]
        return WITHHELD if names(done + rest) else "".join(done + rest)

    def text(self, value):
        said = any(self._mentions(line.split(), form) for line, form in _readings(value).items())
        said = said or self._behind(value, self.listed) or any(map(self._dated, _forms(value)))
        addresses = (run for run in str(value).split() if any(c in run for c in "/=%"))
        return WITHHELD if said or any(map(self._addressed, addresses)) else value

    def _addressed(self, address):
        """Whether an address holds a whole name, in any order, whatever stands between, or joined."""
        return any(
            self._alone(line.split(), form, self.whole, self._anywhere) for line, form in _readings(address).items()
        )

    @staticmethod
    def _anywhere(words, names):
        joined = "".join(words)
        return len(words) > 1 and any(
            all(any(same(part, word) for word in words) for part in parts) or run_together(parts[0], parts[-1], joined)
            for parts in names
        )

    def _mentions(self, words, form):
        if self._spelled(words, self.words | self.agents) or self._alone(words, form, self.full, self._spelled):
            return True
        return self.numbered and bool(AGENT.search(" ".join(words)))

    def _behind(self, value, listed=()):
        """Whether an initial stands behind a surname: "Quill, B." and "Quill B", but not "Quill, b. 1860"."""
        for told in (_eventless(form, self.firsts) for form in _decoded(value)):
            for form in dict.fromkeys((told, _unlabelled(told))):
                text = form.casefold()
                if any(entry in text for entry in listed):
                    return True
                if self._alone(fold(form).split(), form, self.behind, self._spelled):
                    return True
                found = [fold(" ".join(pair)).split() for pair in re.findall(r"([^\s,]+),? *(\w)\.", text)]
                if any(_across(pair, map(fold, listed)) for pair in found):  # the same in another alphabet
                    return True
        return False

    def _dated(self, text):
        """Whether a date of somebody living stands in it."""
        return any(_same_date(written, held) for written in _dates(text) for held in self.days)


def _filter(tree, alive, agents=(), namesakes=False):
    people = [p for p in tree["people"] if p["id"] in alive]
    dates = [p.get(k) for p in people for k in ("born", "died") if p.get(k)]
    dates += [c["date"] for c in tree["claims"] if c.get("date") and alive & {c["person"], c.get("other")}]
    others = [n for p in tree["people"] if p["id"] not in alive for n in [p["name"], *p["aliases"]]]
    return Hidden(people, others, dates, agents, namesakes)


def for_brief(tree):
    """For an agent's brief: hide whoever nobody researches. The people being researched keep their names."""
    return _filter(tree, T.living(tree), agents=None, namesakes=True)


def reworded(tree, hidden):
    """The tree with whoever is hidden taken out of its words, for a brief. IDs and ratings stay.

    The words are a claim's summary and the reason it was judged by, and a source's citation: an agent wrote those
    down, and a notice of a death names the children.
    """
    people = [
        dict(
            p,
            name=hidden.name(p["name"]),
            aliases=[a for a in p["aliases"] if hidden.text(a) == a],
            **{k: hidden.text(p[k]) for k in ("born", "died") if p.get(k)},
        )
        for p in tree["people"]
    ]
    claims = [dict(c, **{k: hidden.text(c[k]) for k in ("summary", "reason") if c.get(k)}) for c in tree["claims"]]
    sources = [dict(s, citation=hidden.text(s["citation"])) for s in tree["sources"]]
    only = {"only": hidden.text(tree["only"])} if tree.get("only") else {}
    return dict(tree, people=people, claims=claims, sources=sources, **only)


def unworded(row, hide):
    """A row of the search log or the tree, or all of a packet, with every text in it as `hide` leaves it.

    That is `Hidden.text`, which leaves out a text that names whoever is hidden, or `Hidden.part`, only the name.
    """
    if isinstance(row, str):
        return hide(row) if row else row
    if isinstance(row, list):
        return [unworded(part, hide) for part in row]
    return {key: unworded(part, hide) for key, part in row.items()} if isinstance(row, dict) else row


def retitled(title, hidden):
    """A question's title: a check quotes a claim, and the others only name people."""
    check = "Check: "
    return check + hidden.text(title[len(check) :]) if title.startswith(check) else hidden.name(title)


def cut(tree, shown):
    """What an agent is shown to judge or to put right: all of each text, but for the names a brief would hide."""
    return unworded(shown, for_brief(tree).part)


# Nothing that names the living is sent or kept as an address


def named(text, people):
    """The first of these people whom words or an address name, however they are encoded, or None."""
    known = []
    for person in people:
        real = map(_real, (person["name"], *person["aliases"]))
        names = [kept for kept, stood_in in real if kept and not (stood_in and len(kept.split()) < 2)]
        *given, last = names[0].split() if names else [""]
        # "Zeffie" as another name: a search writes that with the surname
        names += [f"{short} {last}" for short in names[1:] if given and len(short.split()) == 1]
        if names:
            known.append(dict(person, name=names[0], aliases=names[1:], row=person))
    for form in _decoded(text):
        found = mentions(form, known) or _called(form, known)
        if found:
            return found["row"]
    return None


def _called(text, people):
    """By an initial or a short name, together with the surname."""
    told, text = _unlabelled(_eventless(text)), _unlabelled(text)
    listed, words = told.casefold(), fold(text).split()
    line, joined = f" {' '.join(words)} ", "".join(words)
    # An initial may stand behind the surname. "Quill's mill" is not S. Quill's, nor "Quill a miller" about A. Quill
    behind = re.sub(r"['\u2019`]s\b|(?<=[\s+])a(?=[\s+]+[a-z])", " ", told)
    behind = f" {' '.join(fold(behind).split())} "
    for person in people:
        for name in (person["name"], *person["aliases"]):
            *given, last = _plain(name) or [""]
            for first in (w for w in given if w not in PARTICLES):
                if re.search(rf"\b{last}, *{first[0]}\b", listed) or f" {last} {first[0]} " in behind:
                    return person
                for other in (first[0], *_short(first)):
                    turned = other not in ORDINARY and len(other) > 1 and f" {last} {other} " in line
                    together = len(other) > 1 and len(other + last) >= 8 and other + last in joined
                    if turned or together or f" {other} {last} " in line:
                        return person
                    if _across(words, [f"{other} {last}"]) or _across(fold(told).split(), [f"{last} {other}"]):
                        return person
    return None


def namesakes(person, others):
    """Those of the others whom this person's own names would name too."""
    return [other for other in others if any(named(name, [other]) for name in (person["name"], *person["aliases"]))]


def refuse_living(tree, text, what="address", undone="sent", besides=()):
    """`besides` holds the IDs of those it may name, because it is known to be about somebody else."""
    living = living_people(tree)
    person = named(text, [p for p in living if p["id"] not in besides])
    if not person:
        return
    alive = {p["id"] for p in living}
    dead = named(text, [p for p in tree["people"] if p["id"] not in alive and namesakes(p, [person])])
    said = f"The {what} names {person['name']}, who may be living, so it was not {undone}. "
    if dead:  # to say that the living one has died must not be the only way on
        key = dead["id"]
        said += (
            f"If it is about {key}, the owner can open it in their own browser: nothing here can tell which of the "
            f"two is meant. ./kinsmith lookup {key} writes searches about {key} alone. "
        )
    raise Refused(f"{said}If they have died, record it first: ./kinsmith set {person['id']} --life deceased")


# What goes into the copy for relatives and the export


def tree_files(tree):
    """The family tree files among the sources. One names the living too, so it is never let through like a record."""
    return {s["id"] for s in tree["sources"] if str(s.get("file") or "").lower().endswith(".ged")}


def joined(words):
    *first, last = words
    return f"{', '.join(first)} and {last}" if first else last


class Screen:
    """One tree as outsiders may see it. `let` names the sources the owner has read and let through.

    What may not be said is "" in what it hands out, and `less` says that there was something.
    """

    def __init__(self, tree, let=(), agents=(), this_year=None):
        known = {s["id"] for s in tree["sources"]}
        missing = [key for key in let if key not in known]
        require(not missing, f"No source {', '.join(missing)}")
        self.let, self.year, self.files = set(let), this_year, tree_files(tree)
        self.living = T.living(tree, this_year)
        reviewers = {c["review"]["reviewer"] for c in tree["claims"] if c.get("review")}
        self.hidden = _filter(tree, self.living, {*agents, *reviewers})
        self.births = T.births(tree)
        self.died = {p["id"]: at_latest(p.get("died")) for p in tree["people"]}
        for then, now in zip(tree["people"], T.standing(tree)):
            if then.get("died") and not now.get("died"):  # that year was ruled out, so it can have been last year
                self.died[then["id"]] = this_year or date.today().year
        access = {}
        for claim in tree["claims"]:
            for row in claim["evidence"]:
                access.setdefault(row["source"], set()).add(row["access"])
        self.told = {key for key, how in access.items() if how == {"testimony"}}
        dating = {s["id"]: _dating(s["citation"], this_year) for s in tree["sources"]}
        self.dated = {key for key, (text, _) in dating.items() if self._new(text)}
        self.undated = {key for key, (_, unsaid) in dating.items() if unsaid} - self.let
        self.passages = {}  # what was held back: {which words: the sources that must be let through for them}
        self.unread = set()  # sources whose words are shown though nothing says whether they are recent

    def _new(self, text):
        years = ANY_YEAR.findall(str(text))
        return any(T.recent(int(year), self.year) for year in years)

    def _recent(self, claim):
        """Whether what a claim is about happened, or may have happened, in living memory."""
        year = at_latest(claim.get("date"))
        if year is None and claim.get("event") in ("death", "burial"):
            year = self.died.get(claim["person"])
        if year is not None:
            return T.recent(year, self.year)
        keys = [claim["person"]] + ([claim.get("other")] if claim["kind"] != "parent" else [])
        born = [self.births.get(key) for key in keys if key]
        return any(year is None or T.recent(year, self.year) for year in born)

    def _dates_itself(self, row):
        """Whether the record a reading quotes is itself recent, by its citation or by what it says."""
        return row["source"] in self.dated or self._new(row["says"]) or self._new(row.get("where"))

    def _shows(self, rows):
        """Note whose words go out without a year for the record. Where in it they stand can give one."""
        self.unread |= {r["source"] for r in rows if not _GIVEN.search(r.get("where") or "")} & self.undated

    def _hold(self, passage, sources):
        self.passages[passage] = frozenset(sources)
        return ""

    def said(self, text):
        """The words, or nothing where they name somebody living."""
        return text if text and self.hidden.text(text) == text else ""

    def claim(self, claim):
        """The same claim, with what may not be said replaced."""
        recent, rows = self._recent(claim), claim["evidence"]
        told = bool(rows) and all(r["access"] == "testimony" for r in rows)
        fact = claim["kind"] == "fact"  # a fact's summary is the record's own words
        shown = dict(
            date=self.said(claim.get("date")),
            place=self.said(claim.get("place")),
            summary=self._said(claim, "summary", rows, recent or told, fact),
            reason=self._said(claim, "reason", rows, recent or told, True),
        )
        less = any((claim.get(key) or "") != words for key, words in shown.items())
        evidence = [self._reading(claim, n, row, recent) for n, row in enumerate(rows)]
        less = less or any(row["says"] != given["says"] for row, given in zip(evidence, rows))
        return dict(claim, **shown, evidence=evidence, less=less)

    def _said(self, claim, field, rows, recent_or_told, quotes):
        """A researcher's or reviewer's own words about the records.

        They are held if they give a recent year, or quote a claim or a record that is recent. In the first two
        cases every source is needed to let them through, and in the last only the recent ones.
        """
        text = claim.get(field) or ""
        shown = self.said(text)
        sources = {r["source"] for r in rows}
        if shown != text or not text or (sources and sources <= self.let):
            return shown
        if self._new(text) or (quotes and recent_or_told):
            needed = sources - self.let
        else:
            needed = {r["source"] for r in rows if quotes and self._dates_itself(r)} - self.let
            if not needed:
                self._shows(rows if quotes else ())
                return text
        return self._hold((claim["id"], field), needed)

    def _reading(self, claim, n, row, recent):
        where, says = row.get("where") or "", row["says"]
        shown = dict(row, where=self.said(where), says=self.said(says))
        told = row["access"] == "testimony"
        if row["source"] in self.let or not (told or recent or self._dates_itself(row)):
            self._shows([row] if says else ())
            return shown
        if told or self._new(where):
            shown["where"] = ""
        if shown["says"]:
            shown["says"] = self._hold((claim["id"], n), [row["source"]])
        return shown

    def citation(self, source):
        """(citation, address). Both are held for a source that only ever passed on what someone said."""
        text, url = source["citation"], source.get("url") or ""
        shown, url = self.said(text), self.said(url)
        if source["id"] in self.told - self.let:
            url = ""
            if shown:
                shown = self._hold((source["id"], "citation"), [source["id"]])
        return shown, url

    def person(self, person):
        """A dead person's own details, as far as they may be said."""
        said = {k: self.said(person[k]) for k in ("born", "died") if person.get(k)}
        aliases, name = [a for a in person["aliases"] if self.said(a)], self.hidden.name(person["name"])
        return dict(id=person["id"], name=name, aliases=aliases, life=person["life"], less="" in said.values(), **said)

    def notice(self, again):
        """What to tell the owner about the words held back, and about those that went out and may be recent."""
        said = self._held(again)
        if self.unread:
            whose = "Their citations name" if len(self.unread) > 1 else "Its citation names"
            said += (
                f"\nRead {joined(sorted(self.unread, key=T.number))} before you send this. "
                f"{whose} an index or a database with no year for the record, so "
                "nothing shows whether it is recent."
            )
        return said

    def _held(self, again):
        """It is said when there are none too."""
        count = len(self.passages)
        if not count:
            return (
                "Held back 0 passages. A record with no year in its words or its citation cannot be known to be "
                "recent, so read what you send."
            )
        keys = sorted(set().union(*self.passages.values()), key=T.number)
        text = f"Held back {count} {'passage' if count == 1 else 'passages'}"
        text += f" from {', '.join(keys)}" if keys else ""
        text += ": a recent record, or what someone told you, can name living people."
        # The fewest sources that free something, with those already let through, so that following this ends
        needs = [sources for sources in self.passages.values() if sources and not sources & self.files]
        if needs:
            together = min(needs, key=lambda sources: (len(sources), sorted(map(T.number, sources))))
            who = "they name nobody living let them" if len(together) > 1 else "it names nobody living let it"
            given = " ".join(sorted(self.let | together, key=T.number))
            text += f"\nRead {joined(sorted(together, key=T.number))}, and if {who} through: {again} --with {given}"
        files = [key for key in keys if key in self.files]
        if files:
            whose = "are your family tree files. They name" if len(files) > 1 else "is your family tree file. It names"
            text += f"\n{joined(files)} {whose} living people too, so what was taken from there stays at home."
        return text
