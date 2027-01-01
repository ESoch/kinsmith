"""Matching a name across alphabets takes time that grows with its length, not with the ways to split it."""

import random
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from kinsmith import alphabets

ROOT = Path(__file__).resolve().parent.parent
LIMIT = 30  # seconds: far from the fraction of one that each of these takes

# Every letter the table knows, forty times over, against each of its spellings sixty times and then a stray letter.
REPEATED = """
from kinsmith.alphabets import LATIN, run_together, same

for letters, spellings in LATIN.items():
    word = letters * (40 // len(letters))
    for spelling in filter(None, spellings):
        text = spelling * 60 + "q"
        assert not same(word, text), (letters, spelling)
        run_together(word, word, text)
assert same("\\u043b" * 40, "l" * 40) and same("\\u043b" * 40, "l" * 60) and same("\\u043b" * 40, "l" * 80)
assert not same("\\u043b" * 40, "l" * 39) and not same("\\u043b" * 40, "l" * 81)
assert run_together("\\u043b" * 40, "\\u043b" * 40, "a" + "l" * 80 + "a")
assert not run_together("\\u043b" * 40, "\\u043b" * 40, "l" * 79)
"""

# Invented: a father whose name is one Cyrillic letter repeated, and a mother whose name is one Latin one
FAMILY = "\n".join(
    [
        "0 HEAD",
        "1 GEDC",
        "2 VERS 5.5.1",
        "1 CHAR UTF-8",
        "0 @I1@ INDI",
        "1 NAME Ada /Quillfeather/",
        "1 BIRT",
        "2 DATE 1960",
        "1 FAMC @F1@",
        "0 @I2@ INDI",
        f"1 NAME {'л' * 40} /Щеглоперов/",
        "1 SEX M",
        "0 @I3@ INDI",
        f"1 NAME {'l' * 60}q /Marrow/",
        "1 SEX F",
        "1 DEAT",
        "2 DATE 1931",
        "0 @F1@ FAM",
        "1 HUSB @I2@",
        "1 WIFE @I3@",
        "1 CHIL @I1@",
        "0 TRLR",
        "",
    ]
)


class RepeatedLetters(unittest.TestCase):
    def run_python(self, *args, cwd=ROOT):
        try:
            done = subprocess.run([sys.executable, "-B", *args], capture_output=True, text=True, cwd=cwd, timeout=LIMIT)
        except subprocess.TimeoutExpired:
            self.fail(f"still running after {LIMIT} seconds")
        self.assertEqual(done.returncode, 0, done.stderr[-500:])

    def test_a_letter_repeated_many_times_is_compared_at_once(self):
        self.run_python("-c", REPEATED)

    def test_such_a_name_does_not_stop_the_export_or_the_copy(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name)
        (folder / "family.ged").write_text(FAMILY, encoding="utf-8")
        kinsmith, case = str(ROOT / "scripts" / "kinsmith"), str(folder / "case")
        self.run_python(kinsmith, "new", case, "--person", "Ada Quillfeather", cwd=folder)
        for command in (["import", "family.ged"], ["export", "out.ged"], ["page", "--share", "copy"]):
            with self.subTest(command=command[0]):
                self.run_python(kinsmith, "--case", case, *command, cwd=folder)


def by_pattern(word):
    """The plain way to say every spelling, safe for short words, to hold the table against."""
    return "".join(
        f"(?:{'|'.join(map(re.escape, alphabets.LATIN[x]))})" if x in alphabets.LATIN else re.escape(x)
        for x in alphabets._letters(word)
    )


class AsBefore(unittest.TestCase):
    def test_short_words_match_as_a_pattern_of_every_spelling_would(self):
        chance = random.Random(1)
        table = sorted(alphabets.LATIN.items())
        for _ in range(1500):
            picked = [chance.choice(table) for _ in range(chance.randint(2, 5))]
            word = "".join(letters for letters, _ in picked)
            latin = "".join(chance.choice(spellings) for _, spellings in picked)
            if chance.random() < 0.5:  # a letter lost, gained or changed
                at = chance.randrange(len(latin) + 1)
                latin = latin[:at] + chance.choice(["", "a", "h", "s", "i"]) + latin[at + chance.randint(0, 1) :]
            expected = re.fullmatch(by_pattern(word), latin) is not None
            self.assertEqual(alphabets.same(word, latin), expected or word == latin, ascii((word, latin)))
            joined = f"x{latin}{latin}"
            expected = re.search(by_pattern(word) * 2, joined) is not None
            self.assertEqual(alphabets.run_together(word, word, joined), expected, ascii((word, joined)))


if __name__ == "__main__":
    unittest.main()
