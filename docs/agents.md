# Using it with Claude Code, Codex and other agents

There is one program and one set of instructions. Nothing is written twice for different agents. Your family's folder holds the same four skills in the two places agents look:

| | Claude Code | Codex | Any other agent |
|---|---|---|---|
| Main instructions | `CLAUDE.md`, which points to `AGENTS.md` | `AGENTS.md` | `AGENTS.md` |
| Skills | `.claude/skills/` | `.agents/skills/` | the instructions name each file, so it can just read it |
| A separate agent for each question and review | yes | yes | if it can start one. If not, it gives you a text to paste into a new session |
| Keep going by itself | `/goal` | `/goal` | say "keep going" when it stops |
| Reads page images from disk | yes | yes | check first |

## What was tested

On 30 December 2026, all on macOS:

- **Claude Code 2.1:** whole runs on the open web, from the interview on, with Claude Opus 5.6, [the reviewer test](../evals/review/README.md) with the same model, and [the ten traps](../evals/traps/README.md) with Claude Sonnet 5.6.
- **Stories:** a trial with real agents is not finished. Hold a story against its records before you share it.
- **Codex CLI 0.180:** one question, on an invented family with its records on disk. Codex gave the research and the review to two separate agents, found the right father although the family's own book named another, and the folder passed `./kinsmith check`. It was not tried with the interview or with research on the web.
- **Other agents:** not tried. On Linux the program's own tests pass, but no agent was run there.

## As a plugin

Install it once, open an empty folder and say "Let's start my family tree". Your family is made in that folder. Type these in a terminal.

| | Claude Code | Codex |
|---|---|---|
| Install | `claude plugin install kinsmith --marketplace ESoch/kinsmith` | `codex plugin marketplace add ESoch/kinsmith`<br>`codex plugin add kinsmith@kinsmith` |
| Update | `claude plugin marketplace update kinsmith`<br>`claude plugin update kinsmith@kinsmith` | `codex plugin marketplace upgrade kinsmith`<br>`codex plugin add kinsmith@kinsmith` |
| Remove | `claude plugin uninstall kinsmith@kinsmith`<br>`claude plugin marketplace remove kinsmith` | `codex plugin remove kinsmith@kinsmith`<br>`codex plugin marketplace remove kinsmith` |

Your family's `./kinsmith` runs the newest version the plugin has. After an update, `./kinsmith update` brings the folder's instructions up to date. Removing the plugin leaves your family's folder as it is. Its `./kinsmith` stops once the app has deleted the plugin's files, which Codex does at once and Claude Code later, and then says how to install it again.

## Claude Code

    cd ~/my-family && claude

In a new family folder Claude Code may run the folder's own `./kinsmith` command without asking. That is the only thing it allows, and you can take it out in `.claude/settings.json`. It still asks before it makes a copy for relatives, exports the tree, or turns on a site you are signed in to. It also asks before it searches the web or opens a site. To let it work through the night, allow `WebSearch` and `WebFetch` for the folder too, with `/permissions`.

### If a safety check stops an agent

Claude's own safety check can stop an agent in the middle of family history work: [people have reported it](https://github.com/anthropics/claude-code/issues/117677) for ordinary research, marked `[bio]` (looked at 30 December 2026), though it did not happen in our runs. What is on disk stays: `./kinsmith next` names the agent that still holds a question and gives the `release` command that hands it back, and the next agent gets a copy of the work folder, so you lose what had not yet been written down. Claude Code's documentation says [when it re-runs a flagged request on another model](https://code.claude.com/docs/en/model-config#automatic-model-fallback) and when the request ends with a refusal, and `/model` chooses the model. To report a wrong stop, Anthropic's way is [`/feedback`](https://code.claude.com/docs/en/errors#report-an-error), which sends them the transcript, with any names you told the agent, living relatives too. If it offers to open a GitHub issue, that one is public: put no names in it.

## Codex

    cd ~/my-family && codex

- It asks whether you trust the folder. Say yes: it is your own folder.
- The folder's rules tell Codex to ask you before it makes a copy for relatives, exports the tree, or turns on a site you are signed in to. Codex reads them when it starts, so this holds from the next time you start it in the folder, and only for a command written plainly: with a redirection or a variable, as in `./kinsmith export tree.ged 2>&1`, it does not apply them.
- Codex keeps commands off the internet unless you agree, so it will ask before `./kinsmith save` fetches a page. Say yes each time, and do not choose to stop being asked: that could let any program called `kinsmith` out of Codex's sandbox. There is a switch that stops the asking, `codex -c sandbox_workspace_write.network_access=true`, but it opens more than the internet: every command in the session can then reach programs on your own computer too. If Docker is running, that includes Docker, which can open any of your files. So leave it off, or quit Docker first.
- Codex shows the agent only the names of skills. The instructions name the files, so nothing is lost.

## A newer version

**Got a newer version?** From its folder run `scripts/kinsmith --case ~/my-family update`. Instructions you edited are left as they are. With the plugin, update the plugin and then run `./kinsmith update` in your family's folder.

If an older family's folder says Kinsmith is no longer there and to run `bin/kinsmith`, the program has moved: from its folder run `scripts/kinsmith --case FOLDER update`.

## Sites with a sign-in

`./kinsmith lookup PERSON` writes ready-made searches for FamilySearch, Ancestry, Findmypast and MyHeritage. You open them in your own browser and save what you find. This works with every agent. The addresses follow public notes and are untested.

If your agent has a browser tool, such as Claude in Chrome, you can let it read pages on one of these sites where you are signed in: `./kinsmith allow familysearch.org`. It is off until you do. **Keeping to each site's terms and conditions is your own responsibility.** Kinsmith never signs in for you, downloads in bulk or gets round a block, and MyHeritage cannot be turned on because its terms bar AI agents.

## Another agent

It needs to read files, run commands and look at images. Open the folder in it and say: "Read AGENTS.md, then let's start my family tree."

If it cannot start a separate agent, it will hand you the reviewer's text. Paste that into a **new** session. A session that did the research must not review it, whatever name it uses.
