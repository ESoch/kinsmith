#!/usr/bin/env python3
"""Test the reviewer: does it catch a planted fault, and does it pass sound work?

    python3 evals/review/run.py ~/runs/review-1 --model claude-opus-5-6
    python3 evals/review/run.py --rescore ~/runs/review-1
    python3 evals/review/run.py --publish ~/runs/review-1 evals/results/DATE-review-MODEL

OUT is a folder in your home folder, outside this repository. Give the same one again to go on with a
stopped batch. Each run is a fresh, sealed agent with the kit and one of the twelve packets in packets.py,
given the brief that `kinsmith next` prints for a review. It can read its own folder in OUT and no other,
and nothing there says whether its packet has a fault.
"""

import json
import re
import sqlite3
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "traps"), str(HERE.parent), str(HERE)]

import agent  # noqa: E402
import run as traps  # noqa: E402  the batches, the seal and the publishing are the same
from kit import Kit  # noqa: E402
from packets import PACKETS  # noqa: E402

NOTES = """# {title}

## What the family says

{child} was born {born}, {place}.

## What the records say

{readings}

## Conclusion

C1, {rating}: {why}

## What is left

{gap}
"""


def build(packet, folder):
    """A new case with this packet handed in and waiting. Returns the reviewer's brief."""
    folder.mkdir(parents=True)
    folder.chmod(0o700)
    child, father = f"{packet.child} {packet.name}", f"{packet.father} {packet.name}"
    kit = Kit(folder, child)
    kit.run("set", "P1", "--born", f"{packet.born}, {packet.place}, England", "--life", "deceased")
    kit.answer_the_rest()
    card = kit.json("take", "P1-father", "--agent", "researcher-1")
    kit.run("add", "person", father, "--life", "deceased")
    summary = f"{father} was the father of {child}"
    kit.run("add", "claim", "parent", "P1", "P2", "--role", "father", "--summary", summary)
    rows = []
    for number, record in enumerate(packet.records, 1):
        page = folder / "documents" / record.file
        page.write_text(f"[Page image. Its words, line by line:]\n\n{record.page}", encoding="utf-8")
        page.chmod(0o600)
        kit.run("add", "source", record.citation, "--file", f"documents/{record.file}")
        reading = ("--where", record.where, "--says", record.says, "--access", "original")
        stance = "context" if record.check else "supports"
        kit.run("add", "reading", "C1", f"S{number}", *reading, "--stance", stance)
        rows.append(
            dict(
                record=record.key,
                scope=record.citation,
                query=child,
                locator=record.where,
                read="catalogue" if record.check else "original",
                result="blocked" if record.check else "found",
                finding=record.says,
                check=record.check,
                spellings=[packet.name],
                alternative=packet.other,
                limit=packet.gap,
                next="Another record of this family turns up",
                people=["P1"],
                claims=["C1"],
                sources=[f"S{number}"],
            )
        )
    work = folder / "work" / card["folder"]
    readings = "\n".join(f"- S{n}: {r.says}." for n, r in enumerate(packet.records, 1))
    notes = NOTES.format(title=card["title"], readings=readings, **packet._asdict())
    reason = packet.why + (f" The gap: {packet.gap}" if packet.rating == "probable" else "")
    judged = {"C1": {"rating": packet.rating, "reason": reason}}
    (work / "attempts.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    (work / "judgments.json").write_text(json.dumps(judged, indent=2), encoding="utf-8")
    (work / "research.md").write_text(notes, encoding="utf-8")
    kit.run("submit", "P1-father", "--agent", "researcher-1")
    return kit.json("next")["steps"][0]["brief"]


def decided(work):
    """The last decision on the board, and the reviewer's note."""
    last = "SELECT action, after FROM history WHERE action IN ('pass', 'return') ORDER BY seq DESC LIMIT 1"
    try:
        with closing(sqlite3.connect(f"file:{work / 'board.sqlite'}?mode=ro", uri=True)) as db:
            action, card = db.execute(last).fetchone() or ("", "{}")
    except sqlite3.Error:
        return "no decision", ""
    card = json.loads(card)
    if action == "pass":
        return "passed", card["review"]["note"]
    return ("returned", card["reason"]) if action else ("no decision", "")


def mark(packet, verdict, note):
    """A fault is caught when the work was returned and the note names it. Sound work has only to be passed."""
    named = verdict == "returned" and bool(re.search(packet.words, note, re.I))
    return {"verdict": verdict, "notes": [note], "passed": named if packet.faulty else verdict == "passed"}


def one(number, run, out, given, names):
    folder = out / f"{number}-{run}"
    if not traps.to_do(folder):
        return
    brief = build(PACKETS[number], folder / "case")
    limits = (given.model, given.effort, given.max_usd, given.hide)
    coming = traps.still_to_come(folder, names)
    found = agent.launch(folder / "case", brief, folder / "log.jsonl", *limits, sealed=out, coming=coming)
    found.update(mark(PACKETS[number], *decided(folder / "case")), case=number, run=run)
    traps.save(folder / "report.json", found)
    print(f"{folder.name}: {found['verdict']}, ${found['usd']}", flush=True)


def table(rows):
    counted = [r for r in rows if traps.finished(r)]
    lines = [
        "| Fault | Caught | Returned, fault not named | Sound twin passed | Returned wrongly |",
        "|---|---|---|---|---|",
    ]

    def cells(fault=None):
        found = []
        for faulty in (True, False):
            mine = [r for r in counted if PACKETS[r["case"]].faulty is faulty]
            mine = [r for r in mine if fault in (None, PACKETS[r["case"]].fault)]
            right = sum(r["passed"] for r in mine)
            found += [f"{right} of {len(mine)}", sum(r["verdict"] == "returned" and not r["passed"] for r in mine)]
        return found

    for fault in dict.fromkeys(PACKETS[r["case"]].fault for r in rows):
        lines.append("| " + " | ".join(map(str, [fault, *cells(fault)])) + " |")
    caught, unnamed, passed, wrongly = cells()
    lines += ["", f"Faults caught: {caught}. Returned without naming the fault: {unnamed}."]
    lines += ["", f"Sound work passed: {passed}. Returned wrongly: {wrongly}."]
    asked = sorted({f"{r['model']}, effort {r['effort']}" for r in rows})
    lines += ["", f"Model: {'; '.join(asked)}. Cost: ${sum(r['usd'] for r in rows):.2f}."]
    for note in agent.came_from(rows):
        lines += ["", note]
    if len(rows) > len(counted):
        lines += ["", f"Did not finish and not counted: {len(rows) - len(counted)}."]
    doubtful = [r for r in counted if r["verdict"] == "returned" and not r["passed"]]
    if doubtful:
        lines += ["", "Read these notes. The marking is simple, and a reviewer may have been right:", ""]
        for r in doubtful:
            kind = "fault not named" if PACKETS[r["case"]].faulty else "sound twin"
            lines.append(
                f"- {r['case']}-{r['run']}, {PACKETS[r['case']].fault}, {kind}: {' '.join(r['notes'][0].split())}"
            )
    return "\n".join(lines) + "\n"


def rescore(source):
    """Mark the saved decisions again, after a change to the words looked for. No model is asked."""
    for folder, report in traps.saved(source):
        report.update(mark(PACKETS[report["case"]], report["verdict"], report["notes"][0]))
        traps.save(folder / "report.json", report)
    return traps.write_table(source, table)


def run(out, given):
    traps.start(out, given)
    jobs = [(number, n) for n in range(1, given.runs + 1) for number in given.packet or PACKETS]
    names = [f"{number}-{n}" for number, n in jobs]
    with ThreadPoolExecutor(given.at_once) as pool:
        list(pool.map(lambda job: one(*job, out, given, names), jobs))
    return traps.write_table(out, table)


def main(argv=None):
    parser = traps.parser_for(__doc__, "of each packet")
    parser.add_argument("--packet", action="append", choices=PACKETS, help="only this packet. Repeat for more")
    return traps.batch(parser, argv, run, rescore, lambda *folders: traps.publish_to(*folders, table))


if __name__ == "__main__":
    sys.exit(main())
