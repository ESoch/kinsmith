"""What to send with a bug report: versions and counts, and nothing that names anyone.

Nothing a person wrote is ever printed. Words come from the lists here and in the program, the rest are numbers.
"""

import platform
import re
from collections import Counter

from . import __version__, update
from . import tree as T
from .board import Board
from .case import RESTORE, Refused
from .plan import family_only

STATES = ("ready", "active", "submitted", "passed", "done", "blocked", "waiting", "stale", "family")
KINDS = (  # words that appear in a problem, and the kind it is reported as
    ("without a signed review", "a rating raised without a signed review"),
    ("changed since its signed review", "a claim changed after its review"),
    ("seen in its signed review", "what a reviewer saw cannot be read"),
    ("names it and it is no longer in the tree", "something a logged search names was deleted"),
    ("searches.jsonl: does not match", "the search log differs from what was accepted"),
    ("changed after it was logged", "a logged search was changed"),
    ("removed, added or moved", "the search log was cut or reordered"),
    ("changed after it was accepted", "a work folder changed after it was accepted"),
    ("has changed since it was saved", "a saved file changed after it was saved"),
    ("is outside the case", "a saved file points outside the case"),
    (" is missing", "a saved file is missing"),
    ("two confirmed", "two confirmed parents in one role"),
    ("their own ancestor", "someone is their own ancestor"),
    ("needs a supporting reading", "a rating without a supporting reading"),
)


def _kind(problem):
    return next((kind for words, kind in KINDS if words in problem), "tree.json breaks a rule")


def _tried(make):
    """What `make` returns, or a few safe words on why it could not: the type of a fault, never its message."""
    try:
        return make()
    except Refused:
        return "a file in the case cannot be read"
    except Exception as error:  # a fault is what a bug report is for, so it must not end the report
        return f"stopped with {type(error).__name__}"


def _counted(total, parts):
    listed = ", ".join(f"{name} {count}" for name, count in sorted(parts.items()))
    return f"{total} ({listed})" if total else "0"


def _version():
    release = re.match(r"[\d.]*", platform.release()).group(0)
    return [
        f"kinsmith: {__version__}",
        f"python: {platform.python_version()}",
        f"system: {platform.system()} {release} {platform.machine()}",
    ]


def _format(tree):
    number = tree.get("format")
    return number if type(number) is int and 0 <= number < 100 else "not recognised"


def _claims(tree):
    ratings = [c.get("rating") if isinstance(c, dict) else None for c in tree["claims"]]
    return _counted(len(ratings), Counter(r if r in T.RATINGS else "other" for r in ratings))


def _questions(case, board):
    states = [c["status"] for c in board.cards()] + ["family"] * len(family_only(case.valid_tree()))
    return _counted(len(states), Counter(s if s in STATES else "other" for s in states))


def _checks(board):
    whole, parts = board.trouble()
    # Each thing once: what is wrong, and not also the lines that say how to put it right
    found = [x for x in whole if x != RESTORE] + [wrong for _, wrong, _ in parts]
    kinds = Counter(map(_kind, found))
    listed = ", ".join(f"{kind} ({count})" for kind, count in sorted(kinds.items()))
    return f"{len(found)} {'problem' if len(found) == 1 else 'problems'}: {listed}" if found else "OK"


def _instructions(case):
    state = update.state(case.folder)
    age = "other than Kinsmith's" if state["newer"] else "as Kinsmith gives them"
    return f"{age}, {state['edited']} edited or missing"


def _contents(case):
    board = _tried(lambda: Board(case))
    rows = (
        ("case made by Kinsmith", lambda: update.made_by(case.folder)),
        ("instructions", lambda: _instructions(case)),
        ("file format", lambda: _format(case.tree())),
        ("people", lambda: len(case.tree()["people"])),
        ("sources", lambda: len(case.tree()["sources"])),
        ("claims", lambda: _claims(case.tree())),
        ("searches", lambda: sum(bool(line.strip()) for line in case.read("searches.jsonl").splitlines())),
        ("questions", lambda: _questions(case, board)),
        ("checks", lambda: _checks(board)),
    )
    return [f"{name}: {_tried(make)}" for name, make in rows]


def text(open_case):
    """`open_case` returns the case or raises. The versions are printed whatever happens."""
    lines = ["Kinsmith report: versions and counts only. Read it before you send it."] + _version()
    try:
        case = open_case()
    except (Refused, OSError):
        return "\n".join(lines + ["case: none could be opened"])
    return "\n".join(lines + _contents(case))
