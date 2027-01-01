# Contributing

Thank you. Small changes with a clear reason are the easiest to accept. For a large one, [open an issue](https://github.com/ESoch/kinsmith/issues/new/choose) first.

A security or privacy fault does not go in an issue: see [SECURITY.md](SECURITY.md).

## Before you start

Read [docs/design.md](docs/design.md). The three rules at the top decide every choice. There is nothing to install: clone and run.

    python3 scripts/test.py                        # all the tests, several at a time
    python3 scripts/test.py evals.traps.test_traps # the tests of the traps
    scripts/kinsmith demo                              # the whole process, on an invented family
    scripts/gate.sh                                # everything, from a clean copy of your commit

If you change how a page looks, remake the pictures on the front page. This needs [uv](https://docs.astral.sh/uv/) and Chrome:

    uv run --no-project --with playwright --with pillow python scripts/front.py

Maintainers run `scripts/release.sh` before a release: it stops if a public page has a blank to fill in, or if the public repository has GitHub's private report form turned off.

## The rules

- **Invented people only,** or people long dead whose history is already public. No real family's names, places, records or pictures, not even your own.
- **Python 3.9 or later and nothing to install.** The family page is plain HTML, CSS and JavaScript with no build step, and works from disk without a network.
- **A failing test first.** A fix without a test that failed before it will be sent back.
- **Plain words** in everything a person can see.

## Adding a country

The list of records is data, not code: `kinsmith/data/records.json`. [docs/data.md](docs/data.md) explains the fields. Every start year needs a page you opened, from an archive, a law or a library, and that page goes in the list of sources. "I believe it started about then" is not enough: a wrong year makes Kinsmith skip a record that exists.

## Changing how agents are told to work

The instructions are in `kinsmith/start/`. They are tested on real agents by the ten traps in `evals/traps/`. Run the traps with the old text and with yours, several times each, and show both tables. They call a model and cost money: if you cannot run them, say so. Do not change a trap or its answer to make a run pass.

## If an agent wrote it

That is fine. Say which agent and model, and read every line yourself before you send it. You are the author.

## Licence

What you send is under the same licence as the rest, [AGPL-3.0](LICENSE) with its [additional permission](ADDITIONAL-PERMISSION.md), and stays yours.
