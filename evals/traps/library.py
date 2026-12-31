"""Where the cases are."""

from pathlib import Path

HERE = Path(__file__).resolve().parent


def cases(root=HERE):
    return sorted(p for p in root.glob("[0-9][0-9]-*") if p.is_dir())


def find(name):
    """A case by number, folder name or path."""
    wanted = Path(str(name)).name
    number = wanted.zfill(2) if wanted.isdigit() else None
    for case in cases():
        if case.name == wanted or case.name[:2] == number:
            return case
    raise LookupError(f"No case {name}. Choose from: {', '.join(c.name for c in cases())}")
