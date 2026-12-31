#!/usr/bin/env python3
"""Run Kinsmith for real, on the open web, for one long-dead public person. You play the owner.

    evals/live.py start FOLDER "LET'S START" --person "NAME"      a new case and a new session
    evals/live.py say FOLDER "WHAT THE OWNER SAYS"                the same session goes on
    evals/live.py say FOLDER "KEEP GOING" --kill-after 10         killed in the middle of the next question
    evals/live.py say FOLDER "HELLO AGAIN" --new                  a new session, which knows only the folder
    evals/live.py check FOLDER                                    is every link proved and every stop explained?

The agent gets Kinsmith's own instructions and nothing personal: no settings, memory, skills or servers
from this computer. It may read the web, and run Kinsmith's own command and no other.
"""

import argparse
import json
import os
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import time
import uuid
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import agent  # noqa: E402
import kit  # noqa: E402

TOOLS = ["Read", "Write", "Edit", "Grep", "Glob", "WebSearch", "WebFetch", "Agent", "Skill"]


def ask(folder, sql):
    if not (folder / "board.sqlite").exists():  # made by the first command
        return []
    with closing(sqlite3.connect(f"file:{folder / 'board.sqlite'}?mode=ro", uri=True, timeout=30)) as db:
        return db.execute(sql).fetchall()


def finished(folder):
    return [task for (task,) in ask(folder, "SELECT task FROM history WHERE action = 'accept' ORDER BY seq")]


def busy(folder):
    """Questions somebody is researching right now."""
    last = "SELECT task, action FROM history WHERE action != 'sync' GROUP BY task HAVING seq = max(seq)"
    return [task for task, action in ask(folder, last) if action == "take"]


def state(folder):
    return {
        "finished": finished(folder),
        "busy": busy(folder),
        "searches": (folder / "searches.jsonl").read_text(encoding="utf-8").splitlines(),
        "tree": json.loads((folder / "tree.json").read_text(encoding="utf-8")),
    }


NAMED = re.compile(r"\bkinsmith (?:take|submit|review)\b[^\n;|&]*?--agent[ =]['\"]?([\w.-]+)")


def typists(folder):
    """Which agents in the transcripts ran the board under each name. The board itself knows only the names."""
    found = {}
    for log in sorted((folder.parent / f"{folder.name}-runs").glob("*.jsonl")):
        for entry in agent._entries(log):
            message = entry.get("message")
            content = message.get("content") if isinstance(message, dict) else None
            for part in content if isinstance(content, list) else []:
                asked = part.get("input") if isinstance(part, dict) and part.get("type") == "tool_use" else None
                command = str(asked.get("command", "")) if isinstance(asked, dict) else ""
                for name in NAMED.findall(command):
                    found.setdefault(name, set()).add((entry.get("session_id"), entry.get("parent_tool_use_id")))
    return found


def turn(folder, words, given):
    """One turn of the coordinator. Returns when it stops talking, or once it has been killed.

    A new case allows its own command, but only once the owner has said they trust the folder. Nobody
    clicks that here, so the same rule is given on the command line.
    """
    notes = folder.parent / f"{folder.name}-runs"
    notes.mkdir(exist_ok=True)
    number = len(list(notes.glob("*.jsonl"))) + 1
    log, session = notes / f"{number:02}.jsonl", notes / "session"
    fresh = given.new or not session.exists()
    if fresh:
        session.write_text(str(uuid.uuid4()), encoding="utf-8")
    limits = agent.settings(given.hide)
    del limits["sandbox"]  # the kit has to reach the web, so the short list of allowed commands is the fence
    limits["permissions"]["deny"] = [d for d in limits["permissions"]["deny"] if not d.startswith("Web")]
    # Otherwise the rules somebody keeps for their own agents, in ~/.claude, count as this project's too.
    names = ("CLAUDE.md", "CLAUDE.local.md", "AGENTS.md", ".claude/**")
    limits["claudeMdExcludes"] = [str(above / name) for above in folder.parents for name in names]
    command = ["claude", "-p", words, "--model", given.model, "--effort", given.effort]
    command += ["--session-id" if fresh else "--resume", session.read_text(encoding="utf-8")]
    command += ["--max-budget-usd", str(given.max_usd), "--setting-sources", "project", "--strict-mcp-config"]
    command += ["--tools", ",".join(["Bash", *TOOLS]), "--allowedTools", *TOOLS, "Bash(./kinsmith *)"]
    command += ["--settings", json.dumps(limits), "--output-format", "stream-json", "--verbose"]
    source, began, before, killed = agent.origin("claude"), time.time(), len(finished(folder)), None
    with log.open("w", encoding="utf-8") as sink:
        run = subprocess.Popen(
            command,
            cwd=folder,
            env=agent.environment(given.model),
            stdout=sink,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
        )
        while run.poll() is None:
            time.sleep(3)
            if given.kill_after and len(finished(folder)) - before >= given.kill_after and busy(folder):
                time.sleep(given.kill_wait)  # let the next researcher get well into it
                killed = state(folder)
                os.killpg(run.pid, signal.SIGKILL)
                run.wait()
    if killed:
        (notes / "killed.json").write_text(json.dumps(killed, ensure_ascii=False, indent=1), encoding="utf-8")
    last = next((e for e in reversed(list(agent._entries(log))) if e.get("type") == "result"), {})
    done = finished(folder)
    report = {
        **source,
        "said": last.get("result"),
        "ended": f"killed while {killed['busy']} was being researched"
        if killed
        else last.get("subtype") or "no result",
        "finished in this turn": done[before:],
        "finished so far": len(done),
        **agent.models(last, given.model),
        "usd_session_so_far": round(last.get("total_cost_usd") or 0, 2),  # not the cost of this turn alone
        "minutes": round((time.time() - began) / 60, 1),
        "refused": sorted({json.dumps(d.get("tool_input"))[:200] for d in last.get("permission_denials") or []}),
        "log": str(log),
    }
    text = json.dumps(report, ensure_ascii=False, indent=1) + "\n"
    (notes / f"{number:02}.report.json").write_text(text, encoding="utf-8")
    return report


def check(folder):
    """Read the case itself, not what the agent said about it. Returns what is wrong."""
    if not (folder / "tree.json").is_file():
        sys.exit(f"There is no case in {folder}")
    now, wrong = state(folder), []
    tree, sources = now["tree"], {s["id"]: s for s in now["tree"]["sources"]}
    cards = [json.loads(data) for (data,) in ask(folder, "SELECT data FROM card")]
    worked = set(ask(folder, "SELECT task, agent FROM history WHERE action IN ('take', 'share', 'submit')"))
    worked |= set(ask(folder, "SELECT item, agent FROM worked"))
    last = "SELECT task, agent, action FROM history WHERE action IN ('pass', 'return') GROUP BY task, agent"
    passed = {(task, who) for task, who, action in ask(folder, f"{last} HAVING seq = max(seq)") if action == "pass"}
    typed = typists(folder)
    proved = [c for c in tree["claims"] if c["kind"] == "parent" and c["rating"] in ("probable", "confirmed")]
    for claim in proved:
        cited = [e for e in claim.get("evidence", []) if e.get("stance", "supports") == "supports"]
        if not cited or not all(sources.get(e["source"], {}).get("citation") and e.get("says") for e in cited):
            wrong.append(f"{claim['id']} is {claim['rating']} without a cited record")
        review = claim.get("review") or {}
        task, who = review.get("task"), review.get("reviewer")
        if (task, who) not in passed or {(task, who), (claim["id"], who)} & worked:
            wrong.append(f"{claim['id']} is {claim['rating']} without a separate review")
        others = {name for item, name in worked if item in (task, claim["id"]) and name != who}
        same = [name for name in sorted(others) if typed.get(name, set()) & typed.get(who, set())]
        wrong += [f"{claim['id']}: {who} is the same agent as {name}" for name in same]
    stopped = [c for c in cards if c["status"] in ("waiting", "blocked")]
    wrong += [f"{c['id']} stopped without a reason" for c in stopped if not (c.get("reason") or "").strip()]
    if not proved and not stopped:
        wrong.append("no link was proved and no question stopped, so there is nothing to check")
    own = subprocess.run([str(folder / "kinsmith"), "check"], capture_output=True, text=True)
    wrong += [f"kinsmith check: {own.stdout}{own.stderr}"] if own.returncode else []
    killed = folder.parent / f"{folder.name}-runs" / "killed.json"
    if killed.exists():
        then = json.loads(killed.read_text(encoding="utf-8"))
        if now["finished"][: len(then["finished"])] != then["finished"]:
            wrong.append("a finished question was lost after the kill")
        if now["searches"][: len(then["searches"])] != then["searches"]:
            wrong.append("a logged search was lost after the kill")
        have = {c["id"] for c in tree["claims"]}
        wrong += [f"{c['id']} was lost after the kill" for c in then["tree"]["claims"] if c["id"] not in have]
        wrong += [f"{t} was never picked up again" for t in then["busy"] if t not in now["finished"] + now["busy"]]
    return {
        "finished": len(now["finished"]),
        "links proved": len(proved),
        "stopped": len(stopped),
        "searches": len(now["searches"]),
        "wrong": wrong,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("do", choices=("start", "say", "check"))
    parser.add_argument("folder", type=lambda p: Path(p).expanduser().resolve())
    parser.add_argument("words", nargs="?")
    parser.add_argument("--person")
    parser.add_argument("--model", default="claude-opus-5-6")
    parser.add_argument("--effort", default="medium")
    parser.add_argument("--max-usd", type=float, default=5.0, help="for this turn")
    parser.add_argument("--new", action="store_true", help="start a new session in the same folder")
    parser.add_argument("--kill-after", type=int, metavar="N", help="kill it once N more questions are finished")
    parser.add_argument("--kill-wait", type=int, default=45, metavar="SECONDS")
    parser.add_argument("--hide", action="append", default=[], help="another folder the agents must not read")
    given = parser.parse_args()
    if given.do != "check" and not shutil.which("claude"):
        print("Claude Code is not installed: there is no command claude", file=sys.stderr)
        return 1
    if given.do == "start":
        given.folder.mkdir(parents=True, mode=0o700)
        kit.Kit(given.folder, given.person)
    if given.do == "check":
        found = check(given.folder)
        print(json.dumps(found, ensure_ascii=False, indent=1))
        return 1 if found["wrong"] else 0
    print(json.dumps(turn(given.folder, given.words, given), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
