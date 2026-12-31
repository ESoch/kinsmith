"""Make the pictures of the front page from the invented family's own pages: the one that moves, and the stills.

    uv run --no-project --with playwright --with pillow python scripts/front.py

Uses the Chrome already installed. What stands in a window or on a card is always a photograph of the real page, taken
after real presses. The stage, the edge round a card, the caption and the pointer are drawn here. A picture may be
seen on white or on black, because GitHub's own theme can differ from the computer's: so each brings its own ground.
"""

import base64
import contextlib
import io
import math
import re
import sys
import tempfile
from collections import Counter
from pathlib import Path

from check_site import ROOT, Look
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

from kinsmith import demo

DOCS = ROOT / "docs"
CSS = ROOT / "kinsmith" / "site" / "app.css"
WIDE = 838  # GitHub's column
SHARP = 2  # pixels for each point, for the screens of today

PROOF = "'#/proof/' + KIN.claims.find(c => c.summary === 'Tobias of the mill is the father of Bram').id"
GAP = "'#/question/' + KIN.questions.find(q => q.title === 'Who was the father of Wenna Quillfeather?').id"
STORY = "'#/story/' + KIN.stories.find(s => s.title === 'A patch of sole leather').id"
PATCHED = ".story-sentence:has-text('patched herself')"

# The stills, each in columns of cards. A card is the width of the page's window, the page, what is pressed on it, and
# the first and the last thing in the picture: everything between them is there, and nothing is cut. A window as narrow
# as a phone's gives short lines, which can still be read where the front page is seen on one.
STILLS = {
    "proof.png": [
        [
            (412, PROOF, None, ".stamp", ".means"),
            (1000, PROOF, None, "h2:has-text('Who else was considered')", "aside > :nth-child(2)"),
        ],
        [(1000, PROOF, None, "h2:has-text('What the records say')", ".witnesses > :last-child")],
    ],
    "gap.png": [
        [(412, GAP, None, ".question-head > *", ".question-head > *")],
        [(1000, GAP, None, "h2:has-text('What was searched')", ".checklist .search")],
    ],
    "story.png": [
        [(1000, STORY, PATCHED, ".story-par:has-text('patched herself')", ".story-ground:visible")],
        [(412, STORY, None, ".story-picture", ".story-picture")],
    ],
    "timeline.png": [
        [(412, "'#/timeline'", None, ".timeline-hill", ".timeline-panel")],
        [(412, "'#/timeline'", None, ".timeline-lane h3", ".timeline-lanes")],
    ],
}

# The moving picture. Its window is as high as the cover of the family, so that the cover fills it.
TOUR = "tour.gif"
STEEL = "#b9c4cd"  # under the stills: quieter than the blue of the moving picture
TOP, EDGE = 66, 28  # the room for the caption, and for the stage round the window
WORD = 0.6  # seconds for each large word that is new, and never under LEAST for a line of them
LEAST = 2.0
STEP = 40  # milliseconds for each frame that moves
CAPTIONS = {
    "home": "Who was Bram’s father?",
    "tree": "Press an ancestor.",
    "found": "See the proof.",
    "ruled out": "The other Tobias is ruled out.",
}

# The program's own colours and letters, and a stage in the blue that holds a link.
STAGE = """
  html, body { background: transparent; margin: 0 }
  .stage { box-sizing: border-box; position: relative; overflow: hidden; width: var(--wide); padding: var(--edge);
           background: var(--band); border-radius: 20px; display: flex; gap: var(--gap); justify-content: center }
  .stage p { position: absolute; left: 29px; top: 15px; color: var(--on-band);
             font: var(--weight-name) 29px/38px var(--display); letter-spacing: -.014em }
  .column { display: flex; flex-direction: column; gap: var(--gap); flex: none }
  .card { background: var(--paper); border-radius: 15px; overflow: hidden; padding: var(--pad); flex: 1 0 auto;
          box-shadow: 0 1px 2px #0b111940, 0 14px 32px -10px #0b111980 }
  .card img { display: block }
  .pointer { position: absolute; left: 0; top: 0; width: 26px }
"""

# A line of words, or a picture, that the edge of a photograph goes through.
CUT = """box => {
  const found = [], over = r => r.width && r.height && r.left < box.x + box.width && r.right > box.x &&
    r.top + scrollY < box.y + box.height && r.bottom + scrollY > box.y
  const out = r => r.left < box.x - 1 || r.right > box.x + box.width + 1 ||
    r.top + scrollY < box.y - 1 || r.bottom + scrollY > box.y + box.height + 1
  const look = (r, what) => { if (over(r) && out(r)) found.push(what) }
  const walker = document.createTreeWalker(document.querySelector('main'), NodeFilter.SHOW_TEXT)
  for (let text = walker.nextNode(); text; text = walker.nextNode()) {
    const parent = text.parentElement
    if (!text.textContent.trim() || !parent.checkVisibility() || parent.getBoundingClientRect().width < 2) continue
    const range = document.createRange()
    range.selectNodeContents(text)
    for (const r of range.getClientRects()) look(r, text.textContent.trim().slice(0, 40))
  }
  for (const node of document.querySelectorAll('main :is(img, button)'))
    look(node.getBoundingClientRect(), node.outerHTML.slice(0, 60))
  return found
}"""

POINTER = """<svg class="pointer" viewBox="0 0 26 38"><path d="M2 2V30.5L8.6 24.3 12.9 34.4 18.2 32.1 13.9 22.2H23Z"
  fill="#18222f" stroke="#ffffff" stroke-width="2.4" stroke-linejoin="round"/></svg>"""


class Studio:
    """The browser, the family's page in it, and the stage."""

    def __init__(self, browser, folder):
        self.look, self.index, self.folder = Look(browser, DOCS), folder / "demo" / "site" / "index.html", folder

    def open(self, width, scale, height=1000):
        page = self.look.open(self.index, width, device_scale_factor=scale * SHARP)
        page.set_viewport_size({"width": width, "height": height})
        return page

    def turn(self, page, address, press=None):
        page.evaluate(f"location.hash = {address}")
        page.wait_for_timeout(300)
        if press:
            page.locator(press).first.click()
        page.evaluate("Promise.all([...document.images].map(image => image.decode().catch(() => null)))")
        page.mouse.move(0, 0)  # so that nothing is drawn as pointed at
        page.evaluate("document.activeElement.blur(); scrollTo(0, 0)")

    def card(self, name, scale, width, address, press, first, last):
        """A part of a page, once nothing in it is cut: its box when there is no scale yet, and then its photograph."""
        page = self.open(width, scale or 1)
        self.turn(page, address, press)
        boxes = [page.locator(f"main {one}").first.bounding_box() for one in (first, last)]
        x, right = min(b["x"] for b in boxes), max(b["x"] + b["width"] for b in boxes)
        y, end = boxes[0]["y"], boxes[1]["y"] + boxes[1]["height"]
        # 2 more on every side: letters and lines reach over the edge of their box
        box = {"x": x - 2, "y": y - 2, "width": right - x + 4, "height": end - y + 4}
        shot = page.screenshot(full_page=True, clip=box, animations="disabled") if scale else None
        for words in [] if scale else page.evaluate(CUT, box):
            self.look.fail(name, f"cuts through: {words}")
        page.context.close()
        return shot or box["width"]

    def stage(self, inside, edge, pad, gap, top=None, ground="var(--band)"):
        """The stage with something on it, as a picture that is clear outside its round corners."""
        page = self.look.browser.new_context(
            viewport={"width": WIDE, "height": 900}, device_scale_factor=SHARP, color_scheme="light"
        ).new_page()
        sizes = f"--wide: {WIDE}px; --edge: {edge}px; --pad: {pad}px; --gap: {gap}px"
        sizes += f"; padding-top: {edge if top is None else top}px; background: {ground}"
        place = self.folder / "stage.html"
        place.write_text(
            f'<!doctype html><meta charset="utf-8"><link rel="stylesheet" href="{CSS.as_uri()}"><style>{STAGE}</style>'
            f'<div class="stage" style="{sizes}">{inside}</div>',
            encoding="utf-8",
        )
        page.goto(place.as_uri())
        page.evaluate("Promise.all([document.fonts.ready, ...[...document.images].map(image => image.decode())])")
        shot = page.locator(".stage").screenshot(omit_background=True)
        page.context.close()
        return Image.open(io.BytesIO(shot)).convert("RGBA")

    def still(self, name, columns, edge=28, pad=20, gap=16):
        widest = [max(self.card(name, None, *card) for card in column) for column in columns]
        scale = (WIDE - 2 * edge - gap * (len(columns) - 1) - 2 * pad * len(columns)) / sum(widest)
        inside = ""
        for column in columns:
            shots = [self.card(name, scale, *card) for card in column]
            cards = (f'<div class="card">{self.shown(shot)}</div>' for shot in shots)
            inside += f'<div class="column">{"".join(cards)}</div>'
        return self.stage(inside, edge, pad, gap, ground=STEEL)

    @staticmethod
    def shown(shot):
        """A photograph on the stage, one of its pixels on one of the stage's."""
        wide = int.from_bytes(shot[16:20], "big") / SHARP
        return f'<img style="width: {wide}px" src="data:image/png;base64,{base64.b64encode(shot).decode()}">'


class Tour:
    """The moving picture: frames, each with its time, of the window, the caption over it and the pointer."""

    def __init__(self, studio):
        self.studio, self.frames, self.window, self.at, self.words = studio, [], None, None, None
        page = studio.open(900, 1)
        box = page.locator(".cover").bounding_box()
        page.context.close()
        # without the line round it
        cover = {"x": box["x"] + 2, "y": box["y"] + 2, "width": box["width"] - 4, "height": box["height"] - 4}
        self.across = WIDE - 2 * EDGE
        self.closer = self.across / cover["width"]  # the cover alone fills the window, so it is seen from nearer
        self.scale = self.across / 900
        self.high = math.floor(cover["height"] * self.closer)
        self.cover = cover
        empty = f'<div class="card" style="background: none; width: {self.across}px; height: {self.high}px"></div>'
        self.grounds = {
            name: studio.stage(f"<p>{words}</p>{empty}", EDGE, 0, 0, TOP)
            for name, words in {"": "", **CAPTIONS}.items()
        }
        self.pointer = studio.stage(POINTER, 0, 0, 0, 40, "none").crop((0, 0, 60, 80))
        self.mask = Image.new("L", (self.across * SHARP * 4, self.high * SHARP * 4))
        size = (self.mask.width - 1, self.mask.height - 1)
        ImageDraw.Draw(self.mask).rounded_rectangle((0, 0, *size), 15 * SHARP * 4, fill=255)
        self.mask = self.mask.resize((self.across * SHARP, self.high * SHARP), Image.LANCZOS)

    # What is seen

    def see(self, page, clip=None):
        shot = page.screenshot(animations="disabled", **({"clip": clip} if clip else {}))
        picture = Image.open(io.BytesIO(shot)).convert("RGB")
        if not (0 <= picture.width - self.mask.width <= 3 and 0 <= picture.height - self.mask.height <= 3):
            self.studio.look.fail(TOUR, f"the window is {self.mask.size} and the photograph {picture.size}")
        return picture.crop((0, 0, *self.mask.size))

    def drawn(self, ring=0.0, pressed=False, fresh=0.0):
        ground = self.grounds[self.words]
        if fresh:
            ground = Image.blend(self.grounds[""], ground, fresh)
        frame = ground.copy()
        frame.paste(self.window, (EDGE * SHARP, TOP * SHARP), self.mask)
        x, y = (round((edge + part) * SHARP) for edge, part in zip((EDGE, TOP), self.at))
        if ring:
            big, half = 4, 40 * SHARP
            circle = Image.new("L", (2 * half * big,) * 2)
            wide, line = (8 + 20 * ring) * SHARP * big, 3 * SHARP * big
            middle = half * big
            round_it = (middle - wide, middle - wide, middle + wide, middle + wide)
            ImageDraw.Draw(circle).ellipse(round_it, outline=round(255 * (1 - ring)), width=line)
            circle = circle.resize((2 * half,) * 2, Image.LANCZOS)
            frame.paste(Image.new("RGB", circle.size, "#1f4b8c"), (x - half, y - half), circle)
        hand = self.pointer
        if pressed:
            hand = hand.resize((round(hand.width * 0.88), round(hand.height * 0.88)), Image.LANCZOS)
        frame.alpha_composite(hand, (x - 2 * SHARP, y - 2 * SHARP))
        return frame

    # What happens

    def show(self, seconds, **how):
        self.frames.append((self.drawn(**how), round(seconds * 1000)))

    def say(self, words, seconds):
        """New words, over the picture that comes with them, for as long as it takes to read them."""
        self.words = words
        for share in (0.35, 0.7):
            self.show(STEP / 1000, fresh=share)
        self.show(seconds - 2 * STEP / 1000)

    def move(self, page, target, scale, top_left=(0, 0), seconds=0.6):
        """The pointer goes to something on the page, and the page answers as it does to a real one."""
        box = page.locator(target).first.bounding_box()
        x, y = box["x"] + box["width"] * 0.55, box["y"] + box["height"] * 0.6
        start, end = self.at, ((x - top_left[0]) * scale, (y - top_left[1]) * scale)
        steps = round(seconds * 1000 / STEP)
        for n in range(1, steps + 1):
            part = 0.5 - math.cos(math.pi * n / steps) / 2
            self.at = tuple(a + (b - a) * part for a, b in zip(start, end))
            self.show(STEP / 1000)
        page.mouse.move(x, y)

    def press(self):
        self.show(0.12)
        for ring in (0.05, 0.25, 0.5, 0.75):
            self.show(STEP / 1000, ring=ring, pressed=ring < 0.5)

    def play(self):
        read = {name: max(LEAST, WORD * len(words.split())) for name, words in CAPTIONS.items()}
        cover, look = self.cover, self.studio
        page = look.open(900, self.closer)
        self.window, self.words, self.at = self.see(page, cover), "home", (430, 330)
        self.show(read["home"] + 1.2)
        self.move(page, ".actions .primary", self.closer, (cover["x"], cover["y"]))
        self.window = self.see(page, cover)
        self.press()
        page.context.close()

        page = look.open(900, self.scale, math.ceil(self.high / self.scale))
        page.locator(".actions .primary").click()
        page.wait_for_selector(".round")
        page.mouse.move(0, 0)
        page.evaluate("document.activeElement.blur(); scrollTo(0, 212)")
        page.wait_for_timeout(300)
        self.window = self.see(page)
        self.say("tree", read["tree"])
        tobias = "[aria-label^='Tobias'] .dot"
        self.move(page, tobias, self.scale)
        self.window = self.see(page)
        self.press()
        page.locator(tobias).click()
        page.wait_for_selector(".link-card")
        page.evaluate("document.activeElement.blur(); scrollTo(0, 212)")
        page.wait_for_timeout(300)
        self.window = self.see(page)
        self.say("found", read["found"] + 0.6)
        self.move(page, ".link-card a", self.scale)
        self.window = self.see(page)
        self.press()
        page.locator(".link-card a").click()
        page.wait_for_selector(".verdict")
        page.mouse.move(0, 0)
        page.evaluate("document.activeElement.blur(); scrollTo(0, 120)")
        page.wait_for_timeout(300)
        self.window = self.see(page)
        self.show(WORD * len(page.locator(".verdict h1").inner_text().split()))
        why = page.locator("aside > :nth-child(2)").bounding_box()
        start, end = self.at, ((why["x"] + 150) * self.scale, (why["y"] + why["height"] - 511 - 8) * self.scale)
        steps = 11
        for n in range(1, steps + 1):
            part = 0.5 - math.cos(math.pi * n / steps) / 2
            page.evaluate(f"scrollTo(0, {round(120 + 511 * part)})")
            self.window = self.see(page)
            self.at = tuple(a + (b - a) * part for a, b in zip(start, end))
            if n < steps:
                self.show(0.05)
        self.say("ruled out", read["ruled out"] + 0.4)
        page.context.close()
        return self

    # The file

    def palette(self):
        """255 colours for the whole of it: the flat ones as they are, and the shades at the edges of letters."""
        seen = Counter()
        for picture in (frame for frame, time in self.frames if time > 200):  # every view that is held
            for count, colour in picture.convert("RGB").getcolors(1 << 24):
                seen[colour] += count
        listed = CSS.read_text("utf-8").split("}")[0]  # the program's own colours, in the light
        flat = [tuple(bytes.fromhex(one)) for one in dict.fromkeys(re.findall(r"#([0-9a-f]{6});", listed))]
        flat += [colour for colour, _ in seen.most_common(40) if colour not in flat]
        rest = []
        for colour, count in seen.items():
            rest += [] if colour in flat else [colour] * min(60, math.isqrt(count))
        shades = Image.new("RGB", (len(rest), 1))
        shades.putdata(rest)
        shades = shades.quantize(255 - len(flat), Image.Quantize.MEDIANCUT).getpalette()
        mixed = [tuple(shades[n : n + 3]) for n in range(0, len(shades), 3)]
        found = list(dict.fromkeys(flat + mixed))[:255]
        return [part for colour in found for part in colour]

    def save(self, path):
        colours, clear = self.palette(), 255
        kept = Image.new("P", (1, 1))
        kept.putpalette(colours + colours[:3] * (256 - len(colours) // 3))
        frames = []
        for picture, _ in self.frames:
            frame = picture.convert("RGB").quantize(palette=kept, dither=Image.Dither.NONE)
            frame.paste(clear, mask=picture.getchannel("A").point(lambda a: 255 if a < 128 else 0))
            frames.append(frame)
        frames[0].save(
            path, save_all=True, append_images=frames[1:], duration=[time for _, time in self.frames],
            loop=0, disposal=1, optimize=True, transparency=clear,
        )  # fmt: skip


def main():
    """Make them all, and see that docs/ and README.md have these and no others."""
    made = {}
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as play:
        folder = Path(temp).resolve()
        with contextlib.redirect_stdout(io.StringIO()):
            if demo.play(str(folder / "demo")):
                return "the demo did not run through"
        studio = Studio(play.chromium.launch(channel="chrome"), folder)
        for name, still in STILLS.items():
            made[name] = studio.still(name, still)
        tour = Tour(studio).play()
        studio.look.browser.close()
    made["tour.png"] = tour.frames[0][0]  # for those who asked their computer for less movement
    tour.save(DOCS / TOUR)
    for name, picture in made.items():
        picture.save(DOCS / name, optimize=True)
    names = {TOUR, *made}
    for name in sorted(names):
        size, limit = (DOCS / name).stat().st_size, 5_000_000 if name == TOUR else 600_000
        print(f"docs/{name}: {size / 1000:.0f} KB")
        if size >= limit:
            studio.look.fail(name, f"is {limit / 1000:.0f} KB or more")
    print(f"docs/{TOUR} takes {sum(time for _, time in tour.frames) / 1000:.1f} s")
    kinds = ("png", "jpg", "gif")
    shown = set(re.findall(rf'"docs/([^"/]+[.](?:{"|".join(kinds)}))"', (ROOT / "README.md").read_text("utf-8")))
    there = {path.name for path in DOCS.iterdir() if path.suffix[1:] in kinds}
    for name in sorted((shown | there) ^ names | (shown ^ names)):
        studio.look.fail(name, "is not made here, in docs/ and in README.md alike")
    for problem in studio.look.problems:
        print("PROBLEM", problem)
    return int(bool(studio.look.problems))


if __name__ == "__main__":
    sys.exit(main())
