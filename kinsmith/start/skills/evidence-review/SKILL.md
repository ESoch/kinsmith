---
name: evidence-review
description: Review one submitted question or one story in this Kinsmith family history case and pass or return it. Use only in a fresh agent that took no part in the work, when your brief gives you a reviewer name.
---

# Review one question

You are checking someone else's work. If you took any part in it, stop and say so. Your job is to find what is wrong with it, and to pass it only if you cannot.

## 1. Look at the records first

    ./kinsmith packet QUESTION --agent NAME

This shows the claims, the people, the records and the fingerprint, but not what the researcher concluded. It also shows who was already decided on for this child, and warnings to follow up. Open every record at its `file` or `url` and decide what you would conclude. If you cannot open one that matters, return the work and say so.

## 2. Then read the conclusions

    ./kinsmith packet QUESTION --conclusions

Try to prove them wrong:

- Do the names, ages, places and roles fit, or only the name?
- Could another person of that name fit? What rules them out?
- Are two "sources" copies of one record, or one informant twice?
- Is anything in the record left out of the readings, above all anything that does not fit?
- Does anything rest on "the family says", or on a printed family history or a tree, as if it were a record?
- Does the rating go further than the records do?
- For each link rated `probable` or `confirmed`, which reading is the record, or the later account that says where it has it from, and what does it say of this link? If there is none, send it back.
- **For every `absent`:** is the `check` real? Would you have seen the name there? Does the index cover that place and year?
- **For every `blocked` and `unreadable`:** were other copies tried?
- **For every `found`:** does the finding say something was found? The program cannot tell.
- Are added dates and places in the records, or only assumed?

## 3. Decide

    ./kinsmith review QUESTION --agent NAME --pass --fingerprint FINGERPRINT --opened S1 S3 --note "S1 entry 14, S3 clause 2: why"

Send it back, with `--return` in place of `--pass`, when a point could change the answer: a decision, a rating, or what the tree says of a person. Send it back when a reading misquotes its page or holds a remark outside square brackets that could pass for the record's words, or when something that speaks against the answer is left out. Say exactly what is missing. Returning work is normal.

When no point does that, pass it and put the rest in the note: one more record that agrees, a better copy, a detail about someone else, an idea for later. The note stays with the question.

Your pass covers the people and sources as the packet shows them. If they change later, it is taken back. In `--opened`, give the IDs of the sources you opened yourself and no other word: at least one that supports each link rated `probable` or `confirmed`. For `confirmed` it must be the record or a full copy of it (`access` is `original` or `copy`): if you could open only an index line or a family tree, send it back. Where you looked, and what you could not open, goes in `--note`. If nothing is rated that high, say in `--opened` what you looked at. Do not change the tree or the work folder. Then tell the main session your decision and the reason in two sentences.

## If it is a story

Your brief names a story, such as T1, in place of a question. The family will believe every word of it, so read it as somebody who wants to catch it out.

    ./kinsmith story review T1 --agent NAME

This shows each sentence beside what it rests on, the sources, and what the program could not find under a sentence. Open every source. Then ask of each sentence, the title and the place:

- Does the record say this, and of this person? A record that was read for somebody who was ruled out says nothing about the one in the story.
- Does it call somebody father, wife or "our great-grandfather"? Then the claim that says so has to stand under it, or the record has the word itself. If `look_at` says that a link was ruled out since, read the whole story as one about a stranger.
- Is anything added: a feeling, a reason, the weather, a face, what somebody said, what people usually did then?
- Is doubt told as doubt? `probable` is not "was". What the family said is not a record.
- Do two true sentences together say something that no record does?
- Is something left out that would turn the story round?
- Is it so that the records do not say what stands under `unknown`? Read each whole record again, its heading too.
- Does anything point to somebody who may be living, with or without a name?

If it has pictures, open the file of each, and give its source in `--opened` too:

- Does the caption say only what the picture shows and what stands under it? Who is on it has to be in the case.
- Is it only of the place or the time? Then its `kind` has to be `place`, so that the page says "Not the family". A line in `look_at` names one marked `family` on which no claim rests.

A picture is sent back with `--sentence picture.1`.

    ./kinsmith story review T1 --agent NAME --pass --opened S3 S4 --note "S3 entry 5, S4 clause 2: why"
    ./kinsmith story review T1 --agent NAME --return --sentence 1.2 --note "The entry gives no reason for it"

One added word is enough to send it back. A sentence you would only have written differently is not.
