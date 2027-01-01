"""The instructions a case is given, and bringing them up to a newer kit without undoing the owner's edits.

The case keeps, for each instruction file, the fingerprint of what it was given and of what the kit last
offered. A file that still matches what it was given is replaced. Any other is the owner's.
"""

import json
import os
import re
import shlex
from pathlib import Path

from . import __version__
from . import case as cases
from .case import COMMAND, command_script, digest, write

RECORD = ".kinsmith.json"
SKILLS = (".claude/skills/", ".agents/skills/")
NEWER = f"Kinsmith has newer instructions than the case. Run: {COMMAND} update"


def shipped():
    """Every instruction file a case is given: where it goes, and what this kit says in it."""
    start = cases.START
    files = {name: (start / name).read_text(encoding="utf-8") for name in ("AGENTS.md", "CLAUDE.md")}
    for path in sorted((start / "skills").rglob("*")):
        if path.is_file() and path.name != ".DS_Store":
            for home in SKILLS:
                files[home + path.relative_to(start / "skills").as_posix()] = path.read_text(encoding="utf-8")
    files[".codex/rules/kinsmith.rules"] = cases.codex_rules()
    return files


def _print(text):
    return digest(text.encode())


def _record(folder):
    try:
        record = json.loads((folder / RECORD).read_text(encoding="utf-8"))
        files = record["files"]
        if all(isinstance(f, dict) and {"given", "offered"} <= set(f) for f in files.values()):
            return record
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return {}


def _save(folder, made_by, files):
    write(folder / RECORD, json.dumps({"made_by": made_by, "files": files}, indent=1) + "\n")


def _now(folder, name):
    """The fingerprint of the case's file, None if there is none, or False if it is not ours to touch."""
    path = folder / name
    if path.is_symlink() or folder.resolve() not in path.resolve().parents:
        return False
    if not path.exists():
        return None
    try:
        return _print(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        return False


def _put(folder, name, text):
    path = folder / name
    for parent in reversed(path.relative_to(folder).parents):
        (folder / parent).mkdir(mode=0o700, exist_ok=True)
    write(path, text)


def give(folder):
    """Write the instructions of a new case, and what they were."""
    files = {}
    for name, text in shipped().items():
        _put(folder, name, text)
        files[name] = {"given": _print(text), "offered": _print(text)}
    _save(folder, __version__, files)


def made_by(folder):
    said = str(_record(folder).get("made_by"))
    return said if re.fullmatch(r"\d+(\.\d+){0,3}", said) else "a version from before this was recorded"


def state(folder):
    """Whether the kit's instructions differ from what the case was offered, and how many files are the owner's."""
    record, kit = _record(folder).get("files"), {name: _print(text) for name, text in shipped().items()}
    if record is None:  # nothing was recorded, so any difference may be a newer kit
        differ = sum(_now(folder, name) != offered for name, offered in kit.items())
        return {"newer": bool(differ), "edited": differ}
    edited = sum(_now(folder, name) != seen["given"] for name, seen in record.items())
    return {"newer": kit != {name: seen["offered"] for name, seen in record.items()}, "edited": edited}


def notice(folder):
    """What `next` adds when there is something to update to."""
    return {"update": NEWER} if state(folder)["newer"] else {}


def _instructions(folder, before):
    """Bring each file up to date. Returns the new record and what was done."""
    after, done = {}, {"Updated": [], "Added": [], "Removed": [], "Left as you have them": []}
    kit = shipped()
    for name, text in kit.items():
        now, offered = _now(folder, name), _print(text)
        given = before.get(name, {}).get("given")
        if now is None:
            done["Added"].append(name)
        elif now and now == given and now != offered:
            done["Updated"].append(name)
        elif now != offered:
            done["Left as you have them"].append(name)
            after[name] = {"given": given, "offered": offered}
            continue
        if now != offered:
            _put(folder, name, text)
        after[name] = {"given": offered, "offered": offered}
    for name in sorted(set(before) - set(kit)):
        if name.startswith(SKILLS) and ".." not in name.split("/"):
            now = _now(folder, name)
            if now and now == before[name]["given"]:
                (folder / name).unlink()
                done["Removed"].append(name)
            elif now is not None:
                done["Left as you have them"].append(name)
    return after, done


def _command(folder):
    """Point the case's command at the program that is running now."""
    path = folder / "kinsmith"
    script = command_script()
    if path.is_file() and not path.is_symlink() and path.read_text(encoding="utf-8", errors="replace") == script:
        return []
    write(path, script)
    if os.name == "posix":
        path.chmod(0o700)
    return [f"{COMMAND} now runs this copy of the program."]


def _compared(folder):
    """Which copy of the program the case was compared with. That copy cannot know of a newer one elsewhere."""
    home = Path(__file__).resolve().parents[1]
    there = f"--case {shlex.quote(str(folder))} update"
    if cases.versions_folder():  # the family's own command already runs the plugin's newest
        step = f"Update the plugin, then run: {COMMAND} update"
    elif (home / "scripts" / "kinsmith").is_file():
        step = f"From its folder run: scripts/kinsmith {there}"
    else:
        step = f"Install it, then run: kinsmith {there}"
    return [f"Compared with Kinsmith {__version__} in {home}", f"Got a newer version? {step}"]


def run(folder):
    record = _record(folder)
    files, done = _instructions(folder, record.get("files") or {})
    _save(folder, record.get("made_by"), files)
    lines = _command(folder)
    for what, names in done.items():
        if names:
            lines += [f"{what}:"] + [f"  {name}" for name in names]
    if done["Left as you have them"]:
        if not record:
            lines.append("This case was made before Kinsmith kept track of its instructions, so what differs was left.")
        lines.append(f"To take Kinsmith's version of one, rename yours and run {COMMAND} update again.")
    return "\n".join((lines or ["Nothing to change."]) + _compared(folder))
