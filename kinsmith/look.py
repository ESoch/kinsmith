"""Cut a part out of a page image and enlarge it, so that small handwriting can be read."""

import importlib.util
import re
import shutil
import subprocess
from pathlib import Path

from .case import COMMAND, require

LONGEST = 1900  # pixels on the longer side
KINDS = (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp", ".heic", ".gif", ".bmp")


def tool():
    """The first thing on this computer that can cut pictures."""
    for name in ("sips", "magick", "convert"):
        if shutil.which(name):
            return name
    return "pillow" if importlib.util.find_spec("PIL") else None


def _run(*words):
    done = subprocess.run([str(w) for w in words], capture_output=True, text=True)
    require(done.returncode == 0, f"That picture could not be read: {(done.stderr or done.stdout).strip()[:200]}")
    return done.stdout


def size(source):
    """(width, height) of a picture, in pixels."""
    name, unread = tool(), "That picture could not be read"
    require(name, "Nothing here can cut pictures. Install ImageMagick, or Pillow for Python")
    if name == "sips":
        said = _run("sips", "-g", "pixelWidth", "-g", "pixelHeight", source)
        found = re.findall(r"pixel(?:Width|Height): (\d+)", said)
    elif name == "pillow":
        from PIL import Image

        try:
            found = Image.open(source).size
        except OSError:
            found = ()
    else:
        words = ("magick", "identify") if name == "magick" else ("identify",)
        found = _run(*words, "-format", "%w %h\n", f"{source}[0]").split()[:2]
    require(len(found) == 2, unread)
    return int(found[0]), int(found[1])


def _with_sips(source, box, out, longest):
    form = {".png": "png", ".bmp": "bmp"}.get(out.suffix, "jpeg")
    if tuple(box) == (0, 0, 1, 1):
        _run("sips", "-s", "format", form, "-Z", longest, source, "--out", out)
        return
    width, height = size(source)
    left, top, right, bottom = box
    # sips centres the cut when both offsets are zero, so they are never sent as zero.
    down, across = max(1, int(top * height)), max(1, int(left * width))
    part = max(1, int((bottom - top) * height)), max(1, int((right - left) * width))
    _run("sips", "-s", "format", form, "-c", *part, "--cropOffset", down, across, source, "--out", out)
    _run("sips", "-Z", longest, out)


def _with_magick(name, source, box, out, longest):
    left, top, right, bottom = (int(b * n) for b, n in zip(box, size(source) * 2))
    part = f"{max(1, right - left)}x{max(1, bottom - top)}+{left}+{top}"
    colour = ("-type", "TrueColor") if out.suffix == ".bmp" else ()
    _run(name, f"{source}[0]", "-crop", part, "+repage", "-resize", f"{longest}x{longest}", *colour, out)


def _with_pillow(source, box, out, longest):
    from PIL import Image

    try:
        page = Image.open(source).convert("RGB")
    except OSError as error:
        require(False, f"That picture could not be read: {error}")
    left, top, right, bottom = (int(b * n) for b, n in zip(box, page.size * 2))
    part = page.crop((left, top, max(right, left + 1), max(bottom, top + 1)))
    scale = longest / max(part.size)
    part.resize([max(1, round(n * scale)) for n in part.size]).save(out)


def check_box(box):
    left, top, right, bottom = box
    require(
        0 <= left < right <= 1 and 0 <= top < bottom <= 1,
        "Give left, top, right and bottom as fractions of the page, from 0 to 1, such as 0 0.25 0.5 0.5",
    )


def cut(source, box, out, longest=None):
    """Write the part inside `box` (left, top, right, bottom, as fractions of the page) to `out`."""
    check_box(box)
    source, out, name = Path(source), Path(out), tool()
    require(source.is_file(), f"There is no file {source}")
    require(
        source.suffix.lower() != ".pdf",
        f"{source.name} is a PDF, and this enlarges only pictures. {COMMAND} sheet shows a PDF's pages, with --box for "
        "a part, if pdftoppm is installed. Open it with your own tool, one page at a time, if it is not. "
        "If the writing is still too small, look for that page as a picture, or ask the owner to save it as one",
    )
    require(source.suffix.lower() in KINDS, f"{source.name} is not a picture")
    require(name, "Nothing here can cut pictures. Install ImageMagick, or Pillow for Python")
    longest = longest or LONGEST
    if name == "sips":
        _with_sips(source, box, out, longest)
    elif name == "pillow":
        _with_pillow(source, box, out, longest)
    else:
        _with_magick(name, source, box, out, longest)
    return out


def look(case, file, box):
    """Enlarge part of a page and keep the result in the case's work folder."""
    folder = case.folder / "work" / "look"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    source = Path(file).expanduser()
    source = source if source.is_absolute() or source.is_file() else case.folder / source
    part = "-".join(f"{round(b * 100):02d}" for b in box)
    return cut(source, box, folder / f"{source.stem}-{part}.jpg")
