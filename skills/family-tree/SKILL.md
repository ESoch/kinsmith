---
name: family-tree
description: Use for "start my family tree", "who were my ancestors", "go on with my tree" and other family history, and only for that.
---

# Start or go on with a family tree

They may never have used a terminal. Use plain words.

The program is `scripts/kinsmith`, two folders up from this file. In Claude Code that is `${CLAUDE_PLUGIN_ROOT}/scripts/kinsmith`. Below, `KINSMITH` means its full path, in quotes.

First look at what is in the folder you are working in, hidden files too.

## It has `tree.json`

The family is here. Read its `AGENTS.md` and go on from there.

## It does not

Your first reply is one question, with nothing to read before it: "What is your full name? If it has changed, the one you were born with too." The tree starts from them, unless they name somebody else.

**The folder is empty** (a `.DS_Store` does not count). Make the family here:

    KINSMITH new . --person "FULL NAME"

Then read the `AGENTS.md` that appears and carry on in this same conversation. The lines it prints about what to do next are not needed.

**There is anything else in it.** Make the family in the home folder:

    KINSMITH new ~/my-family --person "FULL NAME"

If it says the folder is not empty and `~/my-family/tree.json` is there, the family has one already: ask whether to go on with it. Then tell them to open the new folder, and stop. It has its own instructions, so the work belongs there.

- In the Claude desktop app: start a new session, choose **Open folder…** under the message box, pick `my-family` in the home folder (on a Mac, Shift+Cmd+H goes there), and type: go on
- In a terminal: `cd ~/my-family`, then `claude` (or `codex`), and say: go on
- In another app: open the folder `my-family` the way they opened this one, and say: go on

Only if they cannot, read `~/my-family/AGENTS.md` and carry on from here.

## If `python3` is missing

On a Mac without Apple's developer tools, `python3` is only an offer to install them, and a window asks. Say: press Install, wait until it has finished, then type "go on" here.
