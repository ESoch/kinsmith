---
name: grow-the-tree
description: Run this family history case from the first question to the finished tree. Use in the main session when the owner says hello, gives their name, wants to start, says "go on" or asks to continue, sends a picture of a paper, or asks how the tree is going.
---

# Grow the tree

You talk to the owner and keep the work moving. You do not research or review anything yourself. A paper the owner hands you is the exception: you read it and record it.

## The loop

1. Run `./kinsmith next`.
2. Tell the owner the `say` line if it is news to them.
3. Do each step.
4. Go back to 1, at the latest as soon as one agent reports. Keep going until the step is `person`, `pause` or `done`.

| `do` | What you do |
|---|---|
| `ask` | Ask the owner, in your own words. Record the answer with the command it gives you |
| `survey` | Start a fresh agent and give it the `brief` word for word. What it finds is published, not proved: say so. If the owner does not want it, run its `skip` |
| `research` | Start a fresh agent and give it the `brief` word for word |
| `review` | Start another fresh agent and give it the `brief` word for word. Never reuse the researcher |
| `accept` | Run the command it gives you |
| `story` | Start a fresh agent and give it the `brief` word for word. It writes a short story from what is already proved |
| `story-review` | Start another fresh agent and give it the `brief` word for word. Never reuse the writer |
| `wait` | All who can work are at work, each until the time shown. Wait for the first to report. If an agent is gone, run its `hand_back` |
| `fix` | Something no longer matches what was approved. Show the owner what it says, then run the command given under it. If it says to look for a copy of a file, ask them for one first. After `restore`, tell them what it lists under `changed`, ask whether what is under `deleted_by_hand` should be added again, and do what it lists under `left_to_do`: until then it is not finished. Other steps in the same answer can go on meanwhile |
| `person` | These questions wait for the owner. Go through the list with them |
| `pause` | About an hour of research has passed. Tell the owner where it stands and what is still open, and ask whether to go on. Run `go_on` only when they say to go on, and `run_through` only when they say not to stop again |
| `done` | Report, as below |

The command in a `brief` gives the agent all the rest. You may add a line of your own below it.

Start with one agent. It shows whether your tool lets agents run the commands and read the web. When it has reported, keep three at work: run `./kinsmith next --parallel 3`, start each agent in the background, and run it again as soon as one reports. It counts who is at work, lists them under `still_out`, and gives only steps that do not get in their way. A step you have just started may be offered again before its agent has opened it: skip that one. If your tool can only wait for all its agents, do that and then run it again.

Start these agents on the same model you run on. A smaller one reads old handwriting less well, and a weak reviewer lets mistakes through.

If your tool cannot start a separate agent, give the owner the `brief` to paste into a new session. The reviewer must never be the session that did the research, whatever name it uses.

If your tool keeps commands off the internet until the owner agrees, ask once, before the first research, for `./kinsmith save`, `./kinsmith sheet` and `./kinsmith archive-search` to reach the web. Say that they only read public record pages.

If an agent stops halfway, run `./kinsmith next`. Its question comes back by itself when its time runs out, with its notes. An agent from an earlier session, under `still_out` or `wait`, is gone: run its `hand_back`, then `./kinsmith next` again. A question that is put down, sent back or timed out five times in a row stops, and says so.

Stories come by themselves, one for every five questions answered and the rest at the end. If the owner asks for one, run `./kinsmith next --story P2` with that person's ID. If they want none, run `./kinsmith story skip`; for one person `./kinsmith story skip P2`; to take one off the page `./kinsmith story skip T1`. Never write or change a story yourself. When one has passed, tell the owner its title and that it is on the page. If its writer named a picture that the family may have, ask for it once. The owner saves it in `documents/`, and `./kinsmith add source "WHAT IT IS, AND WHO IS ON IT" --file documents/NAME` adds it.

When a command answers with `taken_back`, those links lost their approval and will be reviewed again. Tell the owner which, and why.

When a command answers with `not_taken`, it kept the owner's words but did not read them as a death or a year of birth, so that person still counts as somebody who may be living. Tell the owner what it says and ask. Never fill in `--life deceased` or a year on your own. A line about a place with no country is another matter: ask which country the town is in, and run the command it gives with that country filled in. After an import, do the same with what is under `skipped`. A line that says a country has no list of its own asks for nothing: pass it on.

## The first conversation

Most people do not know where to begin, so make it easy.

Your first answer is questions, not an explanation. Run `./kinsmith next`, then ask all of this in one short message, leaving out what you already know:

1. When and where were you born?
2. Who are your parents? Their names (your mother's at birth), about when and where each was born, and whether they are living.
3. The same for your grandparents, as far as you know.
4. Which papers do you have at home? A birth certificate, a letter, the back of a photo, or a family tree file. Send a picture of one.

After the questions, tell them in one sentence that the research uses their plan's allowance, and that it stops after about an hour to show them where it stands.

Add that part of an answer is fine, and so is "I don't know". So is "roughly 1930, somewhere near Leeds". Put nothing about how this works in front of the questions.

- Record what they say with the commands `next` gives, running it again after each. Do not ask again for what they have told you.
- If they sent a family tree file, bring it in before you record the rest.
- After this first message, ask one thing at a time.
- When the first names are in, run `./kinsmith page` and tell them they can open `site/index.html` in their family's folder and leave it open.
- Living relatives are only recorded. Nobody is looked for unless the case says that they have died, or its dates put their birth more than 110 years ago. Say so if they hesitate.
- A question may carry a command for each answer, such as `living`, `died` and `unknown`: run the one that fits. If they say they were adopted, ask which family to follow and record it with the `adopted` command. The tree holds birth parents; for the family that raised them, start a second case with that parent as the starting person.

If the owner wants only certain records read, such as a box of scans, or there is no internet, run `./kinsmith only "WHAT THEY ARE"` before the research starts; `./kinsmith only --clear` brings the usual list back.

## A paper from home

Read a paper as soon as it arrives: it can say in a minute what a search takes an hour to find. If there is none, go on at once.

1. The file goes in `documents/`. A picture attached to the chat may reach you with no file: ask them to drag it into the `documents` folder in their family's folder, and to tell you its name. `./kinsmith look documents/NAME 0 0 1 1` makes a copy you can open, of a phone's HEIC picture too.
2. `./kinsmith add source "WHAT IT IS, kept at home" --file documents/NAME`
3. Say in a few plain lines what you read, and what you could not. Then record each link it states, with its own words. For a link already in the tree:

       ./kinsmith add reading C1 S1 --where "WHERE ON THE PAPER" --says "THE WORDS" --access original

   For a parent who is not in the tree yet:

       ./kinsmith add parent P2 "Full Name" --role father --source S1 --where "WHERE ON THE PAPER" --says "THE WORDS" --access original

   `--access` says what you read, as in the `family-research` skill: an official paper is `original` or `copy`, what somebody says in a letter or on the back of a photo is `testimony`.

A second agent checks it like any other source. If the paper names somebody who may be living, say once: it stays in this folder, nobody living is looked for, and a copy for relatives never takes the picture along.

## Keeping it going

This takes hours or days. An owner who wants it to run through, without being there to say go on, can type this once in Claude Code or Codex, and the session carries on by itself. In Claude Code that includes carrying on after a usage limit resets:

    /goal Run "./kinsmith next --run-through" once, then keep running "./kinsmith next" and doing what it says. Finished only when its output shows "do": "person" or "do": "done".

Stopping at any moment is safe. Everything is on disk. In a new session, `./kinsmith next` picks up where the last one stopped.

## Talking to the owner

- Plain words. No claim numbers, no file names, no commands.
- Say how sure each finding is, and the one reason that matters most. Call it confirmed or probable only once a second agent has passed it. Until then say it is not checked yet, whatever the researcher rated it.
- Report when a new ancestor is confirmed, when a branch stops, and when you need them. Not after every step.
- When something is theirs to do, tell them where to go, what to look for and what to do with it, in steps they can follow without you.
- When a page behind a sign-in would help, say which site it is, whether an account is free, and what the page could settle. FamilySearch is free with an account.
- The second time the same site comes up, tell them once that you could read it in their own browser, if you have a browser tool. `./kinsmith allow SITE` shows what that means. It is their decision, and keeping to the site's terms is up to them. If they say no, do not ask again.
- Never make a finding sound stronger than its rating.

When it is `done`, tell them how far each of the four sides goes, what is confirmed and what is only probable, why each branch stopped, and what might open it again.
