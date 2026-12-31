#!/usr/bin/env python3
"""Run one public benchmark task with the kit, or with the same agent without it.

    python3 evals/benchmark/run.py TASK_FOLDER VOLUMES OUT --system plain --model MODEL --max-usd 4

TASK_FOLDER is a task of genealogy-agent-bench, fetched separately. OUT gets run/ (all the agent
may see), log.jsonl (everything it did) and report.json (score, cost, time, checks). Both systems
get the same pages, zoom tool, tools (helpers of their own included), model, effort and spending
limit. Two things differ, and both are the kit: its arm's folder is also a Kinsmith case, with the
kit's program and instructions in it, and its prompt has one more paragraph. There is no network,
and neither the reference answers nor anything else in OUT can be read. OUT must lie in your home
folder, where the two systems cannot read each other even when started together, and outside every
hidden folder: this repository, the one two above TASK_FOLDER, VOLUMES and --hide.

One thing is shared on a Mac: zoom.py cuts with sips, which writes in the system's temporary folder, and
both systems can read that folder. An agent that set out to could leave a note there under a name sips
would use. Look at `outside` and the transcript for it.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import agent  # noqa: E402
from kit import Kit  # noqa: E402

COMMON = """Follow AGENT.md in this folder and write result.json here. task.json names the person.
The page images are in volumes/<id>/NNNN.jpg. Open an image with Read. To enlarge part of one, run
`python3 zoom.py volumes/<id>/0024.jpg LEFT TOP RIGHT BOTTOM --out view.jpg` with four fractions
from 0 to 1, then open view.jpg. There is no network. Use nothing outside this folder.
You have one run. Finish by writing result.json, and leave out anyone you could not find.
"""
KIT = """
This folder is also a Kinsmith case. Read AGENTS.md, and do the whole job as its grow-the-tree
instructions say, with `./kinsmith next`. The owner is not here: everything they know is in task.json
and is already in the case. The case knows that the volumes are the only records there are, so ask
the owner for nothing. After every answer that goes into the tree, write result.json again from the
case, so that it is complete whenever you stop: `confirmed` is `proved`, `probable` is `likely`, and
anything weaker is left out. Go on until `./kinsmith next` has nothing left that you can do.
"""
GIVEN = "The page images in volumes/, listed in task.json. Nothing else can be opened"


def start_case(folder, told):
    """A new case with what the questionnaire says already entered, and nothing else."""
    root = told["root"]
    kit = Kit(folder, " ".join(root[k] for k in ("given", "patronymic", "surname") if root.get(k)))
    first, last = root["born"]
    born = str(first) if first == last else f"between {first} and {last}"
    kit.run("set", "P1", "--born", f"{born}, {root['place']}", "--life", "deceased")
    while True:
        step = kit.json("next")["steps"][0]
        if step["do"] != "ask":
            break
        kit.run("answer", step["topic"], "--unknown")
    said = f"The questionnaire says: {told['questionnaire']['ru']}"
    kit.run("add", "claim", "fact", "P1", "--summary", said, "--family", "--with", "P1-father")
    kit.run("only", GIVEN)


def prepare(task, volumes, folder, system):
    folder.mkdir(parents=True)
    folder.chmod(0o700)
    told = json.loads((task / "task.json").read_text(encoding="utf-8"))
    if system == "kit":
        start_case(folder, told)
    shutil.copy(task.parents[1] / "AGENT.md", folder)
    shutil.copy(task / "task.json", folder)
    shutil.copy(HERE / "zoom.py", folder)
    for volume in told["volumes"]:
        target = folder / "volumes" / volume["id"]
        target.mkdir(parents=True)
        pages = sorted((volumes / volume["id"]).glob("*.jpg"))
        if len(pages) != volume["pages"]:
            sys.exit(f"{volume['id']}: {len(pages)} pages here, {volume['pages']} expected")
        for page in pages:
            os.link(page, target / page.name)


def sips_writes():
    """zoom.py cuts with sips on a Mac, which first writes in the system's temporary folder, under a UUID.

    Both systems can read that folder, so the rule lets through no more than sips needs: these two names.
    """
    if sys.platform != "darwin":
        return []
    said = subprocess.run(["getconf", "DARWIN_USER_TEMP_DIR"], capture_output=True, text=True, check=True).stdout
    temp = Path(said.strip()).resolve()
    uuid = "????????-????-????-????-????????????"
    return [f"{temp}/{uuid}", f"{temp}/.{uuid}-??????"]


def scored(task, result):
    if not result.is_file():
        return {"answered": False}
    command = [sys.executable, "-I", str(task.parents[1] / "score.py"), str(task / "reference.json"), str(result)]
    ran = subprocess.run([*command, "--json"], capture_output=True, text=True)
    try:
        return {"answered": True, "score": json.loads(ran.stdout)}
    except ValueError:
        return {"answered": True, "score": None, "scorer_said": (ran.stdout + ran.stderr).strip()}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("task", type=Path)
    parser.add_argument("volumes", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--system", choices=("plain", "kit"), required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--effort", default="medium")
    parser.add_argument("--max-usd", type=float, required=True)
    parser.add_argument("--hide", action="append", default=[], help="another folder the agent must not read")
    given = parser.parse_args()
    task, out = given.task.resolve(), given.out.resolve()
    folder, log = out / "run", out / "log.jsonl"
    hidden = [task.parents[1], given.volumes, *given.hide]
    for place in (Path(p).resolve() for p in (agent.PROJECT, *hidden)):
        if out == place or place in out.parents:
            sys.exit(f"{out} is inside {place}, which is hidden from the agent. Choose a folder outside it")
    if agent.unsealed(out):
        sys.exit(agent.unsealed(out))
    if out.exists():
        sys.exit(f"{out} already exists. One run each, so nothing is overwritten")
    prepare(task, given.volumes.resolve(), folder, given.system)
    kit = given.system == "kit"
    prompt = COMMON + (KIT if kit else "")
    report = {"task": task.name, "system": given.system}
    limits = (given.model, given.effort, given.max_usd, hidden)
    sealing = {"sealed": out, "coming": [out / "report.json"], "writable": sips_writes()}
    report.update(agent.launch(folder, prompt, log, *limits, helpers=True, **sealing))
    report.update(scored(task, folder / "result.json"))
    (out / "report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    shutil.rmtree(folder / "volumes")
    print(json.dumps(report, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
