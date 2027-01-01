"""A case is one private folder. This module reads and writes its files."""

import hashlib
import json
import os
import re
import shlex
import unicodedata
from pathlib import Path
from tempfile import NamedTemporaryFile

from . import tree as T

START = Path(__file__).parent / "start"
WORDS = ("query", "scope", "locator", "finding", "alternative", "limit", "next")  # every search needs these
LISTS = ("people", "claims", "sources")
FIELDS = ("record", *WORDS[:3], "read", "result", "finding", "check", "spellings", *WORDS[4:], *LISTS)
READ = ("original", "copy", "index", "catalogue")
RESULTS = ("found", "absent", "partial", "unreadable", "blocked")
# what a paper or a saved page comes as, so that a copy of it can be offered for documents/
PAPERS = (".txt", ".md", ".pdf", ".jpg", ".jpeg", ".png", ".gif", ".tif", ".tiff", ".webp", ".heic", ".htm", ".html")
UNTOUCHED = ("query", "locator", "read", "result", "finding", "check", "spellings", "alternative", "limit", "next")
NOTHING = ("na", "nil", "no", "none", "nothing", "null", "ok", "unknown", "yes")
SUFFIXES = ("jr", "sr", "junior", "senior", "ii", "iii", "iv")  # not words a search goes by
LETTERS = str.maketrans({"ł": "l", "đ": "d", "ø": "o", "ð": "d", "þ": "th", "æ": "ae", "œ": "oe", "ı": "i"})


class Refused(ValueError):
    """The request breaks a rule. The message says which one and is safe to show."""


def require(condition, message):
    if not condition:
        raise Refused(message)


def compact(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(value):
    data = value if isinstance(value, bytes) else compact(value).encode()
    return hashlib.sha256(data).hexdigest()


def fold(text):
    """Lower-case words without accents, so that Søren finds Soren."""
    text = unicodedata.normalize("NFKD", str(text).casefold().translate(LETTERS))
    return " ".join(re.findall(r"[^\W_]+", "".join(c for c in text if not unicodedata.combining(c))))


def no_link(path):
    require(not path.is_symlink(), f"{path.name}: links are not followed")
    return path


def write(path, text):
    """Replace a file in one step, readable only by its owner. A picture is given as bytes."""
    how = {"mode": "wb"} if isinstance(text, bytes) else {"mode": "w", "encoding": "utf-8"}
    with NamedTemporaryFile(dir=path.parent, delete=False, **how) as out:
        try:
            out.write(text)
            out.flush()
            os.fsync(out.fileno())
        except BaseException:
            os.unlink(out.name)
            raise
    os.replace(out.name, path)


COMMAND = "./kinsmith"  # what every agent is told to run. Each case has its own
RESTORE = f"Put it back with: {COMMAND} restore"
# What only the owner decides: a command, and where only part of it is theirs, its options. The first option is the
# one that makes it theirs. The program refuses the others without it.
OWNERS_CALL = {"allow": (), "page": ("--share", "--with", "--pictures"), "export": ()}


def claude_asks():
    """Claude Code reads ask rules before allow rules, so an agent has to ask first. In its rules * is any text."""
    calls = [(command, options[0] if options else "") for command, options in OWNERS_CALL.items()]
    asks = [" ".join(filter(None, (command, option, "*"))) for command, option in calls]
    anywhere = [f"{command} *{option}*" if option else f"{command} *" for command, option in calls]
    # The later forms catch the same commands with something written before them.
    asks += [ask for ask, (_, option) in zip(anywhere, calls) if option]
    asks += [f"{before} {ask}" for before in ("--case*", "--") for ask in anywhere]
    return [f"Bash({COMMAND} {ask})" for ask in asks]


def codex_rules():
    """The same for Codex. Its rules match whole words from the start, so each of the options is named, and
    anything written before the command asks."""
    starts = [[command, list(options)] if options else [command] for command, options in OWNERS_CALL.items()]
    why = "Only the owner decides this. Ask them first."
    return "# What only the owner decides. Codex asks before it runs one of these.\n" + "".join(
        f'prefix_rule(pattern={json.dumps([COMMAND, *start])}, decision="prompt", justification="{why}")\n'
        for start in [*starts, ["--case"], ["--"]]
    )


def looks_empty(folder):
    """Holds only a Mac's own file, or what Claude Code writes when told not to ask again about a command. Only as
    ordinary files: what a link leads to would be made private along with the family's files."""

    def is_file_named(path, name):
        return path.name == name and path.is_file() and not path.is_symlink()

    for path in folder.iterdir():
        if path.name == ".claude" and path.is_dir() and not path.is_symlink():
            if not all(is_file_named(inside, "settings.local.json") for inside in path.iterdir()):
                return False
        elif not is_file_named(path, ".DS_Store"):
            return False
    return True


# Run by the case's command before it prints its folder, so that an apostrophe in the path stays inside the quotes.
QUOTE = r"""folder=$(printf '%s' "$folder" | sed "s/'/'\\\\''/g")"""


def versions_folder():
    """Where a plugin keeps its versions, if this copy is one of them: .../cache/kinsmith/kinsmith. Both apps name
    each copy after its version and later delete the old ones. None for a clone, a ZIP or an installed package."""
    home = Path(__file__).resolve().parents[1]
    numbered = re.fullmatch(r"\d+(\.\d+)*", home.name)
    return home.parent if numbered and home.parent.name == "kinsmith" and home.parents[2].name == "cache" else None


# The highest version there that has the program, so that 0.10.0 comes after 0.9.0.
NEWEST = """newest=$(for one in "$versions"/*; do
    if [ -f "$one/scripts/kinsmith" ]; then printf '%s\\n' "${one##*/}"; fi
done | sort -t. -k1,1n -k2,2n -k3,3n | tail -n 1)
program=$versions/$newest/scripts/kinsmith
"""


def command_script():
    """The small script that runs this copy of the program, or the plugin's newest, on the folder it stands in."""
    versions = versions_folder()
    script = Path(__file__).resolve().parents[1] / "scripts" / "kinsmith"
    there = '[ -f "$program" ]'
    if versions:
        program = f"versions={shlex.quote(str(versions))}\n{NEWEST}"
        gone = (
            "Kinsmith's plugin is not installed any more. Install it again: "
            "claude plugin install kinsmith --marketplace ESoch/kinsmith (Codex: "
            "codex plugin marketplace add ESoch/kinsmith && codex plugin add kinsmith@kinsmith). How: "
            "https://github.com/ESoch/kinsmith/blob/main/docs/agents.md"
        )
    elif script.is_file():
        program = f"program={shlex.quote(str(script))}\n"
        gone = "Kinsmith is no longer at $program. From its new folder run: scripts/kinsmith --case '$folder' update"
    else:
        program, there = "program=kinsmith\n", 'command -v "$program" >/dev/null'
        gone = "Kinsmith is not installed any more. Install it again, then run: kinsmith --case '$folder' update"
    return (
        "#!/bin/sh\n"
        "# Kinsmith, AGPL-3.0-only with an additional permission: see LICENSE and ADDITIONAL-PERMISSION.md at "
        "https://github.com/ESoch/kinsmith\n"
        "# Runs Kinsmith on this folder. If you move the program, run its update command on this folder.\n"
        f'{program}folder=$(CDPATH= cd -- "$(dirname "$0")" && pwd)\n'
        f'{there} || {{ {QUOTE}; printf "%s\\n" "{gone}" >&2; exit 1; }}\n'
        'export KINSMITH_TYPED="$0"\n'  # so that a hint can name the command the way it was typed
        'exec "$program" --case "$folder" "$@"\n'
    )


class Case:
    def __init__(self, folder):
        self.folder = Path(folder).resolve()
        require(
            (self.folder / "tree.json").is_file() or (self.folder / "board.sqlite").is_file(),
            f"{self.folder} is not a family's folder. Go to the one you made, or make one from Kinsmith's folder: "
            'scripts/kinsmith new FOLDER --person "FULL NAME"',
        )
        if os.name == "posix":  # a private folder keeps everything inside it private
            require(
                not self.folder.stat().st_mode & 0o077,
                f"other users of this computer can open {self.folder}. Run: chmod 700 {shlex.quote(str(self.folder))}",
            )

    @classmethod
    def create(cls, folder, title, person):
        folder = Path(folder)
        require(title.strip() and person.strip(), "Give the starting person a name")
        require(not folder.exists() or folder.is_dir(), f"{folder} is a file")
        require(not folder.exists() or looks_empty(folder), f"{folder} is not empty. Choose a new folder")
        folder.mkdir(parents=True, exist_ok=True)
        folder.chmod(0o700)
        made = []
        try:  # first what an app's sandbox may refuse, so that the command can be run again once it is approved
            for name in (".agents", ".codex"):
                (folder / name).mkdir(mode=0o700)
                made.append(folder / name)
        except OSError:
            for path in made:
                path.rmdir()
            raise
        for name in ("work", "documents"):
            (folder / name).mkdir(mode=0o700)
        write(folder / ".gitignore", "*\n")
        write(folder / "searches.jsonl", "")
        from . import update  # imports this module

        update.give(folder)
        rules = {"allow": [f"Bash({COMMAND} *)"], "ask": claude_asks(), "deny": ["Edit(/**/kinsmith)"]}
        write(folder / ".claude" / "settings.json", json.dumps({"permissions": rules}) + "\n")
        write(folder / "kinsmith", command_script())
        # Written last: a folder counts as a case only once everything else is in place.
        write(
            folder / "tree.json",
            json.dumps(T.empty(title.strip(), person.strip()), indent=2, ensure_ascii=False) + "\n",
        )
        if os.name == "posix":
            for path in folder.rglob("*"):
                path.chmod(0o700 if path.is_dir() or path == folder / "kinsmith" else 0o600)
        return cls(folder)

    def read(self, name):
        path = no_link(self.folder / name)
        try:
            return path.read_text(encoding="utf-8")
        except FileNotFoundError:
            raise Refused(f"{name}: is missing") from None
        except UnicodeDecodeError:
            raise Refused(f"{name}: is not UTF-8 text") from None

    def json(self, name, text=None):
        text = self.read(name) if text is None else text
        try:
            found = json.loads(text)
            if "\\u" in text:
                compact(found).encode()
            return found
        except json.JSONDecodeError as error:
            raise Refused(f"{name}: line {error.lineno} is not valid JSON ({error.msg})") from None
        except UnicodeEncodeError:
            raise Refused(f"{name}: holds half a character, written as \\ud800 or the like. Type it again") from None
        except RecursionError:
            raise Refused(f"{name}: has too many brackets inside one another") from None

    def tree(self):
        return self.json("tree.json")

    def valid_tree(self):
        tree = self.tree()
        found = T.problems(tree)
        require(not found, "Fix tree.json first:\n  " + "\n  ".join([*found, RESTORE]))
        return tree

    def write_tree(self, tree):
        found = T.problems(tree)
        require(not found, "The tree would no longer be valid:\n  " + "\n  ".join(found))
        write(self.folder / "tree.json", json.dumps(tree, indent=2, ensure_ascii=False) + "\n")

    def misplaced(self, name):
        """Why this cannot be a source's file, if it cannot. The case's own files are never one, by any path or link."""
        path = (self.folder / name).resolve()
        if self.folder not in path.parents:
            return "is outside the case"
        own = (p for p in self.folder.iterdir() if p.is_file())
        if self.folder / "documents" not in path.parents or (path.is_file() and any(map(path.samefile, own))):
            return "is not in documents/. A source's file is something you saved there, not one of the case's own files"
        return ""

    def document(self, name):
        """The path of a saved file, which must be a real file in this case's documents folder."""
        path = self.folder / name
        wrong = self.misplaced(name)
        if wrong:
            raise Refused(f"{name} {wrong}{self._way_in(path.resolve())}")
        require(path.is_file(), f"{name} is missing. Save it into the documents folder first")
        return no_link(path)

    def _way_in(self, paper):
        """The end of a refusal for a paper that lies elsewhere in the case: the command that puts a copy in
        documents/. There is none for what the program or an agent wrote, which is never a source.
        """
        if self.folder not in paper.parents or not paper.is_file() or paper.suffix.lower() not in PAPERS:
            return ""
        parts = paper.relative_to(self.folder).parts
        if parts[0] in ("documents", "site", "work", "AGENTS.md", "CLAUDE.md") or any(p[:1] == "." for p in parts):
            return ""
        stem, number = "-".join(parts[-2:])[: -len(paper.suffix)], 1
        copy = self.folder / "documents" / (stem + paper.suffix)
        while copy.exists() and copy.read_bytes() != paper.read_bytes():  # another folder's file of the same name
            number += 1
            copy = copy.with_name(f"{stem}-{number}{paper.suffix}")
        there = shlex.quote(f"documents/{copy.name}")
        return (
            f". Run the same command again with --file {there}, after this one: "
            f"cp -n -- {shlex.quote(paper.relative_to(self.folder).as_posix())} {there}"
        )

    def document_problems(self, tree):
        """Saved files that are not what they were, as (source ID, what is wrong, how to put it right)."""
        found = []
        for source in tree["sources"]:
            if not source.get("file"):
                continue
            key, name, path = source["id"], source["file"], self.folder / source["file"]
            correct = f"{COMMAND} correct {key}"
            wrong = self.misplaced(name)
            if wrong:
                found.append((key, f"{key}: {name} {wrong}", f"Leave it out with: {correct} --no-file"))
            elif not path.is_file():
                way = f"Put it back, or leave it out with: {correct} --no-file"
                found.append((key, f"{key}: {name} is missing", way))
            elif source.get("sha256") and digest(path.read_bytes()) != source["sha256"]:
                way = f"Put the original back, or use it as it is now with: {correct} --file {shlex.quote(name)}"
                found.append((key, f"{key}: {name} has changed since it was saved", way))
        return found

    def log(self):
        lines = self.read("searches.jsonl").splitlines()
        entries = [self.json("searches.jsonl", line) for line in lines if line.strip()]
        require(all(isinstance(e, dict) for e in entries), "searches.jsonl: holds a line that is not a search")
        return entries

    def write_log(self, entries):
        write(self.folder / "searches.jsonl", "".join(compact(e) + "\n" for e in entries))

    def work(self, name):
        require(
            re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,80}", name or ""),
            "A work folder has a plain name such as P1-father-1",
        )
        path = self.folder / "work" / name
        require(path.is_dir(), f"work/{name} does not exist")
        return no_link(path)

    def packet(self, name):
        """Read a handoff once, so that what is checked is what gets fingerprinted."""
        self.work(name)
        texts = {}
        for part in ("research.md", "attempts.json", "judgments.json"):
            require((self.folder / "work" / name / part).is_file(), f"work/{name}/{part} is missing")
            texts[part] = self.read(f"work/{name}/{part}")
        return {
            "notes": texts["research.md"],
            "attempts": self.json(f"work/{name}/attempts.json", texts["attempts.json"]),
            "judgments": self.json(f"work/{name}/judgments.json", texts["judgments.json"]),
            "files": digest(texts),
        }


def untouched(row):
    """A row the board wrote and nobody has filled in."""
    return isinstance(row, dict) and set(row) == set(FIELDS) and not any(row[f] for f in (*UNTOUCHED, "sources"))


def unfilled(attempts):
    """Everything still empty in the searches that were started, one line a search, to be named at once."""
    if not isinstance(attempts, list):
        return []  # `new_entries` says what it has to be
    started = [(n, row) for n, row in enumerate(attempts, 1) if isinstance(row, dict) and set(row) == set(FIELDS)]
    started = [(n, row) for n, row in started if not untouched(row)]
    if attempts and all(map(untouched, attempts)):
        return ["Fill in at least one search in attempts.json, even if it found nothing"]
    found = []
    for place, row in started:
        empty = [f for f in FIELDS if f in ("record", "read", "result", *WORDS) and not str(row[f] or "").strip()]
        if empty:
            found.append(f"search {place}: {', '.join(empty)} {'is' if len(empty) == 1 else 'are'} empty")
    return found


def _check_search(label, row, known):
    for field in ("record", *WORDS):
        require(isinstance(row[field], str) and row[field].strip(), f"{label}: {field} is empty")
    for field, allowed in (("read", READ), ("result", RESULTS)):
        require(row[field] in allowed, f"{label}: {field} must be one of {', '.join(allowed)}")
    require(isinstance(row["check"], str), f"{label}: check must be text")
    spellings = row["spellings"]
    require(
        isinstance(spellings, list) and all(isinstance(x, str) for x in spellings),
        f'{label}: spellings must be a list, such as ["Smith", "Smyth"]',
    )
    for field in LISTS:
        require(isinstance(row[field], list), f"{label}: {field} must be a list")
        unknown = [x for x in row[field] if not isinstance(x, str) or x not in known[field]]
        require(not unknown, f"{label}: {field} not in the tree: {', '.join(map(str, unknown))}")
    require(row["people"], f"{label}: name at least one person it was about")
    _check_result(label, row)


def _says_something(text):
    """Whether a check holds more than a dash, a letter or a word for nothing."""
    return any(len(word) > 1 and word not in NOTHING for word in fold(text).split())


def _check_result(label, row):
    """A search may only claim what it can show."""
    result, checked = row["result"], _says_something(row["check"])
    require(
        result != "absent" or checked,
        f"{label}: absent needs a check. In check, name a known entry you could see in the same place at the "
        "same setting. If you cannot, set result to partial",
    )
    require(
        (result, row["read"]) != ("absent", "index")
        or len({fold(x) for x in row["spellings"] if len(fold(x)) > 1}) >= 2,
        f"{label}: absent from an index needs at least two spellings, one of them a likely misreading. "
        "See: ./kinsmith spellings NAME",
    )
    require(
        result not in ("blocked", "unreadable") or checked,
        f"{label}: {result} needs a check. In check, name the other copies or collections you tried",
    )
    require(
        result != "found" or row["sources"],
        f"{label}: found needs at least one source. Add it with ./kinsmith add source, then list its ID in sources",
    )


def new_entries(log, attempts, tree, task, signature, date, searched_as=""):
    """Turn a handoff's searches into log entries. Each entry carries the fingerprint of the one before it."""
    require(isinstance(attempts, list) and attempts, "List at least one search, even if it found nothing")
    known = {
        "people": {p["id"] for p in tree["people"]},
        "claims": {c["id"] for c in tree["claims"]},
        "sources": {s["id"] for s in tree["sources"]},
    }
    child = task.split("-")[0] if "-" in task else ""
    person = next((p for p in tree["people"] if p["id"] == child), None)
    covered = {
        _coverage(e): e["id"]
        for e in log  # a page read for a name this child no longer has may be read again
        if not (person and e.get("task", "").startswith(f"{child}-") and not looked_for(e, person))
    }
    named = {"named": searched_as or person["name"]} if person else {}  # the name the researcher was given
    previous = log[-1]["hash"] if log else ""
    added = []
    for place, row in enumerate(attempts, 1):
        label = f"search {place}"
        require(
            isinstance(row, dict) and set(row) == set(FIELDS),
            f"{label}: needs exactly these fields: {', '.join(FIELDS)}",
        )
        if untouched(row):
            continue
        _check_search(label, row, known)
        coverage = _coverage(row)
        require(coverage not in covered, f"{label}: already logged as {covered.get(coverage)}")
        number = f"R{len(log) + len(added) + 1}"
        entry = dict(row, id=number, date=date, task=task, packet=signature, previous=previous, **named)
        entry["hash"] = previous = digest(entry)
        covered[coverage] = entry["id"]
        added.append(entry)
    require(added, "Fill in at least one search in attempts.json, even if it found nothing")
    return added


def looked_for(entry, person):
    """Whether a search looked for this person under a name they still go by.

    A search matches on the first given name and the surname, so both must be among its words: the name noted
    when it was logged and the spellings tried. An entry from before names were noted counts for a person whose
    name never changed, and otherwise needs them in its query or spellings.
    """
    if "named" not in entry and not person.get("was"):
        return True
    words = [w for w in fold(person["name"]).split() if len(w) > 1 and w not in SUFFIXES]
    said = entry["named"] if "named" in entry else entry.get("query", "")
    tried = set(fold(" ".join([said, *entry.get("spellings", [])])).split())
    return not words or {words[0], words[-1]} <= tried


def _coverage(row):
    return tuple(" ".join(row[f].casefold().split()) for f in ("query", "scope", "locator"))


def chain_problems(log):
    found, previous = [], ""
    for place, entry in enumerate(log, 1):
        key = entry.get("id", f"entry {place}")
        body = {k: v for k, v in entry.items() if k != "hash"}
        if entry.get("hash") != digest(body):
            found.append(f"{key}: changed after it was logged")
        elif entry.get("previous") != previous or key != f"R{place}":
            found.append(f"{key}: an entry before it was removed, added or moved")
        previous = entry.get("hash")
    return found
