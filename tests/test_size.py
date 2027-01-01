"""Large and repetitive trees: the work grows with the people and links, not with the ways back through them."""

import json
import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from kinsmith import plan
from kinsmith import tree as T

KINSMITH = Path(__file__).resolve().parent.parent / "scripts" / "kinsmith"
LIMIT = 60  # seconds for one command: generous, since each takes a second or two at most


def gedcom(widths, parents):
    """A file with `widths[g]` people in generation g, each a child of the families `parents(g, i)` above."""
    out = ["0 HEAD", "1 GEDC", "2 VERS 5.5.1", "1 CHAR UTF-8"]
    families = {}
    for g, width in enumerate(widths):
        for i in range(width):
            name = f"Kin{g}n{i} /Quill/" if g else "Ada /Quillfeather/"
            out += [f"0 @I{g}_{i}@ INDI", f"1 NAME {name}", f"1 SEX {'M' if i % 2 == 0 else 'F'}"]
            out += ["1 BIRT", f"2 DATE {1850 - g * 28}", "1 DEAT Y"]
            for j in parents(g, i) if g + 1 < len(widths) else ():
                out.append(f"1 FAMC @F{g}_{j}@")
                families.setdefault((g, j), []).append(f"@I{g}_{i}@")
    for (g, j), children in families.items():
        out += [f"0 @F{g}_{j}@ FAM", f"1 HUSB @I{g + 1}_{2 * j}@", f"1 WIFE @I{g + 1}_{2 * j + 1}@"]
        out += [f"1 CHIL {child}" for child in children]
    return "\n".join([*out, "0 TRLR", ""])


def hostile(generations):
    """Every child is listed in two families: 4 to the power of the generations ways back."""
    return gedcom([1] + [4] * generations, lambda g, i: (0, 1))


def cousins():
    """2,015 people. From the eighth generation on there is no more room, and cousins marry."""
    widths = [2**g for g in range(8)] + [160] * 11

    def parents(g, i):
        if widths[g + 1] == 2 * widths[g]:
            return (i,)
        return (i * 7 % (widths[g + 1] // 2),)

    return gedcom(widths, parents)


class Size(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.case = self.folder / "case"

    def run_kp(self, *args):
        command = [sys.executable, "-B", str(KINSMITH), *args]
        try:
            done = subprocess.run(command, capture_output=True, text=True, timeout=LIMIT, cwd=self.folder)
        except subprocess.TimeoutExpired:
            self.fail(f"{args[-2:]} was still running after {LIMIT} seconds")
        self.assertEqual(done.returncode, 0, done.stderr[-500:])
        return done.stdout

    def brought_in(self, content):
        path = self.folder / "family.ged"
        path.write_text(content, encoding="utf-8")
        self.run_kp("new", str(self.case), "--person", "Ada Quillfeather")
        self.run_kp("--case", str(self.case), "import", str(path))
        self.assertIn('"do"', self.run_kp("--case", str(self.case), "next"))

    def page(self):
        self.run_kp("--case", str(self.case), "page")
        text = (self.case / "site" / "data.js").read_text(encoding="utf-8")
        return json.loads(text[text.index("{") : text.rindex("}") + 1])

    def test_a_small_file_that_repeats_itself_does_not_hang(self):
        self.brought_in(hostile(12))  # 49 people, 16 million ways back
        data = self.page()
        self.assertTrue(data["cut"])
        self.assertLess(len(data["lines"]), T.MAX_LINES + 100)
        self.assertEqual({x["person"] for x in data["lines"]}, {p["id"] for p in data["people"]})
        command = [sys.executable, "-B", str(KINSMITH), "--case", str(self.case), "lines"]
        listed = subprocess.run(command, capture_output=True, text=True, timeout=LIMIT)
        self.assertEqual(len(json.loads(listed.stdout)), len(data["lines"]))
        self.assertIn("Not every line back is listed", listed.stderr)

    def test_a_large_tree_where_cousins_married(self):
        self.brought_in(cousins())
        data = self.page()
        self.assertGreater(len(data["people"]), 2000)
        deepest = max(x["generation"] for x in data["lines"])
        self.assertEqual(deepest, T.MAX_DEPTH)
        self.run_kp("--case", str(self.case), "questions")


def every_line(tree, depth):
    """The plain way, listing every path, to hold the counting against on small trees."""
    above, alive = T.parents(tree), T.living(tree)
    result, queue = [], [(1, (tree["root"],), ())]
    for place, people, trail in queue:
        gaps = [c["id"] for c in trail if not T.settled(c, alive)]
        result.append({"number": place, "generation": len(trail), "person": people[-1]})
        result[-1].update(trail=[c["id"] for c in trail], gaps=gaps)
        if len(trail) == depth:
            continue
        for offset, role in enumerate(T.ROLES):
            for claim in above[people[-1]]:
                if claim["role"] == role and claim["other"] not in people:
                    queue.append((2 * place + offset, (*people, claim["other"]), (*trail, claim)))
    return result


def muddle(seed):
    """A small tree where parents are shared, have rivals, and are proved or not."""
    chance = random.Random(seed)
    people = [{"id": f"P{n}", "name": f"Kin {n}", "aliases": [], "life": "deceased"} for n in range(1, 10)]
    claims = []
    for child in range(1, 8):
        for role in T.ROLES:
            for other in chance.sample(range(child + 1, 10), chance.choice((0, 1, 1, 2))):
                key = f"C{len(claims) + 1}"
                rating = chance.choice(("uncertain", "confirmed", "probable", "rejected"))
                claim = {"id": key, "kind": "parent", "person": f"P{child}", "other": f"P{other}", "role": role}
                claims.append(dict(claim, rating=rating, review=None, summary=key, reason="", evidence=[]))
    return {"root": "P1", "people": people, "sources": [], "claims": claims}


class Counting(unittest.TestCase):
    def test_counting_gives_what_listing_every_way_back_gave(self):
        for seed in range(60):
            tree, depth = muddle(seed), 1 + seed % 6
            every = every_line(tree, depth)
            self.assertEqual(T.lines(tree, depth), every, seed)
            walk = T.Descent(tree, depth)
            first = {}
            for line in every:
                first.setdefault(line["person"], line)
            self.assertEqual(list(walk.nearest.items()), list(first.items()), seed)
            for person in first:
                self.assertEqual(walk.count(person), sum(x["person"] == person for x in every), (seed, person))
            places = {}
            for claim in (c for c in tree["claims"] if c["rating"] != "rejected"):
                places.setdefault(claim["person"], []).append(claim)
            for claims in places.values():  # one place, or both parents of one child
                keys = {c["id"] for c in claims}
                through = [x for x in every if keys & set(x["trail"])]
                expected = len(through), sum(set(x["gaps"]) <= keys for x in through)
                self.assertEqual(plan._worth(claims, walk, None), expected, (seed, sorted(keys)))

    def test_past_the_limit_every_ancestor_keeps_their_nearest_line(self):
        for seed in range(60):
            tree = muddle(seed)
            every, some = every_line(tree, 6), T.lines(tree, 6, limit=3)
            first = {}
            for line in every:
                first.setdefault(line["person"], line)
            self.assertEqual(some[:3], every[:3], seed)
            self.assertEqual(some[3:], [x for p, x in first.items() if p not in {y["person"] for y in every[:3]}], seed)


if __name__ == "__main__":
    unittest.main()
