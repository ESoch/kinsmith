"""What a reviewer is likely to send back, as far as a program can see it in a packet.

Advice only: the same packet submitted again goes in, and the reviewer is shown what was left. A warning belongs
here only if it was mostly right on packets that real reviewers had judged.
"""

import json
import re
import unicodedata

from . import alphabets, dates, index
from . import tree as T
from .case import COMMAND, LETTERS, Refused, fold
from .spellings import likely

AGES = {"mother": (14, 52), "father": (14, 75)}
APART = 2  # years that two birth years may differ before it is worth a word
YEAR = dates.FIGURES
YEARS = rf"{YEAR}(?:(?:, | and |, and ){YEAR})*"
CENSUS = re.compile(rf"\b({YEARS}) (?:US )?census|\b(?:census(?:es)?|ages?) (?:\d+ )?(?:in|of) ({YEARS})", re.I)

PAGES = "Saved pages nobody has weighed"
PAGE = 250_000  # characters of words. More names hundreds: a book to search, not a page about these people
BULKY = 8 * PAGE  # bytes. A bigger file is not even read: code or two-byte letters do not make it that big
WORDED = tuple(kind for kind in index.TEXT if kind != ".ged")  # an imported tree file is no evidence
BEST = 3  # pages shown with what they say; the others are only named
EVENTS = {"birth": "born", "death": "died", "marriage": "married"}
MONTHS = dates.MONTH_NAMES
MONTH = rf"(?:{'|'.join(MONTHS)}|jan|feb|mar|apr|jun|jul|aug|sept|sep|oct|nov|dec)\b\.?"
# A date with its year in group 3, and its month as figures in group 1 or as a word in group 2.
DATE = rf"(?:(\d{{1,2}})[-/]\d{{1,2}}[-/]|(?:\d{{1,2}} )?({MONTH}),? (?:\d{{1,2}},? )?)?({YEAR})\b"
OTHER = r"(?!born\b|b\.|married\b|m\.|died\b|d\.)"  # a word that does not start what is said of the next event


def warnings(tree, claims, packet, case):
    """One line for each thing to look at again: which words, which record and what to do."""
    votes = packet["judgments"]
    people = {p["id"]: p for p in tree["people"]}
    sources = {s["id"]: s for s in tree["sources"]}
    reasons = " ".join(votes[c["id"]]["reason"] for c in claims)
    stands = [c for c in claims if votes[c["id"]]["rating"] != "rejected"]
    found = _names(tree, stands, people, sources)
    for claim in claims:
        found += _testimony_alone(claim, votes[claim["id"]]["rating"])
        found += _censuses(claim, votes[claim["id"]]["reason"], sources)
        found += _births(claim, reasons, people)
        found += _concluded(claim, votes[claim["id"]]["reason"], people)
    said = [reasons, packet["notes"], json.dumps(packet["attempts"]), *(c.get("reason", "") for c in claims)]
    found += _wrong_pages(claims, sources, case)
    found += _pages(stands, people, sources, " ".join(said), case)
    return list(dict.fromkeys(found))


def told(line, before):
    """Was this shown already? The line about saved pages is, when it names no page that an earlier one did not."""
    if line in before:
        return True
    pages = [set(re.findall(r"\bS\d+\b", x)) for x in before if x.startswith(PAGES)]
    return bool(pages) and line.startswith(PAGES) and set(re.findall(r"\bS\d+\b", line)) <= set().union(*pages)


def answer(found):
    lines = "".join(f"\n  {line}" for line in found)
    return (
        f"Not handed in yet. A reviewer may send this back:{lines}\nPut right what is wrong. Then run the same submit "
        "again: what is left goes in with the packet, and the reviewer sees it."
    )


def _cited(claim, sources):
    """All the words of the records a claim cites, and of what they were copied from."""
    words = []
    for reading in claim["evidence"]:
        words += [reading.get("says", ""), reading.get("where", "")]
        key, done = reading["source"], set()
        while key in sources and key not in done:
            done.add(key)
            words.append(sources[key]["citation"])
            key = sources[key].get("copy_of")
    return " ".join(words)


def _plain(name):
    """A name without the note in brackets or after a comma that tells two people apart."""
    return re.sub(r"\(.*?\)|,.*", "", name)


def _spelled(text):
    return fold(text).replace("ъ", "").replace("ь", "").split()


def _same(word, other):
    stem = word[: max(4, len(word) - 2)]  # an ending changes with the grammar: Степана for Степан
    return alphabets.same(word, other) or (len(word) >= 4 and other.startswith(stem))


def _names(tree, claims, people, sources):
    """Words in the name of a parent or spouse that no reading about that person gives, in this packet or before."""
    found = []
    for claim in claims:
        key = claim.get("other")
        if claim["kind"] not in ("parent", "marriage") or key not in people:
            continue
        about = [c for c in tree["claims"] if key in (c["person"], c.get("other"))]
        held = set(_spelled(" ".join(_cited(c, sources) for c in about)))
        words = re.findall(r"[^\W\d_]{3,}", _plain(people[key]["name"]))
        missing = [w for w in words if not any(_same("".join(_spelled(w)), other) for other in held)]
        if len(missing) == len(words):  # none of the name: "my son", or letters this cannot match
            continue
        shared = set(_spelled(people.get(claim["person"], {}).get("name", "")))  # a surname the child bears
        found += [
            f"{claim['id']}: no cited reading gives '{word}' in {people[key]['name']} ({key}). Correct the name "
            f'({COMMAND} set {key} --name "..."), add a reading that gives it, or say in the reason where it '
            "comes from."
            for word in missing
            if not shared & set(_spelled(word))
        ]
    return found


def _testimony_alone(claim, rating):
    """A parent link rated probable on later accounts and what people say. `confirmed` on those is refused outright."""
    access = {r["access"] for r in claim["evidence"] if r["stance"] == "supports"}
    if claim["kind"] != "parent" or rating != "probable" or access != {"testimony"}:
        return []
    key = claim["id"]
    return [
        f"{key}: rated probable, and every reading that supports it is testimony. Add a record that bears on the link "
        f"({COMMAND} add reading {key} SOURCE), say in the reason where an account has it from, or rate it uncertain."
    ]


def _censuses(claim, reason, sources):
    said = {year for match in CENSUS.finditer(reason) for year in re.findall(YEAR, match[1] or match[2])}
    key = claim["id"]
    return [
        f"{key}: the reason uses the {year} census, and nothing {key} cites is from {year}. Add that record "
        f"({COMMAND} add reading {key} SOURCE), or take the year out of the reason."
        for year in sorted(said - set(re.findall(YEAR, _cited(claim, sources))))
    ]


def _year(person):
    """The year of birth that the tree gives, or the middle of the years it allows."""
    found = dates.read(dates.split(person.get("born", ""))[0])
    return (found.first + found.last) // 2 if found and found.first and found.last else None


def _written(name, text):
    """The years of birth that these words give right after this person's first name and surname."""
    words = [re.escape(w) for w in re.findall(r"[^\W\d_]+", _plain(name))]
    if len(words) < 2:
        return []
    after = r"(?:\((?=\d{4} ?[-–] ?\d{4}\))|\(?(?:born|b\.) (?:[\w.]+,? ){0,3}?(?:\d+[-/.]\d+[-/.])?)"
    pattern = rf"\b{words[0]}(?: (?!and\b)[\w.]+){{0,2}} {words[-1]},? (?:was |is )?{after}({YEAR})\b"
    return [int(year) for year in re.findall(pattern, text)]


def _births(claim, reasons, people):
    """A reading that gives someone a birth year the tree does not, or one no parent could have."""
    found = []
    for reading in claim["evidence"]:
        for key in filter(people.get, (claim["person"], claim.get("other"))):
            name = people[key]["name"]
            for year in _written(name, reading.get("says", "")):
                if str(year) in reasons:
                    continue
                says = f"{claim['id']}: {reading['source']} has {name} born {year}"
                child = _year(people[claim["person"]]) if claim["kind"] == "parent" and key == claim["other"] else None
                low, high = AGES.get(claim.get("role"), (0, 0))
                tree = _year(people[key])
                if child and not low <= child - year <= high:
                    found.append(
                        f"{says}, which makes them {child - year} at {claim['person']}'s birth. "
                        "Say in the reason why, or correct one."
                    )
                elif tree and abs(tree - year) > APART:
                    found.append(f"{says}, and the tree has {tree}. Say in the reason why they differ, or correct one.")
    return found


def _span(value):
    """The first and last year a date allows, and those it states: two either side of a bare "about 1810"."""
    date = dates.split(value or "")[0].lower()
    years = sorted(int(year) for year in re.findall(rf"\b(?:{YEAR})\b", date))
    if not years:
        return None
    wide = APART if date.startswith("about") and not re.search(MONTH, date) else 0
    return years[0] - wide, years[-1] + wide, "-".join(map(str, dict.fromkeys((years[0], years[-1]))))


def _concluded(claim, reason, people):
    """A year of birth or death that a claim concludes, where the tree has another."""
    field = EVENTS.get(claim.get("event"))
    if field not in ("born", "died"):
        return []
    person, key = people[claim["person"]], claim["person"]
    said, tree = _span(claim.get("date")), _span(person.get(field))
    if not said or not tree or (said[0] <= tree[1] and tree[0] <= said[1]) or re.search(rf"\b{tree[2]}\b", reason):
        return []
    return [
        f"{claim['id']}: concludes {person['name']} {field} {claim['date']}, and the tree has {tree[2]}. "
        f'Say in the reason why, or correct the tree ({COMMAND} set {key} --{field} "DATE, PLACE").'
    ]


def _month(figures, word):
    if figures:
        return int(figures) if 1 <= int(figures) <= 12 else None
    return next((n for n, name in enumerate(MONTHS, 1) if word and name.startswith(word[:3])), None)


def _held(claims, people):
    """(person, "born") to the first and last year, the month, and the years as shown: what these claims conclude,
    and where they say nothing, what the tree holds."""
    held = {}
    for claim in claims:
        for key in filter(people.get, (claim["person"], claim.get("other"))):
            for field in ("born", "died"):
                span = _span(people[key].get(field))
                if span:
                    held.setdefault((key, field), (span[0], span[1], None, span[2], False))
    for claim in claims:
        field = EVENTS.get(claim.get("event") or claim["kind"])
        span = _span(claim.get("date")) if field else None
        if span:
            found = re.search(MONTH, dates.split(claim["date"])[0].lower())
            for key in filter(people.get, (claim["person"], claim.get("other"))):
                held[key, field] = (span[0], span[1], _month(None, found and found[0]), span[2], True)
    return held


def _page(text):
    """A saved page as one line of plain lower-case letters, with its punctuation."""
    text = re.sub(r"['’`]", "", text).casefold().translate(LETTERS)
    if not text.isascii():
        text = unicodedata.normalize("NFKD", text)
        marks = [c for c in set(text) if unicodedata.combining(c)]  # asking every letter in turn is many times slower
        text = text.translate(dict.fromkeys(map(ord, marks)))
    text = " ".join(text.split())
    for mark in (" ,", " ;", " :", " )", "( "):  # a tag between a name and its comma leaves a space
        text = text.replace(mark, mark.strip())
    return text


def _any(words):
    return "|".join(map(re.escape, sorted(words, key=lambda w: (-len(w), w))))


def _whole_name(person):
    """This person's first name and surname, in the likely spellings, with only their own middle names between."""
    firsts, lasts, middles = set(), set(), set()
    for name in (person["name"], *person.get("aliases", ())):
        words = fold(re.sub(r"\(.*?\)|,.*|['’`]", "", name)).split()
        if len(words) > 1:
            firsts.add(words[0])
            lasts.add(words[-1])
            middles.update(words[1:-1])
    if not firsts:
        return None
    for last in sorted(lasts):
        lasts |= {fold(row["spelling"]) for row in likely(last)}
    middle = _any(middles | {word[0] for word in middles}) or r"[a-z](?=[ .])"
    return re.compile(rf"\b(?:{_any(firsts)})(?: (?:{middle})\b\.?){{0,2}} (?:{_any(lasts)})\b")


def _dated(page, at):
    """What a page writes right after a name that ends here: {"born": (year, month), ...}."""
    rest = page[at : at + 200]
    span = re.match(rf" ?\(({YEAR}) ?[-–] ?({YEAR})\)", rest)
    if span:
        return {"born": (int(span[1]), None), "died": (int(span[2]), None)}
    found, start = {}, 0
    opening = gap = r"[,:;]? ?\(?(?:(?:who )?(?:was|is) )?"
    born = re.match(rf"{opening}(?:born\b|b\.|birth:),? ?(?:{OTHER}[a-z][a-z.]*,? ){{0,3}}?{DATE}", rest)
    if born:
        found["born"] = int(born[3]), _month(born[1], born[2])
        start, gap = born.end(), rf"[,;]?(?: {OTHER}[a-z][a-z.]*,?){{0,4}}? ?"  # a place of birth, "and"
    died = re.compile(rf"{gap}(?:died\b|d\.|death:),? ?(?:{OTHER}[a-z][a-z.,]* ){{0,8}}?{DATE}").match(rest, start)
    if died:
        found["died"] = int(died[3]), _month(died[1], died[2])
    spouse = rf"(?:,? and (?:{OTHER}[a-z][a-z.]* ){{1,4}}?)?"
    wed = re.match(rf"{spouse},? ?(?:(?:were|was|got) )?married(?: in| on)? {DATE}", rest)
    if wed:
        found["married"] = int(wed[3]), _month(wed[1], wed[2])
    return found


def _births_allowed(key, claims, held):
    """The first and last year this person can have been born: ten either side of the year held for them, or what
    the year of a child's birth leaves."""
    born = held.get((key, "born"))
    if born:
        return born[0] - 10, born[1] + 10
    for claim in claims:
        child = held.get((claim["person"], "born"))
        if claim["kind"] == "parent" and claim["other"] == key and child:
            low, high = AGES.get(claim.get("role"), (14, 75))
            return child[0] - high, child[1] - low
    return None


def _namesake(said, born, died):
    """Is this someone else of the same name? Nobody born when they were has these dates."""
    if born:
        low, high = born
        spans = {"born": (low, high), "died": (low, high + 110), "married": (low + 14, high + 90)}
        return any(not spans[what][0] <= year <= spans[what][1] for what, (year, _) in said.items())
    return bool(died and "died" in said and abs(said["died"][0] - died[0]) > 30)


def _differences(page, people, claims, held):
    """What a page says of these people that is not what is held: the dates that the claims conclude come first."""
    found = {}
    for key in sorted({key for key, _ in held}):
        name = _whole_name(people[key])
        born, died = _births_allowed(key, claims, held), held.get((key, "died"))
        for at in name.finditer(page) if name else ():
            said = _dated(page, at.end())
            if _namesake(said, born, died):
                continue
            for field, (year, month) in said.items():
                if (key, field) not in held or (key, field) in found:
                    continue
                low, high, known, shown, concluded = held[key, field]
                other = field == "married" and month and known and month != known
                if low <= year <= high and not other:
                    continue
                new, old = str(year), shown
                if other:
                    new, old = f"{MONTHS[month - 1].title()} {year}", f"{MONTHS[known - 1].title()} {shown}"
                text = f"{people[key]['name']} {field} {new}, not {old}"
                found[key, field] = concluded, text, at[0]
    return sorted(found.values(), key=lambda row: not row[0])


def _saved(source, case):
    """The words of the page saved for this source, or "" where there are none to go by."""
    name = source.get("file", "")
    if not name.lower().endswith(WORDED) or case.misplaced(name):
        return ""
    path = case.folder / name
    most = BULKY * 8 if name.lower().endswith(".pdf") else BULKY  # much of a PDF's size is often its pictures
    if path.is_symlink() or not path.is_file() or path.stat().st_size > most:
        return ""
    try:
        return index._read(path)[0]  # what `search --in` reads, so that its command finds the place
    except Refused:
        return ""


def _marks(text):
    """The names and figures in some words: what a translation keeps. A name by its start, for its endings change."""
    found = re.findall(r"\w+", text)
    return [
        fold(word)[:4]
        for word in found
        if word.isdigit() or (len(word) > 2 and word[0].isupper() and not re.fullmatch(MONTH, word, re.I))
    ]


def _several_words(says):
    """Three ordinary words or more, "of" and "in" among them. One or two, such as "bap" or "dau of", show nothing."""
    return len({fold(word) for word in re.findall(r"\b[^\W\d_]{2,}\b", says) if word.islower()}) >= 3


def _translated(says, text):
    """Whether the words quoted are in another language or alphabet than the page: no ordinary word is on both."""
    latin = [[c.isascii() for c in fold(part) if c.isalpha()] for part in (says, text)]
    if len({2 * sum(part) > len(part) for part in latin}) > 1:
        return True
    plain = {fold(word) for word in re.findall(r"\w{3,}", says) if word.islower()}
    return bool(plain) and _several_words(says) and not plain & set(fold(text).split())


def _wrong_pages(claims, sources, case):
    """Saved pages that lack a quarter of the names and figures quoted from them: mostly the page next to the right one.

    A PDF is left out, since its words are often a machine's reading of handwriting.
    """
    found = {}
    for claim in claims:
        for reading in claim["evidence"]:
            key, says = reading["source"], re.sub(r"\([^()]*\)|\[[^][]*\]", " ", reading.get("says", ""))  # no remarks
            name, marks = sources.get(key, {}).get("file", ""), _marks(says)
            if key in found or len(marks) < 3 or not name or name.lower().endswith(".pdf"):
                continue
            text = _saved(sources[key], case)
            there = {word[:4] for word in fold(text).split()}
            held = sum(mark in there for mark in marks)
            if text and 4 * held < 3 * len(marks) and not _translated(says, text):
                found[key] = (
                    f"{key}: {name} does not hold what {claim['id']} quotes from it. Open it: is it the page you read? "
                    f"If not, save the right one and run {COMMAND} correct {key} --file documents/NAME."
                )
    return list(found.values())


def _weighed(claims, sources, said):
    """The sources that are cited or named, each with whatever it is a copy of and whatever was copied from it."""
    origin = T.origins({"sources": sources.values()})
    known = {reading["source"] for claim in claims for reading in claim["evidence"]}
    roots = {origin.get(key) for key in known | set(re.findall(r"\bS\d+\b", said))}
    return {key for key in sources if origin[key] in roots}


def _pages(claims, people, sources, said, case):
    """One line for the saved pages that nobody weighed and that give one of these people another date."""
    held, weighed, found = _held(claims, people), _weighed(claims, sources, said), []
    for key, source in sources.items():
        text = "" if key in weighed else _saved(source, case)
        differs = _differences(_page(text), people, claims, held) if text and len(text) <= PAGE else []
        if differs:
            found.append((-sum(row[0] for row in differs), -len(differs), int(key[1:]), key, differs[0]))
    if not found:
        return []
    found.sort()
    shown = "; ".join(
        f"{key} has {text} ({COMMAND} search {words} --in {key})" for *_, key, (_, text, words) in found[:BEST]
    )
    rest = ", ".join(row[3] for row in found[BEST:])
    also = f"; also {rest}" if rest else ""
    return [
        f"{PAGES} give another date: {shown}{also}. Cite each, or name it in a reason or the notes and say why not."
    ]
