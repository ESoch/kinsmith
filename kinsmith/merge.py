"""Merge a family tree file that was read into the tree of a case."""

import shlex

from . import gedcom, privacy
from . import tree as T
from .case import COMMAND, Refused, fold, require


def was_withdrawn(gone, citation, file):
    """What to say of a family tree file whose source was taken out, and how to cite it again."""
    return (
        f"{gone['id']} was withdrawn: {gone['note']}\nNothing was added. The people and links this file gave are "
        "still in the tree. To cite it again, add it as a source:\n"
        f"  {COMMAND} add source {shlex.quote(citation)} --file {file}\n"
        f'then say what it shows for each link: {COMMAND} add reading C1 SOURCE --where "..." --says "..."'
    )


class Import:
    """Merge a family tree file into the tree. People already on the line are matched, not repeated."""

    def __init__(self, tree, rows, start, add):
        self.tree, self.rows, self.start = tree, rows, start
        self.skipped = list(rows.get("skipped", []))
        self.file = {p["key"]: p for p in rows["people"]}
        near = {tree["root"]}
        for _ in range(2):  # one link outward each time
            pairs = [{c["person"], c.get("other")} - {None} for c in tree["claims"]]
            near = near.union(*(pair for pair in pairs if pair & near))
        require(
            add or all(p["id"] in near for p in tree["people"]),
            "This case already has a tree. Add the file to it with --add",
        )

    def run(self, citation, file, fingerprint):
        tree = self.tree
        source = f"S{T.next_number(tree, 'sources')}"
        again = any(s.get("sha256") == fingerprint for s in tree["sources"])
        tree["sources"].append(dict(id=source, citation=citation, file=file, sha256=fingerprint))
        ids, matched = self._match()
        if again:
            matched = self._match_again(ids)
        added = self._people(ids)
        claims = self._add_claims(ids, source, again)
        self._judge_together(claims)
        leads = self._cite(ids)
        return dict(people=added, matched=matched, claims=len(claims), leads=leads, source=source, skipped=self.skipped)

    def _cite(self, ids):
        """Keep what the file cites as leads, for those who have died and only where it names nobody living."""
        by_id, alive = {p["id"]: p for p in self.tree["people"]}, T.living(self.tree)
        hidden, count, left = privacy.for_brief(self.tree), 0, 0
        for key, person in self.file.items():
            found = [x for x in person.get("cited", []) if hidden.text(x) == x]
            if ids[key] in alive:
                left += bool(person.get("cited"))
            elif found:
                row, had = by_id[ids[key]], by_id[ids[key]].get("cited", [])
                row["cited"] = list(dict.fromkeys([*had, *found]))[: gedcom.MOST_CITED]
                count += len(row["cited"]) - len(had)
        if left:
            who = "1 person" if left == 1 else f"{left} people"
            self.skipped.append(f"Cited sources were not kept for {who} who may be living")
        return count

    def _starting(self):
        root = next(p for p in self.tree["people"] if p["id"] == self.tree["root"])
        if self.start:
            require(self.start in self.file, f"There is no person {self.start} in the file")
            return self.start
        names = {fold(n) for n in (root["name"], *root["aliases"])}
        found = [k for k, p in self.file.items() if names & {fold(n) for n in (p["name"], *p["aliases"])}]
        if len(found) != 1:
            shown = found or list(self.file)[:10]
            choices = ", ".join(f"{k} {self.file[k]['name']}".strip() for k in shown)
            raise Refused(f"Say which person in the file is {root['name']} with --as KEY. Choices: {choices}")
        return found[0]

    def _match(self):
        """File keys already in the tree: the starting person, then parents of the same name up each line."""
        first = self._starting()
        ids = {first: self.tree["root"]}
        names = {p["id"]: fold(p["name"]) for p in self.tree["people"]}
        above = T.parents(self.tree)
        links = [c for c in self.rows["claims"] if c["kind"] == "parent"]
        queue = [first]
        for child in queue:
            for link in links:
                key = link.get("other")
                if link.get("person") != child or key not in self.file or key in ids:
                    continue
                for claim in above.get(ids[child], []):
                    if claim["role"] == link.get("role") and names[claim["other"]] == fold(self.file[key]["name"]):
                        ids[key] = claim["other"]
                        queue.append(key)
                        break
        return ids, len(ids)

    def _match_again(self, ids):
        """The same file once more: whoever it added before, off the direct line too, is not added again."""
        taken = set(ids.values())
        for key, person in self.file.items():
            name = fold(person.get("name", "").strip() or "Name not given")
            for row in self.tree["people"]:
                names = {fold(n) for n in (row["name"], *row["aliases"], *row.get("was", []))}
                dates = all(row.get(f, "") == person.get(f, "") for f in ("born", "died"))
                if key not in ids and row["id"] not in taken and name in names and dates:
                    ids[key] = row["id"]
                    taken.add(row["id"])
        return len(ids)

    def _people(self, ids):
        by_id = {p["id"]: p for p in self.tree["people"]}
        for key, known in ids.items():
            self._fill(by_id[known], self.file[key])
        number = T.next_number(self.tree, "people") - 1
        added = 0
        for key, person in self.file.items():
            if key in ids:
                continue
            number, added = number + 1, added + 1
            ids[key] = f"P{number}"
            row = dict(id=ids[key], name=person.get("name", "").strip() or "Name not given", aliases=[], life="unknown")
            self._fill(row, person)
            self.tree["people"].append(row)
        return added

    @staticmethod
    def _fill(row, person):
        """Take what the file knows without overwriting what the case already says."""
        for field in ("born", "died"):
            if person.get(field) and not row.get(field):
                row[field] = person[field]
        if row["life"] == "unknown" and person.get("life") in T.LIFE:
            row["life"] = person["life"]
        for name in (person.get("name", ""), *person.get("aliases", [])):
            if name.strip() and fold(name) not in {fold(n) for n in (row["name"], *row["aliases"])}:
                row["aliases"].append(name.strip())

    def _add_claims(self, ids, source, again):
        alive = T.living(self.tree)
        same = ("kind", "person", "other", "role", "event", "date", "place")
        seen = {tuple(c.get(f) or "" for f in same) for c in self.tree["claims"] if again or c["rating"] != "rejected"}
        number = T.next_number(self.tree, "claims") - 1
        added = []
        for said in self.rows["claims"]:
            row = self._claim(said, ids)
            if not row:
                self.skipped.append(f"Left out a link that does not join two people: {said.get('summary', '')}")
                continue
            key = tuple(row.get(f) or "" for f in same)
            if key in seen:
                continue
            seen.add(key)
            number += 1
            reading = dict(source=source, where="the family tree file", says=row["summary"])
            reading.update(stance="supports", access="testimony")
            rating = "family" if row["kind"] == "parent" and row["person"] in alive else "uncertain"
            row.update(id=f"C{number}", rating=rating, review=None, reason="", evidence=[reading])
            self.tree["claims"].append(row)
            added.append(row)
        return added

    @staticmethod
    def _claim(said, ids):
        kind, person, other = said.get("kind"), ids.get(said.get("person")), ids.get(said.get("other"))
        if kind not in T.KINDS or not person:
            return None
        if kind != "fact" and (not other or other == person):
            return None
        if kind == "parent" and said.get("role") not in T.ROLES:
            return None
        row = dict(kind=kind, person=person, summary=said.get("summary", "").strip() or f"A {kind} in the file")
        if kind != "fact":
            row["other"] = other
        if kind == "parent":
            row["role"] = said["role"]
        else:
            row.update({f: said[f] for f in ("date", "place") if said.get(f)})
        if kind == "fact" and said.get("event"):
            row["event"] = said["event"] if said["event"] in T.EVENTS else "other"
        return row

    def _judge_together(self, claims):
        """Facts and marriages are read along with the question about that person's parents."""
        alive = T.living(self.tree)
        above = T.parents(self.tree)
        nearest = T.Descent(self.tree).nearest
        asked_above = {person for person, line in nearest.items() if line["generation"] < T.MAX_DEPTH}
        for row in claims:
            if row["kind"] == "parent":
                continue
            for person in (row["person"], row.get("other")):
                links = above.get(person, [])
                roles = [c["role"] for c in links] or (["father"] if person in asked_above else [])
                if roles and not alive & {person, *(c["other"] for c in links)}:
                    row["with"] = f"{person}-{min(roles)}"
                    break
