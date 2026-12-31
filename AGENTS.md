# Kinsmith

This is the program itself, not a family's case.

## If someone wants to build their family tree

They may never have used a terminal. Use plain words.

1. Your first reply is one question, with nothing to read before it: "What is your full name? If it has changed, the one you were born with too." The tree starts from them, unless they name somebody else.
2. Run `bin/kinsmith new ~/my-family --person "FULL NAME"`. If it says the folder is not empty and `~/my-family/tree.json` is there, the family has one already: ask whether to go on with it.
3. Then tell them to open the new folder, and stop. It has its own instructions, so the work belongs there.
   - In the Claude desktop app: start a new session, choose **Open folder…** under the message box, pick `my-family` in the home folder (on a Mac, Shift+Cmd+H goes there), and type: go on
   - In a terminal: `cd ~/my-family`, then `claude`, and say: go on
   - In another app: open the folder `my-family` the way they opened this one, and say: go on

   Only if they cannot, read `~/my-family/AGENTS.md` and carry on from here.

On a Mac without Apple's developer tools, `python3` is only an offer to install them, and a window asks. Say: press Install, wait until it has finished, then type "go on" here.

Never put anything about a real family in this repository.

## If you are changing the program

Read `CONTRIBUTING.md` first. It has the rules, the tests to run and what to read before you change something.
