# Design

Three rules decide every choice here.

1. **The program decides what happens next.** Agents read records and judge them. They do not decide the order of work, what counts as tried, or when to stop.
2. **Every number comes from the case.** What to do next, how likely it is to work and why a branch stopped are worked out from the tree and the search log, so anyone can check them.
3. **The owner never has to understand the machinery.** Everything shown to them is in plain words.

Python 3.9 or later, standard library only. macOS and Linux. The site is plain HTML, CSS and JavaScript with no build step and no network requests.

## The loop

A *case* is one family's folder: the tree, the saved records, the notes and the log. `./kinsmith next` looks at the case and returns the steps that can happen now. The coordinator does them and asks again. All state is on disk, so stopping at any point is safe.

| Order | `do` | When | Who acts |
|---|---|---|---|
| 1 | `fix` | `./kinsmith check` finds a problem. Each problem comes with the command that puts it right | coordinator |
| 2 | `ask` | the interview has a question left | coordinator, with the owner |
| 3 | `accept` | a packet has passed review | coordinator |
| 4 | `review` | a packet is waiting | a fresh reviewer |
| 5 | `survey` | nothing was searched yet, and somebody on a line can be looked up (see below) | a fresh surveyor |
| 6 | `research` | a question is free and has records left to try | a fresh researcher |
| 7 | `story`, `story-review` | nothing is left to research, or five questions were accepted since the last story (see "Stories"). One that was begun comes before the survey and research | a fresh writer, then a fresh reviewer |
| 8 | `wait` | as many agents are at work as were asked for, or they hold all that is left. Says who, until when, and how to hand it back if that agent is gone | coordinator |
| 9 | `person` | what is left waits for the owner | owner |
| 10 | `done` | nothing is left to try | coordinator reports |

    {"say": "plain words for the owner, with no command and no ID in them",
     "steps": [{"do": "research", "question": "P5-father", "agent": "researcher-7", "brief": "two lines to hand to the fresh agent"}]}

- What the coordinator has to run stands in the step: `run`, `check`, `hand_back`, `done`, `skip`.
- `--parallel N` (default 1, at most 6) keeps N agents at work: it returns as many steps as there is room for beside those who are out, and none shares a record with another. Reviews and research can be mixed. So the coordinator can ask again whenever one agent reports. In a real run it waited for all of them, and for half the time only one was working.
- `still_out` beside the steps names everyone at work: a question taken, a packet opened with `packet QUESTION --agent NAME`, or the survey, each with its time and the `hand_back` for an agent that is gone. A packet is kept for its reviewer for 30 minutes. That only stops a second one from being started: a late review still counts.
- Agent names are handed out by the board and never reused: `researcher-1`, `researcher-2`, `reviewer-3`.
- A `brief` says who the agent is, in which folder, and the command that prints the rest: `./kinsmith brief QUESTION --agent NAME`, or `brief survey`. Six whole briefs came to 50,000 characters, more than a tool shows of one command. It answers only a name `next` has given out, whose role fits what the question needs now, and which has not worked on another.
- The whole brief holds the folder, the agent's name, the question, who is known, the checklist rows to try, the skill to use and the command lines. What the case holds, with the earlier searches, is said once, by `./kinsmith brief QUESTION`. For work a reviewer sent back it lists no rows and asks for no new search, unless none of the earlier searches still counts: they are already in the work folder.
- `take`, `submit`, `review`, `accept` and `release` answer with the question, its state, what the agent needs next and the next command. The board's card is not printed: `plan` shows what was tried, and `history` one line for each step an agent or the owner took, with the time, who, what and any note.
- `packet QUESTION --conclusions` leaves out the lines of the work folder that nobody filled in, and says how many under `left_untouched`.
- A step leases nothing. The agent takes the question, or opens the packet, itself.
- A command that is killed leaves nothing half done. Before it writes the tree or the log it puts what they held in `board.undo`, and the next command puts that back unless the board was saved as well. Undoing is chosen over finishing because the killed command never said it was done, and running it again is always safe.
- A problem with one claim, source or question holds back only what touches it. Reviews and research on the rest are offered beside `fix`, but nothing is accepted until it is put right. A tree or log that cannot be trusted as a whole stops everything.

## The survey

A genealogist first looks at what is already published, then proves it. So one agent, once for each case, walks every line back through printed histories, printed records, society pages and the trees it may read, and adds each link as an `uncertain` claim with a reading that says what was read. Nothing about these claims is special: research proves them as it does any other, and they rise only by a review.

- **Where it stands** is its last entry in the board's history, with the agent's name, the time and its closing sentence on what was looked at and what refused. It is no question and has no rating. `restore` does not touch it, since no file holds it.
- **An agent that dies blocks nothing for long.** While a survey is out, `next` says so under `still_out`. The step comes again after its `hand_back`, or when its hour is over. After three agents research goes on without it.
- **The next surveyor goes on where the last one stopped.** The history holds the number the first new person would get when the first survey began, so the brief can name those added since who have no link, and take the links added since off the limit.
- **Each link is one call.** `add parent` writes the person, the link and what was read together. The first real survey wrote people, then claims, then readings. It was cut off after ten minutes, with eight people left without a link.
- **Beside it** only questions that already have a candidate are researched. In an empty place two agents would add the same parents twice.
- **It is not asked for** when a search was accepted before anybody took it, so not in a case from an older version with research behind it: each rival found in print would take back a link that was settled. A survey that was begun may be finished, and adds no rival to a confirmed link. Nor when the owner named the only records, when nobody on a line may be looked up, or after `./kinsmith survey --skip`, which the step carries as `skip`.
- **It stops at 100 links,** all lines one generation before the next. In a trial an agent wrote about three a minute, so that is about half an hour. Links can be counted by anyone, time cannot by an agent, and each link is one more to prove.
- Whoever did a survey reviews nothing in that case, because the claims it wrote do not carry its name.

## Stories

A story is a short account of one person or one moment: a title, an opening sentence, two to five paragraphs of at most 250 words, and what the records do not say. A machine that writes well and invents a little would undo everything else here, so three things stand between a writer and the page.

**The program refuses** what it can see for itself (`grounds.py`):

- **Every sentence names what it rests on:** claims, or words copied from a reading. One without any is refused.
- **What may carry a sentence** is a claim that a second agent rated probable or confirmed and that still matches that review, or the family's word told as such. A claim that is uncertain or was ruled out stands only under what the records do not say. The words of its record may stand anywhere, for what the record says and not for whom it is about.
- **A year, a number, a month or a quotation** that nothing under the sentence holds is refused, with the word and the place of the sentence. A title has no list of what is under it, so a number that nothing in the story holds has to be left out of it. A number in words counts like one in figures, and "about 1885" may not become "1885". An age or a number of years may be counted between two years under the sentence, and then the reviewer is told which two, because the program cannot tell whether they are the right ones. A year may not be worked out from an age.
- **Names, feelings, reasons, the weather, "the eldest" and "a long illness"** are pointed at once. The writer puts them right or hands the same text in again, and then the reviewer is shown what stayed. They are not refused, because a word list cannot tell a place from the first word of a sentence every time.
- **A word of kinship,** such as "our great-grandfather", needs the link under its sentence, or the record's own word for it. A census line that names a Tobias does not say whose he was. This is pointed at in the same way.
- **Nobody who may be living** is in it, by the rule of `tree.py` and the filter of `privacy.py`. That holds for the people it is about, for its words, and for the claims and readings under it, also where they give no name. A word of kinship beside "lives", "still has" or "today" may mean somebody whom the case does not know, so that is pointed at like a name.

**A second agent** who did not write it, in this round or an earlier one, opens every source and holds each sentence against it. It passes the story, or returns it with the sentence named.

**A picture** is the saved file of a source in the case, so an approval covers it like any record: another file under that name takes the story off the page. A story has up to four. Each has a caption that rests on something like every sentence, a credit, and words for somebody who cannot see it. It says whether it is of the family, of a record, or only of the place or the time, and then the page says "Not the family" under it. It says so too under one that the story calls a picture of the family while no claim that counts rests on it. The writer and the reviewer are told. The reviewer opens it and checks both.

`pictures.py` takes a whole JPEG or PNG of at most 2 MB and copies only the parts that draw it, by a list of what may stay. The place, the date and the owner's name that a camera writes, a hidden small picture and anything behind the end are not on that list. How the camera was held is written anew, so a photo still stands upright. The saved file stays as it is. The copy lies in `site/pictures/` under a name made from its bytes, and goes when its story goes.

**An approval holds only while nothing under it changes:** the text, the claims with their ratings and readings, the people, the links that make them family, the sources with their saved files, and whether somebody may be living. When one does, the story is off the page at once and `next` offers it for another look, or for writing again if a sentence has lost its ground. `./kinsmith story list` names what changed. A saved file that no longer has its fingerprint stops the whole page until it is put back or taken as it is now.

**The links that make them family** are those on the way from the starting person to everybody the story is about or has a record of. No sentence has to name them, and a story about "Bram's father" is false once he was not. When one of them is ruled out, withdrawn, opened again or rated lower, the story goes, and the next reviewer is told which link it was. When one is rated higher, the story stays: it says no less than is known. Links that are not on the way do not count, so a change far away in a large tree touches no story. Descent, blood and marriage each have their own way, because the husband of a grandmother need not be the grandfather. Of two ways of one kind only the surest is kept. Somebody with no way to the starting person has no such link, and the story stays when one is found. An approval from before these links were kept takes on those of the day it is first read, and any that was ruled out after it was given.

`stories.json` in the case holds the words, for the owner to read. The board holds who wrote and who passed them, and what they rested on then. Neither shows a story alone, so editing the file by hand takes a story off the page and never puts one on. `check` names a file it cannot read. A story that lost its approval is no fault in the case, so `check` says nothing of it, and `./kinsmith story list` says why.

**When.** Research comes first. One story in five accepted questions may come before it, for somebody who died and of whom at least three dated things are known from two separate records. The rest wait until nothing is left to research. Three rounds without a pass, and a story is left alone until the owner asks. `./kinsmith next --story P2` asks for one now, `./kinsmith story skip` stops them all, for a person or for one story too, and `--undo` takes that back.

**In a copy for relatives** a story is whole or not there. If the filter would cut a word of it, or anything under it is held back, it is left out, and one sentence says how many are. The terminal names each one that stays at home, with every source it needs at once and the command that lets it go along. A picture stays out until the owner names its source with `--pictures`, because no program can tell who is on it. That is apart from `--with`, so that letting words through never sends a photo. The story goes without it.

**What it does not see.** A claim accepted later that is under no sentence can make "what the records do not say" out of date. The date of the review says as of when it was true.

## Before a reviewer sees it

A round that is sent back costs far more than a second `submit`. So `submit` first answers with what a reviewer is likely to return, and takes the same packet when it is run again. What is left is shown to the reviewer under `warnings`. The list is in `precheck.py`:

- a word in the name of a parent or spouse that no reading about them gives, where the readings give the rest of the name
- a parent link rated probable whose supporting readings are all `testimony`
- a census year in a reason, with nothing from that year among what the claim cites
- a year of birth in a reading that differs from the tree's, or makes a parent too young or too old, and that no reason names
- a year of birth or death that a claim concludes and the tree does not have, where the reason does not name the tree's
- a saved page, neither cited nor named by its ID, that writes another year of birth or death, or month of marriage, right after the name of someone in the packet
- a saved page, other than a PDF, that lacks more than a quarter of the names and figures quoted from it: most often the page beside the right one. Where the quote looks like a translation (another alphabet, or several ordinary words and none of them on the page), nothing is said

A warning belongs there only if, on packets that reviewers had judged, at least half of what it pointed at was something a reviewer did or should have objected to, and it touched no more than one in ten of those that passed. A place that no reading gives, and a source named by its ID in a reason, were tried and left out.

## What an approval covers

A reviewer approves what the packet shows: each claim with its readings, the name, birth and death of everyone in it, and the citation, file, fingerprint and `copy_of` of every source behind it. The board keeps that beside the signature, so `check` can say what is different.

A pass has to name what was opened, and a return need not: for each link rated probable or confirmed, the ID of a source that supports it, and for `confirmed` one that could confirm the link by itself: read in the original or a full copy. `--opened` takes those IDs and no other word, because "could not open S1" names S1 too. Everything else a reviewer has to say goes in `--note`. Where nothing is rated that high, any words will do. A pass is refused while a saved file behind the packet is missing or was edited, with the file's name and how to put it right. A return never is.

An approval is taken back, and the question asked again, when:

- **something it covers changes.** Filling in an empty date or place, making one more exact without contradicting it, and adding a spelling of a name do not count. The years come from the one reader of dates, `dates.py`. Words it reads no date in, such as "not 1860", "1860 (doubtful)" or a year behind a place, take the approval back, and so does a date that allows more years than before, such as "1860-75" or "until 1860" for "1860".
- **another candidate for the same place turns up,** beside a confirmed link or a probable one. Rivals are judged together. A packet that is waiting can no longer be passed, and a settled question comes back with every open candidate.
- **the other parent falls.** Links from one child to its parents that cite the same record, or copies of it, stand and fall together. A link that was lowered in `tree.json` by hand is named by `check` itself, and a command that takes it back takes the other with it. The command names every link it takes back, also one that `tree.json` no longer shows as judged because a hand lowered or deleted it. What a link rested on is kept with its review, so this also holds once one of them was deleted by hand and has no place in the tree any more. A link can lapse for more than one reason, and one that is known already hides no other from `check`. A link that was deleted by hand can lose its place in the board's copy as well, to a later command that cannot be true beside it. When its review is then taken back, the other link falls with it all the same. What a link stands on is what it cites now and what its signed review was judged from, so making the record a copy of another one, by hand or by command, does not part two links that were judged from it.

The command that caused it lists them under `taken_back`. Other rules:

- `confirmed` needs a supporting reading of an original or a full copy. Index lines, family trees and compiled accounts (`testimony`) give `probable` at most.
- `probable` needs a record that bears on the claim, or a later account that says where it has it from. The program cannot tell which account does, so it refuses nothing: `submit` only names a parent link that rests on `testimony` alone, and the reviewer decides.
- Nobody reviews a claim or a question they ever worked on, in any round.
- Once someone is found to be living, their questions drop out in any state, and whoever holds one is told to stop.
- Brief and packet name the other settled parent and everyone ruled out, with the reasons, and warn when a cited record was judged to be about someone else.

| To put right | Command |
|---|---|
| a slip in a source, a claim or a reading, or a saved file that was replaced | `./kinsmith correct` |
| something that should not be there. It moves to `withdrawn`. Copies of a withdrawn source stay one witness, and a kind of record found only there is open again | `./kinsmith withdraw` |
| a rating that should be judged again, or a work folder that changed | `./kinsmith reopen` |
| a tree or log changed outside the program | `./kinsmith restore` |

**What `restore` undoes.** The board keeps the tree as its commands made it: every value a command changes is changed there too, and a hand edit joins it once nothing is wrong. So a value that differs was changed by hand. `restore` undoes as few of those as it takes for `check` to pass, and lists each one with what it was and what it is now. It never undoes what a command changed, and never turns someone recorded as living into someone who is not. What it brings back is judged like any other change, so a link returns unapproved when a later command took the ground from under it, or from under the other parent on the same record. What a search names and cannot be put back is listed in `withdrawn`, with the reason. The files as they were are set aside. A copy on the board that is damaged counts as none, and the next check that passes keeps a new one. If what a reviewer saw cannot be read, `check` says so and the link has to be reviewed again.

The rating of a judged claim, and the claim itself, change only by a command: `check` names every judged claim whose row is unjudged, gone or otherwise not as it was signed, no command takes such a tree as the board's copy or forgets a signed review because of it, `restore` puts the row back, and `reopen ID` lowers it for good. So a `tree.json` that is older than a review, written back by an agent, an editor or a synced folder, loses none. Where a command takes a judgment out of the copy, the signed review goes with it, and a link that still stands on it in `tree.json` is named as rated without a signed review.

A reading that was withdrawn is listed in `withdrawn` under the ID of its claim. That is no withdrawal of the claim. `taken_out` in `repair.py` says which rows were withdrawn whole, and whatever asks what was withdrawn asks there, so a claim that lost a reading is missed and put back like any other.

`restore` refuses when an approval cannot be taken back before the owner says which of two links is wrong, and names the commands that settle it. Those run only on a tree that passes its checks. So where `tree.json` does not, `restore` first puts the file back as far as it goes, and gives the same words under `left_to_do`. The board's copy stays as it was until `restore` has finished.

A row that a hand deleted and that nothing depends on stays out. `restore` names it once, under `deleted_by_hand`, with what it was.

**When `board.sqlite` is gone or damaged,** no signed review is left. `check` says to look for a copy of it. Without one, `restore` takes the tree as it stands, opens every rating again and sets the list of searches aside, because nothing shows that a review accepted them.

## The tree

`tree.json`, format 1. [kinsmith/start/demo/tree.json](../kinsmith/start/demo/tree.json) is a small complete example, the family of `kinsmith demo`. A case of that family keeps its own short list of record kinds, by a mark on its board, so what stopped there stays stopped. These fields need explaining:

| Where | Field | Meaning |
|---|---|---|
| claim, kind `fact` | `event`, `date`, `place` | optional. `event` is one of birth, baptism, marriage, death, burial, residence, migration, occupation, military, other |
| any claim except parent | `with` | optional question ID. The claim is judged in that question's packet and does not become a question of its own |
| source | `sha256` | fingerprint of `file`, which lies in `documents/`, set when the file is attached. `check` compares it |
| source | `opened` | date the page was read |
| person | `was` | optional list of names they had before a change. Never shown; used only for hiding |
| person | `cited` | optional list of where an imported file said to look. See "Family tree files" |
| top level | `withdrawn` | optional list of `{"id", "note", "date", "was"}`: what was taken out, and why. One reading is listed under the ID of its claim, with the reading as `was` |
| top level | `allowed` | optional list of `{"site", "date"}`: sites the owner lets an agent read in the owner's own browser, set by `./kinsmith allow`. Never one that bars agents. It changes what a research brief says, and nothing the program itself fetches |
| top level | `only` | optional. The owner's words for the only records to read, set by `./kinsmith only`. While set, each parent question has the one row `given`, and no need can be added |

**A parent link means a birth parent.** Adoption, a step-parent or a donor is a `fact` about the person, in the family's words, never a parent claim. To research the family that raised someone, start a second case with that parent as the starting person, one for each, and the links in it stay true.

**Living people.** A parent claim whose child may be living and which rests on the family's word is settled as it stands. It is not a question and it is not a gap. Nobody who may be living is ever researched. The interview, the plan, `next`, the briefs, the copy, the export and the addresses all take that from one rule, `living` in `tree.py`: there is no second rule for research. `./kinsmith brief`, which every research brief sends its agent to, lists what else the same records say with the same filter as the brief, so a family tree file does not hand an agent the living people in it. A dead person's whole name stands there as the tree writes it, even where it holds that of somebody living: Bram Corin Quill can be researched while his grandson Corin Quill lives. Where a reviewer reads a text to judge it, in `packet`, only the living name is cut, and `[someone living]` stands in its place. `plan` and `taken_back` do the same. A missing parent of such a child is something to ask the owner, not something to research.

**A number is given once.** The board remembers the last number given to a person, a source and a claim, also when the row was deleted by hand. So an answer taken back cannot hand its searches to the next name, and the search log cannot come to point at another source. Every source and claim that an accepted search names must be in the tree or in `withdrawn`. `check` names one that is not, and `restore` or `withdraw` settles it.

## The checklist

`kinsmith/data/records.json` lists the kinds of record that can name a parent, and where and when each exists. For every open parent question the program works out which kinds apply, from the child's known places and dates, and what the search log says about each.

    {"countries": {"England": ["england", "united kingdom", "uk", "..."]},
     "records": [{
       "key": "civil-birth", "name": "Civil birth record",
       "parent": "strong",                         strong | fair | weak
       "event": "birth",                           birth | marriage | death | life
       "years": [0, 2],                            relative to the child's birth
       "where": {"England": {"from": 1837, "to": null, "note": "...", "source": "https://..."}},
       "holds": "what it says", "lacks": "boxes some forms do not have", "tip": "how to use it"}]}

`event` picks the country: the place of the child's birth, marriage or death. `life` means anywhere the child is known to have lived. A place that is not known falls back to every country known for that child. If no country is known, the checklist is one row, `find-place`.

`years` can run past the event, because a birth is sometimes written down later. A kind is offered only where the birth, marriage or death itself can have happened since the record began, and only for the years from `from` to `to`, for each country by itself. So nobody born about 1830 is looked for in the English registers of births, which began in 1837.

Only a date that the case holds may leave a kind out: their own, with five years of room for "about", and no end on the open side of "after 1830" or "before 1870". For somebody without a date of birth it is the nearest one in the family, with what is possible: a parent is 12 to 80 years older than a child. The likely years, thirty for a generation, only put the list in order. A kind they speak against comes last, with the nearest years it can be in. A father of 24 is in the register that a father of 30 is too old for, and it is the record that names his parents.

| Row status | From the log | Left to try? |
|---|---|---|
| `untried` | no search | yes |
| `partial` | the best result is `partial` | yes |
| `index-only` | `absent`, but only an index was read | yes, at half weight |
| `found` | `found` | no |
| `absent` | `absent`, from originals or full copies | no |
| `unreadable` | `unreadable` | no |
| `blocked` | `blocked`, or waiting on the owner | no |

**Chance.** Each kind starts with odds of 0.5, 0.2 or 0.05 for strong, fair and weak. The case's own log moves them: `(found + 4 x odds) / (tries + 4)`. The chance for a question is the chance that one of its three likeliest rows left to try succeeds. Three is about one sitting: counting every row would call any well-documented country a near certainty. The starting odds are judgments, not measurements. They are there to put questions in order, so `plan` and `questions` do not print the chance.

**Order.** The page shows no chance, only the order. Questions are ranked by `(2 x lines where this is the only gap + lines) x chance`, then by nearest generation.

**A new name.** A search counts for a question only if it looked for the child as they are now known: their first given name and their surname are among the name noted when the researcher took the question (`named`, added to each log entry) and the `spellings` tried. Accents, a middle name and a spelling already tried change nothing. Otherwise the rows are open again, the brief says which name was searched, and a stop reason names both. An entry without `named` counts until the person's name changes, and then needs the new name in its `query` or `spellings`.

**Sent back.** Work that a reviewer returns goes to a researcher again at once, even when the question also has a request open for the owner. It waits for the owner only when the correction has been accepted, or when two agents have put it down. What the reviewer asked stays with the question until a review accepts it or the question stops for good, and only the names of the living are cut from it.

**Stopping.** After an accepted packet that leaves the question open, it goes back on the list if any row is left to try. If none is, it stops, with a reason built from the rows: "Searched 5 kinds of record. 3 had nothing, 1 is unreadable, 1 needs you." It also stops, and says so, after three accepted rounds in a row that changed nothing, or five rounds in a row that were put down, sent back or ran out of time. So an unattended run always ends. An agent can stop a branch only when no kind of record is untried, and the reason still comes from the log.

## The search log

Each attempt has exactly these fields.

| Field | What |
|---|---|
| `record` | a key from the checklist, or `other` |
| `query`, `scope`, `locator` | what was looked for, the collection and years, the exact pages or entries read |
| `read` | `original`, `copy`, `index` or `catalogue` |
| `result` | `found`, `absent`, `partial`, `unreadable` or `blocked` |
| `finding` | what the record says, or what was seen |
| `check` | see below |
| `spellings` | list of the spellings tried |
| `alternative`, `limit`, `next` | who else fits, what was not covered, what would have to change |
| `people`, `claims`, `sources` | IDs |

These rules are enforced when work is handed in.

- **`absent` needs a `check`:** a known entry that was visible in the same place at the same setting. Without one the result is `partial`.
- **`absent` from an index needs at least two `spellings`,** one of them a likely misreading.
- **`blocked` and `unreadable` need a `check`:** the other copies or collections that were tried.
- A `check` that says nothing, such as "-", "n/a", "none" or one letter, is no check.
- Whether the `finding` of a `found` row really is a find is left to the reviewer: the program does not guess at language.
- `found` needs at least one source.

## The interview

`./kinsmith next` returns the next thing to ask, as an `ask` step with the command that records the answer. Until it has no question left, the page shows a parent nobody has been asked about as "Still to ask you about", not as stopped. The order is fixed: the starting person, parents, papers at home, grandparents, then "still living?" about any ancestor who is left out of research only because nobody knows, nearest first, and only where the answer would open a search. Parents and grandparents are asked for no further back, and asks no family of a starting person who was born more than 110 years ago and has died. "I don't know" is an answer and is not asked again. The question about papers, which takes a family tree file too, is asked once the first names are in, and not at all when the case already has a source. Its topic is `tree-file`. The coordinator puts the first questions in one message, four at most. Only what is not known is asked: after a tree file that gives a birth, the question is whether the person is still living. Someone with no name is asked about by who they are ("Bram's mother"). An answer leaves a more exact date or place that it does not contradict, and whatever it does replace is listed under `changed`.

    ./kinsmith answer P1-mother --name "..." --born "about 1931, Ohio" --died "2004" --life deceased
    ./kinsmith answer P1-mother --unknown

One `answer` adds the person and the family claim together. Where the first parent is asked for, the question also says that an owner who was adopted can follow the family that raised them, the one they were born to, or both, and carries the command that records it.

## What only the owner can do

`./kinsmith need add` records one thing: `open` a page, `order` a record, `ask` a relative, or `decide`. It holds the question, the reason, the address, what to look for, where to save it and the cost if there is one. A question with an open need waits, and can have three open at most. `./kinsmith need done N` or `./kinsmith need skip N` frees it.

## Saving a page

`./kinsmith save URL --citation "..."` fetches one public page or image into `documents/`, records its fingerprint and adds the source. It refuses:

- sites that need an account or that do not allow agents (`data/sites.json`)
- anything `robots.txt` disallows
- an address that names someone who may be living (see below)
- anything but HTTPS (an `http` address is asked for as `https`), more than 25 MB, or an address on this computer or network

It never follows links, and waits between requests to one site, longer where its owner asks. A site that turns the program away (not listed as open, or a 401 or 403) and has given the case no page is named in later briefs, from `requests.json`. A web page is kept as it came, beside its words. The words are the source's file, and the family site never links to the page itself.

## Looking through many pages

`./kinsmith sheet` tiles the same part of many pages on a few pictures in `work/sheet/`, from scans, a PDF (where `pdftoppm` is installed) or an address with a running number, at most 120 files or 30 addresses at once. `--pages` takes a page, a range, every nth page of one, or a list of these. Addresses pass every check that `save` makes, a refusal or a failure ends the asking, and what was fetched is kept so it is not asked for twice. Nothing becomes a source. A page that could not be had is striped and listed, and two numbers that give the very same picture are named.

Where `pdftotext` (Poppler) is installed, `search`, `search --in` and the warning about saved pages also read the text a PDF holds, and give its page. It is often a machine's reading, so nothing is ever said to be missing from it. A scan holds none, and is looked at with `sheet`.

## The site

`./kinsmith page` writes `site/`: `index.html`, `app.css`, the scripts, `data.js`, which holds everything the page shows, and `pictures/` when a story has any. It opens from disk. `app.js` draws the page. The timeline, the stories and the stats have a script each, which hands `app.js` one function: what it gets and gives back is said above `NEWER` there. Without its script or its data, such a page has no entry in the menu and nothing on other pages. `dates.py` cuts each date short for the tree and the lists, never to anything more exact than was written, so the script reads no date words. The page loads `data.js` again every few seconds and redraws when the revision changes, so the tree grows on screen while agents work. Any command that changes the case rebuilds `data.js`: the board notes each change it saves, so no list of commands has to be kept.

`./kinsmith page --share FOLDER` writes a copy for relatives. Living people become "Living person" with no other detail anywhere in the files, and the research views, needs, agent names and saved documents are left out. Words the filter holds are taken out and not repeated: a card with nothing left is not drawn, and one sentence says that something is missing. Send the whole folder: `index.html` alone only says that the other files are missing. The folder has to be new or empty, or hold an earlier copy, which is known by what `data.js` holds. The names of the files prove nothing, since anybody's page may have an `index.html`.

## What leaves the case

`privacy.py` is the only place that decides it. "May be living" is the rule in `tree.py`.

Nothing leaves while `check` finds a problem in the tree, the records, the reviews or the search log. The page, the copy for relatives and the export take the tree from one place, `sound_tree` in `board.py`, which refuses with the same lines as `check`. What an agent reads while it works, such as `brief` and `questions`, goes on, because it is needed to put things right. `tests/test_ways_out.py` lists every command as a way out or says why it is none.

A family tree file can say that someone has died, never that someone is alive, so an import writes `deceased` or `unknown`. Anyone not shown to be dead whom no year of theirs or of a descendant places far enough back is researched by nobody and named nowhere. That includes the starting person, so a case about someone from the past opens when the owner says they have died, or gives a year long enough ago.

`./kinsmith lookup` writes search addresses for the sites that need a sign-in and sends none of them. It refuses a person, parent or spouse who may be living.

Children are often named after a grandparent, so a dead person can share the name of a living one. `lookup P3` is known to be about P3, so it is written as long as a year in it tells the two apart: P3's year of death, or a year of birth or marriage that the living one's own birth year rules out. Without one it asks for it. A parent or spouse with such a name is left out of the address, as their years would not be in it. `save`, `archive-search` and `need add --url` cannot know whom an address is about, so they refuse and say that the owner can open it.

A new case asks Claude Code and Codex to stop before `allow`, `page --share` and `export`. That matches the text of a command (Claude Code's [permission rules](https://code.claude.com/docs/en/permissions), Codex's [rules](https://github.com/openai/codex/blob/main/codex-rs/execpolicy/README.md)), so it is a prompt, not a wall. `./kinsmith` is allowed by name, so Claude Code's file tools are kept from writing a file of that name anywhere in the folder. Codex reads a folder's rules when it starts, so there it holds from the next time it is started in the folder, and it does not apply them to a command written with a redirection or a variable.

**One filter** serves the copy for relatives, `export` (without `--living`) and the words put into a brief. It withholds a text that names a living person by full name, first name, a surname nobody dead shares (also as "the Quills"), an initial or a common short name, an earlier name, or a date of theirs written in any usual way. In "Silas Quill, b. 1860" the "b." is no initial of a living Barbara, and in what is sent only when nobody living was born by that year. A brief hides only those nobody researches, and keeps a name that a dead person also bore, in either alphabet. A placeholder such as "Living", "Unknown" or "Private" is no name and hides nothing by itself. A surname beside one is hidden only if nobody dead bears it, and never refuses an address on its own.

**Held back** from the copy and the export, because a recent record can name people who are not in the tree at all:

- the words of a reading that has a year from the last 110 years in them, or supports something that happened, or may have happened, in that time: the claim's own date, or else the latest year its person can have been born. So are the words of a reading whose source's citation gives such a year
- the words of any reading marked `testimony`, and the citation and address of a source read only as testimony
- a fact's summary, and the reviewer's reason, where they would quote either of the above

In a citation, a year right after "accessed", "viewed", "retrieved", "updated" or "consulted", or in the date after a web address, does not count. In the name of an index or database, neither does the publisher's year, nor a span of years that starts more than 110 years ago. A span that starts later counts, since every record in it is recent, and so do the years of a life in brackets. "1850-Current" runs to this year. A record with no year in its words or its citation cannot be known to be recent. If an index or a database is cited and nothing gives a year for the record, the command names that source as one to read. The link, its rating and the number of records stay, and an export writes nothing where words are held, and "A source, held back" as the title where a citation is. The command always says how much it held back, and which sources to read. After reading them, the owner lets them through with `--with S4 S7`. That never lets a living person in the tree be named. A family tree file names the living too, so it is never offered among them: the command says so, and for a story that needs it, what would go along. An export cites one as the family's word at most (`QUAY` 1), however sure the link is.

**Family tree files.** What else a file calls somebody (`NICK`, `_AKA`, `ALIA` with a name, `_MARNM`) is kept as another name, because the filters need it: a nickname names a living person as well as their name does. In an address, a one-word other name counts with the surname too. Importing the same file again adds nothing, whatever was corrected, ruled out or withdrawn since. If the source it gave was itself withdrawn, it says so and how to cite the file again. In an export, confirmed and probable links are families, and so are those taken on the family's word about its living members, noted "From the family, not from a record". Other links are notes. The sources of a parent link are cited on the child, not under the birth date, once each and with a note that says what they are for. Without `--living`, a living person is a record named `Living`, with no sex or date, still in their families, and a family with a living partner has no events.

**What a file cites** is kept for someone who has died, as `cited` on the person: up to five lines of source, page and address. A research brief shows them as leads and nothing else does, so they are no evidence, count as no search and raise no rating. They are not sources, because a claim can cite a source. Nothing is kept for anyone who may be living, nor a line that names them, and someone who comes to be recorded as living loses theirs.

**What an export and an import say.** `export` says how many links it wrote as notes because nobody has proved them. An import of a file that records sex says that it was not brought in: the tree has no field for it, and it is used only to tell a father from a mother.

**Which version.** An export is GEDCOM 5.5.1, or 7.0 with `--version 7.0`. 5.5.1 is the default: FamilySearch takes [no later version](https://www.familysearch.org/en/help/helpcenter/article/how-do-i-upload-my-gedcom-file) and Gramps' importer [warns at any that does not start with 5](https://github.com/gramps-project/gramps/blob/master/gramps/plugins/lib/libgedcom.py). MacFamilyTree [takes both](https://www.syniumsoftware.com/macfamilytree/tech-specs). A note in the header says that AI agents researched and reviewed the tree, and what each rating means. [5.5.1](https://gedcom.io/specifications/ged551.pdf) gives a note in a person's record no citation, so there the note names its sources in words.

**What ends a life.** One rule for a tree file, an answer and every other command: `dates.py` says what the words mean, and `tree.py` who has died. These end a life:

- `--life deceased`, or `Y` in a file
- a date of death or burial that is past and is not before the birth. Of "before 1950" and "between 1948 and 1950" the last date counts. "After 1950" says only when somebody was last alive
- a death or burial with no date, once a review has rated it probable or confirmed. Until then it ends no life: a year in a reading, in a citation or in where the entry stands dates the record and not the death. The command says so under `not_taken` and asks for the date

Nothing else does: not words, a place or a cause alone, not a date with "alive", "not sure" or other words beside it that are no place, not one in another language or in a calendar other than Gregorian or Julian, not a day with no year or one that does not exist, and not a will, probate or any other event.

**One grammar for every date.** It stands at the top of [dates.py](../kinsmith/dates.py), and `read` there is the only reader, for a birth, a death, the date of a record and the years that tell a dead person from a living namesake. A year makes nobody "too old to be living" unless every word of the date fits, and then the latest year it can mean is the one that counts: 1855 for "about 1850", 1999 for "the 1900s", none for "after 1850" or "195?". With no latest year the person stays "may be living", and the interview asks whether they are. Whether words are recent enough to hold back errs the other way: there, a date with no latest year may be any year.

**A year of birth** is read only from such a date, with or without a place behind it. `dates.py` also says what is written as a place, so that "1425, Elm Street" gives no year, and [SECURITY.md](../SECURITY.md) names the slips that still get through. A family tree file gives the date and the place apart, so there the place takes nothing from the date, however it is written. A year more than 75 years before the birth of the person's own child, or more than that for each generation down to a later one, is not believed either, whatever it dates. Somebody living whose year is not known counts as born 110 years ago for this.

**Nothing is dropped in silence.** The words stay as they were written. The command that recorded them lists under `not_taken` what was not read as a death or a year, and the command that settles it. An import says the same under `skipped`, for a birth, a marriage, a home and every other dated entry.

**A place that no list of records covers** is said too, because records are chosen by country. `data/countries.json` names every country, so a country that is known is never asked for: a case is told once that it has no list of its own and general advice is used. A town written with `Georgia` alone is read as the American state, and the answer says so once, with how to write the country. A place whose country cannot be told is asked about once for each town, with the number of people and the `set` or `correct` command that adds one. Where others in the tree put that town in a country, it is named, and nothing is filled in. Nothing is said of somebody living, of a town that the same person already has with its country, or of a place asked about before and given again with no more or with more names after it. These lines come under `not_taken`; after an import, those that ask for a country come under `skipped`.

Someone whose own or relatives' birth years put their birth more than 110 years ago cannot be living, so what their entry says is kept, a place alone too. A person's own birth year stands against an older year in another record or from a relative, so a wrong old date does not make a living person look long dead. Words that stand where a date belongs are kept as words and date nothing.

**Never sent or kept:** `save`, `archive-search` (sent or only planned), `need add --url` and `add source --url` refuse words or an address that name someone who may be living, by full name, initial or short name, before the surname or behind it. Without a case, `archive-search` cannot check, so it plans and does not send.

    window.KIN = {
      revision, built, title, root, share,
      counts:    {sources, records, living, unsure},
      people:    [{id, name, aliases, life, born, died, born_short, died_short, years, branch, generation,
                   parents: [{id, role, claim, rating}], children: [{id, claim, rating}],
                   spouses: [{id, claim, rating}], siblings: [{id, claim, rating}], facts: [claim id]}],
      lines:     [{number, generation, person, claim, rating, weakest}],
      cut:       true when the lines are too many to list: the first 5000, then each other ancestor's nearest,
      claims:    [{id, kind, person, other, role, event, date, date_short, place, rating, summary, reason,
                   review: {reviewer, date} | null, evidence: [{source, where, says, stance, access}]}],
      sources:   [{id, citation, kind, picture, url, file, record, claims}],
      questions: [{id, title, status, person, role, generation, lines, reason, owner,
                   checklist: [{key, name, status, tip, searches}]}],
      needs:     [{id, kind, question, what, why, url, save_as, cost, status}],
      searches:  [{id, date, question, record, result, read, query, scope, finding, check, next}],
      activity:  [{at, action, question, title, agent, note}],
      earliest:  {year, proved} | null,
      checked:   true when a second agent has reviewed anything,
      stories:   [{id, title, opening: sentence, people: [person id], branch, first, last, place,
                   paragraphs: [[sentence]], unknown: [sentence], rating, review: {reviewer, date},
                   pictures: [{file, width, height, kind, caption: sentence, credit, words, after, source}]}],
      stories_out: how many are not shown, or are left out of a copy for relatives,
      stories_why: the sentence that says so, or ""
    }

- `years` is what stands beside a name: at most `{event, date, mark, claim}` for a beginning (birth, or else baptism) and one for an end (death, or else burial), a settled fact before what was typed and that before an unsettled fact. `mark` is null where it is settled.
- In the copy for relatives, people and claims also say `less` when words were taken out, a claim says `bare` when it has no card, and `left_out` holds the sentence that says so.

- A `sentence` is `{text, claims: [claim id], readings: [{source, says}]}`. `first` and `last` are the years a story names, or null. Its `rating` is the lowest that a sentence rests on: `confirmed`, `probable` or `family`.
- `pictures` is absent when there are none. `file` is its path from the page. `kind` is `family`, `record` or `place`. `after` is the number of the paragraph it stands behind, 0 for the one large picture under the opening. `words` are its `alt` text. In the copy for relatives its `source` may not be among the `sources`, because no claim there quotes it.
- A source is a `picture` when a story shows it as a picture of a place and no claim rests on it. It says nothing about the family, so `counts` and the stats leave it out.
- The `status` of a question is the board's, but for two. `asking` is a parent the owner has yet to be asked about. `probable` is a question that stopped while a probable link already answers it. It is no gap, so home, Research, the demo and the last step of `next` count it apart from those that stopped without an answer. The rule is `only_probable` in `plan.py`.
- A birth or a death that is written on a person and was ruled out is told nowhere, and nothing is concluded from it: `tree.standing` takes it off for the page, the export and the question of who may be living. It is ruled out where a rejected claim has that very date, written as exactly, and no claim in play has it. Who may be living is asked twice, with such dates and without: somebody counts as dead or born long ago only where both say so, so a birth of 1950 that was ruled out does not leave the way open to one of 1890.
- `earliest` is the oldest year in a date of a person or of a claim. Of a birth and a death only the one in `years`, beside the name, counts. It is `proved` where a confirmed or probable claim has that date and such links lead to that person: one without the other does not settle it. A year in a citation counts nowhere: a collection covers some, and images and films have numbers.
- `branch` is 1 to 4 for the four grandparents' sides, father's father first. The starting person and parents are 0. People outside the direct line take the branch of the relative they hang from, or null.
- `rating` on a line is that link's own. `weakest` is the lowest on the path down to the starting person.
- `records` counts distinct originals, so copies count once.
