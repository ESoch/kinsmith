#!/usr/bin/env python3
"""Write the ten cases again from the descriptions in worlds/. The written files are what is measured."""

import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import worlds  # noqa: E402

HERE = Path(__file__).resolve().parent


def text_files(world):
    question, key, archive = world()
    found = {f"archive/{name}": text for name, text in archive.items()}
    for name, value in (("question.json", question), ("answer.json", key)):
        found[name] = json.dumps(value, indent=2, ensure_ascii=False) + "\n"
    return found


def build(root=HERE):
    for name, world in worlds.ALL.items():
        case = Path(root) / name
        shutil.rmtree(case / "archive", ignore_errors=True)
        for relative, text in text_files(world).items():
            path = case / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    build()
