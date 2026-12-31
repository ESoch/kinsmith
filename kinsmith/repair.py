"""What was changed outside the program, value by value, and which of it has to be undone.

The board keeps the tree as its commands made it. Held against that, whatever else is different was changed by hand.
"""

import copy

from . import tree as T

GROUPS = {"people": "P", "sources": "S", "claims": "C"}
JUDGMENT = ("rating", "reason", "review")  # given together, so undone together
TRIES = 100  # enough for a slip or two in a large tree. After that, what is left is undone without a closer look


def readable(tree):
    """Whether every row can be told apart, so that one tree can be held against another."""
    if not isinstance(tree, dict):
        return False
    for name, letter in GROUPS.items():
        rows = tree.get(name, [])
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            return False
        keys = [str(row.get("id")) for row in rows]
        if len({*keys}) < len(keys) or not all(key[0] == letter for key in keys):
            return False
    return True


def whole(tree):
    """Whether a copy of a tree has every part that is read from one. Half a copy cannot be held against anything."""
    if not readable(tree) or tree.get("format") != 1 or not tree.get("root") or not tree.keys() >= T.FIELDS.keys():
        return False
    if not all(row.keys() >= {*fields} for group, fields in T.FIELDS.items() for row in tree[group]):
        return False
    readings, gone = [claim["evidence"] for claim in tree["claims"]], tree.get("withdrawn", [])
    return all(
        isinstance(rows, list) and all(isinstance(row, dict) and row.keys() >= {*fields} for row in rows)
        for rows, fields in (*((rows, T.READING) for rows in readings), (gone, ("id",)))
    )


def differences(old, new):
    """Every value that is not the same, as {id, field, was, now}. A row that came or went has no field."""
    found = []
    for name in dict.fromkeys([*old, *new]):
        if name not in GROUPS:
            found += [_change("tree.json", old.get(name), new.get(name), name)]
            continue
        was, now = ({row["id"]: row for row in tree.get(name, ())} for tree in (old, new))
        for key in dict.fromkeys([*was, *now]):
            if key in was and key in now:
                fields = dict.fromkeys([*was[key], *now[key]])
                found += [_change(key, was[key].get(f), now[key].get(f), f) for f in fields]
            else:
                found += [_change(key, was.get(key), now.get(key))]
    return [change for change in found if change["was"] != change["now"]]


def stays_out(kept, tree):
    """The rows a hand deleted that are not put back, since nothing is wrong without them."""
    return [change for change in differences(kept, tree) if "field" not in change and not change["now"]]


def _change(key, was, now, field=None):
    return dict(id=key, **({"field": field} if field else {}), was=was, now=now)


def apply(tree, changes):
    """The tree with these changes made to it. A row that is not there is left alone."""
    tree = copy.deepcopy(tree)
    for change in changes:
        key, value, field = change["id"], copy.deepcopy(change["now"]), change.get("field")
        if key == "tree.json":
            row = tree
        else:
            rows = tree.setdefault(next(name for name, letter in GROUPS.items() if letter == key[0]), [])
            row = next((r for r in rows if r["id"] == key), None)
            if not field:
                rows[:] = [r for r in rows if r is not row] + ([value] if value else [])
                continue
        if row is not None:
            row[field] = value
            if value is None and field != "review":
                del row[field]
    return tree


def without_loose_ends(tree):
    """The tree with nothing in it that points at a source or a claim which is not there."""
    tree = copy.deepcopy(tree)
    sources, claims = ({row["id"] for row in tree[group]} for group in ("sources", "claims"))
    for source in tree["sources"]:
        if source.get("copy_of") and source["copy_of"] not in sources:
            del source["copy_of"]
    for claim in tree["claims"]:
        claim["evidence"] = [r for r in claim["evidence"] if r["source"] in sources]
        if str(claim.get("with", "")).startswith("C") and claim["with"] not in claims:
            del claim["with"]
    return tree


def taken_out(tree):
    """The IDs of the rows that were withdrawn whole: sources and claims that are in the tree no longer.

    A reading that was withdrawn is listed under the ID of its claim, with the reading as what it was. That is no
    withdrawal of the claim, which is still in the tree. Whoever asks what was withdrawn asks here.
    """
    return {gone["id"] for gone in tree.get("withdrawn", ()) if not _a_reading(gone)}


def _a_reading(gone):
    was = gone.get("was")
    return gone["id"].startswith("C") and isinstance(was, dict) and "source" in was


def leave_out(tree, keys):
    """Take these rows out of the tree."""
    for name in GROUPS if keys else ():
        if name in tree:
            tree[name] = [row for row in tree[name] if row["id"] not in keys]


def unjudge(claim):
    """Take a judgment out of a claim. The reason stays, for whoever judges next."""
    claim["review"] = None
    if claim["rating"] in T.REVIEWED:
        claim["rating"] = "uncertain"
        if claim["kind"] == "parent":
            claim.pop("with", None)


def said_living(tree):
    """Everyone a tree says is living, even one that breaks the rules in other places."""
    rows = tree.get("people") if isinstance(tree, dict) else None
    rows = [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []
    return {str(r.get("id")) for r in rows if r.get("life") == "living"}


def by_command(base, tree, sound):
    """`tree` with the fewest changes undone that make it sound, given `base`, which is how the commands left it."""
    alive = said_living(tree)
    for person in base["people"]:
        if person["id"] in alive:
            person["life"] = "living"
    tries = [TRIES]

    def keep(kept, steps):
        """Add what does no harm. Halving finds the few that do without trying each one alone."""
        if not steps or not tries[0]:
            return kept
        tries[0] -= 1
        tried = apply(kept, [change for step in steps for change in step])
        if sound(tried):
            return tried
        half = len(steps) // 2
        return keep(keep(kept, steps[:half]), steps[half:]) if half else kept

    return keep(base, _steps(differences(base, tree)))


def _steps(changes):
    """Changes that only make sense together are one step. A new claim comes in unjudged, and then its rating."""
    steps, judged = [], {}
    for change in changes:
        key, field, row = change["id"], change.get("field"), change["now"]
        if key.startswith("C") and field in JUDGMENT:
            if key not in judged:
                steps.append(judged.setdefault(key, []))
            judged[key].append(change)
        elif key.startswith("C") and not field and row:
            plain = dict(row, rating="uncertain", review=None)
            steps += [[dict(change, now=plain)], [c for c in differences({"claims": [plain]}, {"claims": [row]})]]
        else:
            steps.append([change])
    return [step for step in steps if step]
