#!/usr/bin/env python3
"""All tests, several at a time: python3 scripts/test.py [NAME ...]

The same tests as `python3 -W error -m unittest`, one process for each class. Any failure, error or warning, and any
file that cannot be read, fails the run and is printed in full. JOBS=4 uses four processes and not one a processor.
"""

import os
import subprocess
import sys
import unittest
import warnings
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SLOW = ("tests.test_ways_in.", "tests.test_dates.")  # started first, so that no long class is left to run alone


def classes(suite):
    for part in suite:
        if isinstance(part, unittest.TestSuite):
            yield from classes(part)
        else:
            yield f"{type(part).__module__}.{type(part).__qualname__}"


def run(name):
    done = subprocess.run(
        [sys.executable, "-W", "error", "-m", "unittest", name], cwd=ROOT, capture_output=True, text=True
    )
    # a warning raised where nothing can catch it, such as a file left open, is only printed
    return name, done.returncode or "Exception ignored" in done.stderr, done.stderr


def main(asked):
    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT))
    warnings.simplefilter("error")  # what compiles a file here is not compiled again, so it warns here or nowhere
    loader = unittest.defaultTestLoader
    found = loader.loadTestsFromNames(asked) if asked else loader.discover(".")
    if loader.errors:  # a file that cannot be read has no tests to fail
        print(*loader.errors, sep="\n")
        return 1
    names, failed = sorted(set(classes(found)), key=lambda name: (not name.startswith(SLOW), name)), 0
    with ThreadPoolExecutor(int(os.environ.get("JOBS") or os.cpu_count())) as pool:
        for task in as_completed([pool.submit(run, name) for name in names]):
            name, bad, said = task.result()
            if bad:
                failed += 1
                print(f"{name}\n{said}")
    count = found.countTestCases()
    print(f"{count} tests in {len(names)} classes: " + (f"{failed} classes FAILED" if failed else "OK"))
    return 1 if failed or not count else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
