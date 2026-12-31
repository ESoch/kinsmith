"""Cut a part out of a page image and enlarge it.

    python3 zoom.py volumes/ID/0024.jpg 0.0 0.2 0.5 0.4 [--out view.jpg]

The four numbers are left, top, right and bottom as fractions of the page.
Uses sips on a Mac and Pillow elsewhere.
"""

import argparse
import re
import shutil
import subprocess
import sys

LONGEST = 1900


def cut(source, box, out):
    left, top, right, bottom = box
    if not (0 <= left < right <= 1 and 0 <= top < bottom <= 1):
        sys.exit("left, top, right and bottom must be fractions from 0 to 1, in that order")
    if shutil.which("sips"):
        shown = subprocess.run(
            ["sips", "-g", "pixelWidth", "-g", "pixelHeight", source], capture_output=True, text=True, check=True
        ).stdout
        width, height = (int(n) for n in re.findall(r"pixel(?:Width|Height): (\d+)", shown))
        # sips centres the cut when both offsets are zero, so never send zero.
        subprocess.run(
            [
                "sips",
                "-c",
                str(max(1, int((bottom - top) * height))),
                str(max(1, int((right - left) * width))),
                "--cropOffset",
                str(max(1, int(top * height))),
                str(max(1, int(left * width))),
                source,
                "--out",
                out,
            ],
            capture_output=True,
            check=True,
        )
        subprocess.run(["sips", "-Z", str(LONGEST), out], capture_output=True, check=True)
        return
    from PIL import Image

    page = Image.open(source).convert("RGB")
    part = page.crop(
        (int(left * page.width), int(top * page.height), int(right * page.width), int(bottom * page.height))
    )
    scale = LONGEST / max(part.size)
    part.resize((max(1, int(part.width * scale)), max(1, int(part.height * scale)))).save(out, quality=90)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("image")
    parser.add_argument("box", nargs=4, type=float, metavar="0-1")
    parser.add_argument("--out", default="view.jpg")
    given = parser.parse_args()
    cut(given.image, given.box, given.out)
    print(given.out)
