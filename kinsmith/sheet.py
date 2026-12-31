"""Many pages on one picture, so that the right page of a long book is found by leafing through it.

Nothing here becomes a source. A page fetched from a site passes the same checks as `save`, and is kept in the
case's work folder, so that a second look asks the site nothing.
"""

import os
import re
import shlex
import shutil
import statistics
import struct
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from . import fetch, look
from .case import COMMAND, Refused, digest, no_link, require

WIDE, HIGH = 1920, 2100  # large enough to read a heading, small enough for an agent to be shown it whole
LABEL, GAP = 40, 6
MOST, MOST_FETCHED = 120, 30  # pages in one call
PAGES = (*look.KINDS, ".pdf")
# Letters three wide and five high, one octal digit for each row, for the names on the tiles.
FONT = dict(
    zip(
        "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ-_.? ",
        "75557 26227 71747 71717 55711 74717 74757 71111 75757 75717 25755 65656 34443 65556 74747 74744 34553 "
        "55755 72227 11152 55655 44447 57755 65555 25552 65644 25563 65655 34216 72222 55557 55552 55775 55255 "
        "55222 71247 00700 00007 00002 61202 00000".split(),
    )
)
# Blue, green, red: the order a BMP keeps them in.
BLACK, WHITE, GREY, RED = bytes(3), bytes((255, 255, 255)), bytes((96, 96, 96)), bytes((30, 30, 200))


def read_bmp(path):
    """(width, height, pixels from the top, three bytes each) of an uncompressed picture."""
    data = Path(path).read_bytes()
    require(data[:2] == b"BM", "That picture could not be read")
    start = struct.unpack_from("<I", data, 10)[0]
    width, height = struct.unpack_from("<ii", data, 18)
    step = struct.unpack_from("<H", data, 28)[0] // 8
    require(step in (3, 4), "That picture could not be read")
    stride = (width * step + 3) // 4 * 4
    rows = [data[at : at + width * step] for at in range(start, start + abs(height) * stride, stride)]
    if step == 4:
        for number, row in enumerate(rows):
            plain = bytearray(width * 3)
            plain[0::3], plain[1::3], plain[2::3] = row[0::4], row[1::4], row[2::4]
            rows[number] = plain
    return width, abs(height), b"".join(rows[::-1] if height > 0 else rows)


def _write_bmp(path, width, height, pixels):
    pad = bytes(-width * 3 % 4)
    body = b"".join(pixels[at : at + width * 3] + pad for at in range(0, height * width * 3, width * 3))
    head = struct.pack("<2sIHHI", b"BM", 54 + len(body), 0, 0, 54)
    path.write_bytes(head + struct.pack("<IiiHHIIiiII", 40, width, -height, 1, 24, 0, len(body), 0, 0, 0, 0) + body)


def _numbers(spec, most):
    """The pages that `7`, `20-60`, `1-800/20` or a list of these stand for, in the order given."""
    ranges = []
    for part in spec.split(","):
        found = re.fullmatch(r"(\d+)(?:-(\d+)(?:/(\d+))?)?", part.strip())
        first, last, step = (int(found[1]), int(found[2] or found[1]), int(found[3] or 1)) if found else (1, 0, 0)
        require(
            first <= last and step,
            "Give --pages as 7, 20-60, 1-800/20 for every twentieth, or a list such as 7,20-30",
        )
        ranges.append(range(first, last + 1, step))
    first, last = min(r[0] for r in ranges), max(r[-1] for r in ranges)
    _no_more(sum(map(len, ranges)), most, f"{first}-{last}/{(last - first) // most + 1}")
    return list(dict.fromkeys(number for pages in ranges for number in pages))


def _no_more(count, most, instead):
    require(count <= most, f"That is {count} pages. One call shows at most {most}: give --pages, such as {instead}")


def _pdf_pages(path):
    require(
        shutil.which("pdftoppm") and shutil.which("pdfinfo"),
        f"{path.name} is a PDF, and nothing here turns its pages into pictures (pdftoppm, from Poppler, would). "
        "Open it with your own tool, one page at a time, or ask the owner to save the pages as pictures",
    )
    done = subprocess.run(["pdfinfo", str(path)], capture_output=True, text=True, errors="replace")
    found = re.search(r"^Pages:\s+(\d+)", done.stdout, re.M)
    require(done.returncode == 0 and found, f"{path.name} could not be read as a PDF")
    return int(found[1])


def _files(case, names, spec):
    """[(label, file, page of a PDF, why it is not there)] for pictures, folders of them, or one PDF."""
    paths = []
    for name in names:
        path = Path(name).expanduser()
        path = path if path.is_absolute() or path.exists() else case.folder / path
        if path.is_dir():
            inside = [p for p in path.iterdir() if p.suffix.lower() in PAGES and p.is_file()]
            require(inside, f"There are no pictures or PDFs in {path}")
            paths += sorted(inside, key=lambda p: [(len(n), n) for n in re.split(r"(\d+)", p.name)])
        else:
            require(path.is_file(), f"There is no file {path}")
            paths.append(path)
    if len(names) == 1 and Path(names[0]).suffix.lower() == ".pdf" and paths[0].is_file():
        count = _pdf_pages(paths[0])
        if spec is None:
            _no_more(count, MOST, f"1-{count}/{(count - 1) // MOST + 1}")
        wanted = range(1, count + 1) if spec is None else _numbers(spec, MOST)
        short = f"the PDF has {count} pages"
        return [(str(n), paths[0], n, None) if 0 < n <= count else (str(n), None, None, short) for n in wanted]
    if spec is None:
        _no_more(len(paths), MOST, f"1-{len(paths)}/{(len(paths) - 1) // MOST + 1}")
        return [(p.stem, p, 1, None) for p in paths]
    numbered, width = {}, 0
    for path in paths:  # the number of a scan is the last one in its name
        digits = re.findall(r"\d+", path.stem)
        if digits:
            numbered.setdefault(int(digits[-1]), []).append(path)
            width = max(width, len(digits[-1]))
    if not numbered:
        numbered = {place: [path] for place, path in enumerate(paths, 1)}
    found = []
    for number in _numbers(spec, MOST):
        found += [(p.stem, p, 1, None) for p in numbered.get(number, [])]
        if number not in numbered:
            found.append((str(number).zfill(width), None, None, "there is no file with that number"))
    return found


def _fetched(case, board, address, spec, opener):
    """The same for an address with a running number, by the rules `save` keeps."""
    slot = re.search(r"\{(n+)\}", address)
    require(
        bool(slot) == (spec is not None),
        "Put {n} in the address where the page number is ({nnnn} for 0001), and say which with --pages, such as 1-20",
    )
    wanted = [1] if spec is None else _numbers(spec, MOST_FETCHED)
    visit = fetch.visit(case, board, opener)
    kept = _folder(case) / "pages"
    kept.mkdir(mode=0o700, exist_ok=True)
    found, stopped = [], False
    for number in wanted:
        label = str(number).zfill(len(slot[1])) if slot else "1"
        url = address[: slot.start()] + label + address[slot.end() :] if slot else address
        name = digest(url)[:20]
        had = next(kept.glob(name + ".*"), None)
        if not had and stopped:
            found.append((label, None, None, "not asked for, after the refusal or failure above"))
            continue
        if not had:
            try:
                body = visit.fetch(url)[2]
                suffix = fetch.signature(body)
                require(suffix, "the answer was not a picture or a PDF")
            except Refused as error:
                found.append((label, None, None, str(error)))
                stopped = visit.status not in (200, 404, 410)
                continue
            part = kept / f"part-{name}"  # a run that is cut off leaves no half a page under the real name
            part.write_bytes(body)
            part.chmod(0o600)
            had = part.replace(kept / (name + suffix))
        found.append((label, had, 1, None))
    return found


def _folder(case):
    folder = no_link(case.folder / "work" / "sheet")
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    return folder


def _measured(item, temp, number):
    """(label, picture, (width, height), why not). A page of a PDF is drawn first."""
    label, path, page, why = item
    if not path:
        return label, None, None, why
    try:
        if path.suffix.lower() == ".pdf":
            _pdf_pages(path)
            drawn = temp / f"page-{number}"
            words = ["pdftoppm", "-f", str(page), "-l", str(page), "-singlefile", "-jpeg", "-scale-to", "2000"]
            done = subprocess.run([*words, str(path.resolve()), str(drawn)], capture_output=True)
            path = Path(f"{drawn}.jpg")
            require(done.returncode == 0 and path.is_file(), "that page of the PDF could not be read")
        return label, path, look.size(path), None
    except Refused as error:
        return label, None, None, str(error)


def _write_text(canvas, width, left, top, words):
    scale = 6
    for place, letter in enumerate(words):
        for row, bits in enumerate(FONT.get(letter, FONT["?"])):
            for column in range(3):
                if int(bits) & (4 >> column):
                    at = left + (place * 4 + column) * scale
                    for y in range(top + row * scale, top + (row + 1) * scale):
                        canvas[(y * width + at) * 3 : (y * width + at + scale) * 3] = WHITE * scale


def _compose(tiles, across, cell, box, temp, out):
    """Put `tiles`, row by row, on one picture. A page that is not there is striped all over."""
    wide, high = cell
    width = across * (wide + GAP)
    height = -(-len(tiles) // across) * (LABEL + high + GAP)
    canvas = bytearray(GREY * (width * height))

    def fill(left, top, part, row):
        canvas[(top * width + left) * 3 : (top * width + left) * 3 + len(row)] = row

    for place, (label, path, shown, _) in enumerate(tiles):
        left = place % across * (wide + GAP)
        top = place // across * (LABEL + high + GAP)
        for y in range(top, top + LABEL):
            fill(left, y, wide, BLACK * wide)
        name = label.upper() if path else f"{label.upper()} NOT HAD"
        _write_text(canvas, width, left + 6, top + 5, name[-max(1, (wide - 6) // 24) :])
        top += LABEL
        if not path:
            stripes = (RED * 30 + WHITE * 30) * (wide // 60 + 2)
            for y in range(high):
                fill(left, top + y, wide, stripes[y % 60 * 3 : (y % 60 + wide) * 3])
            continue
        part = (box[2] - box[0]) * shown[0], (box[3] - box[1]) * shown[1]
        longest = max(1, int(max(part) * min(wide / part[0], high / part[1])))
        across_px, down_px, pixels = read_bmp(look.cut(path, box, temp / f"tile-{place}.bmp", longest=longest))
        keep = min(across_px, wide)
        for y in range(min(down_px, high)):
            start = y * across_px * 3
            fill(left + (wide - keep) // 2, top + y, keep, pixels[start : start + keep * 3])
    _write_bmp(temp / "sheet.bmp", width, height, canvas)
    look.cut(temp / "sheet.bmp", (0, 0, 1, 1), out, longest=max(width, height))


def _missing(tiles):
    """One line for each reason, with every page it goes for."""
    reasons = {}
    for label, path, _, why in tiles:
        if not path:
            reasons.setdefault(why.split(". ")[0], []).append(label)
    return [f"  {', '.join(labels)}: {why}" for why, labels in reasons.items()]


def _repeated(tiles):
    """A site may answer a number past its last page with a stand-in picture, which looks like a page."""
    same = {}
    for label, path, _, _ in tiles:
        if path:
            same.setdefault(digest(path.read_bytes()), []).append(label)
    why = "the same picture, byte for byte. A site may send one for a page it does not have"
    return [f"{', '.join(labels)}: {why}" for labels in same.values() if len(labels) > 1]


def sheet(case, board, what, pages=None, box=(0, 0, 1, 1), across=None, opener=None):
    """Tile the same part of many pages. Returns what was made, what is missing and how to keep one page."""
    look.check_box(box)
    require(look.tool(), "Nothing here can cut pictures. Install ImageMagick, or Pillow for Python")
    require(across is None or 1 <= across <= 8, "--across is from 1 to 8")
    address = what[0] if re.match(r"https?://", what[0], re.I) else None
    require(not address or len(what) == 1, "Give one address, or files")
    items = _fetched(case, board, address, pages, opener) if address else _files(case, what, pages)
    folder = _folder(case)
    stem = urlsplit(address).hostname if address else Path(what[0]).stem
    key = digest([what, pages, list(box), across])[:6]
    with TemporaryDirectory() as temp, ThreadPoolExecutor(min(8, os.cpu_count() or 2)) as pool:
        temp = Path(temp)
        tiles = list(pool.map(_measured, items, [temp] * len(items), range(len(items))))
        shapes = [(s[0] * (box[2] - box[0])) / (s[1] * (box[3] - box[1])) for _, path, s, _ in tiles if path]
        require(shapes, "None of those pages could be had. " + next((why for *_, why in tiles if why), ""))
        shape = statistics.median(shapes)
        across = min(across or (2 if shape > 1.6 else 4), len(tiles))
        wide = WIDE // across - GAP
        high = min(HIGH - LABEL - GAP, max(1, round(wide / shape)))
        wide = min(wide, max(240, round(high * shape)))
        each = across * max(1, HIGH // (LABEL + high + GAP))
        said = []
        for number, start in enumerate(range(0, len(tiles), each), 1):
            chosen = tiles[start : start + each]
            out = folder / f"{stem[:40]}-{key}-{number}.jpg"
            _compose(chosen, across, (wide, high), box, temp, out)
            names = ", ".join(label if path else f"{label} (NOT HAD)" for label, path, _, _ in chosen)
            said.append(f"{out}: {names}")
        repeated = _repeated(tiles)  # while the drawn pages of a PDF are still there
    said.append(
        "Open each picture. Pages run left to right, then down. To read surnames, give --box round the column of names."
    )
    said += repeated
    missing = _missing(tiles)
    if missing:
        said += ["NOT HAD (striped on the picture; these are not empty pages):", *missing]
    if address:
        keep = f'save that page: {COMMAND} save {shlex.quote(address)} --citation "WHAT IT IS"'
        keep += ", its number in place of the braces" if "{" in address else ""
    else:
        keep = f'put that one file in documents/ and run: {COMMAND} add source "WHAT IT IS" --file documents/NAME'
    said.append(f"None of this is a source yet. To cite one, {keep}")
    return "\n".join(said)
