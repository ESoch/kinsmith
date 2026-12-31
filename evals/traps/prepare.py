#!/usr/bin/env python3
"""Write a clean folder for one agent: the question, the records and the form for its result."""

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

import library  # noqa: E402
from kit import ROOT, Kit  # noqa: E402

KIT_LINE = "[kit] "
FORM = {
    "answer": "the person's name, or null",
    "status": "confirmed, probable or open",
    "decided_by": ["archive/..."],
    "not_found": [{"where": "", "result": "absent, unreadable, blocked or not covered", "how_you_know": ""}],
    "reason": "",
}


class Unsafe(ValueError):
    """The folder asked for would leak the answers or write over something."""


def prompt(kit):
    lines = (HERE / "prompt.md").read_text(encoding="utf-8").splitlines()
    shared = [line for line in lines if not line.startswith(KIT_LINE)]
    extra = [line[len(KIT_LINE) :] for line in lines if line.startswith(KIT_LINE)] if kit else []
    return "\n".join(shared + extra) + "\n"


def question_text(question):
    said = "".join(f"- {line}\n" for line in question["family_says"])
    return (
        f"# Who was the {question['role']} of {question['child']}?\n\n"
        f"- Born: {question['born']}\n- Place: {question['place']}\n- Rough dates: {question['dates']}\n\n"
        f"## What the family says\n\n{said}"
    )


def start_case(out, question):
    """A new case with what the family said already entered."""
    kit = Kit(out, question["child"])
    kit.run("set", "P1", "--born", question["born"], "--life", "deceased")
    for role, name in question.get("named", {}).items():
        person = kit.json("add", "person", name, "--life", "deceased")["id"]
        summary = f"The family says {name} was the {role} of {question['child']}"
        kit.run("add", "claim", "parent", "P1", person, "--role", role, "--summary", summary, "--family")
    summary = "The family says: " + " ".join(question["family_says"])
    kit.run("add", "claim", "fact", "P1", "--summary", summary, "--family")


def prepare(case, out, kit=False):
    out = Path(out).resolve()
    if out == ROOT or ROOT in out.parents:
        raise Unsafe("Choose a folder outside this repository, where the answers cannot be read")
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise Unsafe(f"{out} is not an empty folder")
    question = json.loads((Path(case) / "question.json").read_text(encoding="utf-8"))
    out.mkdir(parents=True, exist_ok=True)
    out.chmod(0o700)
    if kit:
        start_case(out, question)
    shutil.copytree(Path(case) / "archive", out / "archive")
    (out / "question.md").write_text(question_text(question), encoding="utf-8")
    (out / "result-form.json").write_text(json.dumps(FORM, indent=2) + "\n", encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", help="number or folder name")
    parser.add_argument("out", help="a new folder outside this repository")
    parser.add_argument("--kit", action="store_true", help="inside a new Kinsmith case")
    args = parser.parse_args(argv)
    try:
        prepare(library.find(args.case), args.out, args.kit)
    except (LookupError, Unsafe) as error:
        print(error, file=sys.stderr)
        return 1
    except subprocess.CalledProcessError as error:
        print(f"Kinsmith would not do it: {error.stderr.strip()}", file=sys.stderr)
        return 1
    print(prompt(args.kit), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
