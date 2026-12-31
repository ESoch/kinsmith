---
name: family-stories
description: Write one short story about somebody in this Kinsmith family history case, in which every sentence rests on a record. Use only when your brief gives you a writer name.
---

# Write one story

The family will read this and pass it on as true. So the records tell the story, and you only put them in order. The program looks up every year, number, month and quotation. A second agent then opens the records and looks for anything you added.

## 1. Find what there is to tell

    ./kinsmith story start P2 --agent NAME

It makes a work folder. `known.json` in it has all you may use: each claim with how sure it is and where it can stand, and the words that were read in each record. Open the records you mean to use, at their `file` or `url`. If you find something new in one, leave it out: nobody has judged it yet.

- Tell one moment, or one life with something in it. Not a list of dates.
- What the records disagree about is often the best story: two men of one name, an age that does not fit, a wife with two surnames.
- Ask yourself what somebody would tell on at the next family dinner. If there is nothing but dates, say so with `./kinsmith story skip T1 --agent NAME --note "WHY"`. That is a good answer.

## 2. Write it

Fill in `story.json`:

- `title`: a few plain words. It is held to the records like the rest.
- `people`: the IDs of those it is about. `place`: where, only what a record under the story says of that place, even if `known.json` says more.
- `opening`: one sentence that says what this is about and makes one want to read on.
- `paragraphs`: two to five, with at most 250 words together. Each is a list of sentences.
- `unknown`: one to five sentences on what the records do not say. The page puts them under that heading. Before you write that a record does not say something, read the whole record again, its heading too. What is listed among somebody's goods is recorded as theirs.

Every sentence is written like this, with what it rests on:

    {"text": "One was a carter, buried in 1860.", "claims": [], "readings": [{"source": "S5", "says": "Tobias Quillfeather, carter, aged 40"}]}

- `claims` are IDs from `known.json`. `readings` are words copied from it, letter for letter. A `remark` beside them is a researcher's own: never quote it, and rest nothing on it.
- A claim that is `probable` is told as probable. What the family said is told as "The family says".
- A claim that is uncertain or was ruled out stands only in `unknown`. The words of its record can stand anywhere, for what the record says and no more: "A carter of that name was buried in 1860", never "Bram's father was a carter".
- "Our great-grandfather Tobias", "his son", "her husband": name the claim that says so, such as C3, beside what else the sentence rests on. A record that only names a Tobias does not say whose father he was. If that claim is ever ruled out, the story leaves the page.
- Keep years, numbers and names as the record has them. "About 1885" stays "about 1885".
- Short sentences in plain words, one thing in each. End where the records end.

## A picture, if there is one

`known.json` lists under `pictures` the saved files that are pictures. Open the one you think of. Use it when the reader sees something in it that the words cannot give: the face, the handwriting, the ship, the street. Most stories need none, and four is the most. In `story.json`:

    "pictures": [{"source": "S7", "kind": "family", "after": 0, "caption": {"text": "...", "claims": ["C3"], "readings": []}, "credit": "Photograph kept by the family.", "words": "A woman in a dark coat beside an open car."}]

- `kind`: `family` when a claim that rests on it says who or what of theirs is on it, `record` for a page or a cutting, `place` for the place or the time. The page writes "Not the family" under a `place`, and under a `family` on which no claim rests.
- `after`: 0 for one large picture under the opening, or the number of the paragraph that it stands behind.
- `caption`: a sentence like all the others. It may also use what the source is called in the case. Who is on a photograph is known only if something in the case says so. A likeness is no reason.
- `credit`: who made or keeps it, and why it may be shown, as the source has it. `words`: what is to be seen, for somebody who cannot see it.

Never make a picture, never take one from the web that is not in the case, and never write as if there were one. If one would make the story and the family may well have it, such as the photograph that a record speaks of, say in your last message which one and why. The owner can add it, and the story can be written again.

## What never to add

- A feeling, a reason, the weather, a face, or what anybody said or thought.
- What people of that time usually did, what a trade was like, or what was in the news. You know it, and no record here says it of them.
- "Must have", "no doubt", "surely". What nobody wrote down goes under `unknown`.
- Two true sentences side by side that together say something no record does.
- Anybody who may be living, by name or in any other way: not "his granddaughter, who still has the watch".

## 3. Hand it in

    ./kinsmith story submit T1 --agent NAME

If it is refused, each line names the sentence and the word. Correct the sentence, or name what carries it. Do not change a claim or a record to make a sentence fit.

If it answers "Not handed in yet", it points at names and words that no record under the sentence has. Put right what is wrong, then run the same command again. What you leave goes in, and the reviewer sees it.

When a story comes back, correct what was named and leave the rest.

## Two examples

Good. Each sentence is in a record, and the reader is left to see why it matters:

> One was a carter, buried in January 1860 at the age of 40. Bram was born two years later, on 28 January 1862, the son of Tobias Quillfeather and Wenna.

Sent back:

> The old carter died in the cold January of 1860, never to meet the boy who would carry on his name.

The entry gives his age as 40 and says nothing of the cold. That he had anything to do with the boy was ruled out. And the last words are a feeling of the writer's.
