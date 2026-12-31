---
name: family-research
description: Research one open question in this Kinsmith family history case, from taking it to handing it in for review. Use when your brief names a question and gives you a researcher name.
---

# Research one question

You have one question and one name. Finish it, or put it down properly.

## 1. Take it and read

    ./kinsmith take QUESTION --agent NAME
    ./kinsmith brief QUESTION

`take` makes `work/QUESTION-1/` with three files for you to fill in. `brief` is what is already known and what was already searched. Your brief lists the records left to try, and `./kinsmith plan QUESTION` shows them again. Run `./kinsmith search` with the names and places as well. Never repeat a search unless something about it has changed. One kinsmith command for each call, with no cd, pipes or loops.

## 2. Decide what would settle it

Write in `research.md`, before you search:

- what the records already say, kept apart from what people concluded
- one other person or explanation that could fit
- the record that would settle it, and the words it would have to contain

## 3. Search, strongest record first

Read [the field methods](references/field-methods.md) before your first search. They are the difference between "not there" and "not seen".

- Work down the plan. Do two or three kinds of record well rather than all of them badly.
- Place before name: find the town, then the office that kept its records, then the person.
- Before you say where a book ends, list its images on their own, count them and open the last one. A long list that was cut short looks complete.
- `./kinsmith archives COUNTRY` lists places to look and which of them agents may use. `./kinsmith archive-search` plans a search of a public archive, and `--send` runs it. `loc` searches old US newspapers: `./kinsmith archive-search loc '"Full Name"' --from 1874 --to 1882 --state Missouri --send`. Save a result's address, which gives the page's words, then `./kinsmith search NAME --in SOURCE` finds the name in it. Its `image` is the scan: save that with `--copy-of` the words' source.
- Save every page you rely on: `./kinsmith save URL --citation "Parish, baptisms 1889, entry 14"`. Read the web with that or with your own web tool. Never fetch pages with `curl` or a script: `save` keeps to each site's rules, and they do not.
- To find a page among many, do not save them one by one: `./kinsmith sheet` tiles a folder of scans, a PDF, or an address with `{n}` for the page number on a few pictures (`--pages 20-60`, or a list such as `7,20-30`). Then save the one that matters.
- To find a name in a long saved page: `./kinsmith search NAME --in S12`. A saved PDF can be searched too, where `pdftotext` is installed and the PDF holds its words as text. That is often a machine's reading, so a name that is not found may still be there: look with `sheet FILE --pages N`.
- To read small handwriting, enlarge a quarter of the page or less: `./kinsmith look documents/page.jpg 0 0.25 0.5 0.5` prints the file to open. The four numbers are left, top, right and bottom, from 0 to 1.
- Before FamilySearch, Ancestry, Findmypast or MyHeritage, read [the sites that need a sign-in](references/signed-in-sites.md). `./kinsmith lookup PERSON` writes the search addresses. The owner opens them, unless your brief says they have allowed the site.
- If a page needs a sign-in or refuses you, first look for another copy. A `blocked` row needs a `check` that says what stopped you, not a request of its own. Ask the owner only for the one to three most likely to settle it:

      ./kinsmith need add --question QUESTION --kind open --what "THE PAGE OR ENTRY" --why "..." --url URL --save-as documents/NAME --record ROW

## 4. Record what you found

    ./kinsmith add source "Parish, baptisms 1889, entry 14" --file documents/page.txt
    ./kinsmith add source "Printed index, p. 31" --copy-of S1
    ./kinsmith add person "Full Name" --born "about 1862, Nether Sallow, England"
    ./kinsmith add claim parent P1 P2 --role father --summary "..."
    ./kinsmith add claim fact P2 --event burial --date 1901 --place "Nether Sallow, England" --with QUESTION --summary "..."
    ./kinsmith add reading C1 S1 --where "entry 14" --says "the words in the record" --access original

- One source per entry or page, not per register.
- A maiden name or a better spelling: `./kinsmith set P3 --name "NAME AT BIRTH" --alias "NAME BEFORE"`. The old name is kept, and records already searched are open again under the new one. `--alias` replaces the list of other names, so give it once for each to keep in view.
- `--copy-of` whenever the record it was made from is also in the case. Copies of one record are one witness.
- `--says` gives the record's own words first, then, if they are in another language, the owner's in brackets. Anything that is not in the record goes in square brackets at the end: `[no relationship is stated]`.
- Say what you really read with `--access`: `original`, `copy` for a full copy, `index` for an index line, `testimony` for what someone says, in a family tree or a compiled account too.
- Put right your own slip with `./kinsmith correct C1 --reading 1 --where "entry 15"`. Take out what should not be there with `./kinsmith withdraw C1 --reading 1 --note "why"`.
- Add what counts against the claim too, with `--stance contradicts`.
- Add dates and places you learn on the way as facts with `--with QUESTION`. They open new records to try, and they are checked along with this question.
- Two people who both fit are two claims. Judge them together.
- A parent claim means a birth parent. An adoptive or step parent goes in as a fact about the person, in the source's words: `./kinsmith add claim fact P3 --event other --summary "..." --with QUESTION`.
- One record often names both parents. Then judge both here, so that one review settles both. Add the second one with `--with QUESTION`. If the claim is already in the case: `./kinsmith join C2 QUESTION`.
- A new reading takes back an earlier rating of that claim, because someone has to judge it again. Give your new rating in `judgments.json`.

## 5. Fill in the other two files

`attempts.json` has one entry for each search, including those that found nothing. It starts with a line for each record still to try. Fill in the ones you did and leave the rest as they are.

| Field | What to write |
|---|---|
| `record` | which line of the plan this was |
| `query`, `spellings` | what you looked for, and every spelling you tried |
| `scope`, `locator` | the collection and years, and the exact pages or entries you read |
| `read` | `original`, `copy`, `index` or `catalogue` |
| `result` | `found`, `absent`, `partial`, `unreadable` or `blocked` |
| `finding` | what it says, or what you saw |
| `check` | for `absent`: a known entry you could see in the same place. For `blocked` and `unreadable`: the other copies you tried. A dash or "none" is refused |
| `alternative` | who or what else could fit, and what you did about it |
| `limit`, `next` | what you did not cover, and what would have to change before anyone looks again |

`judgments.json` needs a rating and a reason for every claim:

| Rating | Meaning |
|---|---|
| `confirmed` | the records name these people in these roles, no one else fits, and you read one of them in the original or a full copy |
| `probable` | the best explanation, with a gap you can name, and a record that bears on the claim itself or a later account that says where it has it from |
| `uncertain` | not settled |
| `family` | known only from relatives |
| `rejected` | the records rule it out |

With neither, or where later accounts disagree and no record decides, it is `uncertain`, however many printed genealogies, town or county histories, websites and trees repeat it.
A printed register or a full transcript of records is a record. A historian's sentence is not, even on a scan of the book: its `--access` is `testimony`.

If a slip in a copy could change the answer, it is `probable`. If you found no candidate, leave it as `{}`. An open question is a good result when the search was real.

## 6. Hand it in

    ./kinsmith submit QUESTION --agent NAME

If it is refused, the message says what to fix. It may first name a saved page that gives another date than yours and that you have not weighed: open each place it names, cite the page, or name it by its ID in a reason or your notes and say why not, then submit again. It may also name a saved page that does not hold the words you quoted: save the page you read in its place. If it says the question was dropped because someone may be living, stop at once. After that, leave the folder alone and tell the main session in three sentences what you found, how sure it is, and what is left. If you must stop early, use `./kinsmith release` and say exactly where you stopped.
