"""Where to look, a planned search of the archives that offer a public search interface, the search addresses of
the big sites that need a sign-in, and what the owner has allowed there.

Nothing is sent unless `send` is called. Every other site is opened by the person, in their own browser.
The interfaces need no key. Their documentation:

- Library of Congress newspapers: https://www.loc.gov/apis/json-and-yaml/ and, for the pace,
  https://www.loc.gov/apis/json-and-yaml/working-within-limits/ and https://www.loc.gov/legal/ (read 2026-12-30).
  Its search filters by `dates` and `fa=location_state:`. It ignores `start_date`, `end_date` and `ops`.
- Internet Archive: https://archive.org/advancedsearch.php
"""

import http.client
import json
import re
import shlex
import time
from itertools import takewhile
from pathlib import Path
from urllib.parse import parse_qs, quote, urlencode, urlsplit

from . import __version__, coverage, dates, privacy
from . import tree as T
from .case import COMMAND, Refused, fold, require, write
from .spellings import _split

SITES = Path(__file__).parent / "data" / "sites.json"
ACCESS = ("open", "account", "no-agents")
ENDPOINTS = {
    "loc": "https://www.loc.gov/collections/chronicling-america/",
    "internet-archive": "https://archive.org/advancedsearch.php",
}
# Searches that are not sent, with what an agent is told instead.
CLOSED = {
    "open-archives": "The robots.txt of Open Archives shuts out AI agents, and its terms for a search by program could "
    "not be read, so nothing is sent. The owner can search https://www.openarchieven.nl/ in their own browser",
}
# The Library of Congress's service for the words on a newspaper page
TEXT = "https://tile.loc.gov/text-services/word-coordinates-service"
IMAGES = "https://tile.loc.gov/image-services/iiif/"  # and for the scan of it
YEARS = (1690, 2000)  # around every newspaper the Library holds
AGENT = f"kinsmith/{__version__} (personal family history tool)"
LIMIT, TIMEOUT, MAX_BODY = 25, 25, 2 * 1024 * 1024
SLOW = {"www.loc.gov": 60}  # the Library says its searches can be slow
GAP = 3.0  # seconds between requests to one site, unless its row in the list asks for more
SNIPPETS, SNIPPET = 5, 300  # results given their words, one request each, and how many letters


def sites(path=SITES):
    """The known record sites. A list that cannot be read stops the work: it is never taken as empty."""
    try:
        rows = json.loads(Path(path).read_text(encoding="utf-8"))["sites"]
        good = rows and all(map(_complete, rows))
    except (OSError, ValueError, KeyError, TypeError):
        good = False
    require(good, f"The list of record sites ({Path(path).name}) is missing or damaged. Install Kinsmith again")
    return rows


def _complete(row):
    words = all(isinstance(row[field], str) for field in ("host", "name", "holds", "tip"))
    words = words and isinstance(row.get("gap", GAP), (int, float))
    return words and row["host"] and row["name"] and row["access"] in ACCESS and isinstance(row["countries"], list)


def _known_as(name, records):
    """The name the record list uses for a country, so that England, UK and USA find their sites."""
    return (coverage.country(name, records) or name).lower()


def guide(region=None, path=SITES):
    """One row for each site and country, or only those for one country and for anywhere."""
    listed, records, found = sites(path), coverage.load(), []
    wanted = region and _known_as(region, records)
    if wanted:
        known = {"anywhere", *(key.lower() for key in records["countries"])}
        known |= {_known_as(c, records) for site in listed for c in site["countries"]}
        require(wanted in known, f"{region} was not recognised. Give a country, such as England, or nothing for all")
    for site in listed:
        countries = [c.lower() for c in site["countries"]]
        for country in ["anywhere"] if "anywhere" in countries else countries:
            if not wanted or country == "anywhere" or _known_as(country, records) == wanted:
                row = {"region": country, "name": site["name"], "url": f"https://{site['host']}/"}
                found.append(dict(row, start_with=site["tip"], holds=site["holds"], access=site["access"]))
    return found


def requests(case):
    """What the case remembers of the sites: when each was last asked, how long to wait and who refused."""
    return case.json("requests.json") if (case.folder / "requests.json").is_file() else {}


def keep_requests(case, held):
    write(case.folder / "requests.json", json.dumps(held) + "\n")


def keep_delay(case, board, host, seconds):
    """Keep the wait that a site's robots.txt asks for, so that the next command knows it before it asks anything."""
    with board.tx():
        times = requests(case)
        delays = {key: value for key, value in times.get("delays", {}).items() if key != host}
        if seconds:
            delays[host] = seconds
        if delays != times.get("delays", {}):
            keep_requests(case, dict(times, delays=delays))


def wait(case, board, host, path=SITES, clock=time.time, sleep=time.sleep):
    """Leave a gap between requests to one site, as long as it asks. The turn is booked in the case, then waited for."""
    asks = next((s for s in sites(path) if "gap" in s and f".{host}".endswith("." + s["host"])), None)
    name, gap = (asks["host"], asks["gap"]) if asks else (host, GAP)
    with board.tx():
        times = requests(case)
        now = clock()
        gap = max(gap, times.get("delays", {}).get(host, 0))
        turn = max(now, min(times[name], now + 600) + gap) if name in times else now
        keep_requests(case, dict(times, **{name: turn}))
    if turn > now:
        sleep(turn - now)


def _state(name):
    """A state as the newspaper search writes it. One it does not know would find nothing and look like an answer."""
    known = coverage.load()["countries"]["United States"]
    state = " ".join(name.lower().split())
    whole = {"united states", "united states of america", "new england", "u.s."}
    require(
        state in ("puerto rico", "virgin islands") or (state in known and len(state) > 3 and state not in whole),
        f"{name} is not a state. Write it in full, such as --state Missouri",
    )
    return state


def search_url(provider, query, limit=5, first=None, last=None, state=None):
    require(provider not in CLOSED, CLOSED.get(provider))
    require(provider in ENDPOINTS, f"Choose one of {', '.join(ENDPOINTS)}")
    require(
        query.strip() and len(query) <= 300 and query.isprintable(), "Give a search of 1 to 300 ordinary characters"
    )
    require(1 <= limit <= LIMIT, f"Ask for 1 to {LIMIT} results")
    fields = {
        "loc": {"q": query, "fo": "json", "c": limit, "sp": 1, "at": "results,pagination"},
        "internet-archive": {"q": query, "output": "json", "rows": limit, "page": 1, "fl": "identifier,title,date"},
    }[provider]
    if first is not None or last is not None or state:
        require(provider == "loc", "--from, --to and --state only go with loc")
    if first is not None or last is not None:
        years = (YEARS[0] if first is None else first), (YEARS[1] if last is None else last)
        in_order = YEARS[0] <= years[0] <= years[1] <= YEARS[1]
        require(in_order, f"Give each year in four figures, from {YEARS[0]} to {YEARS[1]}, the earlier one first")
        fields["dates"] = "{}/{}".format(*years)
    if state:
        fields["fa"] = f"location_state:{_state(state)}"
    return ENDPOINTS[provider] + "?" + urlencode(fields, safe="/:" if provider == "loc" else "")


def parse(provider, body, limit):
    """Read an answer. Anything unexpected is an error, never 'nothing found'."""
    try:
        data = json.loads(body)
        if any(data.get(key) for key in ("error", "errors", "error_code")):
            raise ValueError
        rows, total = _rows(provider, data)
        if type(total) is not int or bool(total) != bool(rows):
            raise ValueError
        records = [_record(provider, row) for row in rows[:limit]]
    except (ValueError, KeyError, TypeError, AttributeError):
        raise Refused("The archive's answer could not be read. This says nothing about what it holds") from None
    return {"total": total, "records": records}


def _rows(provider, data):
    if provider == "loc":
        return data["results"], data["pagination"]["of"]
    return data["response"]["docs"], data["response"]["numFound"]


def _record(provider, row):
    if provider == "internet-archive":
        url = "https://archive.org/details/" + quote(row["identifier"], safe="")
        return {"url": url, "title": row.get("title"), "date": row.get("date")}
    record = {"title": row.get("title"), "date": row.get("date")}
    # The Library's page views refuse programs, so the address is that of the page's words, built here on the one
    # host that serves them. A result without words has none.
    segment = parse_qs(urlsplit(row.get("word_coordinates_url") or "").query).get("segment")
    # A record lists thumbnails of the scan. The same service gives it whole, which small print needs.
    scans = [url for url in row.get("image_url") or [] if url.startswith(IMAGES)]
    if scans:
        record["image"] = re.sub(r"/full/[^/]+/", "/full/pct:100/", scans[0].split("#")[0])
    return {"url": _service(segment[0], full_text=1), **record} if segment else record


def _service(segment, **asked):
    return f"{TEXT}?{urlencode(dict(segment=segment, format='alto_xml', **asked))}"


def _get(url):
    """One request, no retries and no redirects."""
    parts = urlsplit(url)
    connection = http.client.HTTPSConnection(parts.hostname, timeout=SLOW.get(parts.hostname, TIMEOUT))
    try:
        connection.request(
            "GET", f"{parts.path}?{parts.query}", headers={"Accept": "application/json", "User-Agent": AGENT}
        )
        response = connection.getresponse()
        require(
            response.status != 429,
            "The archive says it has had too many requests. Nothing was searched. Wait at least an hour",
        )
        require(
            response.status == 200,
            f"The archive answered {response.status}. Nothing was searched. Do not work around a refusal",
        )
        body = response.read(MAX_BODY + 1)
        require(len(body) <= MAX_BODY, "The archive's answer was too large to read")
    except (OSError, http.client.HTTPException) as error:
        raise Refused(f"The archive could not be reached ({type(error).__name__}). Nothing was searched") from None
    finally:
        connection.close()
    return body


def _snippet(body):
    """The words around the first match on a page, or an error if the answer is not the one expected."""
    said = " ".join(next(iter(json.loads(body).values()))["relevant_snippet"].split())
    start = max(0, said.find("[[tag]]") - SNIPPET // 3)
    return re.sub(r"\[\[/?tag\]\]", "", said)[start : start + SNIPPET]


def send(provider, query, limit=5, wait=lambda host: None, **how):
    """The search, then for the first newspaper pages the words around the match. `wait` is called before each."""
    url = search_url(provider, query, limit, **how)
    wait(urlsplit(url).hostname)
    found = parse(provider, _get(url), limit)
    if provider == "loc" and not found["total"]:  # seen 2026-12-30: nothing, then 348 pages for the same search
        found["note"] = "The Library can answer with nothing when it is busy. Run this once more before you believe it"
    pages = [r for r in found["records"] if provider == "loc" and "url" in r]
    for record in pages[:SNIPPETS]:
        segment = parse_qs(urlsplit(record["url"]).query)["segment"][0]
        url = _service(segment, q=query, relevant_snippet=1)
        wait(urlsplit(url).hostname)
        try:
            record["snippet"] = _snippet(_get(url))
        except (Refused, ValueError, KeyError, TypeError, AttributeError, StopIteration) as error:
            why = str(error) if isinstance(error, Refused) else "A page's words could not be read"
            found["note"] = f"The results stand, but not every one has its words. {why}"
            break
    return found


# The big sites that need a sign-in. Their addresses are built for the owner to open and are never sent from here.
# docs/data.md says where each format is documented. None has been tried signed in.


def _query(rows):
    """Fields as an address holds them. What is not known is left out, and the first value of a field wins."""
    found = {}
    for field, value in rows:
        if value != "":
            found.setdefault(field, quote(str(value), safe=""))
    return "&".join(f"{field}={value}" for field, value in found.items())


def _middle(low, high):
    """A range of years as one year and a number of years either side."""
    return (low + high) // 2, (high - low + 1) // 2


def _familysearch(given, surname, events, relatives):
    rows = [("q.givenName", given), ("q.surname", surname)]
    for event, years, place in events:
        low, high = years or ("", "")
        rows += [(f"q.{event}LikeDate.from", low), (f"q.{event}LikeDate.to", high), (f"q.{event}LikePlace", place)]
    for role, first, last in relatives:
        rows += [(f"q.{role}GivenName", first), (f"q.{role}Surname", last)]
    return _query(rows)


FINDMYPAST_YEARS = {"birth": "yearofbirth", "marriage": "eventyear", "death": "yearofdeath"}
FINDMYPAST_NAMES = {
    "father": ("fatherfirstname", "fatherlastname"),
    "mother": ("motherfirstname", "mothersmaidenname"),
    "spouse": ("spousefirstname", "spouselastname"),
}


def _findmypast(given, surname, events, relatives):
    rows = [("firstname", given), ("firstname_variants", "true" if given else ""), ("lastname", surname)]
    for event, years, place in events:
        if years:
            year, spread = _middle(*years)
            field = FINDMYPAST_YEARS[event]
            rows += [(field, year), (f"{field}_offset", next((n for n in (2, 5, 10, 20) if n >= spread), 40))]
        rows += [("keywordsplace", place), ("keywordsplace_proximity", 5 if place else "")]
    for role, first, last in relatives:
        rows += zip(FINDMYPAST_NAMES[role], (first, last))
    return _query(rows)


def _plus(text):
    return "+".join(quote(word, safe="") for word in text.replace("_", " ").split())


def _ancestry(given, surname, events, relatives):
    rows = [f"name={_plus(given)}_{_plus(surname)}"]
    for event, years, place in events:
        year, spread = _middle(*years) if years else ("", 0)
        where = "-".join(filter(None, map(_plus, place.split(","))))
        if year or where:
            rows.append(f"{event}={year}" + (f"_{where}" if where else ""))
        if year:
            rows.append(f"{event}_x={spread}-0-0")
    rows += [f"{role}={_plus(first)}_{_plus(last)}" for role, first, last in relatives]
    return "&".join(rows)


# Where MyHeritage takes each relative: the field for the name, and the field that says who it is.
MYHERITAGE_KIN = {
    "father": ("qrelative_relativeName", "qrelatives-relative"),
    "mother": ("qaddRelative_1_addRelativeName", "qrelatives-addRelative_1"),
    "spouse": ("qaddRelative_2_addRelativeName", "qrelatives-addRelative_2"),
}


def _slashed(text):
    """MyHeritage writes a space inside one value as %2F3, and a full stop as %2F2."""
    return quote(" ".join(text.split()), safe="").replace("%20", "%2F3").replace(".", "%2F2")


def _myname(given, surname):
    return "Name" + "".join(f"+{part}.{_slashed(word)}" for part, word in (("fn", given), ("ln", surname)) if word)


def _myheritage(given, surname, events, relatives):
    rows = ["formId=master", "formMode=1", "action=query", f"qname={_myname(given, surname)}"]
    shown = [row for row in events if row[1] or row[2]]
    for (event, years, place), field in zip(shown, ("qevents-event1", "qevents-any%2F1event_1")):
        value = f"{field}=Event+et.{event}"
        if years:
            year, spread = _middle(*years)
            value += f"+ey.{year}+me.true+mer.{2 if spread <= 2 else 10}"
        if place:
            value += f"+ep.{_slashed(place)}+epmo.similar"
        rows.append(value)
    rows += ["qevents=List"] if shown else []
    for role, first, last in relatives:
        field, kind = MYHERITAGE_KIN[role]
        rows += [f"{field}={_myname(first, last)}+lnmsrs.false", f"{kind}=Relative+rt.{role}+rn.*{field}"]
    rows += ["qrelatives=List"] if relatives else []
    return "&".join(rows)


# One row a site, the one to try first at the top: its search page, how a search is written there, and a warning.
LOOKUPS = {
    "familysearch": (
        "FamilySearch",
        "https://www.familysearch.org/search/record/results",
        _familysearch,
        "Free with an account. Take a record, not a Family Tree profile.",
    ),
    "ancestry": (
        "Ancestry",
        "https://www.ancestry.com/search/",
        _ancestry,
        "Paid. Take a record, not a member's tree or a hint.",
    ),
    "findmypast": (
        "Findmypast",
        "https://www.findmypast.co.uk/search/results",
        _findmypast,
        "Paid. Take a record, not a tree.",
    ),
    "myheritage": (
        "MyHeritage",
        "https://www.myheritage.com/research",
        _myheritage,
        "Paid. Its terms bar AI agents, so only you use it.",
    ),
}
# The other addresses of the big sites: one site, one set of terms. From
# https://github.com/RobPavey/wikitree-sourcer/blob/master/extension/manifest.json
OTHER_ADDRESSES = {
    "ancestry.com": tuple(f"ancestry.{end}" for end in "co.uk ca com.au de fr it mx se".split()),
    "findmypast.co.uk": ("findmypast.com", "findmypast.ie", "findmypast.com.au"),
}


def bare_host(name):
    """ancestry.com from ancestry.com, www.ancestry.com or the address of its front page."""
    return re.sub(r"^(?:https?://)?(?:www\.)?", "", name.strip().lower()).split("/")[0]


def main_address(host):
    """The address this list knows a site by."""
    return next((main for main, others in OTHER_ADDRESSES.items() if host in others), host)


def _chosen(site):
    """(key, host to write it on, or None) for the name of a search or any address of its site."""
    if site in LOOKUPS:
        return site, None
    host = bare_host(site)
    home = f"www.{main_address(host)}"
    key = next((key for key, row in LOOKUPS.items() if urlsplit(row[1]).hostname == home), None)
    require(key, f"lookup writes addresses for {', '.join(LOOKUPS)}, or one of their other addresses")
    return key, f"www.{host}"


# A day and its month with no year: a date all the same, and no part of a place
_MONTH = rf"\b(?:{'|'.join(sorted(coverage.MONTHS, key=len, reverse=True))})\b\.?"
_DAY = r"\d{1,2}(?:st|nd|rd|th)?"
_YEARLESS = re.compile(
    r"(?:\b(?:on|born|died|baptised|buried|married) +)?(?:\bthe +)?"
    rf"(?:(?<!\d){_DAY} *(?:of +)?{_MONTH}|{_MONTH} *{_DAY}\b)"
    r"(?![.,]? *,? *\d{4})|\(julian\)",  # with its year, the date is taken out below
    re.I,
)


# Said of a time that nobody can date, as in "don't know, before the war"
_SPOKEN = re.compile(r"n't\b|\?|\b(war|know|sure|unknown|before|after|during|when|ago|young)\b", re.I)


# What a search is for: the events it names, the relatives their records usually name, and the words for it.
FOR = {
    None: (("birth", "death"), (), "an entry that fits", "To find records that name this person"),
    "birth": (("birth",), T.ROLES, "the birth or baptism entry", "A birth or baptism entry names the parents"),
    "marriage": (("marriage",), ("spouse",), "the marriage entry", "A marriage entry ties the two of them together"),
    "death": (("death",), ("spouse",), "the death or burial entry", "A death or burial entry says when and where"),
}
HAPPENED = {"birth": "born", "marriage": "married", "death": "died"}


def _in_date(word):
    return any(c.isdigit() for c in word) or fold(word.replace(".", "")) in coverage.DATE_WORDS


def _dated(words):
    """How many of the words, from the first, belong to a date. Without a number they are a name, such as Spring."""
    run = list(takewhile(_in_date, words))
    return len(run) if any(c.isdigit() for c in "".join(run)) else 0


def _place(text):
    """The place in words that may hold a date as well."""
    found = []
    for part in str(text or "").split(","):
        words = _YEARLESS.sub(" ", part).split()
        words = words[_dated(words) :]
        words = words[: len(words) - _dated(words[::-1])]
        said = r"^(?:(?:probably|possibly|perhaps|likely|in|at|near|on|born|died)(?:\s+|$))+"
        place = re.sub(said, "", " ".join(words), flags=re.I)
        if coverage._is_place(place) and not _SPOKEN.search(place):
            found.append(place)
    return ", ".join(found)


def _parts(name):
    """Given names and surname as a search form takes them: no nickname, nothing in brackets, no Jr."""
    plain = re.sub(r"\([^)]*\)|\[[^\]]*\]|\"[^\"]*\"|\u201c[^\u201d]*\u201d|[?_,]", " ", name)
    words = [w for w in plain.split() if w.casefold().strip(".") not in privacy.SUFFIXES]
    return _split(" ".join(words)) if len(words) > 1 else (" ".join(words), "")


def _kin(tree, key, role):
    """The claim for one parent or a spouse: the best rated one that was not rejected."""

    def fits(claim):
        if role in T.ROLES:
            return claim["kind"] == "parent" and claim["person"] == key and claim["role"] == role
        return claim["kind"] == "marriage" and key in (claim["person"], claim["other"])

    claims = [c for c in tree["claims"] if c["rating"] != "rejected" and fits(c)]
    return max(claims, key=lambda c: T.RATINGS.index(c["rating"]), default=None)


def _cleared(tree, person, alive):
    """Nobody who may be living goes into an address."""
    if person["id"] in alive:
        privacy.refuse_living(tree, person["name"], undone="printed")
        raise Refused(f"{person['id']} may be living, so nothing about them goes into an address")


def _apart(found, sharing, known):
    """Whether the years in an address are those of the dead person alone, and of none who share the name.

    Nobody living has a year of death. A birth or a marriage tells two people apart only when the other one's own
    birth year is known and does not fit.
    """
    years = {what: span for what, span, _ in found if span}
    if "death" in years:
        return True

    def another(first, last):
        early = first is not None and any(high < first for _, high in years.values())
        return early or (last is not None and "birth" in years and years["birth"][0] > last)

    return all(another(*_born(known, person["id"])) for person in sharing)


def _born(known, key):
    """(the earliest, the latest) year in which somebody can have been born, by every date of birth given for them.

    None is no limit on that side: "before 1960", "after 1900" and words that are not understood as a date.
    """
    given = [date for kind, date, _ in known.events[key] if kind == "birth" and dates.ANY_YEAR.search(date or "")]
    said = [dates.read(dates.split(date)[0]) for date in given]
    if not said or not all(said):
        return None, None
    first, last = [row.first for row in said], [row.last for row in said]
    return None if None in first else min(first), None if None in last else max(last)


def lookup(tree, key, site=None, event=None, spelling=None):
    """One search address a site, for the owner to open. Nothing is sent."""
    people = {p["id"]: p for p in tree["people"]}
    require(key in people, f"No person {key} in this case")
    require(
        spelling is None or (spelling.strip() and spelling.isprintable() and len(spelling) <= 100),
        "Give a name of 1 to 100 ordinary characters",
    )
    events, roles, sought, why = FOR[event]
    alive = T.living(tree)
    living = privacy.living_people(tree, alive)
    _cleared(tree, people[key], alive)
    kin, marriage, left_out = [], {}, []
    for role in roles:
        claim = _kin(tree, key, role)
        if claim:
            other = claim["other"] if claim["person"] == key else claim["person"]
            _cleared(tree, people[other], alive)
            if privacy.named(people[other]["name"], living):  # their years do not go in, so nothing would tell
                left_out.append(role)
            else:
                kin.append((role, people[other]["name"]))
            marriage = claim if role == "spouse" and event == "marriage" else marriage
    if marriage:  # another marriage must not lend this one its date or place
        others = [c for c in tree["claims"] if c["kind"] == "marriage" and c is not marriage]
        known = coverage.Known(dict(tree, claims=[c for c in tree["claims"] if c not in others]))
    else:
        known = coverage.Known(tree)
    found = []
    for what in events:
        years = known.dated(key, what)
        if years and years[0] == years[1]:
            years = years[0] - 2, years[1] + 2
        places = known.places(key, what)
        place = max(map(_place, places), key=lambda p: (p.count(","), len(p)), default="")
        found.append((what, years, place))
    name = " ".join((spelling or people[key]["name"]).split())
    given, surname = _parts(name)
    require(given or surname, "That name has no words to search for")
    sharing = privacy.namesakes(people[key], living)
    require(
        not sharing or _apart(found, sharing, known),
        f"{key} shares a name with somebody who may be living, and no year in this search tells them apart. Give one: "
        f"{COMMAND} set {key} --died YEAR. Or the owner can type the search in their own browser",
    )
    besides = {person["id"] for person in sharing}
    privacy.refuse_living(tree, name, undone="printed", besides=besides)
    for place in (place for _, _, place in found):
        privacy.refuse_living(tree, place, undone="printed")
    relatives = [(role, *_parts(who)) for role, who in kin]
    rows = []
    for chosen, host in [_chosen(site)] if site else [(key, None) for key in LOOKUPS]:
        title, page, write, note = LOOKUPS[chosen]
        page = page.replace(urlsplit(page).hostname, host) if host else page
        url = f"{page}?{write(given, surname, found, relatives)}"
        privacy.refuse_living(tree, url, undone="printed", besides=besides)
        rows.append({"site": chosen, "name": title, "url": url, "note": note})
    facts = [
        f"{HAPPENED[what]} {f'{years[0]} to {years[1]}' if years else ''}{f' in {place}' if place else ''}"
        for what, years, place in found
        if years or place
    ]
    named = " and ".join(who for _, who in kin)
    if named:
        sought += f" {'of them and' if event == 'marriage' else 'naming'} {named}"
    return {
        "about": ", ".join([name, *(" ".join(f.split()) for f in facts)]),
        "sought": sought,
        "why": why,
        "rows": rows,
        "shared": bool(sharing),
        "left_out": left_out,
    }


def _question_about(tree, cards, key):
    """The open question to put a search under: one about their parents, or one that rests on a claim about them."""
    waiting = [c for c in cards if c["status"] not in ("done", "stale")]
    theirs = {c["id"] for c in tree["claims"] if key in (c["person"], c.get("other"))}
    own = sorted((c for c in waiting if (c.get("place") or [None])[0] == key), key=lambda c: c["id"])
    return next((c["id"] for c in own or waiting if own or theirs & set(c["claims"])), None)


def lookup_text(tree, cards, key, site=None, event=None, spelling=None):
    """The addresses as the owner reads them, ending with the command that puts the first one on their list."""
    found = lookup(tree, key, site, event, spelling)
    lines = ["Nothing was sent. These are for your own browser.", NOTICE, "", found["about"]]
    if found["shared"]:
        lines.append(
            f"{key} shares this name with somebody who may be living. Take only a record that fits these years."
        )
    lines += [f"The {role} is left out: somebody who may be living has that name." for role in found["left_out"]]
    for row in found["rows"]:
        lines += ["", row["name"], f"  {row['url']}", f"  Look for {found['sought']}. {row['note']}"]
    first = found["rows"][0]
    question = _question_about(tree, cards, key)
    lines += ["", f"To put the {first['name']} search on your list:"]
    if not question:
        lines.append(f"No open question is about {key}. Put an ID from {COMMAND} questions in place of QUESTION.")
    path = f"documents/{key}-{f'{event}-' if event else ''}{first['site']}.jpg"
    command = [COMMAND, "need", "add", "--question", question or "QUESTION", "--kind", "open"]
    task, address = "Open the search", ["--url", first["url"]]
    if found["shared"]:  # there, an address does not say whom it is about, and would be refused
        again = [COMMAND, "lookup", key, "--site", first["site"], *(["--for", event] if event else [])]
        task, address = f"Run {' '.join(again)}, open the address it gives", []
    command += ["--what", f"{task} and save {found['sought']}: {found['about']}", "--why", found["why"]]
    command += [*address, "--save-as", path]
    return "\n".join([*lines, f"  {shlex.join(command)}"])


# The owner may let an agent read a site in the owner's own browser. Off until they say, one site at a time.
NOTICE = (
    "Keeping to each site's terms and conditions is your own responsibility. "
    "This is not legal advice, and terms change."
)


def listed(name, path=SITES):
    """The row for a site as the owner writes it: ancestry.com, or the address of its front page."""
    host = main_address(bare_host(name))
    row = next((s for s in sites(path) if s["host"] == host), None)
    require(row, f"{name} is not on the list of sites. See: {COMMAND} archives")
    return row


def allowed(tree):
    """The sites the owner has turned on, as far as they can be: never one whose terms bar agents."""
    may = {s["host"] for s in sites() if s["access"] != "no-agents"}
    named = (main_address(row["site"]) for row in tree.get("allowed", []))
    return list(dict.fromkeys(host for host in named if host in may))


def allow_text(row):
    """What is known of a site's terms, for the owner to read before they decide."""
    if "terms" in row["source"].lower():
        about = "Its terms"
    else:
        about = "We hold no address for its terms, so read them on the site. What we know comes from"
    others = OTHER_ADDRESSES.get(row["host"])
    return "\n".join(
        [
            f"{row['name']} ({row['host']})",
            *([f"Also at {', '.join(others)}. The same answer covers them."] if others else []),
            f"What we know, checked {row['checked']}: {row['tip']}",
            f"{about}: {row['source']}",
            "",
            "This is not legal advice, and terms change. Reading the terms and keeping to them is your "
            "responsibility. The site may close your account if it objects. To let your agent read pages there in "
            f"your own browser, one at a time: {COMMAND} allow {row['host']} --yes",
        ]
    )
