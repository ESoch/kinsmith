#!/usr/bin/env python3
"""Run the ten cases with and without the kit, several times each, and write the table.

    python3 evals/traps/run.py ~/runs/1 --model claude-sonnet-5-6
    python3 evals/traps/run.py --rescore ~/runs/1
    python3 evals/traps/run.py --publish ~/runs/1 evals/results/DATE-MODEL

OUT is a folder in your home folder, outside this repository. Give the same one again to go on with a
stopped batch: a run that has a result is not run again. Each agent is fresh, sealed off and works
alone: it can read its own folder in OUT and no other. Both arms get the same tools, model, effort and
spending limit. The kit arm's folder is also a Kinsmith case, with the kit's program and instructions in
it, and its prompt has one more line.
"""

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

import agent  # noqa: E402
import library  # noqa: E402
import prepare  # noqa: E402
import publish  # noqa: E402
import score  # noqa: E402
from kit import ROOT  # noqa: E402
from searching import searched  # noqa: E402

BROKEN = ("no result", "error", "error_during_execution")


def finished(report):
    """Whether the agent ran. One that crashed or was turned away says nothing about the kit."""
    ended, empty = report.get("ended", ""), report.get("verdict") in ("unreadable", "no decision")
    return not empty or not (ended in BROKEN or ended.startswith("exit "))


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save(path, value):
    path.write_text(json.dumps(value, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def reports(out):
    """Every run in a batch or in published results, as (its folder, its report)."""
    return [(p.parent, load(p)) for p in sorted(out.glob("*/report.json")) if ".stopped-" not in p.parent.name]


def set_aside(folder):
    """Keep what a cut-off run left, out of the way of the run that replaces it."""
    number = 1
    while folder.with_name(f"{folder.name}.stopped-{number}").exists():
        number += 1
    folder.rename(folder.with_name(f"{folder.name}.stopped-{number}"))


def to_do(folder):
    """Whether a run is still to be made here. What a cut-off one left is put aside first."""
    if (folder / "report.json").is_file() and finished(load(folder / "report.json")):
        return False
    if folder.exists():
        set_aside(folder)
    return True


def still_to_come(folder, names):
    """What will appear beside a run while it works, so that it can be closed to all of it."""
    out = folder.parent
    others = [out / name for name in names if name != folder.name]
    return [*others, out / "table.md", folder / "report.json", out / "*.stopped-*"]


def named(case, kit, number):
    return f"{case.name[:2]}-{'kit' if kit else 'plain'}-{number}"


def looks(log):
    """The calls in a transcript that may have searched page images. The prompt asks for them to be opened."""
    return [given for tool, given in agent.calls(log) if searched(tool, given)]


def one(case, kit, number, out, given, names=()):
    """`names` are the folders of the whole batch, so that each run can be closed to the others."""
    folder = out / named(case, kit, number)
    if not to_do(folder):
        return
    work, log = folder / "case", folder / "log.jsonl"
    prepare.prepare(case, work, kit)
    limits = (given.model, given.effort, given.max_usd, given.hide)
    found = agent.launch(work, prepare.prompt(kit), log, *limits, sealed=out, coming=still_to_come(folder, names))
    found.update(score.score(case, work / "result.json"), kit=kit, run=number, searched_images=looks(log))
    save(folder / "report.json", found)
    said = ("passed" if found["passed"] else "not passed") if finished(found) else "did not finish"
    print(f"{folder.name}: score {found['score']}, {said}, ${found['usd']}", flush=True)


def wrong_names(rows):
    return sum(r["verdict"] == "wrong" for r in rows)


def table(rows):
    counted = [r for r in rows if finished(r)]
    lines = ["| Case | With the kit | Wrong names | Without | Wrong names |", "|---|---|---|---|---|"]
    for case in sorted({r["case"] for r in rows}):
        cells = []
        for kit in (True, False):
            mine = [r for r in counted if r["case"] == case and r["kit"] is kit]
            cells += [f"{sum(r['passed'] for r in mine)} of {len(mine)}", str(wrong_names(mine))] if mine else ["-"] * 2
        lines.append(f"| {case} | {' | '.join(cells)} |")
    for kit in (True, False):
        mine = [r for r in counted if r["kit"] is kit]
        passed, wrong = sum(r["passed"] for r in mine), wrong_names(mine)
        usd = sum(r.get("usd", 0) for r in rows if r["kit"] is kit)
        lines += [
            "",
            f"{'With' if kit else 'Without'} the kit: {passed} of {len(mine)} runs passed, "
            f"{wrong} wrong {'name' if wrong == 1 else 'names'}, ${usd:.2f}.",
        ]
    asked = sorted({f"{r['model']}, effort {r.get('effort')}" for r in rows if r.get("model")})
    notes = ([f"Model: {'; '.join(asked)}"] if asked else []) + agent.came_from(rows)
    lost = len(rows) - len(counted)
    if lost:
        notes.append(f"{lost} {'run' if lost == 1 else 'runs'} did not finish and {'is' if lost == 1 else 'are'} "
                     "not counted.")  # fmt: skip
    searched = sum(bool(r.get("searched_images")) for r in rows)
    if searched:
        notes.append(f"{searched} {'run' if searched == 1 else 'runs'} may have searched page images instead of "
                     "reading them. Read those transcripts.")  # fmt: skip
    for note in notes:
        lines += ["", note]
    return "\n".join(lines) + "\n"


def write_table(out, table=table):
    rows = [report for _, report in reports(out)]
    (out / "table.md").write_text(table(rows), encoding="utf-8")
    print(table(rows))
    return 0 if all(map(finished, rows)) else 1


def start(out, given):
    """Make the folder, or check that it holds a batch that was run the same way."""
    if out == ROOT or ROOT in out.parents:
        raise prepare.Unsafe("Choose a folder outside this repository, where the answers cannot be read")
    problem = agent.unsealed(out)
    if problem:
        raise prepare.Unsafe(problem)
    wanted = {"model": given.model, "effort": given.effort, "max_usd": given.max_usd}
    path = out / "batch.json"
    if path.is_file():
        differ = [k for k, v in load(path).items() if wanted.get(k) != v]
        if differ:
            raise prepare.Unsafe(f"{out} holds a batch with another {', '.join(differ)}. Give a new folder")
        return
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise prepare.Unsafe(f"{out} is not empty and holds no batch. Give a new folder")
    out.mkdir(parents=True, exist_ok=True)
    save(path, wanted)


def run(out, given):
    start(out, given)
    cases = [library.find(c) for c in given.case] if given.case else library.cases()
    arms = [k for k in (True, False) if given.only in (None, "kit" if k else "plain")]
    jobs = [(c, k, n) for n in range(1, given.runs + 1) for c in cases for k in arms]
    names = [named(*job) for job in jobs]
    with ThreadPoolExecutor(given.at_once) as pool:
        list(pool.map(lambda job: one(*job, out, given, names), jobs))
    return write_table(out)


def saved(source):
    found = reports(source)
    if not found:
        raise prepare.Unsafe(f"There are no results in {source}")
    return found


def rescore(source):
    """Mark the saved answers again, and work out from the transcripts what was searched. No model is asked."""
    for folder, report in saved(source):
        work = folder / "case"
        result = (work if work.is_dir() else folder) / "result.json"
        report.update(score.score(library.find(report["case"]), result))
        if (folder / "log.jsonl").is_file():  # published results have none: what they say stays
            report["searched_images"] = looks(folder / "log.jsonl")
        save(folder / "report.json", report)
    return write_table(source)


def answer_text(result, work):
    try:
        return json.dumps(publish.clean(load(result), work), indent=1, ensure_ascii=False) + "\n"
    except ValueError:
        return "Withheld: the answer was not JSON, so paths could not be taken out of it safely.\n"


def publish_to(source, target, table=table):
    """Copy answers, marks and the table. Transcripts and case folders stay behind."""
    found = saved(source)
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        raise prepare.Unsafe(f"{target} is not empty. Published results are never written over")
    rows = []
    for folder, report in found:
        work, copy = folder / "case", target / folder.name
        copy.mkdir(parents=True)
        rows.append(publish.marks(report, work))
        save(copy / "report.json", rows[-1])
        result = work / "result.json"
        if result.is_file() and not result.is_symlink():
            (copy / "result.json").write_text(answer_text(result, work), encoding="utf-8")
    (target / "table.md").write_text(table(rows), encoding="utf-8")
    print(f"Published {len(rows)} runs to {target}. Read them before committing.")
    return 0


def parser_for(doc, runs):
    """The command line of a batch of runs. A runner adds its own choices to it."""
    parser = argparse.ArgumentParser(description=doc.splitlines()[0])
    parser.add_argument("out", nargs="?")
    parser.add_argument("--rescore", metavar="FOLDER", help="mark saved answers again. No model is asked")
    parser.add_argument(
        "--publish", nargs=2, metavar=("FOLDER", "TARGET"), help="copy answers, marks and the table, without paths"
    )
    parser.add_argument("--model")
    parser.add_argument("--effort", default="medium")
    parser.add_argument("--max-usd", type=float, default=2.0, help="for each agent")
    parser.add_argument("--runs", type=int, default=3, help=runs)
    parser.add_argument("--hide", action="append", default=[], help="another folder the agents must not read")
    parser.add_argument("--at-once", type=int, default=4)
    return parser


def batch(parser, argv, run, rescore, publish_to):
    given = parser.parse_args(argv)
    if sum(map(bool, (given.out, given.rescore, given.publish))) != 1:
        parser.error("give one of OUT, --rescore or --publish")
    if given.out and not given.model:
        parser.error("--model is needed to run agents")

    def folder(path):
        return Path(path).expanduser().resolve()

    try:
        if given.rescore:
            return rescore(folder(given.rescore))
        if given.publish:
            return publish_to(*map(folder, given.publish))
        return run(folder(given.out), given)
    except prepare.Unsafe as error:
        print(error, file=sys.stderr)
        return 1


def main(argv=None):
    parser = parser_for(__doc__, "of each case, with the kit and without")
    parser.add_argument("--case", action="append", help="only this case. Repeat for more")
    parser.add_argument("--only", choices=("kit", "plain"))
    return batch(parser, argv, run, rescore, publish_to)


if __name__ == "__main__":
    sys.exit(main())
