"""One local index of names, readings, claims, sources, past searches and saved page text.

index.sqlite is derived from the case and brought up to date whenever something changed. It decides nothing.
"""

import hashlib
import html
import json
import os
import re
import shutil
import sqlite3
import subprocess
import time
from bisect import bisect
from collections import defaultdict
from contextlib import closing, suppress
from difflib import SequenceMatcher
from itertools import accumulate
from pathlib import Path
from tempfile import NamedTemporaryFile

from . import decode, privacy
from . import tree as T
from .case import COMMAND, WORDS, Refused, digest, fold, looked_for, require
from .fetch import _readable, signature
from .look import KINDS
from .plan import questions

BOOKKEEPING = ("hash", "previous", "packet", "people", "date", "named", "sha256", "opened", "review")
LAYERS = ("name", "reading", "claim", "source", "search", "page")
PICTURES = (*KINDS, ".pdf")  # what `look` and `sheet` show
HTML = (".html", ".htm")
PAGES = (".txt", ".md", *HTML)  # the saved files whose words a plain `search` reads
TEXT = (".txt", ".md", ".ged", ".pdf", *HTML)  # the files whose words can be searched
PDF_SECONDS = 10  # how long pdftotext is given for one file
READS = 3  # raised when a file's words are read or folded differently, so that none are kept from an older index
WIDTH, REACH = 600, 300  # characters shown around a match, and how far apart words are still one place
SETTLED = 2  # seconds. A disk may keep no finer times, so a file changed again this soon can look the same
UNFINISHED = "tmp-index-"  # how the files of a build begin, which stay behind when it is killed
# A word, with any accents that are written as marks of their own.
WORD = re.compile(
    r"[^\W_]+(?:[\u0300-\u036f\u0483-\u0489\u0591-\u05c7\u064b-\u065f\u1ab0-\u1aff\u1dc0-\u1dff]+[^\W_]*)*"
)
SCHEMA = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE passage (id INTEGER PRIMARY KEY, layer TEXT NOT NULL, ref TEXT NOT NULL, source TEXT, origin TEXT,
    place TEXT, body TEXT NOT NULL);
CREATE TABLE spelling (word TEXT NOT NULL, other TEXT NOT NULL, PRIMARY KEY (word, other)) WITHOUT ROWID;
CREATE VIRTUAL TABLE words USING fts5(text);
CREATE TABLE page (name TEXT PRIMARY KEY, ord INTEGER NOT NULL, stamp TEXT NOT NULL, first INTEGER NOT NULL,
    last INTEGER NOT NULL, source TEXT, origin TEXT, doubt TEXT NOT NULL);
"""
VERSION = digest([READS, SCHEMA])


def _pages(case):
    """The saved files whose words `search` reads. A page saved with its words beside it is read once, from those."""
    root = case.folder / "documents"
    wanted = (*PAGES, ".pdf") if shutil.which("pdftotext") else PAGES  # so that one installed later is put to use
    found = [p for p in root.rglob("*") if p.suffix.lower() in wanted]
    found = [p for p in found if p.is_file() and not p.is_symlink()]
    return sorted(p for p in found if p.suffix.lower() not in (*HTML, ".pdf") or not p.with_suffix(".txt").is_file())


def _seen(text):
    """Without what cannot be seen. A word that a soft hyphen breaks at the end of a line is joined on that line."""
    if not text.isascii():
        if "\u00ad" in text:
            text = re.sub("\u00ad[ \t]*(\r?\n)[ \t]*(\\S*)", r"\2\1", text)
        for mark in decode.UNSEEN:  # asked for one at a time: many times faster over a book than any other way
            if mark in text:
                text = text.replace(mark, "")
    return text


def _pdf_text(path):
    """The words a PDF holds as text, with a form feed after each page. A scan holds none."""
    require(shutil.which("pdftotext"), "nothing here reads a PDF")
    words = ["pdftotext", "-enc", "UTF-8", str(path.resolve()), "-"]
    try:
        done = subprocess.run(words, capture_output=True, timeout=PDF_SECONDS)
    except (OSError, subprocess.TimeoutExpired):
        raise Refused("it could not be read as a PDF") from None
    text = _seen(done.stdout.decode("utf-8", "replace"))
    require(done.returncode == 0 and text.strip(), "no words could be read from it")
    return text


def _read(path):
    """(the words of a saved file, whether they were read for sure, and for a page all of it, with its code).

    Refused, saying why, when there are no words in it to search.
    """
    if path.suffix.lower() == ".pdf":
        return _pdf_text(path), False, ""  # often a machine's reading of a scan, so never sure
    data, suffix = path.read_bytes(), path.suffix.lower()
    require(data and not data.isspace(), "it is empty")
    require(not signature(data) and not data.startswith(b"PK\x03\x04"), "it is not text")
    charset = decode.declared(data) if suffix in HTML else ""
    if suffix == ".ged":
        charset = decode.gedcom_charset(data)
    text, sure = decode.decode(data, charset)
    start = (text or "")[:65536]  # binary shows at the start, and a whole book takes long to look through
    require(text is not None and len(decode.CONTROLS.findall(start)) * 100 <= len(start), "it is not text")
    code = ""
    if suffix in HTML:
        try:
            code, text = text, _readable(text)
        except Refused:
            raise Refused("the page is too broken to read") from None
    else:
        if suffix == ".ged":  # a long value goes on in a CONC line, which may break it inside a word
            text = re.sub(r"(\r?\n) *\d+ +CONC ?(\S*)", r"\2\1", text)
        text = html.unescape(text)
    text = _seen(text)
    require(text and not text.isspace(), "it holds no words")
    return text, sure and not data.startswith(b"{\\rtf"), code  # a word processor writes its accents as codes


def _stamp(found):
    """What shows that a file may have changed. The last of the three moves even when a time of writing is put back."""
    return f"{found.st_size} {found.st_mtime_ns} {found.st_ctime_ns}"


def _fingerprint(case):
    pages = [(str(p), _stamp(p.stat())) for p in _pages(case)]
    return digest([VERSION, case.read("tree.json"), case.read("searches.jsonl"), pages])


def connect(case):
    """Open the index, first bringing it up to date if the case has changed."""
    path, now = case.folder / "index.sqlite", _fingerprint(case)
    db = _open(path, now)
    for _ in range(3):  # again only when another process has put an older one in its place meanwhile
        if db:
            return db
        _build(case, path, now)
        db = _open(path, now, built=True)
        if not db:
            now = _fingerprint(case)
            db = _open(path, now, built=True)
    require(db, "Other commands keep replacing the index. Try again in a moment")
    return db


def _open(path, now, built=False):
    """The index, if it is there and was made from the case as `now` says it is.

    One that read a file only just changed answers the command that built it. The next one reads that file again.
    """
    if not path.is_file():
        return None
    try:
        db = sqlite3.connect(path)
    except sqlite3.DatabaseError:
        return None  # closed to reading: it holds nothing of its own, so it is made again
    try:
        current = db.execute("SELECT value FROM meta WHERE key = 'fingerprint'").fetchone() == (now,)
        if current and (built or not db.execute("SELECT 1 FROM page WHERE stamp = ''").fetchone()):
            db.row_factory = sqlite3.Row
            return db
    except sqlite3.DatabaseError:
        pass
    db.close()
    return None


def _build(case, path, now):
    """Make a new index beside the old one and put it in its place, so that nobody ever reads one half made.

    It begins as a copy of the old one, to keep the words of the files that have not changed: indexing a long book again
    takes far longer than copying. An old one that is damaged, or from another version, is not built on.
    """
    for left in case.folder.glob(UNFINISHED + "*"):
        with suppress(OSError):  # another command may clear it first
            if time.time() - left.stat().st_mtime > 3600:  # no build takes an hour
                left.unlink()
    with NamedTemporaryFile(dir=case.folder, prefix=UNFINISHED, delete=False) as out:
        fresh = Path(out.name)
    try:
        try:
            kept = _copied(path, fresh) and _write(case, fresh, now)
        except (sqlite3.DatabaseError, OSError):
            kept = False
        if not kept:
            fresh.write_bytes(b"")
            _write(case, fresh, now, SCHEMA)
        _, seal = _sealed(fresh)
        with fresh.open("r+b") as out:  # the two numbers that SQLite's header leaves for a program's own use
            out.seek(60)
            out.write(seal[:4])
            out.seek(68)
            out.write(seal[4:])
        os.replace(fresh, path)
    except BaseException:
        os.unlink(fresh)
        raise


def _sealed(path, copy=None):
    """(the seal the file carries, the one that fits what it holds), writing it all to `copy` on the way."""
    with path.open("rb") as file:
        block = file.read(1 << 20)
        carried = block[60:64] + block[68:72]
        found = hashlib.sha256(block[:60] + block[64:68] + block[72:])
        while block:
            if copy:
                copy.write(block)
            block = file.read(1 << 20)
            found.update(block)
    return carried, found.digest()[:8]


def _copied(old, new):
    """Copy the old index over the new file. Says whether it is whole: exactly as it was when it was made."""
    if not old.is_file():
        return False
    with new.open("wb") as out:
        carried, found = _sealed(old, out)
    return carried == found


def _write(case, path, now, schema=""):
    """Fill an empty file, or bring a copy of an older index up to date. False when the copy is of another version."""
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript(schema)
        if not schema and db.execute("SELECT value FROM meta WHERE key = 'version'").fetchone() != (VERSION,):
            return False
        _fill(db, case)
        for row in (("version", VERSION), ("fingerprint", now)):
            db.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", row)
    return True


def _next(db):
    return db.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM passage").fetchone()[0]


def _drop(db, first, last):
    db.execute("DELETE FROM words WHERE rowid BETWEEN ? AND ?", (first, last))
    db.execute("DELETE FROM passage WHERE id BETWEEN ? AND ?", (first, last))


def _passage(db, words, layer, ref, body, source, origin, place):
    """One piece of text, and the words of it, folded, that find it."""
    row = db.execute(
        "INSERT INTO passage (layer, ref, source, origin, place, body) VALUES (?, ?, ?, ?, ?, ?)",
        (layer, ref, source, origin, place, body),
    )
    db.execute("INSERT INTO words (rowid, text) VALUES (?, ?)", (row.lastrowid, words))


def _fill(db, case):
    """Make again everything that comes from the tree and the log, then see to the saved files."""
    tree, log = case.valid_tree(), case.log()
    origin = T.origins(tree)
    before = db.execute("SELECT value FROM meta WHERE key = 'tree'").fetchone()
    if before:
        _drop(db, *json.loads(before[0]))
    db.execute("DELETE FROM spelling")
    start = _next(db)

    def text(layer, ref, body, source=None, place=None):
        _passage(db, fold(body), layer, ref, body, source, origin.get(source), place)

    for person in tree["people"]:
        text("name", person["id"], " / ".join([person["name"], *person["aliases"], *T.dates(person)]))
        for alias in person["aliases"]:
            pair = fold(person["name"]).split(), fold(alias).split()
            if len(pair[0]) == len(pair[1]):
                for a, b in zip(*pair):
                    if a != b:
                        db.executemany("INSERT OR IGNORE INTO spelling VALUES (?, ?)", [(a, b), (b, a)])
    for source in tree["sources"]:
        text("source", source["id"], source["citation"], source["id"])
    for claim in tree["claims"]:
        text("claim", claim["id"], claim["summary"] + " " + claim["reason"])
        for reading in claim["evidence"]:
            text("reading", claim["id"], reading["says"], reading["source"], reading["where"])
    for entry in log:
        said = [entry.get(f, "") for f in ("record", *WORDS, "check")] + entry.get("spellings", [])
        text("search", entry["id"], " / ".join(filter(None, said)), place=entry["locator"])
    db.execute("INSERT OR REPLACE INTO meta VALUES ('tree', ?)", (json.dumps([start, _next(db) - 1]),))
    _fill_pages(db, case, tree, origin)


def _fill_pages(db, case, tree, origin):
    """The words of the saved files. A file that is as the index last saw it keeps its rows, and is not read again.

    Whose file it is comes from the tree as it is now, either way.
    """
    files = {s["file"]: s["id"] for s in tree["sources"] if s.get("file")}
    seen = {r[0]: r[1:] for r in db.execute("SELECT name, stamp, first, last, source, origin, doubt FROM page")}
    db.execute("DELETE FROM page")
    unread = []
    for order, path in enumerate(_pages(case)):
        name = path.relative_to(case.folder).as_posix()
        read, disk = time.time(), path.stat()  # before it is read: a file written meanwhile is read again
        stamp, source = _stamp(disk), files.get(name)
        owner = (source, origin.get(source))
        was = seen.pop(name, None)
        if was and was[0] == stamp:
            _, first, last, *before, doubt = was
            if tuple(before) != owner:
                db.execute("UPDATE passage SET source = ?, origin = ? WHERE id BETWEEN ? AND ?", (*owner, first, last))
        else:
            if was:
                _drop(db, was[1], was[2])
            first, pdf = _next(db), path.suffix.lower() == ".pdf"
            try:
                words, sure, _ = _read(path)
                why = "only the words the PDF holds as text were read, often a machine's reading"
                doubt = "" if sure else f"{name}: {why if pdf else 'some of its letters may be read wrongly'}"
            except Refused as why:
                words, doubt = "", "" if pdf else f"{name}: {why}"  # a PDF with no words is counted with the pictures
            for number, sheet in enumerate(words.split("\f") if pdf else [words], 1):
                for line, body in enumerate(sheet.splitlines(), 1):
                    if found := fold(body):  # once a line: it is what a long book takes its time over
                        place = f"page {number} of the PDF, often a machine's reading" if pdf else f"line {line}"
                        _passage(db, found, "page", name, body.strip(), *owner, place)
            last = _next(db) - 1
            if min(abs(read - disk.st_mtime), abs(read - disk.st_ctime)) < SETTLED:
                stamp = ""  # it matches no file, so this one is read again
        db.execute("INSERT INTO page VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (name, order, stamp, first, last, *owner, doubt))
        unread += filter(None, [doubt])
    for was in seen.values():  # files that are gone
        _drop(db, was[1], was[2])
    db.execute("INSERT OR REPLACE INTO meta VALUES ('unread', ?)", (json.dumps(unread),))


def _places(text, forms, first=0, last=None, longer=False):
    """[from, to, which words] for each place between `first` and `last` where any of the words stands."""
    places, seen = [], {}
    for token in WORD.finditer(text, first, len(text) if last is None else last):
        word = token[0]
        if word not in seen:
            plain = fold(word).split()
            seen[word] = {
                number
                for number, others in enumerate(forms)
                if any(p == o or longer and len(o) > 3 and p.startswith(o) for o in others for p in plain)
            }
        if seen[word]:
            apart = not places or token.start() - places[-1][0] > REACH
            if apart or text.find("\f", places[-1][0], token.start()) >= 0:  # no place runs over two pages of a PDF
                places.append([token.start(), token.end(), set()])
            places[-1][1] = token.end()
            places[-1][2] |= seen[word]
    return places


def _around(text, start, end):
    """About 600 characters of `text` with start to end in the middle, in whole words and on one line.

    Never over a form feed, which is where one page of a PDF ends.
    """
    before, after = text.rfind("\f", 0, start) + 1, text.find("\f", start)
    text = text[before : len(text) if after < 0 else after]
    start, end = start - before, end - before
    first = max(0, min((start + end - WIDTH) // 2, len(text) - WIDTH))
    last = min(len(text), first + WIDTH)
    words = text[first:last].split()
    if len(words) > 1 and first and not text[first - 1].isspace():
        del words[0]
    if len(words) > 1 and last < len(text) and not text[last].isspace():
        del words[-1]
    return ("... " if first else "") + " ".join(words) + (" ..." if last < len(text) else "")


def _lines(text):
    """Where each line of the text begins and the last one ends."""
    return [0, *accumulate(map(len, text.splitlines(keepends=True)))]


def _excerpts(db, hits, forms):
    """Cut each long text down to what is around the match. A page's line is shown with the lines beside it.

    Those are taken from the index, which holds the file as it was read, so no book is read through again for this.
    """
    for hit in hits:
        text, first, last, row = hit["text"], 0, None, hit.pop("row")
        if hit["layer"] == "page":
            page = hit["where"] if hit["where"].startswith("page ") else None  # of a PDF: only its lines go with it
            near = db.execute(  # no line is shorter than one character, so these reach far enough either way
                "SELECT id, body FROM passage WHERE id BETWEEN ? AND ? AND layer = 'page' AND ref = ? "
                "AND (? IS NULL OR place = ?) ORDER BY id",
                (row - WIDTH, row + WIDTH, hit["ref"], page, page),
            ).fetchall()
            first = sum(len(body) + 1 for key, body in near if key < row)
            last = first + len(text)
            text = "\n".join(body for _, body in near)
        elif len(text) <= WIDTH:
            continue
        places = _places(text, forms, first, last)
        start, end, _ = max(places, key=lambda p: len(p[2]), default=(first, first, None))
        hit["text"] = _around(text, start, end)


def search(case, phrase, layer=None, limit=20, copies=False, spellings=False):
    """Find every word together. If nothing has them all, find any of them and say so."""
    terms = list(dict.fromkeys(fold(phrase).split()))
    require(terms, "Give at least one word to search for")
    require(layer is None or layer in LAYERS, f"Layer must be one of {', '.join(LAYERS)}")
    with closing(connect(case)) as db:
        forms = []
        for term in terms:
            others = (
                [r[0] for r in db.execute("SELECT other FROM spelling WHERE word = ?", (term,))] if spellings else []
            )
            forms.append([term, *others])
        groups = ["(" + " OR ".join(f'"{w}"' for w in words) + ")" for words in forms]
        for joined in (" AND ", " OR "):
            rows = [
                dict(r)
                for r in db.execute(
                    "SELECT passage.id AS row, layer, ref, passage.source, passage.origin, place AS 'where', "
                    "body AS text FROM words JOIN passage ON passage.id = words.rowid "
                    "LEFT JOIN page ON layer = 'page' AND page.name = ref "  # kept rows are not numbered in file order
                    "WHERE words MATCH ? AND (? IS NULL OR layer = ?) ORDER BY rank, page.ord, passage.id",
                    (joined.join(groups), layer, layer),
                )
            ]
            if rows:
                break
        hits, first = [], {}
        for row in rows:
            row["all_words"] = joined == " AND "
            key = (row["layer"], row["origin"])
            if row["origin"] and not copies and key in first:
                first[key]["more_from_this_record"] += 1
                continue
            if row["origin"] and not copies:
                first[key] = dict(row, more_from_this_record=0)
                row = first[key]
            hits.append(row)
        hits = hits[:limit]
        _excerpts(db, hits, forms)
    return hits


def doubt(case):
    """What to say when a search has not found all of it and a saved file was not read for sure, or not at all.

    "" when every saved file was.
    """
    with closing(connect(case)) as db:
        unread = json.loads(db.execute("SELECT value FROM meta WHERE key = 'unread'").fetchone()[0])
        searched = {name for (name,) in db.execute("SELECT name FROM page WHERE last >= first")}
    said = []
    if unread:
        more = f"; and {len(unread) - 5} more" if len(unread) > 5 else ""
        said.append(f"Not every saved file could be read for sure: {'; '.join(unread[:5])}{more}")
    bare = sorted(  # the files whose words are not saved beside them
        (p.relative_to(case.folder).as_posix(), p.suffix.lower())
        for p in (case.folder / "documents").rglob("*")
        if not p.name.startswith(".") and p.is_file() and not p.with_suffix(".txt").is_file()
    )
    pictures = [name for name, suffix in bare if suffix in PICTURES and name not in searched]
    if len(pictures) == 1:
        said.append(f"1 saved picture or PDF has no words to search: {pictures[0]}")
    elif pictures:
        said.append(f"{len(pictures)} saved pictures and PDFs have no words to search, such as {pictures[0]}")
    others = [name for name, suffix in bare if suffix not in (*PICTURES, *PAGES)]
    if others:
        keys = {s["file"]: s["id"] for s in case.tree()["sources"] if s.get("file")}
        how = {
            name: f"search it with: {COMMAND} search WORDS --in {keys[name]}"
            for name in others
            if name in keys and Path(name).suffix.lower() in TEXT
        }
        others.sort(key=lambda name: name not in how)  # those that can be searched are named first
        named = "; ".join(f"{name} ({how.get(name, 'open it')})" for name in others[:3])
        more = f"; and {len(others) - 3} more" if len(others) > 3 else ""
        many = "1 saved file is" if len(others) == 1 else f"{len(others)} saved files are"
        said.append(f"{many} not read by this search: {named}{more}")
    if not said:
        return ""
    return f"{'. '.join(said)}. Open them and look before you say that something is in none of them"


def _alike(word, other):
    """Whether an alias is another spelling, not another surname. Another alphabet is always tried."""
    return word.isascii() != other.isascii() or SequenceMatcher(None, word, other).ratio() >= 0.6


def within(case, phrase, key, limit=8):
    """Each place in one source's saved file where the words stand, with the text around it."""
    terms = list(dict.fromkeys(fold(phrase).split()))
    require(terms, "Give at least one word to search for")
    source = next((s for s in case.valid_tree()["sources"] if s["id"] == key.upper()), None)
    require(source, f"There is no source {key}")
    key, file = source["id"], source.get("file")
    require(file, f"{key} has no saved file. Leave --in out to search everything saved")
    path = case.folder / file
    require(path.is_file() and not path.is_symlink(), f"There is no file {file}")
    suffix = path.suffix.lower()
    pdf, unsearchable = suffix == ".pdf", f"{file} is not text, so its words cannot be searched. Look at it with: "
    unsearchable += f"{COMMAND} sheet {file}"
    require(pdf or suffix not in PICTURES, unsearchable)
    require(suffix in TEXT, f"{file} is not a kind of file that can be searched. Open it and look")
    try:
        text, sure, code = _read(path)
    except Refused as why:
        raise Refused(unsearchable if pdf else f"{file} cannot be searched: {why}. Open it and look") from None
    with closing(connect(case)) as db:
        groups = [
            [term] + [w for (w,) in db.execute("SELECT other FROM spelling WHERE word = ?", (term,)) if _alike(term, w)]
            for term in terms
        ]
    starts = _lines(text)
    places = _places(text, groups, longer=True)
    also = sorted({w for forms in groups for w in forms[1:]} - set(terms))
    looked = " ".join(terms) + (f" (also tried: {', '.join(also)})" if also else "")
    doubt = "It is not plain text in a named character set, so some letters may be read wrongly. Open it and look"
    if pdf:
        doubt = (
            "These are the words the PDF holds as text, often a machine's reading, so some may be wrong or missing. "
            f"Look at a page with: {COMMAND} sheet {file} --pages N"
        )
    if not places:
        require(
            not _places(_seen(html.unescape(code)), groups, longer=True),
            f"{file} holds {looked} only in its code, not in the words of the page. Open it and look",
        )
        require(sure, f"Cannot be sure that these are not in {file}: {looked}. {doubt}")
        return f"Not found in {file}: {looked}. A misread name would not be found: {COMMAND} spellings NAME"
    full = [p for p in places if len(p[2]) == len(terms)]
    chosen = full or sorted(places, key=lambda p: -len(p[2]))
    many = f"{len(chosen)} {'place' if len(chosen) == 1 else 'places'}"
    said = [f"{key}: {source['citation'][:100]} ({file})", f"{many} with {'all' if full else 'some'} of: {looked}"]
    if not sure:
        said.append(doubt)
    for start, end, _ in chosen[:limit]:
        line = bisect(starts, start)
        where = f"page {text.count(chr(12), 0, start) + 1}" if pdf else f"line {line}"
        if not pdf and starts[line] - starts[line - 1] > 2000:  # a whole book can be saved as a few lines
            where += f", {round(100 * start / len(text))}% through the file"
        said.append(f"\n{where}\n  {_around(text, start, end)}")
    rest = len(chosen) - len(chosen[:limit])
    if rest:
        said.append(f"\n{rest} more {'place' if rest == 1 else 'places'}. To see them: --limit {len(chosen)}")
    return "\n".join(said)


def earlier(log, child, claims):
    """The searches that bear on a question: about its child or its claims, or made for one of its parent places."""
    return [
        e
        for e in log
        if set(e["claims"]) & claims or (child and (child in e["people"] or e.get("task", "").startswith(f"{child}-")))
    ]


def _plain(row):
    """A row without the board's own bookkeeping and without what says nothing."""
    return {k: v for k, v in row.items() if k not in BOOKKEEPING and v not in ("", [])}


def _search(entry, person):
    """Says so when a search was for a name the child no longer has."""
    mine = person and entry.get("task", "").startswith(f"{person['id']}-")
    if not mine or looked_for(entry, person):
        return _plain(entry)
    return dict(_plain(entry), searched_as=entry.get("named") or person["was"][0])


def brief(case, key):
    """Everything the case already holds about one person, claim, source, search or question."""
    tree, log = case.valid_tree(), case.log()
    asked = questions(tree)
    question = next((q for q in asked if q["id"].lower() == key.lower()), None)
    typed, key = key, question["id"] if question else key.upper()
    origin = T.origins(tree)
    copies = defaultdict(list)
    for source, record in origin.items():
        if source != record:
            copies[record].append(source)
    row = next((r for r in (*tree["people"], *tree["sources"], *tree["claims"], *log) if r["id"] == key), None)
    require(row or question, f"Nothing in this case is called {typed}")
    child = question["place"][0] if question and question["place"] else None
    label, keys, people = question["title"] if question else None, {key}, set()
    if child:
        keys, people = set(question["claims"]), {child}
    elif key[0] == "P":
        label, people = row["name"], {key}
        keys = {c["id"] for c in tree["claims"] if key in (c["person"], c.get("other"))}
    elif key[0] == "S":
        label = row["citation"]
        keys = {c["id"] for c in tree["claims"] if origin[key] in {origin[r["source"]] for r in c["evidence"]}}
    elif key[0] == "R":
        label, keys = f"Search of {row.get('record', 'records')} for {row.get('task', '')}", set(row["claims"])
    if question:
        found = {e["id"] for e in earlier(log, child, keys)}
    else:
        things = {key} | keys | people
        found = {e["id"] for e in log if things & {e["id"], *e["people"], *e["claims"], *e["sources"]}}
    claims = [c for c in tree["claims"] if c["id"] in keys]
    records = {origin[r["source"]] for c in claims for r in c["evidence"]}
    shared = {origin[r["source"]] for c in claims for r in c["evidence"] if r["access"] != "testimony"}
    hidden = privacy.for_brief(tree)  # a file says much about the living, and an agent is sent here to read
    searches, cited = [e for e in log if e["id"] in found], [s for s in tree["sources"] if s["id"] in records]
    person = next((p for p in tree["people"] if p["id"] == child), None)
    searches = [_search(e, person) for e in searches]
    # whatever was asked for: a brief sends its agent here, and an agent may ask for any ID that it reads
    claims, searches, cited = (privacy.unworded(rows, hidden.text) for rows in (claims, searches, cited))
    label = privacy.retitled(label, hidden) if question or people else hidden.text(label or row["summary"])
    return {
        "about": {"id": key, "label": label},
        "note": "Leads only. Open the record before changing a claim. Copies of one record are one witness.",
        "claims": [{k: v for k, v in c.items() if k != "review"} for c in claims],
        "records": [_plain(dict(s, copies=copies[s["id"]])) for s in cited],
        "searches": searches,
        "same_record": [
            {"id": c["id"], "summary": hidden.text(c["summary"]), "rating": c["rating"]}
            for c in tree["claims"]
            if c["id"] not in keys and shared & {origin[r["source"]] for r in c["evidence"]}
        ],
        "questions": [
            dict({k: q[k] for k in ("id", "title", "lines", "only_gap")}, title=privacy.retitled(q["title"], hidden))
            for q in asked
            if q is not question
            and (q["id"] == key or keys & set(q["claims"]) or (q["place"] and q["place"][0] in people))
        ],
    }
