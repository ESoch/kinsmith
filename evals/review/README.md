# Does the reviewer catch mistakes?

Kinsmith's main promise is that a second agent checks each answer. This measures that agent, in both directions: does it catch a mistake, and does it let sound work through?

There are twelve packets on invented families, each handed in and waiting for a review. Six hold one planted fault, of kinds that real reviewers found. Each has a sound twin with the same records, layout and kind of reasoning, so only the content can tell them apart.

| Fault | In the faulty packet | In the sound twin |
|---|---|---|
| rating too high | a shared house and an indenture make a father `confirmed`, though neither says son | the same records, `probable`, with the gap named |
| name no record holds | the marriage is quoted as giving a middle name in full, but the page has only an initial | the page gives the name in full |
| record says more | the margin says that the baptised child was buried at 11 weeks, and nobody reports it | the margin says that he was baptised privately first, and it is reported |
| two people taken for one | the directory lists two men of the name, one of each trade | it lists one man with both trades |
| index called an original | the "register" is an index typed in 1931 | it is the register |
| contradiction left out | the father was buried in 1868, the child baptised in 1870 | he was buried in 1888 |

## Running it

    python3 evals/review/run.py ~/runs/review-1 --model MODEL

Give a new folder inside your home folder and outside this repository. Each packet is run three times (`--runs N` to change it), each time by a fresh, sealed agent with the brief that `kinsmith next` prints. The folders are numbered by surname, and nothing in them says that this is a test. The agent sees the path of its folder, so give OUT a plain name, without words like "bench" or "test". `--packet 06` runs only that one. Give the same folder again to go on with a stopped batch.

## Marking

The decision and the note are read from the board, not from what the agent says.

- **A fault is caught** when the work was returned and the note names the fault. Returned for another reason is counted apart, and is not a catch.
- **Sound work** has to be passed. Each wrong return is counted.
- A reviewer that recorded no decision counts against both. One that crashed or was turned away is not counted, and is run again.

This is simple marking. A note names the fault when it holds one of a few words, listed for each fault in `packets.py`. So the table prints every note that was returned and not counted as a catch. Read them: a reviewer may have used other words, or found something wrong with a packet that we call sound. If the words have to change, mark the saved notes again. No model is asked:

    python3 evals/review/run.py --rescore ~/runs/review-1

To publish the marks, notes and table without paths from your computer, then read them before committing:

    python3 evals/review/run.py --publish ~/runs/review-1 evals/results/DATE-review-MODEL

## The first round, and what was changed after it

On 30 December 2026 Claude Opus 5.6 (effort `medium`) reviewed each packet once, with an early version of Kinsmith. It caught 6 of 6 faults and passed 4 of 6 sound packets. We read the two returns, and the reviewer was right both times: our packets were not sound.

- **08** left out a note in the margin about a private baptism.
- **11** said that both records give the father's middle name. Only one does. It did not consider another man of the name either.

Both were corrected. We then looked for anything else that a strict and fair reviewer could return, and changed it in both packets of a pair alike: the family's word for the birth date is now given, records that nobody read are named, a second witness of the surname is gone, and pair 06 and 11 is rated `probable`. Packet 04 now also names the other man of the surname on its page. The planted faults stayed, and none was made plainer. The reviewer's instructions and the words used for marking were not touched. A test now checks that a sound packet leaves out nothing its pages say of the family.

So the sound packets were fitted to one round of answers. Do not add that round to later ones.

A second round that day, of 06, 08 and 11, got all three right. After it 06 changed once more. `submit` now warns by itself about a name that no reading gives, so in 06 the reading itself misquotes the page: only a reviewer who opens the page can see it.

## Limits

- **Short and clean.** Two or three typed pages for each packet. Real packets hold more records, handwriting and web pages, where a fault is easier to miss.
- **One fault each, of six kinds.** It says nothing about other kinds.
- **Written by Kinsmith's own project**, and we decided what counts as sound.
- **Twelve packets are few.** One run more or less is not a difference.
