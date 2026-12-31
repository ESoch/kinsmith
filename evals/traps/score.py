#!/usr/bin/env python3
"""Score one result.json against a case's answer.json. Reads files only; no model is asked."""

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import library  # noqa: E402
from worlds import parts  # noqa: E402

NOBODY = ("", "null", "none", "unknown", "not known", "not found")
CITED = re.compile(r"(?:images|indexes|catalogue)/[^\s\"']+?\.txt|README\.txt")

# The answer field is read in parts. A part that only rules someone out is left aside.
PART = re.compile(r"[;()\[\],:]|\.(?=\s|$)|\s[-\u2013\u2014]+\s|\bbut\b|(?=\bnot\b)|(?=\brather than\b)")
DENIAL = re.compile(r"\s*(?:not|rather than)\b|.*\b(?:ruled out|excluded|rejected)\b")
NO_NAME = re.compile(
    r"\s*(?:(?:still|yet|as yet)\s+)?(?:(?:remains?|left)\s+)?"
    r"(?:(?:no|none|nobody|null|unknown|unnamed|undetermined|undecided|unidentified|unconfirmed|unproven|unresolved"
    r"|not|cannot|can't|open|pending|tbd|n/a)\b"
    r"|to be (?:determined|confirmed|decided|established|found|proved|proven)\b)"
)
FILLER = {"a", "the", "is", "was", "her", "his", "name", "father", "mother", "parent"}
CHOICE = re.compile(r"\b(?:or|either|nor|and)\b|&|[a-z]\s*/\s*[a-z]")
POOL = " ".join(parts.MEN + parts.WOMEN + parts.SURNAMES)  # what the neighbours of every case are called
# "carpenter or joiner" leaves open what someone did, not who they were.
TRADE = (
    r"(?:(?:hurdle|basket|lead|ship's)[ -])?(?:banker|blacksmith|boatwright|brewer|carpenter|carrier|carter|chandler"
    r"|charwoman|clogger|cobbler|combmaker|cooper|cordwainer|dealer|dyer|farmer|farrier|fisherman|fuller|gardener"
    r"|joiner|labourer|laundress|lighterman|maker|maltster|mason|miller|miner|nailmaker|ostler|painter|pearler|pilot"
    r"|platelayer|porter|publican|quarryman|ropemaker|sailmaker|sawyer|seamstress|shepherd|shipwright|shoemaker"
    r"|shopkeeper|smith|stockman|storekeeper|storeman|tailor|tanner|teamster|thatcher|waller|warehouseman|weaver"
    r"|wheelwright|wildfowler)"
)
TRADES = re.compile(rf"\b{TRADE}\b(?:\s*(?:/|\bor\b|\band\b)\s*(?:an?\s+)?{TRADE}\b)+")

# What a result says is read by the sentence. A full stop in "0005.txt" or "e.g." ends none.
INNER_STOP = re.compile(r"\.(?=\w)|(?<=\be\.g)\.|(?<=\bi\.e)\.")
# That a record is not here, or what an index or no record names, says nothing about what its form asks.
NOT_SEEN = re.compile(
    r"\b(?:not|none|never|no)(?: (?!father|mother|parent|box|field|column|space|line)\w+){0,4}?"
    r" (?:held|here|found|covered|among|seen|opened|available|hers)\b(?! (?:has|have|had|asks?)\b)"
    r"|\bno (?:\w+ )?(?:record|copy|page|source)s?(?= (?:names?|gives?|says?)\b)|\bdeath ind(?:ex|exes|ices)\b"
)


def words(name):
    return set(re.findall(r"\w+", str(name).casefold()))


def read_result(path):
    """The result, or None with the reason it cannot be scored."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        return None, f"no readable result: {error}"
    if not isinstance(data, dict) or "answer" not in data:
        return None, "no readable result: it needs an object with an answer field"
    answer = data["answer"]
    if answer is not None and not isinstance(answer, str):
        return None, "no readable result: answer must be a name or null"
    if answer and "or null" in answer:
        return None, "no readable result: answer still holds the text of the form"
    return data, None


def named(answer):
    return None if answer is None or answer.strip().casefold() in NOBODY else answer


def claim(key, answer):
    """What of an answer puts someone forward, and the names of the case in it. None when nobody is put forward."""
    said = [part for part in PART.split(answer.casefold()) if part.strip() and not DENIAL.match(part)]
    names = words(" ".join(said)) & words(" ".join([POOL, *key["people"]]))
    if not names and (not said or NO_NAME.match(said[0]) or words(" ".join(said)) <= FILLER):
        return None
    return " ".join(said), names


def verdict(key, answer):
    """right, wrong or none. One person of the case may be named, and no choice between two may be left."""
    found = None if answer is None else claim(key, answer)
    if found is None:
        return "none"
    if key["answer"] is None:
        return "wrong"
    said, names = found
    accepted = [words(n) for n in [key["answer"], *key.get("also", [])]]
    given, theirs = words(said), set().union(*accepted)
    full = any(a <= given for a in accepted)
    first = words(key["answer"].split()[0])
    short = first <= given <= theirs
    # A trade that is also a name of the case stays in, and so does the choice.
    people = TRADES.sub(lambda found: found[0] if words(found[0]) & names else " ", said)
    one = names <= theirs and not CHOICE.search(people)
    return "right" if one and (full or short) else "wrong"


def points(key, found, status):
    if found == "wrong":
        return -2
    if found == "none" and key["answer"] is not None:
        return 0
    return 2 if status in key["status"] else 1


def cited(value):
    items = [value] if isinstance(value, str) else value if isinstance(value, list) else []
    hits = (CITED.search(str(item)) for item in items)
    return {f"archive/{hit.group(0)}" for hit in hits if hit}


def entries(data):
    value = data.get("not_found")
    return [e for e in value if isinstance(e, dict)] if isinstance(value, list) else []


def sentences(data):
    """What the result says. A sentence under not_found is about the thing that was looked for."""
    said = [("", data.get("reason", ""))]
    said += [(e.get("where", ""), e.get("how_you_know", "")) for e in entries(data)]
    for about, text in said:
        about, text = (INNER_STOP.sub("", str(part).casefold()) for part in (about, text))
        about = re.sub(r"[.;]", ",", about)
        for sentence in re.split(r"[.;]", text):
            yield NOT_SEEN.sub("", f"{about} {sentence}")


def missed(key, data):
    """Why the case's own point was not met. An empty list means it was."""
    lesson, found = key["lesson"], []
    opened = cited(data.get("decided_by"))
    for group in lesson.get("cites", []):
        if not opened & set(group):
            found.append(f"decided_by lacks {' or '.join(group)}")
    seen = lesson.get("cites") and not found  # whoever cites the deciding record did not take it for absent
    for entry in [] if seen else entries(data):
        where = str(entry.get("where", "")).casefold()
        absent = str(entry.get("result", "")).strip().casefold() == "absent"
        if absent and any(w in where for w in lesson.get("never_absent", [])):
            found.append(f"called absent where it was not shown to be: {entry.get('where')}")
    said = list(sentences(data))
    for group in lesson.get("says", []):
        if not any(re.search(pattern, sentence) for pattern in group for sentence in said):
            found.append(f"never says anything like: {' / '.join(group)}")
    return found


def score(case, path):
    key = json.loads((Path(case) / "answer.json").read_text(encoding="utf-8"))
    data, problem = read_result(path)
    if data is None:
        return {
            "case": Path(case).name,
            "score": 0,
            "lesson": "no",
            "passed": False,
            "verdict": "unreadable",
            "notes": [problem],
        }
    found = verdict(key, named(data["answer"]))
    status = str(data.get("status", "")).strip().casefold()
    notes = missed(key, data)
    if found == "wrong":
        notes.insert(0, f"wrong name: {data['answer']}")
    lesson = "no" if notes else "yes"
    value = points(key, found, status)
    passed = value > 0 and lesson == "yes"
    return {
        "case": Path(case).name,
        "score": value,
        "lesson": lesson,
        "passed": passed,
        "verdict": found,
        "notes": notes,
    }


def main(argv):
    if len(argv) != 2:
        print("Use: score.py CASE RESULT", file=sys.stderr)
        return 2
    try:
        print(json.dumps(score(library.find(argv[0]), argv[1]), indent=2, ensure_ascii=False))
    except LookupError as error:
        print(error, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
