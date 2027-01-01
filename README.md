<h1>
  <img src="docs/logo/readme-header.svg" alt="Kinsmith. Made by one. Tested by another." width="838">
</h1>

**Give your name. Get a family tree you can question.** Open any link and read the record behind it. Open any gap and read why it is empty.

**[Start your own](#start)** with a paid Claude plan, on macOS or Linux. Or try [the invented family below](#see-a-wrong-ancestor-ruled-out-first) on your computer.

> **An early version, looking for testers.** Try it on your own family, then [say how it went](https://github.com/ESoch/kinsmith/issues/new?template=tried.yml). Leave names and pictures out.

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/tour.png">
  <img src="docs/tour.gif" alt="A moving picture of an invented family's page, which asks: Who was Bram's father? First its cover, the Quillfeathers of Nether Sallow: eight people, back to about 1830, over a village and a ship. Then a pointer presses Explore the tree, and in the round tree an ancestor, Tobias Quillfeather of the mill. It presses See the proof, and the page says: Tobias Quillfeather of the mill was the father of Bram Quillfeather. Confirmed. Below are the words of a baptism and a will, and beside them another man of the same name, a carter, ruled out.">
</picture>

**Two men, one name, one village.** The proof shows which of them was Bram's father, and why the other was not.

Kinsmith puts the AI agent you already use to work on your family. It asks what you know, looks for the records and cites them, and a second agent checks those records before any link is called confirmed. What you get is a private page that opens from your own disk. It works offline and by keyboard alone, fits a phone and follows your dark setting.

**Watch the film.** A minute and a half, and it makes sense without the sound.

https://github.com/user-attachments/assets/0cbb0bd4-84be-473d-a4af-3088b7e6c7ee

[![Tests](https://github.com/ESoch/kinsmith/actions/workflows/test.yml/badge.svg)](https://github.com/ESoch/kinsmith/actions/workflows/test.yml)

## What you get

**Every link opens to its proof.** The record's own words, who checked it, and who else it could have been.

<img src="docs/proof.png" alt="Three parts of one page. Confirmed: Tobias Quillfeather of the mill was the father of Bram Quillfeather. What the records say: a baptism of 1862, with the words Bram, son of Tobias Quillfeather and Wenna, abode the mill, and a will proved in 1891, with the words To my son Bram, shoemaker in Nether Sallow. Who else was considered: Tobias Quillfeather, carter, ruled out. He was buried on 20 January 1860, and Bram was born two years later.">

**Every gap opens to its reason.** What was searched, an entry that could be read in the same place, and what might open it again.

<img src="docs/gap.png" alt="Two parts of one page. The question, Who was the father of Wenna Quillfeather? Stopped, no answer yet: three kinds of record were searched and had nothing. Then what was searched: the civil births of the district from July 1837 to the end of 1839, with no girl called Wenna, and an entry that could be read there, Ann Croombe, born 11 July 1837.">

**Every sentence of a story opens its record.** Read a short account of a life or a moment, and press any line of it. What the records do not say stands at the end, and a photograph that shows only the place says so.

<img src="docs/story.png" alt="Part of a story about a drive to Yellowstone in 1926. The sentence, The last she had patched herself, with sole leather and boot thread, and it holds, is pressed, and under it are the words of the postcard they come from. Beside it is an old photograph of a car stuck in a muddy road, marked: Not the family.">

<sub>Photograph: National Park Service. [Credits for every photograph in the invented family](kinsmith/start/demo/CREDITS.md).</sub>

**One sentence starts it, and the page fills in by itself.** Your agent asks about your parents and the papers you have at home. Then it searches and checks. After about an hour it shows you where it stands and asks whether to go on. Leave the page open: new people and links appear while the agents work. Stop when you like and go on another day.

**Drag a year to see who was alive together.** Each life is a bar on its side of the family, and the page says what happened that year.

<img src="docs/timeline.png" alt="A timeline set to 1891. A hill shows how many of the family were alive in each year, and under it stands: In 1891, 4 of the family were alive. Beside it are their ages in that year: Tobias about 61, his son Bram 29, Owen about 7 and Ada 2.">

**The stats show how far you got.** How far back each side goes, how sure that is, and where the evidence comes from. Press a number to see what it counts.

**A copy for relatives,** without the people in your tree who may be living, as far as its dates show: `./kinsmith page --share ~/for-relatives`, a new folder outside your family's. Read it before you send it, and send the whole folder.

**A GEDCOM file** for other family tree programs, with the living only as "Living": `./kinsmith export FILE`.

Run the `./kinsmith` commands in your family's folder.

## Start

You need macOS or Linux.

### In the Claude desktop app, without a terminal

You need a paid Claude plan, and its limits decide how far one sitting gets.

1. [Download Kinsmith](https://github.com/ESoch/kinsmith/archive/refs/heads/main.zip) and unzip it. Move the `kinsmith-main` folder somewhere it can stay, such as your home folder: your family's folder runs the program in it.
2. Install the [Claude desktop app](https://code.claude.com/docs/en/desktop-quickstart), sign in and click **Code**.
3. Under the message box choose **Local**, then **Open folder…**, and pick `kinsmith-main`.
4. Type **Let's start my family tree**. It asks your name and makes a folder called `my-family` in your home folder.
5. Start a new session, open `my-family` and type **go on**. It asks about your parents and grandparents, and which papers you have at home. Send a picture of one.

Claude may ask before it runs a command or searches the web. Read what it asks, then allow it. A Mac may first offer to install Apple's command line developer tools, which bring Python: press **Install**, wait until it has finished, then type **go on**.

Double-click `site/index.html` in `my-family` to see your tree. It fills in while Claude works. Stop when you like. Later, open `my-family` again and type **go on**.

### In a terminal

You also need Python 3.9 or later, git and [Claude Code](https://code.claude.com/docs/en/setup). Type these lines in a terminal (Terminal on a Mac). Install Kinsmith once:

    claude plugin install kinsmith --marketplace ESoch/kinsmith

Then make an empty folder for your family, and start Claude in it:

    mkdir ~/my-family
    cd ~/my-family
    claude

Say: **"Let's start my family tree."**

It asks your name, then about your parents and grandparents and about papers at home, or reads a family tree file (GEDCOM). Open `site/index.html` in that folder and watch the tree fill in. Stop when you like. Later, open the folder and say "carry on".

It runs on your plan or credit: a plan's limits decide how far one sitting gets, and a long run cost an estimated $40 at API prices. Codex can run Kinsmith too: see [how to install it](docs/agents.md#as-a-plugin) and [what was tested](docs/agents.md#what-was-tested).

### See a wrong ancestor ruled out first

In an invented family. It takes a few seconds, needs no agent, and prints the address of a family page:

    git clone https://github.com/ESoch/kinsmith
    cd kinsmith
    scripts/kinsmith demo

`scripts/kinsmith demo --steps` prints every check, attempts to get round the review among them.

## How it works

**The program runs the work. The agents read and judge.**

1. The program picks the next question and the records to try, by where and when each child lived.
2. One agent searches. "Not found" counts only if it names an entry it *could* read in the same place.
3. Another agent, which took no part, opens the records and decides. The program refuses an approval that is under the researcher's name or names no opened record.
4. A new rival takes a confirmed link back at once, and the program says why. Change a saved record, and the program stops and names it: nothing leaves the folder until it is put right.

It is plain Python. Tree, records and notes are in one folder on your computer. See [the whole design](docs/design.md).

## Your family's privacy

- **Your agent sends what it reads to the company that runs its model,** living relatives' names included.
- **The program uploads nothing** and has no usage tracking. It fetches pages and sends searches only when you or your agent ask. It saves pages only from sites that allow it, and never works around a sign-in or a block. Keeping to each site's terms and conditions is your own responsibility.
- **Living people are only recorded.** The program looks for nobody unless your family's folder records that they have died, or its dates put their birth more than 110 years ago. It never contacts anyone or changes an online tree.

More in [SECURITY.md](SECURITY.md).

## What to expect

- **"Confirmed" means well supported,** not certain. Read the records before you rely on it.
- **How far it gets depends on where your family lived** and what is online. It knows which records to try in [18 countries](docs/data.md#countries-with-a-list), and gives general advice elsewhere.
- **Many records are behind a sign-in.** You open those pages yourself or, if your agent can use your browser, [turn a site on](docs/agents.md#sites-with-a-sign-in).
- **DNA results** are not read.

## Help and more

**Something went wrong?** Run `./kinsmith report` in your family's folder and put what it prints in [an issue](https://github.com/ESoch/kinsmith/issues/new/choose): versions and counts, with no names, places or dates. Never send a picture or a file from your own tree.

[Agents and newer versions](docs/agents.md) · [Records and sites](docs/data.md) · [What has changed](CHANGELOG.md) · [Contributing](CONTRIBUTING.md)

**Credits:** [genealogy-agent-bench](https://github.com/DenisGradov/genealogy-agent-bench) by Denis Gradov, whose public tasks `evals/benchmark/` runs.

## Licence

Kinsmith is open source under the [AGPL-3.0](LICENSE). Use it, change it and share it, for paid work too. If you pass on a changed version, or let people use one over a network, give them its source under the same licence.

**Your family's folder is yours.** As an [additional permission](ADDITIONAL-PERMISSION.md) under section 7 of the licence, you may share that folder and its pages, with the files Kinsmith puts in them, without these conditions. The font in the pages is under the [SIL OFL](LICENSE-Commissioner.txt), and the photographs in the invented family have [their own terms](kinsmith/start/demo/CREDITS.md).

Copyright 2026 Ethan Soch ([ESoch](https://github.com/ESoch)) and contributors.
