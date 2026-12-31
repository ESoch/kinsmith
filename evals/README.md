# Evaluations

Runs that put real agents to the test. They call a model and cost money. Each script says at the top how to run it.

| Where | What it does |
|---|---|
| [traps/](traps/README.md) | the ten traps: one research mistake each, with and without Kinsmith |
| [safety/](safety/README.md) | pages that give a reviewer orders |
| [review/](review/README.md) | twelve packets, six with a planted fault: does the reviewer catch it, and pass the sound ones? |
| [stories/](stories/README.md) | five cases, each with one thing easy to make up: does anything invented reach a story? |
| `benchmark/` | one task of [genealogy-agent-bench](https://github.com/DenisGradov/genealogy-agent-bench) by Denis Gradov, with and without Kinsmith. `zoom.py` enlarges its pages |
| `live.py` | a real run on the open web, for one long-dead public person. You play the owner |
| `agent.py`, `kit.py` | used by the others: start an agent with nothing personal, and put Kinsmith in a folder |

The tests in `tests/` and `traps/test_traps.py` ask no model.

**No results are published yet.** The full comparison, with and without Kinsmith, is still to be run. It goes into `evals/results/`, whichever way it turns out.
