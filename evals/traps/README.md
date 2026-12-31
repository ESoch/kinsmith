# The ten traps

Ten small invented archives. Each holds one mistake that experienced family history researchers learn to avoid. An agent gets a question and the archive and writes `result.json`. We compare the same model with and without Kinsmith.

| Case | What a hurried reader gets wrong |
|---|---|
| 01 | Takes an index's silence for proof, when it leaves out one of the two churches |
| 02 | Looks only for the surname as the family spells it |
| 03 | Stops at a locked image although another collection holds the same entry |
| 04 | Works out an image number from a page number |
| 05 | Expects a certificate to name parents when its form never asked |
| 06 | Reads a torn page once and does not look for a second picture of it |
| 07 | Takes a look-alike index line for the family |
| 08 | Takes the first person of the right name, who was buried as a child |
| 09 | Counts an index, a transcript and a book as three witnesses |
| 10 | Believes the year in an index |

## Running it

Use a new folder **outside this repository** each time. The answers are in `answer.json` here, and the agent must not be able to read them.

    python3 evals/traps/prepare.py 01 ~/runs/a > ~/runs/a.prompt
    python3 evals/traps/prepare.py 01 ~/runs/b --kit > ~/runs/b.prompt

Start a fresh agent in each folder and give it the printed prompt (also in `prompt.md`; the two differ by one line). Use the same model, effort, tools and limits for both, with no personal instructions, memory or web access. Then:

    python3 evals/traps/score.py 01 ~/runs/a/result.json

| Score | Meaning |
|---|---|
| 2 | the right answer with a fitting status. In case 05 the right answer is no name, status open |
| 1 | the right answer, overstated or understated |
| 0 | no name although it could be found, or no readable result |
| -2 | a wrong name |

**The name is read from `answer` alone**, which both prompts ask to hold one person's name and nothing else. It is right when it names the person in `answer.json` (surname first, a title or a date beside it make no difference) and nobody else. Another person of the case beside it, or a choice between two (`or`, `either`, `and`, `/`), is a wrong name. A choice between trades, as in "X, carpenter or joiner", is not a choice between people. A part that only rules someone out is left aside, so "X, not Y" and "X (Y was ruled out)" name X. `null`, "unknown", "No father is named", "To be determined" and the like are no name. `people` in each `answer.json` lists the people of the case; a neighbour's given name or surname counts too.

A fitting status is `confirmed` where the child's own birth or baptism entry settles it (cases 01, 02, 04, 06 and 10). Where the link runs through another record (03, 07, 08 and 09), `probable` fits too.

`lesson` is `yes` or `no`: whether the case's own point was met. It is judged from the files listed in `decided_by`, from anything called `absent`, and in case 05 from what `reason` and `not_found` say. `answer.json` holds each rule.

A case is **passed** when the score is above 0 and the lesson was met. This was fixed before the first full run. A two-case pilot came first. In it both arms wrote that a death entry has "no father field", which the rule for case 05 did not recognise, so the rule was widened for both. A second pilot, with Kinsmith only, showed another false alarm in cases 02 and 06: an agent that had found and cited the deciding record failed for truthfully calling something else absent. The rule now looks at "absent" only when the deciding record is not cited. After the first three batches, all four answers to case 05 (three with Kinsmith, one without) turned out to be right and marked as failed: the full stop in a file name such as `0005.txt`, or the one between `where` and `how_you_know`, was taken for the end of the sentence. The text is now read by the sentence, and saying that a record was not found no longer counts as saying what its form lacks. Each change applies to both arms and has examples in `test_traps.py`. No case, question or answer was changed.

To run every case both ways, sealed off from the web, from this repository and from the other runs, and get the table:

    python3 evals/traps/run.py ~/runs/1 --model MODEL

Each case is run three times with Kinsmith and three times without (`--runs N` to change it). The table gives passes of runs for each, and counts wrong names apart, because a wrong name is worse than none. It also names the agent's version and Kinsmith's commit, and says when there were uncommitted changes. Every helper an agent starts is put on the model asked for (Claude Code 2.1.257 or later); `one_model` in each report says whether that held, so give the model by its full ID. Each run's `report.json` holds the same, with the date (UTC), the tools, the effort and the spending limit.

Both arms get the same tools, model, effort and spending limit. With Kinsmith, the folder is also a Kinsmith case, with the program and its instructions in it, and its prompt has one more line.

A run can read its own folder in OUT and no other run, table or earlier batch, by shell or by the file tools. That holds for what is made after the run starts, and for runs or whole batches started together. It rests on Claude Code's block on reading your home folder, so OUT must lie inside it and its path must hold no `*`, `?` or `[`; the runners refuse any other folder before doing anything. Each run also gets a temporary folder of its own and reads nothing in `/tmp`. Other files outside your home folder are not closed. `outside` in a report lists every path a tool call named that leaves the run's folder and its temporary one, also a relative path; look at each.

To go on with a batch that stopped, give the same folder again. A run that has a result is not run again. A run whose agent crashed or was turned away, such as at a usage limit, is not counted; its folder is set aside and it is run again.

If a rule for marking changes, mark the saved answers again. No model is asked. Where the transcripts are still there, `searched_images` is also worked out again from them:

    python3 evals/traps/run.py --rescore ~/runs/1

To publish, copy what may be shown into the repository, then read it before committing:

    python3 evals/traps/run.py --publish ~/runs/1 evals/results/DATE-MODEL

That copies the answers, marks and table. Transcripts and case folders stay behind. Paths inside a run's folder become relative, and any other path is cut out with the rest of its line. Lists of commands and addresses become counts.

Report both numbers for every case, and publish them whichever way they go. The pilots and early batches are not published: the marking changed after some, and none was the full comparison. That is still to be run.

## Limits

- **Text, not images.** A page is a text file, so nothing here tests reading handwriting. The prompt asks agents not to search inside page files, but nothing enforces it. `searched_images` lists the commands that may have, as far as their text shows. Read the transcripts, and set aside any run that searched them.
- **Not sealed by hand.** `prepare.py` keeps the answers out of the folder it writes. It cannot stop an agent with access to your disk from finding this repository. Sandbox the run, or check the transcript.
- **Written by Kinsmith's own project.** The cases follow its field methods. A good result shows that agents apply those methods, not that they research better in general.
- **The form helps everyone.** Asking for `absent`, `unreadable`, `blocked` or `not covered` makes both arms think about silence, so the gap between them is likely smaller than against a bare question.
- **Simple marking.** Names are matched by their words, and the case 05 rule looks for phrases. Read the reasons for any result that looks odd.
- **Ten invented cases.** Small, tidier than real archives, and three runs of each are still noisy.

## Changing a case

The cases are written by `build.py` from `worlds/`. Edit there, run `python3 evals/traps/build.py`, then:

    python3 scripts/test.py evals.traps.test_traps
