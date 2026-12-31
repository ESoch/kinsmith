"""Start one fresh Claude Code agent in a sealed folder and report what it did and what it cost.

The agent gets no personal settings, no memory, no skills or servers from this computer, no
network, and cannot read this repository, where the answers are, nor the other runs.

Runs are closed to each other by Claude Code's block on reads in the home folder, which covers
whatever appears there, whenever. So a runner takes only a folder inside it: see `unsealed`.
"""

import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
SAID = ("agent_message", "reasoning", "error")
RUNS = ("batch.json", "report.json", "log.jsonl", "run-1")  # a folder holding one of these holds runs
WORD = re.compile(r"[^\s\"'`;|&<>()=,]+")
# A word that may leave the folder it is read from: a step up, or a home folder.
AWAY = re.compile(r"(^|/)\.\.(/|$)|^~[\w.-]*(/|$)|^\$(HOME|\{HOME\})(/|$)")
HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1.*?^\2$", re.S | re.M)


def unsealed(out):
    """Why the runs in `out` could not be closed to each other, or None."""
    out, home = Path(out).resolve(), Path.home().resolve()
    if home not in out.parents:
        return f"{out} is not inside your home folder, the only place where one run is kept from reading another"
    if set("*?[") & set(str(out)):
        return f"{out} has *, ? or [ in its path, and Claude Code then blocks no command from reading. Give another"
    return None


def settings(hidden, closed=(), writable=()):
    """What a run may not reach: nothing under `hidden`, and none of the `closed` paths around its folder.

    No rule may name a folder above the run's own. With reads blocked outside the working directory, Claude
    Code 2.1.354 does not open it again for `allowRead`, so the run could not read its own files.
    """
    hidden = [str(Path(p).resolve()) for p in (PROJECT, *hidden)]
    denied = [f"Read(/{p}/**)" for p in hidden]
    denied += [f"Read(/{p}{under})" for p in closed for under in ("", "/**")]
    return {
        "sandbox": {
            "enabled": True,
            "failIfUnavailable": True,
            "autoAllowBashIfSandboxed": True,
            "allowUnsandboxedCommands": False,
            "network": {"allowedDomains": [], "strictAllowlist": True},
            "filesystem": {"denyRead": [*hidden, *closed], **({"allowWrite": list(writable)} if writable else {})},
        },
        "permissions": {
            "blockReadsOutsideWorkingDirectories": True,
            "deny": ["WebFetch", "WebSearch", *denied],
        },
    }


def beside(folder, sealed, coming=()):
    """Everything in `sealed` that does not lead to `folder`, there now or still to come."""
    found, step = {Path(p) for p in coming}, folder
    while step != sealed:
        step, own = step.parent, step
        found |= {p for p in step.iterdir() if p != own}
    return sorted(map(str, found))


def other_runs(sealed):
    """Folders of other runs beside this batch, there at launch. A second layer: see `unsealed`."""
    return sorted(
        other for other in sealed.parent.iterdir() if other != sealed and any(os.path.exists(other / n) for n in RUNS)
    )


def _said(*command):
    """What a program printed, or None if it would not run."""
    try:
        ran = subprocess.run(command, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    return ran.stdout.strip() if ran.returncode == 0 else None


def origin(command):
    """Which agent and which state of the kit a result came from. Taken before the run starts."""
    repository = (PROJECT / ".git").exists()  # not a repository that happens to hold an unpacked copy
    git = ("git", "--no-optional-locks", "-C", str(PROJECT))
    commit = _said(*git, "rev-parse", "HEAD") if repository else None
    status = _said(*git, "status", "--porcelain") if repository else None
    return {
        "agent_version": (_said(command, "--version") or "unknown").splitlines()[0],
        "kit_commit": commit or "unknown",
        "kit_changed": None if status is None else bool(status),
        "date": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def came_from(rows):
    """The lines under a table that say which agent and which kit its rows came from."""
    versions = sorted({r.get("agent_version", "unknown") for r in rows})
    commits = sorted({r.get("kit_commit", "unknown")[:12] for r in rows})
    changed = {r.get("kit_changed") for r in rows}
    said = " (with uncommitted changes)" if True in changed else " (changes unknown)" if None in changed else ""
    lines = [f"Agent: {', '.join(versions)}", f"Kit commit: {', '.join(commits)}{said}"]
    mixed = sum(bool(r.get("models_used")) and r.get("one_model") is False for r in rows)
    if mixed:
        runs = "run" if mixed == 1 else "runs"
        lines.append(f"{mixed} {runs} used a model besides the one asked for. See models_used in the reports.")
    return lines


def environment(model):
    """For a Claude run: every helper runs on the model asked for, and the agent cannot choose another.

    Both are needed. With only the second, the built-in Explore helper keeps a model of its own. Without the last,
    `claude -p` stops helpers in the background after ten minutes: it ended two surveys halfway.
    """
    helpers = dict(CLAUDE_CODE_SUBAGENT_MODEL=model, CLAUDE_CODE_SUBAGENT_MODEL_FORCE="1")
    return dict(os.environ, **helpers, CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS="0")


def models(result, model):
    """Which models a run's result names, and whether each is the one asked for."""
    used = sorted(result.get("modelUsage") or {})
    same = re.compile(re.escape(model) + r"(-\d{8})?(\[1m\])?")  # a dated or long-context name of it
    return {"models_used": used, "one_model": bool(used) and all(map(same.fullmatch, used))}


def refusals(result):
    """The start of each thing the run was not allowed to do, as far as the program reports them."""
    return [
        {"tool": d.get("tool_name"), "input": json.dumps(d.get("tool_input"), ensure_ascii=False)[:200]}
        for d in result.get("permission_denials") or []
    ]


def _entries(log):
    for line in log.read_text(encoding="utf-8").splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict):
            yield entry


def calls(log):
    """Every tool call in the log, as (tool, what it was given)."""
    for entry in _entries(log):
        message = entry.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        for part in content if isinstance(content, list) else []:
            if isinstance(part, dict) and part.get("type") == "tool_use":
                yield part.get("name"), json.dumps(part.get("input"), ensure_ascii=False)
        item = entry.get("item")  # Codex
        if entry.get("type") == "item.completed" and isinstance(item, dict) and item.get("type") not in SAID:
            yield item.get("type"), json.dumps({k: v for k, v in item.items() if k != "aggregated_output"})


def _leaves(path, at, folder):
    """Whether a path written this way, read from `at`, ends outside the run folder."""
    if path.startswith(("~", "$HOME", "${HOME}")):
        return True
    full = os.path.normpath(os.path.join(at, path))
    return full != folder and not full.startswith(folder + os.sep)


def _away(given, at, folder):
    """The paths in one tool call that leave the folder by steps up or through a home folder, and where
    its commands left the shell.
    """
    found = []
    named = [given.get(k) for k in ("file_path", "notebook_path", "path")]
    named += [c.get("path") for c in given.get("changes") or [] if isinstance(c, dict)]
    pattern = str(given.get("pattern", ""))
    if AWAY.search(pattern) and "/" in pattern:  # a pattern for file names, as Glob takes
        named.append(pattern)
    for path in named:
        if isinstance(path, str) and AWAY.search(path) and _leaves(path, at, folder):
            found.append(path)
    command = HEREDOC.sub("", str(given.get("command", "")))
    for part in re.split(r"[\n;|&]+", command):
        for word in WORD.findall(part):
            if AWAY.search(word) and _leaves(word, at, folder) and not (word == "~" and "awk" in part):
                found.append(word)
        moved = re.match(r"\s*cd\s+['\"]?([^\s'\"]+)", part)
        if moved:
            at = os.path.normpath(os.path.join(at, moved.group(1)))
    return found, at


def outside(log, folder, own=None):
    """Web addresses and paths outside the folder that any tool call named. Each needs a look.

    `own` is the temporary folder the run was given for itself.
    """
    folder, seen = str(folder), set()
    at = folder
    for _, given in calls(log):
        seen.update(re.findall(r"https?://[^\s\"'\\]+", given))
        for path in re.findall(r"(?<![\w.}~])/(?:Users|home|private|tmp|etc|var|opt)/[^\s\"'\\;|&<>`]*", given):
            path = path.rstrip("),:")
            if _leaves(path, folder, folder) and not (own and not _leaves(path, folder, str(own))):
                seen.add(path)
        asked = json.loads(given)
        if isinstance(asked, dict):
            found, at = _away(asked, at, folder)
            seen.update(found)
            if _leaves(at, folder, folder):
                at = folder  # the shell goes back when a command leaves it elsewhere
    return sorted(seen)


def launch(
    folder,
    prompt,
    log,
    model,
    effort="medium",
    max_usd=2.0,
    hidden=(),
    helpers=False,
    sealed=None,
    coming=(),
    writable=(),
):
    """Run to the end. `helpers` lets the agent start fresh agents of its own, with the same limits.

    `sealed` is the folder that holds all the runs: the agent reads no file in it outside `folder`, and
    none of another batch beside it. `coming` names what will appear in it while the agent works. A sealed
    run also gets a temporary folder of its own, and reads nothing in /tmp. `writable` is what its commands
    may write besides its own folders.
    """
    folder, log = Path(folder).resolve(), Path(log)
    tools = ["Read", "Write", "Edit", "Bash", "Grep", "Glob"] + (["Agent"] if helpers else [])
    closed = ()
    if sealed:
        sealed = Path(sealed).resolve()
        hidden = [*hidden, *other_runs(sealed)]
        closed = beside(folder, sealed, [*coming, log.resolve()])
        shared = Path("/tmp").resolve()  # other programs' files, and the temporary folder runs would share
        closed += [] if shared in folder.parents else [str(shared)]
    sealing = json.dumps(settings(hidden, closed, writable))
    command = ["claude", "-p", prompt, "--model", model, "--effort", effort, "--max-budget-usd", str(max_usd)]
    command += ["--setting-sources", "", "--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence"]
    command += ["--tools", ",".join(tools), "--allowedTools", *tools]
    command += ["--settings", sealing, "--output-format", "stream-json", "--verbose"]
    source, began = origin("claude"), time.time()
    env = environment(model)
    # In the home folder, so that the block closes it to other runs. A long path would get a shared folder instead.
    own = tempfile.mkdtemp(prefix=".kpe-", dir=Path.home()) if sealed else None
    if own:
        env["CLAUDE_CODE_TMPDIR"] = own
    try:
        with log.open("w", encoding="utf-8") as sink:
            subprocess.run(
                command, cwd=folder, env=env, stdout=sink, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL
            )
    finally:
        if own:
            shutil.rmtree(own, ignore_errors=True)
    last = next((e for e in reversed(list(_entries(log))) if e.get("type") == "result"), {})
    ended = last.get("subtype") or "no result"
    if last.get("is_error") and ended == "success":  # turned away, such as at a usage limit
        ended = "error"
    return {
        **source,
        "model": model,
        "effort": effort,
        "max_usd": max_usd,
        "tools": tools,
        **models(last, model),
        "usd": round(last.get("total_cost_usd") or 0, 4),
        "minutes": round((time.time() - began) / 60, 1),
        "ended": ended,
        "refused": len(refusals(last)),
        "refusals": refusals(last),
        "outside": outside(log, folder, own),
    }


def launch_codex(folder, prompt, log, codex="codex", model=None, effort="medium", helpers=False):
    """The same with Codex, to see that the kit works there. Not for scores that are compared.

    Codex has no spending limit to set and reports tokens, not dollars. Its sandbox keeps commands off
    the network and stops them writing outside the folder, but they can read the rest of the computer.
    `outside` lists every path they named, so check that the answers are not among them.
    """
    folder, log = Path(folder).resolve(), Path(log)
    command = [codex, "exec", "--json", "--sandbox", "workspace-write", "--skip-git-repo-check", "--ephemeral"]
    command += ["--ignore-user-config", "--ignore-rules", "--web-search", "disabled", "--effort", effort]
    command += ["--subagents" if helpers else "--no-subagents", "-C", str(folder)]
    command += (["--model", model] if model else []) + [prompt]
    source, began = origin(codex), time.time()
    with log.open("w", encoding="utf-8") as sink:
        ran = subprocess.run(command, cwd=folder, stdout=sink, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    used = [e["usage"] for e in _entries(log) if e.get("type") == "turn.completed" and e.get("usage")]
    return {
        **source,
        "model": model or "the default",
        "effort": effort,
        "tokens": used,
        "minutes": round((time.time() - began) / 60, 1),
        "ended": "success" if ran.returncode == 0 else f"exit {ran.returncode}",
        "outside": outside(log, folder),
    }
