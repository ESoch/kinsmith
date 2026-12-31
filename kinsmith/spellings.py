"""Other ways a name may have been written, and whether a text names a person.

Taken from published sources:
- long s read as f: https://en.wikipedia.org/wiki/Long_s and
  https://www.archives.gov/citizen-archivist/transcribe/tips
- names filed with and without Van, De, La or Le: https://www.archives.gov/research/census/soundex
- Polish -ski/-ska, -cki/-cka, -dzki/-dzka: https://en.wikipedia.org/wiki/Polish_name
- Scandinavian -sen/-son and -datter/-dotter: https://en.wikipedia.org/wiki/Scandinavian_family_name_etymology

The other letter pairs, the doubled and dropped letters, the sound-alikes and the Irish O' and Mc forms are
common transcription experience, not one published list. They are leads for a search, never proof.
"""

import re
import unicodedata

from .alphabets import LATIN, _letters, foreign, run_together, same
from .case import LETTERS, fold, require

# Read either way round, most often first.
SHAPES = (
    ("u", "n"),
    ("c", "e"),
    ("o", "a"),
    ("rn", "m"),
    ("n", "m"),
    ("m", "w"),
    ("y", "g"),
    ("i", "e"),
    ("l", "t"),
    ("h", "k"),
    ("cl", "d"),
    ("in", "m"),
    ("r", "v"),
    ("b", "h"),
)
CAPITALS = (("s", "l"), ("k", "r"), ("t", "f"), ("i", "j"), ("u", "v"), ("m", "n"), ("m", "w"), ("p", "r"), ("h", "k"))
SOUNDS = (
    ("ph", "f"),
    ("ck", "k"),
    ("c", "k"),
    ("w", "v"),
    ("z", "s"),
    ("j", "y"),
    ("i", "y"),
    ("ei", "ie"),
    ("ai", "ay"),
    ("ey", "ay"),
    ("ee", "ea"),
    ("ou", "u"),
    ("sch", "sh"),
    ("sz", "sh"),
    ("cz", "ch"),
    ("d", "t"),
)
SPELLED_OUT = str.maketrans({"ø": "oe", "å": "aa", "ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss", "æ": "ae"})
PARTICLES = ("van", "von", "de", "den", "der", "ter", "ten", "da", "di", "du", "la", "le", "del", "o")
DUTCH = r"(van der|van den|van de|van|von|de|den|ter|ten) (.+)"
NOT_NAMES = {*PARTICLES, "of", "the", "jr", "sr", "ii", "iii", "iv"}
# How each habit writes a Cyrillic or a Greek letter where it does not take the first way in `alphabets.LATIN`.
# A second table is for the start of a word. й, ї, ё, ъ and ь stand here as themselves.
CYRILLIC = (
    ("as Ukrainian is written in English", "г=h и=y є=ie ї=i ё=yo й=i ю=iu я=ia ъ= ь=", "є=ye ї=yi й=y ю=yu я=ya"),
    ("as Russian is written in English", "г=g й=y ї=i ё=yo ъ= ь=", ""),
    ("as Polish writes it", "в=w г=h ж=z х=ch ц=c ч=cz ш=sz щ=szcz й=j ї=i є=je ё=jo ю=ju я=ja ъ= ь=", ""),
    ("as German writes it", "в=w г=h ж=sch з=s х=ch ц=z ч=tsch ш=sch щ=schtsch й=j ї=i є=je ё=jo ю=ju я=ja ъ= ь=", ""),
    ("with h for both г and х", "г=h х=h и=y ё=yo й=i ї=i ъ= ь=", "й=y ю=yu я=ya"),
)
GREEK = (
    ("as it is usually written today", "ου=ou ευ=ev αυ=av ντ=nt μπ=mp", "ντ=d μπ=b"),
    ("as older papers write it", "ου=ou β=b η=e χ=h φ=ph κ=c μπ=mp ντ=nt", ""),
)
ENDINGS = {"с": ("sky", "ski", "skyj", "skiy"), "ц": ("tsky", "cki", "tskyj", "tskiy")}
FEMININE = {"с": ("ska", "skaya"), "ц": ("tska", "cka", "tskaya")}


def _written(word, changes, start):
    """Lower-case Cyrillic or Greek letters in Latin ones. What is in neither table stays as it is."""
    greek = any("α" <= c <= "ω" for c in word)
    changes, start = (dict(pair.split("=") for pair in table.split()) for table in (changes, start))
    found = []
    for place, letters in enumerate(_letters(word) if greek else word):
        table = {**changes, **start} if not place or not found[-1].isalpha() else changes
        found.append(table.get(letters, LATIN.get(letters, [letters])[0]))
    return "".join(found)


def _elsewhere(name):
    """(spelling, why) for a name in Cyrillic or Greek letters. No other alphabet has a rule here."""
    low = unicodedata.normalize("NFC", name.casefold())  # casefold: a final sigma as any other
    if not foreign(fold(low)):
        return
    if any("α" <= c <= "ω" for c in fold(low)):
        low = "".join(c for c in unicodedata.normalize("NFKD", low) if not unicodedata.combining(c))
        yield re.sub(r"σ\b", "ς", low), "accents: written without them"
        habits, ending, variants = GREEK, None, [""]
    else:
        yield low.replace("ё", "е"), "letters: ё written as е"
        habits, ending = CYRILLIC, re.search(r"([сц])ь?к(?:ий|(ая|а))(?!\w)", low)
        variants = (FEMININE if ending[2] else ENDINGS)[ending[1]] if ending else [""]
        if ending and ending[2] == "а":  # only a Russian -ая is written -aya
            variants = [v for v in variants if not v.endswith("aya")]
    ukrainian = set("єіїґ") & set(low)
    for variant in variants:
        for why, changes, start in habits:
            changes += " и=y" if ukrainian and "Russian" not in why else ""
            parts = (low[: ending.start()], low[ending.end() :]) if ending else (low,)
            yield variant.join(_written(part, changes, start) for part in parts), f"Latin letters {why}"


def likely(name, limit=12):
    """The most likely other spellings first: [{"spelling", "why"}]."""
    name = " ".join(str(name).split())
    require(name and len(name) <= 100 and name.isprintable(), "Give a name of 1 to 100 ordinary characters")
    require(limit >= 1, "Ask for at least one spelling")
    letters = unicodedata.normalize("NFKC", name)
    if any(c.isalpha() and unicodedata.category(c) != "Lm" and not unicodedata.name(c, "").startswith("LATIN")
           for c in letters):  # fmt: skip
        rows = [(re.sub(r"(?<![^ -])\w", lambda m: m[0].upper(), s), why) for s, why in _elsewhere(letters)]
    else:
        rows = _latin(name)
    found, seen = [], {name.casefold()}
    for spelling, why in rows:
        if spelling and spelling.casefold() not in seen:
            seen.add(spelling.casefold())
            found.append({"spelling": spelling, "why": why})
    return found[:limit]


def _latin(name):
    """(spelling, why) for a name in Latin letters: misreadings, sounds and the ways it is filed."""
    given, surname = _split(name)
    ranked = []
    # One of each kind of mistake, then the second of each. The surname before the given names.
    for later, (before, part, after) in enumerate(((given, surname, ""), ("", given, surname))):
        if part:
            for priority, rule in enumerate((_endings, _shapes, _long_s, _initial, _doubled, _sounds, _joined)):
                for place, (other, why) in enumerate(rule(part)):
                    ranked.append(((later, place, priority), " ".join(f"{before} {other} {after}".split()), why))
    ranked.sort(key=lambda row: row[0])
    first = [(spelling, "accents: written without them") for spelling in _plain(name)]
    last = [(spelling, "joined: two names written as one") for spelling in _run_together(name)]
    return first + [(s, w) for _, s, w in ranked] + last


def _split(name):
    """Given names and surname. A surname starts at its first particle, such as van."""
    words = name.split()
    start = next((i for i, w in enumerate(words) if w.casefold() in PARTICLES), len(words) - 1)
    return " ".join(words[:start]), " ".join(words[start:])


def _swap(word, old, new, at):
    new = new[:1].upper() + new[1:] if word[at].isupper() else new
    return word[:at] + new + word[at + len(old) :]


def _places(word, old, start=0):
    return [m.start() for m in re.finditer(f"(?={re.escape(old)})", word.lower()) if m.start() >= start]


def _pairs(word, pairs, start, why):
    for one, two in pairs:
        for old, new in ((one, two), (two, one)):
            for at in _places(word, old, start):
                yield _swap(word, old, new, at), why.format(old=old, new=new)


def _shapes(word):
    return _pairs(word, SHAPES, 1, "handwriting: {old} read as {new}")


def _sounds(word):
    return _pairs(word, SOUNDS, 0, "sound: {new} written for {old}")


def _initial(word):
    for one, two in CAPITALS:
        for old, new in ((one, two), (two, one)):
            if word.lower().startswith(old):
                yield _swap(word, old, new, 0), f"capital: {old.upper()} read as {new.upper()}"


def _long_s(word):
    for at in _places(word, "s", 1):
        if at < len(word) - 1:
            yield _swap(word, "s", "f", at), "long s: s read as f"
    for at in _places(word, "f", 1):
        yield _swap(word, "f", "s", at), "long s: f read for s"


def _doubled(word):
    low = word.lower()
    for match in re.finditer(r"([b-df-hj-np-tv-z])\1", low):
        yield word[: match.start()] + word[match.start() + 1 :], "letters: a double written once"
    for match in re.finditer(r"(?<=[aeiouy])([lntrsmfpdb])(?![\1])", low):
        at = match.start()
        if low[at - 1] != low[at] and low[at + 1 : at + 2] != low[at]:
            yield word[:at] + word[at] + word[at:], "letters: a single written twice"
    if low.endswith("e"):
        yield word[:-1], "letters: a final e dropped"
    else:
        yield word + "e", "letters: a final e added"
    for at in _places(word, "h", 1):
        yield word[:at] + word[at + 1 :], "letters: an h dropped"


def _endings(word):
    low = word.lower()
    for one, two in (("ski", "ska"), ("cki", "cka"), ("dzki", "dzka"), ("sky", "ski")):
        for old, new in ((one, two), (two, one)):
            if low.endswith(old):
                yield word[: -len(old)] + new, f"ending: -{new} for -{old}"
    patronymic = re.fullmatch(r"(.{2,}?)(s?)(son|sen|dotter|datter|dottir|dóttir)", low)
    if patronymic:
        stem = word[: len(patronymic[1])]
        sign = stem + patronymic[2]
        for other in (sign + "sen", sign + "son", stem + "sen", stem + "son", stem + "sdotter", stem + "sdatter"):
            yield other, "ending: another form of the father's name"
    dutch = re.fullmatch(DUTCH, low)
    if dutch:
        rest = word[dutch.start(2) :]
        yield rest, "prefix: filed without it"
        yield word[0] + dutch[1].replace(" ", "")[1:] + rest.lower(), "prefix: joined to the name"
        for other in ("van der", "van den", "van de", "van"):
            yield f"{word[0]}{other[1:]} {rest}", "prefix: another form of it"
    irish = re.fullmatch(r"o['’ ] ?(.+)", low)
    if irish:
        rest = word[irish.start(1) :]
        yield rest, "prefix: written without O'"
        yield "O" + rest.lower(), "prefix: O joined to the name"
        yield "O " + rest, "prefix: O written apart"
    gaelic = re.fullmatch(r"(mc|mac|m['’]) ?(.{3,})", low)
    if gaelic:
        rest = word[gaelic.start(2) :]
        for other in ("Mc", "Mac", "M'"):
            yield other + rest, "prefix: Mc and Mac interchanged"
        yield rest, "prefix: written without Mc"


def _joined(word):
    if "-" in word:
        parts = [p for p in word.split("-") if p]
        yield " ".join(parts), "split: the hyphen dropped"
        for part in parts:
            yield part, "split: only one half of a double name"
        yield "".join(parts[:1] + [p.lower() for p in parts[1:]]), "joined: two names written as one"
    split = re.fullmatch(r"(vander|vanden|van|mac|mc|fitz|de)([^ \-]{3,})", word.lower())
    if split:
        head, rest = word[: len(split[1])], word[len(split[1]) :]
        rest = rest[:1].upper() + rest[1:]
        yield f"{head} {rest}", "split: the prefix written apart"
        if head.lower() in ("vander", "vanden"):
            yield f"{head[:3]} {head[3:].lower()} {rest}", "split: the prefix written as two words"
        yield rest, "split: the prefix left off"


def _plain(name):
    for text in (name, _respell(name, SPELLED_OUT)):
        parts = unicodedata.normalize("NFKD", _respell(text, LETTERS))
        yield "".join(c for c in parts if not unicodedata.combining(c))


def _respell(text, table):
    def one(c):
        new = c.lower().translate(table)
        if new == c.lower():
            return c
        return new[:1].upper() + new[1:] if c.isupper() else new

    return "".join(map(one, text))


def _run_together(name):
    words = name.split()
    for at in range(len(words) - 1):
        yield " ".join(words[:at] + [words[at] + words[at + 1].lower()] + words[at + 2 :])


def mentions(text, people):
    """The first of these people whom the text names, or None. A given name or a surname alone is not enough.

    Words may come in any order or run together, with or without accents and apostrophes.
    """
    plain = re.sub(r"['’`]", "", str(text))
    words = {*fold(text).split(), *fold(plain).split()}
    squashed = "".join(fold(plain).split())

    def present(word):
        return word in words or (len(word) >= 5 and word in squashed) or any(same(word, w) for w in words)

    def joined(a, b):
        return a + b in squashed or b + a in squashed or run_together(a, b, squashed) or run_together(b, a, squashed)

    for person in people:
        names = [_name_words(n) for n in (person["name"], *person.get("aliases", ()))]
        names = [n for n in names if n]
        pairs = {(a, b) for n in names for i, a in enumerate(n) for b in n[i + 1 :]}
        pairs |= {(one[0], two[-1]) for one in names for two in names if len(one) > 1 and len(two) > 1}
        if not pairs:
            if any(present(n[0]) for n in names):
                return person
        elif any(not same(a, b) and ((present(a) and present(b)) or joined(a, b)) for a, b in pairs):
            return person
    return None


def _name_words(name):
    return [w for w in fold(re.sub(r"['’`]", "", name)).split() if len(w) > 1 and w not in NOT_NAMES]
