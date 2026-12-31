"""One invented family used by the tests."""

import copy
import shlex

from kinsmith import steps

TREE = {
    "format": 1,
    "title": "Invented family",
    "root": "P1",
    "people": [
        {"id": "P1", "name": "Ada Quillfeather", "aliases": [], "life": "deceased"},
        {"id": "P2", "name": "Bram Quillfeather", "aliases": ["Abram Quilfether"], "life": "deceased"},
        {"id": "P3", "name": "Odile Marrowby", "aliases": [], "life": "deceased"},
        {"id": "P4", "name": "Tobias Quillfeather, miller", "aliases": [], "life": "deceased"},
        {"id": "P5", "name": "Tobias Quillfeather, carter", "aliases": [], "life": "deceased"},
    ],
    "sources": [
        {"id": "S1", "citation": "Nether Sallow baptisms, 1850-1899"},
        {"id": "S2", "citation": "Printed index to the Nether Sallow baptisms", "copy_of": "S1"},
        {"id": "S3", "citation": "Will of Tobias Quillfeather, miller, 1891"},
    ],
    "claims": [
        {
            "id": "C1",
            "kind": "parent",
            "person": "P1",
            "other": "P2",
            "role": "father",
            "rating": "uncertain",
            "review": None,
            "summary": "Bram is the father of Ada",
            "reason": "",
            "evidence": [
                {
                    "source": "S1",
                    "where": "p. 4",
                    "says": "Ada, daughter of Bram Quillfeather, shoemaker",
                    "stance": "supports",
                    "access": "original",
                }
            ],
        },
        {
            "id": "C2",
            "kind": "parent",
            "person": "P1",
            "other": "P3",
            "role": "mother",
            "rating": "uncertain",
            "review": None,
            "summary": "Odile is the mother of Ada",
            "reason": "",
            "evidence": [
                {
                    "source": "S2",
                    "where": "line 9",
                    "says": "Quillfeather, Ada; mother Odile Marrowby",
                    "stance": "supports",
                    "access": "index",
                }
            ],
        },
        {
            "id": "C3",
            "kind": "parent",
            "person": "P2",
            "other": "P4",
            "role": "father",
            "rating": "uncertain",
            "review": None,
            "summary": "Tobias the miller is the father of Bram",
            "reason": "",
            "evidence": [
                {
                    "source": "S3",
                    "where": "clause 2",
                    "says": "my son Bram, shoemaker",
                    "stance": "supports",
                    "access": "original",
                }
            ],
        },
        {
            "id": "C4",
            "kind": "parent",
            "person": "P2",
            "other": "P5",
            "role": "father",
            "rating": "uncertain",
            "review": None,
            "summary": "Tobias the carter is the father of Bram",
            "reason": "",
            "evidence": [
                {
                    "source": "S2",
                    "where": "line 2",
                    "says": "Quillfeather, Bram; father Tobias",
                    "stance": "supports",
                    "access": "index",
                }
            ],
        },
    ],
}


def tree():
    return copy.deepcopy(TREE)


def opened(case):
    """What a reviewer who read every source gives under --opened."""
    return " ".join(source["id"] for source in case.tree()["sources"]) or "The search page"


def command(step):
    """The words of the command under what `next` prints for an agent, which prints its whole brief."""
    return shlex.split(step["brief"].splitlines()[-1])[1:]


def told(test, step):
    """The whole brief of an agent."""
    _, key, _, agent = command(step)
    return steps.brief(test.case, test.board, key, agent)
