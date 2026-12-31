"""Family tree files (GEDCOM): read and write 5.5.1 and 7.0, and judge who may still be living."""

import re
from collections import Counter, defaultdict
from pathlib import Path

from . import __version__, dates, decode, privacy
from . import tree as T
from .case import require
from .spellings import PARTICLES

MAX_FILE = 200 * 1024 * 1024
NAMED = 20  # the most people named for one reason
MOST_CITED = 5  # the most citations kept as leads for one person
LINE = re.compile(r"[ \t]*(0|[1-9]\d?) (?:(@[^@]+@) )?([A-Za-z0-9_]+)(?: (.*))?$")
EVENTS = {
    "BIRT": ("birth", "born"),
    "BAPM": ("baptism", "baptised"),
    "CHR": ("baptism", "baptised"),
    "DEAT": ("death", "died"),
    "BURI": ("burial", "buried"),
    "CREM": ("burial", "cremated"),
    "RESI": ("residence", "lived"),
    "IMMI": ("migration", "immigrated"),
    "EMIG": ("migration", "emigrated"),
    "OCCU": ("occupation", "occupation"),
}
OWN_TYPES = ("marriage", "military", "migration", "other")
LEFT_OUT = {
    "CENS": "census",
    "WILL": "will",
    "PROB": "probate",
    "NATU": "naturalisation",
    "GRAD": "graduation",
    "RETI": "retirement",
    "CONF": "confirmation",
    "EDUC": "education",
    "RELI": "religion",
    "TITL": "title",
    "EVEN": "other event",
}
BIRTH_WORDS = ("", "birth", "natural", "biological", "unknown")
# What a program writes in a death or burial line where nothing is known. It is not brought in as a place or a cause.
NOT_SAID = {"", "living", "alive", "private", "n", "no", "none", "n/a", "na", "not applicable", "not known", "unknown"}
DATE_WORDS = {
    "abt": "about",
    "cal": "calculated",
    "est": "estimated",
    "bef": "before",
    "aft": "after",
    "bet": "between",
    "from": "from",
    "to": "to",
    "and": "and",
}
QUAY = {"confirmed": "3", "probable": "2", "family": "1", "uncertain": "0", "rejected": "0"}
VERSIONS = ("5.5.1", "7.0")  # the first is written unless the other is asked for
LINE_MOST = 255  # characters in a line of 5.5.1, with the one that ends it
ABOUT = (
    "Researched and reviewed with AI agents, using Kinsmith. Each link has a rating, the QUAY of its sources; "
    "a source cited once for two links has the lower, and its note names both. "
    "confirmed (3): from a record that was read, and a second agent agreed. probable (2): a second agent found it "
    "likely, not proven. family (1): the family's word, with no record. uncertain or rejected (0): not proved, or "
    "ruled out. A family tree file is cited as 1 at most."
)
FAMILY = "From the family, not from a record"
CALLED = ("NICK", "_AKA")  # what else somebody is called. It names them as their name does
UNNAMED_LIVING = "Living"  # all a file says of a living person, unless they are asked for
# Codes that steer a terminal or turn text backwards have no place in a name.
CONTROL = re.compile("[\x00-\x08\x0a-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")


class Node:
    __slots__ = ("tag", "xref", "parts", "children")

    def __init__(self, tag, xref, value):
        self.tag, self.xref, self.parts, self.children = tag, (xref or "").strip("@"), [value], []

    @property
    def value(self):
        return "".join(self.parts)

    def all(self, tag):
        return [c for c in self.children if c.tag == tag]

    def first(self, tag):
        return next((c for c in self.children if c.tag == tag), None)

    def text(self, tag):
        child = self.first(tag)
        return child.value.strip() if child else ""


# Reading


def load(path):
    """People, the claims the file makes about them, and what was left out. Nothing here counts as proof."""
    skipped = []
    roots = _parse(_text(path, skipped), skipped)
    people, families = _records(roots, "INDI", skipped), _records(roots, "FAM", skipped)
    names = {key: _names(node) for key, node in people.items()}
    claims, facts = [], {}
    for key, node in people.items():
        found, facts[key] = _events(key, names[key][0], node)
        claims += found
    undated = []
    claims = _parents(people, families, names, skipped) + _marriages(people, families, names, undated) + claims
    _count_left_out(roots, people, skipped)
    if any(node.text("SEX").upper()[:1] in ("M", "F", "X") for node in people.values()):
        skipped.append("Sex was not brought in: the tree does not record it")
    dead, unsaid = _deaths(facts, claims)
    claims = [c for c in claims if c["event"] not in ("death", "burial") or c["person"] in dead]
    rows = [
        {
            "key": key,
            "name": names[key][0],
            "aliases": names[key][1:],
            "life": "deceased" if key in dead else "unknown",
            "born": facts[key]["born"],
            "died": facts[key]["died"] if key in dead else "",
        }
        for key in people
    ]
    _cite(rows, people, families, _records(roots, "SOUR", skipped))
    for key in unsaid[:NAMED]:
        skipped.append(
            f"Not known whether {names[key][0]} has died: the death or burial entry has no date that settles it"
        )
    if len(unsaid) > NAMED:
        skipped.append(f"Not known whether {len(unsaid) - NAMED} more people have died, for the same reason")
    unread, start = [key for key in people if facts[key]["unread"]], "Not read as a year of birth for"
    for key in unread[:NAMED]:
        words = facts[key]["unread"]
        skipped.append(f'{start} {names[key][0]}, because {_why_unread(words)}: "{words}"')
    if len(unread) > NAMED:
        skipped.append(f"{start} {len(unread) - NAMED} more people, for the same reason")
    undated += [(names[key][0], *said) for key in people for said in facts[key]["undated"]]
    for name, event, words in undated[:NAMED]:
        skipped.append(f'Not read as a year for {name} ({event}), because {_why_unread(words)}: "{words}"')
    if len(undated) > NAMED:
        skipped.append(f"Not read as a year in {len(undated) - NAMED} more entries, for the same reason")
    unbounded, start = [key for key in people if facts[key]["open"]], "No latest year of birth for"
    for key in unbounded[:NAMED]:
        skipped.append(f'{start} {names[key][0]}: "{facts[key]["open"]}"')
    if len(unbounded) > NAMED:
        skipped.append(f"{start} {len(unbounded) - NAMED} more people, for the same reason")
    nameless = sum(row["name"] == "Unknown" for row in rows)
    if nameless:
        skipped.append(f"{nameless} without a name, listed as Unknown")
    return {"people": rows, "claims": claims, "skipped": skipped}


def _cite(rows, people, families, sources):
    """Where the file says to look, for each person: the source, page and address of what it cites."""
    married = defaultdict(list)
    for family in families.values():
        for tag in ("HUSB", "WIFE"):
            married[family.text(tag).strip("@")].append(family)
    for row in rows:
        records = [people[row["key"]], *married.get(row["key"], ())]
        found = (_lead(node, sources) for record in records for node in _under(record, "SOUR"))
        kept = list(dict.fromkeys(filter(None, found)))[:MOST_CITED]
        if kept:
            row["cited"] = kept


def _under(node, tag=""):
    """This line and all below it, in the order of the file, or only those with this tag."""
    stack = [node]
    while stack:
        node = stack.pop()
        if not tag or node.tag == tag:
            yield node
        stack += reversed(node.children)


def _lead(citation, sources):
    value = citation.value.strip()
    pointer = re.fullmatch(r"@([^@]+)@", value)
    record = sources.get(pointer[1]) if pointer else None
    title = (record.text("TITL") or record.text("ABBR")) if record else "" if pointer else value
    said = "; ".join(filter(None, map(_one_line, (title, citation.text("PAGE")))))
    address = _address(citation) or (_address(record) if record else "")
    return "; ".join(filter(None, (said, "" if address in said else address)))


def _address(record):
    found = (re.search(r"https?://[^\s<>\"]+", privacy.visible(node.value)) for node in _under(record))
    return next((match[0] for match in found if match and len(match[0]) <= 300), "")


def _one_line(text):
    """Words of a file as one short line. Half of a name would not be known for the name of somebody living."""
    words = " ".join(privacy.visible(text).split())
    return words if len(words) <= 200 else words[:201].rpartition(" ")[0][:200] or words[:200]


def _why_unread(words):
    return "other words stand with it" if dates.ANY_YEAR.search(words) else "a year has four figures, from 1000 to 2099"


def _text(path, skipped):
    path = Path(path)
    require(path.is_file(), f"{path} is not a file")
    require(path.stat().st_size <= MAX_FILE, f"{path.name} is over {MAX_FILE // 1024 // 1024} MB")
    data = path.read_bytes()
    codec = decode.gedcom_charset(data)
    try:
        text = data.decode(codec)
    except UnicodeDecodeError:
        text = data.decode("cp1252" if codec.startswith("utf-8") else codec, errors="replace")
        skipped.append("Some letters did not match the file's character set. Check names that have accents")
    text = text.lstrip("\ufeff \t\r\n")
    require(
        re.match(r"0 HEAD *(\r|\n|$)", text) and "\x00" not in text[:4096],
        f"{path.name} is not a GEDCOM family tree file",
    )
    return text


def _parse(text, skipped):
    """The file as trees of lines. A stack, not recursion, so depth and size do not matter."""
    roots, stack, nodes, broken = [], [], [], 0
    for line in re.split(r"\r\n|\r|\n", text):
        if not line.strip():
            continue
        match = LINE.match(line)
        level = int(match[1]) if match else None
        if not match or level > len(stack):
            broken += 1
            continue
        del stack[level:]
        tag, value = match[3].upper(), CONTROL.sub("", match[4] or "")
        if tag in ("CONC", "CONT"):
            if stack:
                stack[-1].parts.append(("\n" if tag == "CONT" else "") + value)
            continue
        node = Node(tag, match[2], value)
        (stack[-1].children if stack else roots).append(node)
        stack.append(node)
        nodes.append(node)
    _unescape(roots[0], nodes)
    if broken:
        skipped.append(f"{broken} {'line' if broken == 1 else 'lines'} could not be read and were left out")
    if not any(root.tag == "TRLR" for root in roots):
        skipped.append("The file has no end line, so it may be cut short")
    return roots


def _unescape(head, nodes):
    gedc = head.first("GEDC")
    seven = bool(gedc) and gedc.text("VERS").startswith("7")
    for node in nodes:
        if seven:
            node.parts = [re.sub(r"^(\n?)@@", r"\1@", part) for part in node.parts]
        elif "@@" in node.value:
            node.parts = [node.value.replace("@@", "@")]


def _records(roots, tag, skipped):
    found = {}
    for node in roots:
        if node.tag == tag and node.xref:
            if node.xref in found:
                skipped.append(f"Two records are both numbered {node.xref}. Only the first was read")
            else:
                found[node.xref] = node
    return found


def _names(person):
    found = []
    for node in person.all("NAME"):
        main = node.value or " ".join(filter(None, (node.text("GIVN"), node.text("SURN"))))
        found += [main, *(sub.value for sub in node.children if sub.tag in ("TRAN", "ROMN", "FONE", *CALLED))]
        married = node.text("_MARNM")
        if married:
            found.append(f"{node.text('GIVN') or main.split('/')[0]} {married}")
    found += [node.value for node in person.children if node.tag in (*CALLED, "ALIA") and "@" not in node.value]
    cleaned = (" ".join(re.sub(r"(?<=\w)/(?=\w)", " ", n).replace("/", "").split()) for n in found)
    return list(dict.fromkeys(filter(None, cleaned))) or ["Unknown"]


def _events(key, name, person):
    """The dated things said about one person, and what they say about being born and having died.

    What a death or burial entry says is brought along here. `_deaths` decides whether it counts.
    """
    claims = []
    facts = {"born": "", "died": "", "entry": False, "ends": [], "words": False, "alive": False, "unread": ""}
    facts["open"] = ""  # "after 1850": a date of birth that sets no latest year
    facts["undated"] = []  # (lived, "198?"): figures where another date belongs that gave no year
    for node in person.children:
        kind = EVENTS.get(node.tag)
        if node.tag == "EVEN" and node.text("TYPE").lower() in OWN_TYPES:
            kind = (node.text("TYPE").lower(),) * 2
        if not kind:
            continue
        event, words = kind
        (date, phrase), place = _date(node), _place(node)
        payload = " ".join(node.value.split())
        payload = "" if payload.upper() == "Y" else payload
        if event in ("death", "burial"):
            cause = node.text("CAUS")
            facts["entry"] = True
            facts["alive"] |= dates.alive(payload, date, phrase, place, cause)
            facts["ends"] += [(event, words) for words in (node.value.strip(), _plain_date(node)) if words]
            date, phrase, payload, place = ("" if _unsaid(word) else word for word in (date, phrase, payload, place))
            facts["words"] |= bool(date or phrase or payload or place or not _unsaid(cause))
        if event == "birth" and not date and not facts["born"] and dates.unread(phrase):
            facts["unread"] = phrase
        if event == "birth" and not facts["born"] and dates.unread(date):
            facts["open"] = date
        if event not in ("birth", "death", "burial") and not date and dates.unread(phrase):
            facts["undated"].append((words, phrase))
        payload = _join(payload, phrase)
        word = {"birth": "born", "death": "died"}.get(event)
        if word and not facts[word] and (date or place):
            facts[word] = _together(date, place)
        if date or place or payload:
            said = f"{words}: {payload}" if payload else words
            claims.append(_claim("fact", key, "", "", event, date, place, _join(f"{name}: {said}", date, place)))
    return claims, facts


def _together(date, place):
    """A date and a place in one text, as a person's birth and death are kept, or the date alone.

    The file gives them apart. So the date is read as the file gives it, whatever the place looks like: "of Leeds" is
    no place when somebody types it, and 1850 Mill Road is no year.
    """
    whole = _join(date, place)
    return whole if dates.split(whole)[0] == dates.split(date)[0] else date


def _unsaid(text):
    return all(part.casefold().strip(" .?()[]-") in NOT_SAID for part in text.split(","))


def _deaths(facts, claims):
    """Who has died, and whose death or burial entry leaves that open.

    The tree decides it, as it does for whatever is typed: here its entries are only put before it. Someone born too
    long ago to be living has died whatever the entry says, so what it says is kept.
    """
    people = [dict(id=key, life="unknown", born=said["born"]) for key, said in facts.items()]
    known = [dict(c, rating="uncertain") for c in claims if c["event"] not in ("death", "burial")]
    entry = dict(kind="fact", rating="uncertain", summary="", evidence=[])
    for key, said in facts.items():
        known += [
            dict(entry, person=key, event=event, date=words) for event, words in said["ends"] if not said["alive"]
        ]
    tree = {"people": people, "claims": known}
    ended, births = T.died(tree), T.births(tree)
    dead, unsaid = set(), []
    for key, said in facts.items():
        old = key in births and not T.recent(births[key])
        if key in ended or (old and said["words"] and not said["alive"]):
            dead.add(key)
        elif said["entry"] and not old:
            unsaid.append(key)
    return dead, unsaid


def _plain_date(node):
    """The date of a death, or nothing where words stand in its place or may take it back."""
    line = node.first("DATE")
    date, phrase = _date(node)
    only_words = not (line and line.value.strip()) or line.value.strip()[0] == "("
    return "" if only_words or (phrase and not dates.ends(phrase)) else date


def _claim(kind, person, other, role, event, date, place, summary):
    return {
        "kind": kind,
        "person": person,
        "other": other,
        "role": role,
        "event": event,
        "date": date,
        "place": place,
        "summary": summary,
    }


def _join(*parts):
    return ", ".join(filter(None, parts))


def _typed(words):
    """How a date is read when somebody types it, with or without a place behind it."""
    return dates.read(dates.split(words)[0])


def _date(event):
    """(the date, the words beside it or in its place)."""
    node = event.first("DATE")
    if not node:
        return "", ""
    value = " ".join(node.value.split())
    split = re.fullmatch(r"([^(]*)\((.*)\)", value)
    if split and split[1].strip() and not re.match(r"INT\b", value, re.I) and _typed(value) != _typed(split[1]):
        split = None  # 1912 (or 1922): the words in brackets change what is said, as they do when somebody types them
    value, phrase = (split[1].strip(), split[2]) if split else (value, " ".join(node.text("PHRASE").split()))
    if not value:
        return (phrase, "") if dates.is_date(phrase) else ("", phrase)
    julian = bool(re.search(r"\bJULIAN\b|@#DJULIAN@", value))
    value = re.sub(r"@#D[A-Z ]+@|\b(GREGORIAN|JULIAN|FRENCH_R|HEBREW)\b", " ", value)
    value = re.sub(r"^INT ", "", " ".join(value.split()), flags=re.I)
    words = []
    for word in value.split():
        low = word.lower().rstrip(".")
        words.append(DATE_WORDS.get(low) or (low.title() if low in dates.CODES else word))
    said = " ".join(words)
    said, beside = dates.split(said)
    return said + (" (Julian)" if said and julian else ""), _join(beside, phrase)


def _place(event):
    node = event.first("PLAC") or event.first("ADDR")
    return _join(*(part.strip() for part in re.split(r"[,\n]", node.value))) if node else ""


def _parents(people, families, names, skipped):
    listed = {key: {c.value.strip("@ "): c for c in family.all("CHIL")} for key, family in families.items()}
    for key, person in people.items():
        for famc in person.all("FAMC"):
            listed.get(famc.value.strip("@ "), {}).setdefault(key, None)
    claims, seen, unsaid, missing = [], set(), [], 0
    for key, family in families.items():
        partners = {tag: family.text(tag).strip("@") for tag in ("HUSB", "WIFE")}
        for child, entry in listed[key].items():
            if child not in people:
                missing += 1
                continue
            excluded = _not_birth(people[child], key, entry)
            for tag, parent in partners.items():
                if not parent:
                    continue
                if parent not in people:
                    missing += 1
                    continue
                if parent == child:
                    skipped.append(f"Left out a link: {names[child][0]} is listed as their own parent")
                    continue
                if tag in excluded:
                    unsaid.append(f"{names[child][0]} to {names[parent][0]}")
                    continue
                sex = people[parent].text("SEX").upper()[:1]
                role = {"M": "father", "F": "mother"}.get(sex) or ("father" if tag == "HUSB" else "mother")
                if (child, parent, role) not in seen:
                    seen.add((child, parent, role))
                    summary = f"{names[parent][0]} is the {role} of {names[child][0]}"
                    claims.append(_claim("parent", child, parent, role, "", "", "", summary))
    _say_links(unsaid, "not a birth parent (adoptive, step or disproven)", skipped)
    if missing:
        skipped.append(f"{missing} family links point to people who are not in the file")
    return _without_loops(claims, skipped)


def _say_links(links, why, skipped):
    for link in links[:NAMED]:
        skipped.append(f"Left out the link from {link}: {why}")
    if len(links) > NAMED:
        skipped.append(f"Left out {len(links) - NAMED} more links: {why}")


def _not_birth(child, family, entry):
    """Which of the family's partners (HUSB, WIFE) are not this child's birth parents."""
    both, excluded = {"HUSB", "WIFE"}, set()
    for famc in child.all("FAMC"):
        by_birth = famc.text("PEDI").lower() in BIRTH_WORDS and famc.text("STAT").lower() != "disproven"
        if famc.value.strip("@ ") == family and not by_birth:
            return both
    for adoption in child.all("ADOP"):
        famc = adoption.first("FAMC")
        if famc and famc.value.strip("@ ") == family:
            which = famc.text("ADOP").upper()
            excluded |= {which} if which in both else both
    if entry:
        for tag, custom in (("HUSB", "_FREL"), ("WIFE", "_MREL")):
            if entry.text(custom).lower() not in BIRTH_WORDS:
                excluded.add(tag)
    return excluded


def _without_loops(claims, skipped):
    """Drop any parent link that would make someone their own ancestor."""
    above = defaultdict(list)
    for claim in claims:
        above[claim["person"]].append(claim)
    done, open_now, dropped = set(), set(), []
    for start in list(above):
        stack = [(start, iter(above.get(start, ())))] if start not in done else []
        open_now.add(start)
        while stack:
            person, rest = stack[-1]
            claim = next(rest, None)
            if claim is None:
                stack.pop()
                open_now.discard(person)
                done.add(person)
            elif claim["other"] in open_now:
                dropped.append(claim)
            elif claim["other"] not in done:
                open_now.add(claim["other"])
                stack.append((claim["other"], iter(above.get(claim["other"], ()))))
        open_now.discard(start)
    _say_links([c["summary"] for c in dropped], "it would make someone their own ancestor", skipped)
    gone = {id(c) for c in dropped}
    return [c for c in claims if id(c) not in gone]


def _marriages(people, families, names, undated):
    claims, seen = [], set()
    for family in families.values():
        marriage = family.first("MARR")
        one, two = (family.text(tag).strip("@") for tag in ("HUSB", "WIFE"))
        if marriage and one in people and two in people and one != two and frozenset((one, two)) not in seen:
            seen.add(frozenset((one, two)))
            (date, phrase), place = _date(marriage), _place(marriage)
            summary = _join(f"{names[one][0]} married {names[two][0]}", date or phrase, place)
            if not date and dates.unread(phrase):
                undated.append((f"{names[one][0]} and {names[two][0]}", "married", phrase))
            claims.append(_claim("marriage", one, two, "", "marriage", date, place, summary))
    return claims


def _count_left_out(roots, people, skipped):
    counts = Counter(
        LEFT_OUT[node.tag]
        for person in people.values()
        for node in person.children
        if node.tag in LEFT_OUT and not (node.tag == "EVEN" and node.text("TYPE").lower() in OWN_TYPES)
    )
    if counts:
        listed = ", ".join(f"{word} ({n})" for word, n in sorted(counts.items()))
        skipped.append(f"Left out entries the tree does not hold: {listed}")
    if any(r.tag in ("SOUR", "NOTE", "SNOTE", "OBJE") for r in roots) or any(
        c.tag in ("SOUR", "NOTE", "OBJE") for p in people.values() for c in p.children
    ):
        skipped.append(
            "Sources in the file came in only as leads, notes and pictures not at all. Keep the file to read them"
        )


# Writing


def dump(tree, living=False, screen=None, version=VERSIONS[0]):
    """The tree as GEDCOM, in one of VERSIONS.

    Family links are those that are confirmed or probable, and those taken on the family's word about its living
    members, which say so. The rest are notes. Unless `living`, only what a privacy.Screen lets out is written,
    and a living person is a record with no name of their own, date or sex, still in their families.
    """
    if not living:
        screen = screen or privacy.Screen(tree)
    hidden = set() if living else screen.living
    vouched = _vouched(tree)
    # A link to a living person is kept as who is joined to whom, and nothing that was said about it
    joins = [
        {"id": c["id"], "kind": c["kind"], "person": c["person"], "other": c["other"], "role": c.get("role")}
        | {"rating": c["rating"], "evidence": [], "bare": True}
        for c in tree["claims"]
        if c["kind"] in ("parent", "marriage")
        and {c["person"], c["other"]} & hidden
        and (c["rating"] in T.PROVED or c["id"] in vouched)
    ]
    claims = [
        c
        for c in tree["claims"]
        if (c["rating"] != "rejected" or c["kind"] == "parent") and not {c["person"], c.get("other")} & hidden
    ]
    people = [{"id": p["id"], "unnamed": True} if p["id"] in hidden else p for p in T.standing(tree)]
    sources = tree["sources"]
    if not living:
        people = [p if p.get("unnamed") else screen.person(p) for p in people]
        claims = [_screened(screen, c) for c in claims]
        sources = _screened_sources(screen, sources, claims)
    out = Writer(version, sources)
    families = _families(claims + joins, vouched)
    mine, child_of, partner_of = defaultdict(list), defaultdict(list), defaultdict(list)
    for claim in claims:
        mine[claim["person"]].append(claim)
    for number, ((husband, wife), family) in enumerate(families.items(), 1):
        for child, links in family["children"].items():
            child_of[child].append((number, links))
        for partner in filter(None, (husband, wife)):
            partner_of[partner].append(number)
    _write_head(out, any(c.get("less") for c in claims) or not all(s["citation"] for s in sources))
    for person in people:
        key = person["id"]
        _write_person(out, person, mine[key], child_of[key], partner_of[key], vouched)
    for number, ((husband, wife), family) in enumerate(families.items(), 1):
        _write_family(out, number, husband, wife, family, vouched)
    _write_sources(out, dict(tree, sources=sources))
    out.add(0, "TRLR")
    return "\ufeff" + "\n".join(out.lines) + "\n"


def unproved(tree, hidden):
    """How many links are written as notes and not as family links, because nobody has proved them."""
    vouched = _vouched(tree)
    return sum(
        c["kind"] in ("parent", "marriage")
        and c["rating"] not in (*T.PROVED, "rejected")
        and c["id"] not in vouched
        and not {c["person"], c["other"]} & hidden
        for c in tree["claims"]
    )


def _vouched(tree):
    """Links with no record behind them that are taken on the family's word, as they concern its living members."""
    alive = T.living(tree)
    married = {frozenset((c["person"], c["other"])) for c in tree["claims"] if _proved_marriage(c)}
    found = set()
    for claim in tree["claims"]:
        if claim["kind"] == "parent" and claim["rating"] == "family" and T.settled(claim, alive):
            found.add(claim["id"])
        elif claim["kind"] == "marriage" and claim["rating"] in ("family", "uncertain"):
            told = claim["evidence"] and all(r["access"] == "testimony" for r in claim["evidence"])
            pair = frozenset((claim["person"], claim["other"]))
            if pair & alive and pair not in married and (told or claim["rating"] == "family"):
                found.add(claim["id"])
    return found


def _proved_marriage(claim):
    return claim["kind"] == "marriage" and claim["rating"] in T.PROVED


def _screened(screen, claim):
    shown = screen.claim(claim)
    shown["emigrated"] = "emigrat" in claim["summary"]  # the summary itself may be held back
    return shown


def _screened_sources(screen, sources, claims):
    """The sources the claims quote and what those were copied from, as they may be said."""
    cited = {r["source"] for c in claims for r in c["evidence"]}
    wanted = cited | {s.get("copy_of") for s in sources if s["id"] in cited}
    said = [(s, screen.citation(s)) for s in sources if s["id"] in wanted]
    return [dict(s, citation=citation, url=url) for s, (citation, url) in said]


def _write_head(out, less):
    out.add(0, "HEAD")
    if out.seven:
        out.add(1, "GEDC")
        out.add(2, "VERS", "7.0")
    out.add(1, "SOUR", "kinsmith")
    out.add(2, "VERS", __version__)
    out.add(2, "NAME", "Kinsmith")
    if not out.seven:
        out.point(1, "SUBM", "U1")
        out.add(1, "GEDC")
        out.add(2, "VERS", "5.5.1")
        out.add(2, "FORM", "LINEAGE-LINKED")
        out.add(1, "CHAR", "UTF-8")
    out.add(1, "NOTE", f"{ABOUT} {privacy.PARTLY}" if less else ABOUT)
    if not out.seven:  # 5.5.1 wants to be told who sends the file
        out.add(0, "SUBM", xref="U1")
        out.add(1, "NAME", "Kinsmith")


def _pieces(text, room, more):
    """A value cut for CONC: not beside a space, which a reader may trim, nor inside a doubled @."""
    while len(text) > room:
        cut = next((n for n in range(room, 1, -1) if _may_cut(text, n)), room)
        yield text[:cut]
        text, room = text[cut:], more
    yield text


def _may_cut(text, n):
    before = text[:n]
    return " " not in (text[n - 1], text[n]) and (len(before) - len(before.rstrip("@"))) % 2 == 0


class Writer:
    def __init__(self, version=VERSIONS[0], sources=()):
        self.lines, self.cited = [], set()
        self.seven, self.sources = version == "7.0", {s["id"]: s for s in sources}
        self.files = privacy.tree_files({"sources": sources})

    def add(self, level, tag, value="", xref=""):
        value = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ufeff]", "", str(value))
        head = f"{level} @{xref}@ {tag}" if xref else f"{level} {tag}"
        for place, part in enumerate(re.split(r"\r\n|\r|\n", value)):
            start = head if place == 0 else f"{level + 1} CONT"
            if self.seven:
                pieces = ["@" + part if part.startswith("@") else part]
            else:
                more = f"{level + 1} CONC"
                part = part.replace("\t", " ").replace("@", "@@")
                pieces = _pieces(part, LINE_MOST - len(start) - 2, LINE_MOST - len(more) - 2)
            for n, piece in enumerate(pieces):
                lead = more if n else start
                self.lines.append(f"{lead} {piece}" if piece else lead)

    def point(self, level, tag, key):
        self.lines.append(f"{level} {tag} @{key}@")

    def cite(self, level, claims, stances=("supports",), parents=False):
        """Each source once, however often these claims quote it, with the lowest of their ratings. A family tree file
        is somebody's word, however sure the link is that it also gives.

        With `parents`, these are links to parents: the citation says so, as the standard has no place for it on the
        link itself and it would pass for proof of a date if it stood under one.
        """
        found = defaultdict(list)
        for claim in claims:
            for reading in claim["evidence"]:
                if reading["stance"] in stances:
                    found[reading["source"]].append((claim, reading))
        for source, rows in found.items():
            self.cited.add(source)
            self.point(level, "SOUR", source)
            where = "; ".join(dict.fromkeys(reading["where"] for _, reading in rows if reading["where"]))
            if where:
                self.add(level + 1, "PAGE", where)
            said = dict.fromkeys(reading["says"] for _, reading in rows if reading["says"])
            if said:  # the head says once that words are left out
                self.add(level + 1, "DATA")
                for words in said:
                    self.add(level + 2, "TEXT", words)
            if parents:
                links = " and ".join(dict.fromkeys(f"{claim['role']} ({claim['rating']})" for claim, _ in rows))
                self.add(level + 1, "NOTE", f"Cited for the link to the {links}, not for any date")
            most = [QUAY["family"]] if source in self.files else []
            self.add(level + 1, "QUAY", min([QUAY[claim["rating"]] for claim, _ in rows] + most))

    def told(self, claim, stances):
        """The same sources as words, for where the version has no place for a citation."""
        for reading in claim["evidence"]:
            if reading["stance"] in stances:
                source = self.sources[reading["source"]]
                cited = ", ".join(filter(None, (source["citation"], reading["where"], source.get("url"))))
                yield "Source: " + ": ".join(filter(None, (cited, reading["says"])))


def _families(claims, vouched):
    """{(father or "", mother or ""): {"children": {child: [claims]}, "marriage": claim or None}}"""
    families, above = {}, defaultdict(lambda: {"father": [], "mother": []})
    for claim in sorted(claims, key=lambda c: -T.RATINGS.index(c["rating"])):  # the surest parent first
        if claim["kind"] == "parent" and (claim["rating"] in T.PROVED or claim["id"] in vouched):
            above[claim["person"]][claim["role"]].append(claim)

    def family(key):
        return families.setdefault(key, {"children": defaultdict(list), "marriage": None})

    for child, found in above.items():
        fathers, mothers = found["father"], found["mother"]
        family((_other(fathers), _other(mothers)))["children"][child] += fathers[:1] + mothers[:1]
        for claim in fathers[1:]:
            family((claim["other"], ""))["children"][child].append(claim)
        for claim in mothers[1:]:
            family(("", claim["other"]))["children"][child].append(claim)
    mothers = {c["other"] for found in above.values() for c in found["mother"]}
    for claim in claims:
        if claim["kind"] == "marriage" and (claim["rating"] in T.PROVED or claim["id"] in vouched):
            one, two = claim["person"], claim["other"]
            if (two, one) in families or one in mothers:
                one, two = two, one
            family((one, two))["marriage"] = claim
    return families


def _other(claims):
    return claims[0]["other"] if claims else ""


def _write_person(out, person, claims, child_of, partner_of, vouched):
    """`claims` are those about this person; `child_of` and `partner_of` number the families they are in."""
    out.add(0, "INDI", xref=person["id"])
    if person.get("unnamed"):
        out.add(1, "NAME", UNNAMED_LIVING)
        _write_links(out, child_of, partner_of, vouched)
        return
    name = person["name"]
    out.add(1, "NAME", name if name == privacy.UNNAMED else _slashed(name))
    for alias in person["aliases"]:
        out.add(1, "NAME", _slashed(alias))
        out.add(2, "TYPE", "AKA" if out.seven else "aka")
    for event in _person_events(person, claims):
        _write_event(out, event)
    out.cite(1, [c for _, links in child_of for c in links if not c.get("bare")], parents=True)
    _write_links(out, child_of, partner_of, vouched)
    for claim in claims:
        _write_note(out, claim, vouched)


def _write_links(out, child_of, partner_of, vouched):
    for number, links in child_of:
        out.point(1, "FAMC", f"F{number}")
        if any(c["id"] in vouched for c in links):
            out.add(2, "NOTE", FAMILY)
    for number in partner_of:
        out.point(1, "FAMS", f"F{number}")


def _person_events(person, claims):
    """What happened to somebody, a birth and a death first, and of two births the surer one: other programs show the
    first."""
    events = []
    facts = [c for c in claims if c["kind"] == "fact" and c["rating"] in T.PROVED]
    for tag, word, event in (("BIRT", "born", "birth"), ("DEAT", "died", "death")):
        date, place = _date_and_place(person.get(word, ""))
        same = [
            c for c in facts if c.get("event") == event and (c.get("date", ""), c.get("place", "")) == (date, place)
        ]
        facts = [c for c in facts if c not in same]
        stated = event == "death" and person["life"] == "deceased" and not any(c.get("event") == event for c in facts)
        if date or place or same or stated:
            said = "Y" if event == "death" and person["life"] == "deceased" and not dates.ends(date) else ""
            events.append({"tag": tag, "date": date, "place": place, "claims": same, "payload": said})
    for claim in facts:
        events.append(_fact_event(claim))
    first = ("BIRT", "DEAT")
    sure = {id(e): max((T.RATINGS.index(c["rating"]) for c in e["claims"]), default=0) for e in events}
    return sorted(events, key=lambda e: (first.index(e["tag"]), -sure[id(e)]) if e["tag"] in first else (2, 0))


def _fact_event(claim):
    event = claim.get("event") or "other"
    date, place = claim.get("date", ""), claim.get("place", "")
    tags = {"birth": "BIRT", "baptism": "BAPM", "death": "DEAT", "burial": "BURI", "residence": "RESI"}
    left = claim.get("emigrated", "emigrat" in claim["summary"])
    tags.update(occupation="OCCU", migration="EMIG" if left else "IMMI")
    row = {"tag": tags.get(event, "EVEN"), "date": date, "place": place, "claims": [claim]}
    if row["tag"] == "EVEN":
        row.update(payload=claim["summary"], type=event)
    elif row["tag"] == "OCCU":
        said = re.search(r"occupation: (.*)", claim["summary"], re.S)
        text = said[1] if said else claim["summary"]
        tail = ", " + _join(date, place)
        row["payload"] = text[: -len(tail)] if text.endswith(tail) else text
    elif row["tag"] == "RESI" and not (date or place):
        row["payload"] = claim["summary"]
    return row


def _write_event(out, event):
    tag, payload, told = event["tag"], event.get("payload", ""), ""
    bare = not (event["date"] or event["place"]) and tag != "RESI"
    if not payload and bare and tag not in ("OCCU", "EVEN") and (out.seven or tag in ("BIRT", "DEAT", "MARR")):
        payload = "Y"
    if tag == "RESI" and not out.seven:  # 5.5.1 gives a residence no words of its own
        payload, told = "", payload
    out.add(1, tag, payload)
    if told:
        out.add(2, "NOTE", told)
    if event.get("type"):
        out.add(2, "TYPE", event["type"])
    if event["date"]:
        written = _gedcom_date(event["date"])
        out.add(2, "DATE", written or ("" if out.seven else f"({event['date']})"))
        if out.seven and not written:
            out.add(3, "PHRASE", event["date"])
    if event["place"]:
        out.add(2, "PLAC", event["place"])
    out.cite(2, event["claims"])


def _write_note(out, claim, vouched):
    """What cannot be a family link or an event, and what speaks against one that is."""
    shown = claim["rating"] in T.PROVED or claim["id"] in vouched
    summary = claim["summary"]
    if "less" in claim:  # the file is for others: a reading with nothing left of it is not written, nor such a note
        kept = [r for r in claim["evidence"] if r["says"] or out.sources[r["source"]]["citation"]]
        claim = dict(claim, evidence=kept)
        if not (summary or claim["reason"] or kept):
            return
    about = (lambda head: f"{head}: {summary}") if summary else (lambda head: head)
    if claim["kind"] == "sibling":
        _note(out, about(f"Sibling ({claim['rating']})"), claim)
    elif claim["rating"] == "rejected":
        why = f". Why: {claim['reason']}" if claim.get("reason") else ""
        _note(out, about("Ruled out") + why, claim)
    elif not shown:
        _note(out, about(f"Not proved ({claim['rating']})"), claim)
    if any(r["stance"] != "supports" for r in claim["evidence"]):
        _note(out, about("Records that do not support this"), claim, ("contradicts", "context"))


def _note(out, said, claim, stances=("supports",)):
    if out.seven:
        out.add(1, "NOTE", said)
        out.cite(2, [claim], stances)
    else:  # 5.5.1 gives a note in a person's record no citation of its own
        out.add(1, "NOTE", "\n".join([said, *out.told(claim, stances)]))


def _write_family(out, number, husband, wife, family, vouched):
    out.add(0, "FAM", xref=f"F{number}")
    for tag, key in (("HUSB", husband), ("WIFE", wife)):
        if key:
            out.point(1, tag, key)
    for child in family["children"]:
        out.point(1, "CHIL", child)
    claim = family["marriage"]
    if claim and claim["id"] in vouched:
        out.add(1, "NOTE", FAMILY)
    if claim and not claim.get("bare"):
        event = {"tag": "MARR", "date": claim.get("date", ""), "place": claim.get("place", ""), "claims": [claim]}
        _write_event(out, event)


def _write_sources(out, tree):
    sources = {s["id"]: s for s in tree["sources"]}
    for key, source in sources.items():
        if key in out.cited:
            out.add(0, "SOUR", xref=key)
            held = "A family tree file, held back" if key in out.files else "A source, held back"
            out.add(1, "TITL", source["citation"] or held)
            if source.get("url"):
                out.add(1, "NOTE", f"Address: {source['url']}")
            if source.get("copy_of") and sources[source["copy_of"]]["citation"]:
                out.add(1, "NOTE", f"Copied from: {sources[source['copy_of']]['citation']}")


def _slashed(name):
    """A name with its surname marked: Ada /Quillfeather/."""
    head, comma, tail = name.replace("/", "-").partition(",")
    words = head.split()
    end = words.index("of", 1) if "of" in words[1:] else len(words)
    if end and words[end - 1][-1] in ")]" and words[end - 1][0] not in "([":  # a bracketed note after the name
        end = next((i for i in range(end - 1, 0, -1) if words[i][0] in "(["), end)
    while end > 1 and words[end - 1].casefold().rstrip(".") in privacy.SUFFIXES:  # Jr. is not the surname
        end -= 1
    if end < 2:
        return head + comma + tail
    start = end - 1
    while start > 1 and words[start - 1].lower() in PARTICLES:
        start -= 1
    surname = " ".join(word.strip("()[]") for word in words[start:end])
    marked = words[:start] + [f"/{surname}/"] + words[end:]
    return " ".join(marked) + comma + tail


def _date_and_place(text):
    """Split "about 1931, Ohio". What cannot be read as a date stays together and is kept word for word."""
    date, place = dates.date_and_place(text)
    return (text, "") if not date and re.search(r"\d{3}", text) else (date, place)


def _gedcom_date(text):
    """A date in plain words as GEDCOM writes it, or None."""
    for pattern, shape in (
        (r"between (.+) and (.+)", "BET {} AND {}"),
        (r"from (.+) to (.+)", "FROM {} TO {}"),
        (r"from (.+)", "FROM {}"),
        (r"to (.+)", "TO {}"),
        (r"(?:about|abt\.?|circa|c\.) (.+)", "ABT {}"),
        (r"calculated (.+)", "CAL {}"),
        (r"estimated (.+)", "EST {}"),
        (r"before (.+)", "BEF {}"),
        (r"after (.+)", "AFT {}"),
        (r"(.+)", "{}"),
    ):
        match = re.fullmatch(pattern, text, re.I)
        if match:
            days = [_day(part) for part in match.groups()]
            if all(days):
                return shape.format(*days)
    return None


def _day(text):
    text = re.sub(r"^([A-Za-z]{3,9})\.? (\d{1,2}),? (?=\d{4}$)", r"\2 \1 ", text)  # May 3, 1900
    match = re.fullmatch(r"(?:(?:(\d{1,2}) )?([A-Za-z]{3,9})\.? )?(\d{4})", text)
    if not match:
        return None
    day, month, year = match.groups()
    if month and month[:3].lower() not in dates.CODES:
        return None
    return " ".join(filter(None, (day, month and month[:3].upper(), year)))
