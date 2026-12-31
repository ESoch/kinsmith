"""Open the site in Chrome, take pictures of every view, and fail on anything broken.

    uv run --no-project --with playwright python scripts/check_site.py OUT
    uv run --no-project --with playwright python scripts/check_site.py --front

Uses the Chrome already installed. Checks for console errors, page errors, pop-ups, network requests,
sideways scrolling and faint text, then tries the things only a browser can: keyboard, search, live
updates and a large family. With --front it writes the pictures for the front page into docs/.
"""

import contextlib
import io
import itertools
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from playwright.sync_api import sync_playwright  # noqa: E402

from kinsmith import chronicle, cli, dates, demo, privacy, site  # noqa: E402
from kinsmith.board import Board  # noqa: E402
from kinsmith.case import Case  # noqa: E402
from tests import site_data  # noqa: E402

WIDTHS = {1440: 1000, 390: 844}
SCHEMES = ("light", "dark")

# Text under 4.5 to 1 against what is behind it.
FAINT = """() => {
  const parse = c => (c.match(/[\\d.]+/g) || []).map(Number)
  const lum = ([r, g, b]) => [r, g, b].map(v => (v /= 255) <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4)
    .reduce((sum, v, i) => sum + v * [0.2126, 0.7152, 0.0722][i], 0)
  const behind = node => {
    for (let n = node; n; n = n.parentElement) {
      const c = parse(getComputedStyle(n).backgroundColor)
      if (c.length === 3 || c[3] > 0.5) return c
    }
    return parse(getComputedStyle(document.documentElement).backgroundColor)
  }
  const found = new Set()
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT)
  for (let text = walker.nextNode(); text; text = walker.nextNode()) {
    const node = text.parentElement
    if (!text.textContent.trim() || node.closest('svg, template, noscript, script, .skip')) continue
    const style = getComputedStyle(node), box = node.getBoundingClientRect()
    if (!box.width || style.visibility === 'hidden' || !node.checkVisibility({ opacityProperty: true })) continue
    const inside = node.closest('a, button')
    const a = lum(parse(style.color)), b = lum(behind(inside && node.closest('.actions, .toggle') ? inside : node))
    const ratio = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)
    const what = `${node.tagName.toLowerCase()}.${node.className}`
    if (ratio < 4.5) found.add(`${what} ${ratio.toFixed(2)} "${text.textContent.trim().slice(0, 30)}"`)
  }
  return [...found].slice(0, 6)
}"""


class Look:
    def __init__(self, browser, out):
        self.browser, self.out, self.problems, self.pictures = browser, out, [], 0

    def open(self, path, width=1440, scheme="light", **more):
        context = self.browser.new_context(
            viewport={"width": width, "height": WIDTHS.get(width, 1000)}, color_scheme=scheme, **more
        )
        page = context.new_page()
        where = f"{path.parent.parent.name} {width} {scheme}"
        page.on("console", lambda m: m.type in ("error", "warning") and self.fail(where, f"console: {m.text}"))
        page.on("pageerror", lambda e: self.fail(where, f"page error: {e}"))
        page.on("dialog", lambda d: (self.fail(where, f"pop-up: {d.message}"), d.dismiss()))
        page.on("request", lambda r: r.url.startswith("file:") or self.fail(where, f"network request: {r.url[:80]}"))
        page.goto(path.as_uri())
        page.wait_for_selector("main h1, main .empty")
        return page

    def fail(self, where, what):
        self.problems.append(f"{where}: {what}")

    def check(self, page, where):
        wide = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        if wide > 0:
            self.fail(where, f"scrolls sideways by {wide}px")
        sides = page.locator(".sides strong").all_inner_texts()
        if len(set(sides)) < len(sides):
            self.fail(where, f"two sides of the family have one name: {sides}")
        text = "\n" + page.locator("main").inner_text()
        if "\n0 sources," in text and "No source matches" in text:
            self.fail(where, "a case with no sources is told to clear a filter")
        if where.split()[1] == "waiting" and not (
            page.locator(".pill", has_text="Waiting for you").count() and page.locator("main .need").count()
        ):
            self.fail(where, "a question waiting for the owner does not say what it needs")
        if "undefined" in page.locator("main").inner_text():
            self.fail(where, "the word undefined is on the page")
        for faint in page.evaluate(FAINT):
            self.fail(where, f"faint text: {faint}")

    def picture(self, page, name, full=True):
        height = page.evaluate("document.documentElement.scrollHeight")
        width = page.viewport_size["width"]
        options = {}
        if full:
            options = {"full_page": True, "clip": {"x": 0, "y": 0, "width": width, "height": min(height, 3200)}}
        page.screenshot(path=str(self.out / f"{name}.png"), animations="disabled", **options)
        self.pictures += 1

    def views(self, case_name, path, views):
        for width in WIDTHS:
            for scheme in SCHEMES:
                page = self.open(path, width, scheme)
                for name, address in views:
                    page.evaluate("hash => { location.hash = hash }", address)
                    page.wait_for_timeout(60)
                    page.evaluate("scrollTo(0, 0)")
                    where = f"{case_name} {name} {width} {scheme}"
                    self.check(page, where)
                    self.picture(page, f"{case_name}-{name}-{width}-{scheme}")
                page.context.close()
        page = self.open(path, 768)
        for name, address in views:
            page.evaluate("hash => { location.hash = hash }", address)
            page.wait_for_timeout(60)
            self.check(page, f"{case_name} {name} 768")
        page.context.close()


def choose(data):
    """The people, links and questions that show the most on their views."""
    claims = [c for c in data["claims"] if c["kind"] == "parent"]
    deep = {x["person"]: x["generation"] for x in data["lines"]}
    rivals = {}
    for c in claims:
        rivals.setdefault((c["person"], c["role"]), []).append(c)

    def weight(c):
        stances = {r["stance"] for r in c["evidence"]}
        sources = {r["source"] for r in c["evidence"]}
        return (len(rivals[c["person"], c["role"]]), "contradicts" in stances, len(sources), c["rating"] == "confirmed")

    link = max(claims, key=weight)
    person = next(p for p in data["people"] if p["generation"] == 2 and p["facts"])
    far = max((p for p in data["people"] if p["id"] in deep and p["parents"] == []), key=lambda p: deep[p["id"]])
    asked = [q for q in data["questions"] if q["role"]]
    stopped = next((q for q in asked if q["status"] == "blocked"), asked[0])
    return link, person, far, stopped


def big_views(data):
    link, person, far, stopped = choose(data)
    return [
        ("home", "#/"),
        ("radar", f"#/radar/{far['id']}"),
        ("tree", f"#/pedigree/{person['id']}"),
        ("person", f"#/person/{person['id']}"),
        ("proof", f"#/proof/{link['id']}"),
        ("people", "#/people"),
        ("sources", f"#/source/{data['claims'][0]['evidence'][0]['source']}"),
        ("research", "#/research"),
        ("question", f"#/question/{stopped['id']}"),
        ("waiting", f"#/question/{next(q['id'] for q in data['questions'] if q['status'] == 'waiting')}"),
    ]


def twins(folder):
    """A family in which both of the father's parents are recorded under one surname."""
    case, board = site_data.big(folder, size=30)
    head = {x["number"]: x["person"] for x in site.data(case, board)["lines"]}
    tree = case.tree()
    people = {p["id"]: p for p in tree["people"]}
    first = people[head[5]]["name"].split()[0]
    people[head[5]]["name"] = f"{first} {people[head[4]]['name'].split()[-1]}"
    case.write_tree(tree)
    return site.build(case, board)


def every_row(look, page):
    """Each record on a question's list is on its page once, whatever became of it and of the question."""
    missing = page.evaluate("""async () => {
        const wait = () => new Promise(done => setTimeout(done, 30))
        const question = KIN.questions.find(q => q.checklist.length && !q.family)
        const states = ['untried', 'found', 'partial', 'index-only', 'absent', 'unreadable', 'blocked']
        const search = KIN.searches[0].id
        question.checklist = states.flatMap(status => [[], [search]].map(searches => (
            { ...question.checklist[0], status, searches, name: `${status} ${searches.length}` })))
        const wrong = [], claims = question.claims
        for (const status of ['ready', 'blocked', 'done', 'stale']) for (const given of [claims, []]) {
            Object.assign(question, { status, claims: given })
            location.hash = '#/research'
            await wait()
            location.hash = '#/question/' + question.id
            await wait()
            const shown = [...document.querySelectorAll('main .checklist > li b')].map(b => b.textContent)
            const lost = question.checklist.map(r => r.name).filter(n => shown.filter(s => s === n).length !== 1)
            if (lost.length) wrong.push(`${status} with ${given.length} links: ${lost.join(', ')}`)
        }
        return wrong
    }""")
    for text in missing:
        look.fail("question", f"not shown once on its page: {text}")


def finished(look, folder):
    """A question that is closed says what was searched for it, and never that something is left to do."""
    case, board = site_data.proved(folder / "proved")
    page = look.open(site.build(case, board), 1440)
    page.evaluate("location.hash = '#/question/P1-father'")
    page.wait_for_timeout(60)
    heads = page.locator("main h2").evaluate_all("all => all.map(h => h.firstChild.textContent.trim())")
    if heads != ["Found", "Tried, without an answer", "Not tried", "Who it could be"]:
        look.fail("question", f"the page of a finished question has {heads}")
    every_row(look, page)
    page.context.close()
    page = look.open(site.build(*site_data.joined(folder / "left")), 1440)
    page.evaluate("location.hash = '#/question/P1-mother'")
    page.wait_for_timeout(60)
    text = page.locator("main").inner_text()
    if "The tree no longer asks this" not in text or "Left to try" in text or "Not tried" not in text:
        look.fail("question", f"the page of a question nobody asks any more says {text[:400]!r}")
    page.context.close()


def could_be_read(look, folder):
    """What shows that a place could be searched at all stands under each search, on the page of the gap and in the
    log. A search from before this was asked for says nothing of it.
    """
    case, board = site_data.proved(folder / "read")
    path, data = site.build(case, board), site.data(case, board)
    checks = {"absent": "Jem Harkaway, page 4", "blocked": "The copy in the county library", "unreadable": "The film"}
    row = data["searches"][0]
    data["searches"] = [dict(row, id=f"R9{result}", result=result, check=said) for result, said in checks.items()]
    data["searches"].append({k: v for k, v in dict(row, id="R9old", result="absent").items() if k != "check"})
    (path.parent / "data.js").write_text(site.script(data), encoding="utf-8")
    page = look.open(path, 1440)
    for address, wanted in ((f"#/question/{row['question']}", checks), ("#/research/absent", {"absent"})):
        to(page, address)
        rows = {}
        for one in page.locator("main .search").all():
            rows.setdefault(one.get_attribute("class").split()[1], []).append(one.inner_text())
        for result, said in checks.items():
            if result in wanted and sum(said in text for text in rows.get(result, [])) != 1:
                look.fail("searches", f"{address} does not say under a search that was {result}: {said!r}")
        if len(rows.get("absent", [])) != 2 or "undefined" in str(rows):
            look.fail("searches", f"{address}: a search without such an entry says {rows.get('absent')}")
    page.context.close()


def behaviour(look, case, board, path):
    """Keyboard, search, print, reduced motion and a redraw while someone is reading."""
    data = site.data(case, board)
    link, person, far, _ = choose(data)
    page = look.open(path, 1440, reduced_motion="reduce")

    page.keyboard.press("/")
    page.wait_for_selector("#finder[open]")
    page.keyboard.type(person["name"].split()[0][:5])
    look.picture(page, "big-find-1440-light", full=False)
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    page.wait_for_timeout(80)
    if "#/person/" not in page.url:
        look.fail("search", f"Enter did not open a person, at {page.url[-30:]}")
    page.keyboard.press("Meta+k")
    if not page.is_visible("#finder"):
        look.fail("search", "Cmd K did not open it")
    page.keyboard.press("Escape")

    page.evaluate(f"location.hash = '#/radar/{person['id']}'")
    page.wait_for_timeout(80)
    page.focus(".star[tabindex='0']")
    page.keyboard.press("ArrowUp")
    page.wait_for_timeout(80)
    focused = page.evaluate("document.activeElement.getAttribute('data-key') || ''")
    if not focused.startswith("star-") or person["id"] in focused:
        look.fail("keyboard", f"arrow up on the radar left focus on {focused!r}")
    page.keyboard.press("ArrowRight")
    page.wait_for_timeout(80)
    look.picture(page, "big-keyboard-1440-light", full=False)

    page.evaluate(f"location.hash = '#/person/{person['id']}'")
    page.wait_for_timeout(80)
    page.focus("[data-key='to-radar']")
    page.evaluate("scrollTo(0, 300)")
    before = page.evaluate("[scrollY, document.activeElement.dataset.key, document.querySelector('h1').textContent]")
    tree = case.tree()
    next(p for p in tree["people"] if p["id"] == person["id"])["aliases"].append("Newly Found Spelling")
    case.write_tree(tree)
    site.refresh(case, board)
    page.wait_for_selector("text=Newly Found Spelling", timeout=12000)
    after = page.evaluate("[scrollY, document.activeElement.dataset.key, document.querySelector('h1').textContent]")
    if after != before:
        look.fail("redraw", f"scroll, focus or person moved: {before} became {after}")
    if not page.is_visible(".news.show"):
        look.fail("redraw", "nothing says that the tree was updated")
    look.picture(page, "big-updated-1440-light", full=False)

    page.evaluate(f"location.hash = '#/proof/{link['id']}'")
    page.wait_for_timeout(80)
    page.emulate_media(media="print", color_scheme="light")
    page.evaluate("dispatchEvent(new Event('beforeprint'))")
    look.picture(page, "big-proof-print")
    page.evaluate(f"location.hash = '#/person/{person['id']}'")
    page.wait_for_timeout(80)
    page.evaluate("dispatchEvent(new Event('beforeprint'))")
    look.picture(page, "big-person-print")
    page.context.close()


def counts(data):
    """The open questions, counted apart, in the words the page should use."""
    groups = (
        (("ready", "active", "submitted", "passed"), "still being looked for"),
        (("waiting",), "waiting for you"),
        (("blocked",), "stopped"),
        (("probable",), "with a probable answer"),
    )
    found = [(sum(q["status"] in states for q in data["questions"]), words) for states, words in groups]
    return [f"{n} {words}" for n, words in found if n], [words for n, words in found if not n]


def said(look, where, page, data, addresses=("#/", "#/research")):
    """Home and Research count open questions the same way and leave out the zeros."""
    here, gone = counts(data)
    boxes = {"#/": ".standing", "#/research": "header .aside"}
    for address in addresses:
        box = boxes[address]
        page.evaluate("hash => { location.hash = hash }", address)
        page.wait_for_timeout(60)
        text = page.locator(f"main {box}").inner_text()
        for words in here:
            if words not in text:
                look.fail(where, f"{address} does not say '{words}', it says {text[-90:]!r}")
        for words in gone + ["open question"]:
            if words in text:
                look.fail(where, f"{address} should not say '{words}'")
        stopped = page.locator("main a[href='#/research/stopped']")
        if any("stopped" in words for words in here) and not stopped.count():
            look.fail(where, f"{address} does not link the stopped questions to their reasons")


def polish(look, folder):
    """What a reader is told about stopped questions, agents, empty lists, sources and the first screen."""
    case, board = site_data.ended(folder / "ended")
    path = site.build(case, board)
    data = site.data(case, board)
    stopped = next(q for q in data["questions"] if q["status"] == "blocked")
    views = [("home", "#/"), ("research", "#/research"), ("question", f"#/question/{stopped['id']}")]
    look.views("ended", path, views + [("sources", "#/sources"), ("proof", "#/proof/C1")])

    page = look.open(path, 1440)
    said(look, "ended", page, data)
    reasons = page.locator("main header .aside a[href='#/research/stopped']")
    if reasons.count():
        reasons.click()
        page.wait_for_timeout(80)
    top = page.evaluate("document.getElementById('stopped')?.getBoundingClientRect().top")
    if top is None or not 0 <= top < 500:
        look.fail("stopped", f"the link did not bring the reasons into view: {top}")

    for address in ("#/", "#/research", "#/proof/C1"):
        page.evaluate("hash => { location.hash = hash }", address)
        page.wait_for_timeout(60)
        for name in re.findall(r"(?:researcher|reviewer)-\d+|coordinator", page.locator("main").inner_text()):
            look.fail("agents", f"{address} shows the agent name {name}")
    page.evaluate("location.hash = '#/research'")
    page.wait_for_timeout(60)
    steps = [" ".join(t.split()) for t in page.locator(".activity li > div").all_inner_texts()]
    told = "\n".join(steps)
    for words in (
        "A reviewer checked",
        "was the father of",
        "Nothing was found",
        "sent",
        "The year was not read",
        "The register is away",
    ):
        if words not in told:
            look.fail("agents", f"what the agents did never says '{words}': {told[:300]!r}")
    for step in steps:
        if not step.endswith((".", "?", "\u201d")):
            look.fail("agents", f"not a whole sentence: {step[-60:]!r}")
    if not page.locator(".activity [title='reviewer-1']").count():
        look.fail("agents", "the reviewer's name is not kept as a tooltip")

    page.evaluate("hash => { location.hash = hash }", f"#/question/{stopped['id']}")
    page.wait_for_timeout(60)
    text = page.locator("main").inner_text()
    for words in ("What was searched", "What might open it again", "A marriage record"):
        if words not in text:
            look.fail("question", f"a question without an answer does not show '{words}'")

    page.evaluate("location.hash = '#/sources'")
    page.wait_for_timeout(60)
    if page.locator("main h2.kind").count() < 3:
        look.fail("sources", "not grouped by kind of record")
    for meta in page.locator(".source summary .meta").all_inner_texts():
        if "link" not in meta:
            look.fail("sources", f"does not say how many links it supports: {meta!r}")
            break
    everything = page.locator(".source").count()
    if page.locator("button", has_text="Clear filter").is_visible():
        look.fail("sources", "offers to clear a filter that is not set")
    page.fill("main .tools input", "will")
    if page.locator(".source").count() >= everything:
        look.fail("sources", "the filter did nothing")
    if page.locator("button", has_text="Clear filter").is_visible():
        page.click("text=Clear filter")
    if page.locator(".source").count() != everything or page.input_value("main .tools input"):
        look.fail("sources", "the filter cannot be cleared")
    page.context.close()

    # A probable answer is no gap: it is counted apart and never stands under "no answer yet".
    likely = dict(data, questions=[dict(q, status="probable") if q is stopped else q for q in data["questions"]])
    (path.parent / "data.js").write_text(site.script(dict(likely, revision="likely")), encoding="utf-8")
    page = look.open(path, 1440)
    said(look, "likely", page, likely)
    lists = [" ".join(text.split()) for text in page.locator("#stopped section").all_inner_texts()]
    heads = ("Stopped, no answer yet", "Stopped, with a probable answer")
    if len(lists) != 2 or not all(text.startswith(head) for text, head in zip(lists, heads)):
        look.fail("stopped", f"the questions that stopped are not told apart: {lists}")
    elif stopped["title"] in lists[0] or stopped["title"] not in lists[1]:
        look.fail("stopped", f"a question with a probable answer stands under no answer yet: {lists}")
    page.context.close()

    new, plain = site_data.new(folder / "quiet")
    page = look.open(site.build(new, plain), 1440)
    said(look, "quiet", page, site.data(new, plain), ["#/research"])
    page.evaluate("location.hash = '#/pedigree/P1'")
    page.wait_for_timeout(60)
    cards = [" ".join(t.split()) for t in page.locator(".pedigree .unknown").all_inner_texts()]
    if len(cards) != 2 or any("Still to ask you about" not in c or "Only the family" in c for c in cards):
        look.fail("asking", f"the empty places in a new tree say {cards}")
    page.evaluate("location.hash = '#/radar/P1'")
    page.wait_for_timeout(60)
    titles = page.locator("main .sky a.hole title").all_text_contents()
    if len(titles) != 2 or not all(t.startswith("Still to ask you about: ") for t in titles):
        look.fail("asking", f"the empty places of a new round view say {titles}")
    page.evaluate("location.hash = '#/research'")
    page.wait_for_timeout(60)
    headings = page.locator("main h2").all_inner_texts()
    for empty in ("Needs you", "Working now", "Stopped"):
        if any(h.startswith(empty) for h in headings):
            look.fail("quiet", f"'{empty}' has a section of its own with nothing in it")
    if page.locator("main .quiet").count() != 1:
        look.fail("quiet", "the empty lists are not folded into one line")
    page.context.close()


def both_parents(look, folder):
    """A question about two parents is found from either place and does not call them the father."""
    new, _ = site_data.new(folder / "paired")
    tree = new.tree()
    tree["people"][0]["life"] = "deceased"  # nothing is asked about the parents of the living
    new.write_tree(tree)
    page = look.open(site.build(new, site_data.Paired(new)), 1440)
    page.evaluate("location.hash = '#/pedigree/P1'")
    page.wait_for_timeout(80)
    slots = page.locator(".pedigree a.unknown")
    found = [slots.nth(i).get_attribute("href") for i in range(slots.count())]
    if found != ["#/question/P1-father"] * 2:
        look.fail("both parents", f"the empty places in the tree lead to {found}")
    page.evaluate("location.hash = '#/radar/P1'")
    page.wait_for_timeout(80)
    ticks = page.locator("main .sky a.hole")
    found = [ticks.nth(i).get_attribute("href") for i in range(ticks.count())]
    if found != ["#/question/P1-father"] * 2:
        look.fail("both parents", f"the empty places on the radar lead to {found}")
    page.context.close()

    case, board = site_data.joined(folder / "joined")
    path = site.build(case, board)
    look.views("joined", path, [("question", "#/question/P1-father"), ("research", "#/research")])
    page = look.open(path, 1440)
    page.evaluate("location.hash = '#/question/P1-father'")
    page.wait_for_timeout(80)
    named = [" ".join(t.split()) for t in page.locator("main aside .side-note li a").all_inner_texts()]
    if not all(any(w in n for n in named) for w in ("Father", "Mother")):
        look.fail("both parents", f"who it could be does not say which parent: {named}")
    page.context.close()


def newcomer(look, folder):
    """A living starting person: what a first reader is told about links, ends, ruled-out people and dates."""
    case, board = site_data.living_owner(folder / "owner")
    path = site.build(case, board)
    views = [("home", "#/"), ("radar", "#/radar/P2"), ("tree", "#/pedigree/P1"), ("person", "#/person/P1")]
    views += [("ruled-out", "#/person/P4"), ("proof", "#/proof/C3"), ("people", "#/people")]
    look.views("owner", path, views + [("question", "#/question/P1-mother"), ("research", "#/research")])
    relatives = folder / "owner-relatives" / "copy"
    site.share(case, board, relatives)
    shared = [("proof", "#/proof/C2"), ("ruled-out", "#/person/P4"), ("radar", "#/radar/P2")]
    look.views("owner-shared", relatives / "index.html", shared)

    page = look.open(path, 1440)

    def read(address, selector="main"):
        page.evaluate("hash => { location.hash = hash }", address)
        page.wait_for_timeout(60)
        found = page.locator(selector)
        return " ".join(" ".join(found.all_inner_texts()).split())

    def expect(name, address, selector, *words, never=()):
        text = read(address, selector)
        for word in words:
            if word.lower() not in text.lower():
                look.fail(name, f"{address} {selector} does not say {word!r}: {text[:160]!r}")
        for word in never:
            if word.lower() in text.lower():
                look.fail(name, f"{address} {selector} should not say {word!r}: {text[:160]!r}")

    expect("legend", "#/", ".standing", "From the family")
    expect("earliest", "#/", ".stats", "between 1860 and 1865 earliest year, not settled")
    expect("legend", "#/radar/P2", ".sky .key", "From the family")
    for rating in ("confirmed", "vouched"):
        read("#/radar/P2")
        if not page.locator(f".star.{rating}").count():
            look.fail("radar", f"no dot is shown as {rating}")
    for rating, name in (("confirmed", "Tobias"), ("vouched", "Bram")):
        read("#/people")
        if not page.locator(f"main select option[value={rating}]").count():
            look.fail("people", f"cannot be filtered by {rating}")
            continue
        page.select_option("[data-key='people-rating']", rating)
        expect("people", "#/people", "main .list", name, never=("Edwin",))
        page.select_option("[data-key='people-rating']", "all")
    ruled = "Ruled out as a parent"
    expect("ruled out", "#/people", "[data-key='row-P4']", ruled, never=("Relative",))
    expect("ruled out", "#/person/P4", "main header .ribbon", ruled, never=("A relative",))
    expect("ruled out", "#/radar/P4", ".panel .ribbon", ruled, never=("A relative",))
    expect("ruled out", "#/proof/C3", "main .tally", "rules it out", never=("supports it",))
    expect("ruled out", "#/proof/C3", "main .proof h2", "What rules it out", never=("What speaks against it",))
    expect("ruled out", "#/proof/C3", "main .proof figcaption", "Spoke for it", never=("Speaks against",))
    expect("limits", "#/person/P2", "main header .years", "1900 \u2013 before 1947")
    expect("limits", "#/person/P3", "main header .years", "between 1860 and 1865 \u2013 after 1921")
    family = "Ada Quillfeather is living, so only the family can say"
    expect(
        "family end",
        "#/question/P1-mother",
        "main",
        family,
        never=("What was searched", "put forward", "Something new"),
    )
    expect("family end", "#/pedigree/P1", ".pedigree .unknown", "Only the family can say", never=("Not found",))
    expect("family end", "#/person/P1", "main", family)
    expect("family end", "#/research", "main", family)

    page.keyboard.press("/")
    page.wait_for_selector("#finder[open]")
    page.keyboard.type("bra")
    page.keyboard.press("Escape")
    if page.is_visible("#finder"):
        look.fail("search", "Escape did not close it at the first press")
    page.context.close()

    page = look.open(relatives / "index.html", 1440)
    page.evaluate("location.hash = '#/proof/C2'")
    page.wait_for_timeout(60)
    said_once(look, "held back", page)
    page.context.close()


def said_once(look, where, page):
    """What the copy does not repeat is said one time, and no card stands empty where it was."""
    text = page.locator("main").inner_text()
    if text.count(privacy.PARTLY) != 1 or "Held back" in text or "Left out: this" in text:
        look.fail(where, f"does not say once what is left out: {text[:300]!r}")
    for empty in page.locator("main :is(h1, h2, h3, h4, blockquote, .title, summary)").all_inner_texts():
        if not empty.strip():
            look.fail(where, "a heading or a quotation is empty")


# A family tree file from another program, recent enough for all that it says to be held.
FILED = """0 HEAD\n1 CHAR UTF-8
0 @I1@ INDI\n1 NAME Ada /Quillfeather/\n1 BIRT\n2 DATE EST 1926\n1 DEAT\n2 DATE 1999\n1 FAMC @F1@
0 @I2@ INDI\n1 NAME Bram /Quillfeather/\n1 BIRT\n2 DATE ABT 1890\n1 DEAT\n2 DATE BEF 1960\n1 FAMS @F1@
0 @F1@ FAM\n1 HUSB @I2@\n1 CHIL @I1@
0 TRLR
"""


def imported(look, folder):
    """The relatives' copy of an imported tree, and its index.html taken out of the folder on its own."""
    folder.mkdir()
    case = Case.create(folder / "case", "Filed", "Ada Quillfeather")
    (folder / "family.ged").write_text(FILED, encoding="utf-8")
    with contextlib.redirect_stdout(io.StringIO()):
        for more in ([], ["--add"]):
            cli.main(["--case", str(case.folder), "import", str(folder / "family.ged"), *more])
    relatives = folder / "copy"
    site.share(case, Board(case), relatives)
    path = relatives / "index.html"
    views = [("home", "#/"), ("person", "#/person/P1"), ("tree", "#/pedigree/P1"), ("sources", "#/sources")]
    look.views("imported-shared", path, views + [("proof", "#/proof/C1")])

    page = look.open(path, 1440)
    if page.locator(".mast nav a", has_text="Research").count():
        look.fail("research", "the relatives' copy has a Research tab")
    for address in ("#/research", "#/question/P1-father"):
        page.evaluate("hash => { location.hash = hash }", address)
        page.wait_for_timeout(60)
        if page.locator("main h1").inner_text() != "Filed":
            look.fail("research", f"{address} does not lead to the home page of the relatives' copy")
    for address in ("#/person/P1", "#/proof/C1", "#/sources"):
        page.evaluate("hash => { location.hash = hash }", address)
        page.wait_for_timeout(60)
        said_once(look, f"imported {address}", page)
    page.evaluate("location.hash = '#/person/P1'")
    page.wait_for_timeout(60)
    cards = page.locator("main .proofs .claim").count()
    if cards != 1:
        look.fail("left out", f"the profile has {cards} cards where only the link to a father can show anything")
    years = page.locator("main header .years").inner_text()
    if years != "about 1926 \u2013 1999":
        look.fail("rough", f"a rough year of birth is shown as {years!r}")
    when = page.locator("main .timeline .when").all_inner_texts()
    if " ".join(when[0].split()) != "about 1926":
        look.fail("rough", f"the timeline puts a rough birth at {when}")
    if page.locator("main .timeline a.more").count():
        look.fail("left out", "the timeline links to a proof that has nothing to show")
    page.context.close()

    page = look.open(path, 1440)
    data = page.evaluate("window.KIN")
    for checked, words in ((False, "Nothing has been checked by a second agent yet"), (True, "has reviewed a search")):
        (relatives / "data.js").write_text(site.script(dict(data, checked=checked)), encoding="utf-8")
        page.reload()
        page.wait_for_selector("main h1")
        if words not in page.locator("main .lately").inner_text():
            look.fail("checked", f"with checked {checked}, the home page does not say {words!r}")
    page.context.close()

    page_alone = folder / "alone" / "index.html"
    page_alone.parent.mkdir()
    shutil.copy(path, page_alone)
    for width in WIDTHS:
        context = look.browser.new_context(viewport={"width": width, "height": WIDTHS[width]})
        page = context.new_page()
        page.goto(page_alone.as_uri())
        line = page.locator("#alone")
        if not line.count() or "missing its other files" not in line.inner_text():
            look.fail("alone", "index.html on its own does not say that the other files are missing")
        elif page.evaluate("document.querySelector('.brand svg').getBoundingClientRect().width") > 60:
            look.fail("alone", "index.html on its own shows a giant mark")
        look.picture(page, f"alone-{width}", full=False)
        context.close()
    page = look.open(path, 1440)
    if page.locator("#alone").count():
        look.fail("alone", "the line about missing files stays on a page that has them all")
    page.context.close()


AFTER_THE_SIGN = """years => [...years.querySelectorAll('.year-mark')].map(mark => {
  const rest = document.createRange()
  rest.setStartAfter(mark)
  rest.setEndAfter(years.lastChild)
  return rest.toString().trim()
}).filter(Boolean)"""
# Whether the sign stays with the word before it when there is room for nothing, and whether, a little short of room,
# the line breaks between birth and death.
BROKEN = """years => {
  const mark = years.querySelector('.year-mark'), text = mark.previousSibling, word = document.createRange()
  word.setStart(text, text.length - 1)
  word.setEnd(text, text.length)
  const line = document.createRange()
  line.selectNodeContents(years)
  years.style.display = 'block'
  const full = line.getBoundingClientRect().width
  years.style.width = '1px'
  const one = word.getBoundingClientRect(), two = mark.getBoundingClientRect()
  const together = one.top < two.bottom && two.top < one.bottom
  years.style.width = `${full - 4}px`
  const parts = [...years.querySelectorAll('.life-part')].map(part => part.getClientRects())
  const whole = parts.length === 2 && parts.every(rects => rects.length === 1)
  const split = whole && parts[1][0].top >= parts[0][0].bottom - 1
  years.style.width = years.style.display = ''
  return [together, split]
}"""


def found_years(look, folder):
    """A birth and a death that were found stand wherever a person's years stand, on the family's page and in the copy
    for relatives, with the sign of what is not settled. A burial is told as one.
    """
    folder.mkdir()
    case = Case.create(folder / "case", "Found", "Ada Quillfeather")
    tree = case.tree()
    tree["people"][0].update(born="1889", life="deceased")
    tree["people"].append(
        {"id": "P2", "name": "Bram Quillfeather", "aliases": [], "life": "deceased", "born": "about 1862"}
    )
    tree["sources"] = [{"id": "S1", "citation": "Harrow Bend Courier, 1958, p. 2"}]
    reading = {"source": "S1", "where": "p. 2", "says": "As written", "stance": "supports", "access": "original"}

    def claim(number, kind="fact", person="P1", rating="confirmed", **more):
        row = dict(id=f"C{number}", kind=kind, person=person, rating=rating, review=None, evidence=[reading])
        return dict(row, summary=f"Claim {number}", reason="As the record says", **more)

    tree["claims"] = [claim(1, "parent", other="P2", role="father")]
    for number, year in enumerate((1891, 1901, 1911, 1921), 2):  # more than the panel has room for
        tree["claims"].append(claim(number, event="residence", date=str(year), place="Harrow Bend"))
    tree["claims"].append(claim(6, event="death", date="5 October 1958", place="Harrow Bend"))
    tree["claims"].append(claim(7, person="P2", event="burial", date="3 May 1920", place="Harrow Bend"))
    tree["people"].append({"id": "P3", "name": "Odile Marrowby", "aliases": [], "life": "deceased"})
    tree["claims"] += [claim(8, "parent", other="P3", role="mother")]
    tree["claims"] += [claim(9, person="P3", event="death", date="4 June 1915", place="Harrow Bend")]
    # Both years only typed: two that are not settled, and still one sign.
    silas = {"id": "P4", "name": "Silas Quillfeather", "aliases": [], "life": "deceased"}
    tree["people"].append(dict(silas, born="about 1830", died="1899"))
    tree["claims"].append(claim(10, "parent", person="P2", other="P4", role="father"))
    case.write_tree(tree)
    board = Board(case)
    # No review stands behind these claims, so the files come from an empty case and the data goes in after.
    shell = Case.create(folder / "shell", "Found", "Ada Quillfeather")
    path = site.build(shell, Board(shell))
    copy = folder / "copy"
    site.share(shell, Board(shell), copy)
    for name, where, data in (
        ("found years", path.parent, site.data(case, board)),
        ("found years, copy", copy, site.share_data(case, board)),
    ):
        (where / "data.js").write_text(site.script(data), encoding="utf-8")
        views = [("person", "#/person/P2"), ("tree", "#/pedigree/P1"), ("radar", "#/radar/P1"), ("people", "#/people")]
        look.views(name.replace(", ", "-").replace(" ", "-"), where / "index.html", views)
        page = look.open(where / "index.html", 1440)

        def shown(address, selector, page=page):
            to(page, address)
            found = page.locator(selector)
            text = " ".join(" ".join(found.all_inner_texts()).split())
            return text, found.locator(".year-mark .mark.r-uncertain").count()

        # What was typed has no record under it, so the year of birth carries the sign and the death does not.
        for address, selector, want in (
            ("#/person/P1", "main header .years", ("1889 – 1958", 1)),
            ("#/person/P2", "main header .years", ("born about 1862, buried 1920", 1)),
            ("#/radar/P1", ".panel > .years", ("1889 – 1958", 1)),
            ("#/pedigree/P1", ".pedigree .focus em", ("1889 – 1958", 1)),
            ("#/pedigree/P1", "[data-key='ped-P2'] em", ("born about 1862, buried 1920", 1)),
            ("#/people", "[data-key='row-P1'] .years", ("1889 – 1958", 1)),
            ("#/people", "[data-key='row-P4'] .years", ("about 1830 – 1899", 1)),
        ):
            if shown(address, selector) != want:
                look.fail(name, f"{address} {selector} shows {shown(address, selector)}, not {want}")
        # One sign on a line of years, last on it, whose spoken words say which of them it is about.
        to(page, "#/people")
        for key, spoken in (("P1", "birth not settled"), ("P2", "birth not settled"), ("P4", "dates not settled")):
            line = page.locator(f"[data-key='row-{key}'] .years")
            said = line.locator(".year-mark").evaluate_all("all => all.map(mark => mark.ariaLabel)")
            after = line.evaluate(AFTER_THE_SIGN)
            if said != [spoken] or after:
                look.fail(name, f"the years of {key} have the signs {said}, with {after!r} after one")
        together, split = page.locator("[data-key='row-P4'] .years").evaluate(BROKEN)
        if not (together and split):
            look.fail(name, f"years on two lines part from their sign ({together}) or break elsewhere ({split})")
        panel_says, marked = shown("#/radar/P1", ".panel .mini-facts")
        if not ("Born 1889" in panel_says and "Died 5 October 1958" in panel_says and marked == 1):
            look.fail(name, f"the panel does not show the birth and the death: {panel_says!r}, {marked} signs")
        if page.locator(".panel .mini-facts li").count() != 4:
            look.fail(name, "the panel does not keep to four facts")
        page.keyboard.press("/")
        page.wait_for_selector("#finder[open]")
        page.keyboard.type("ada")
        hit = page.locator("#finder-hits [role=option] small").first
        if " ".join(hit.inner_text().split()) != "1889 – 1958" or not hit.locator(".year-mark").count():
            look.fail(name, f"Find shows {hit.inner_text()!r}")
        page.keyboard.press("Escape")
        to(page, "#/timeline/1900")
        said = page.locator("[data-key='life-P1'] .timeline-sr").text_content()
        if "1889 – 1958 (birth not settled)" not in said:
            look.fail(name, f"a screen reader hears the years as {said!r}")
        said = page.locator("[data-key='life-P3'] .timeline-sr").text_content()
        if "died 1915" not in said:
            look.fail(name, f"a screen reader hears of a death that a claim dates: {said!r}")
        page.context.close()


def noted(look, folder):
    """A dated fact of no other kind is told for its year in its own words, after what else happened."""
    folder.mkdir()
    case = Case.create(folder / "case", "Noted", "Ada Quillfeather")
    tree = case.tree()
    tree["people"][0].update(born="1889", died="1958", life="deceased")
    tree["sources"] = [{"id": "S1", "citation": "Harrow Bend Courier, 1926, p. 5"}]
    reading = {"source": "S1", "where": "p. 5", "says": "As written", "stance": "supports", "access": "original"}
    drive, watch = "Ada drove from Harrow Bend to Yellowstone and back.", "Ada had an English watch"
    rows = [("other", "July and August 1926", drive), ("residence", "1926", "Ada lived in Harrow Bend")]
    rows += [("other", "14 March 1931", watch), ("migration", "1935", "Ada moved west")]
    rows += [("other", "1935", f"Note {n} of 1935") for n in (1, 2, 3)]
    tree["claims"] = [
        dict(id=f"C{n}", kind="fact", person="P1", event=event, date=date, place="", summary=summary)
        | dict(rating="confirmed", review=None, reason="As the record says", evidence=[reading])
        for n, (event, date, summary) in enumerate(rows, 1)
    ]
    case.write_tree(tree)
    shell = Case.create(folder / "shell", "Noted", "Ada Quillfeather")
    path = site.build(shell, Board(shell))
    (path.parent / "data.js").write_text(site.script(site.data(case, Board(case))), encoding="utf-8")
    look.views("noted", path, [("year", "#/timeline/1926"), ("full-year", "#/timeline/1935")])
    page = look.open(path, 1440)

    def told(year):
        to(page, f"#/timeline/{year}")
        return " ".join(page.locator(".timeline-panel .timeline-facts").inner_text().split())

    said = told(1926)
    lived, note = said.find("was living"), said.find(drive[:-1])
    if "No event is dated" in said or not 0 <= lived < note or drive in said:  # its own full stop is not doubled
        look.fail("noted", f"1926 is told as {said!r}")
    said = told(1931)
    if "No event is dated" in said or watch not in said:
        look.fail("noted", f"1931 is told as {said!r}")
    said = told(1935)
    if "Note 1 of 1935" not in said or "Note 2" in said or "And 2 more" not in said:
        look.fail("noted", f"a year with several notes is told as {said!r}")
    to(page, "#/timeline/1928")
    for key, year in (("before", "1926"), ("after", "1931"), ("after", "1935")):
        page.locator(f"[data-key=timeline-{key}]").click()
        if not address(page).endswith(f"/{year}"):
            look.fail("noted", f"the arrow {key} leads to {address(page)}, not to {year}")
    page.locator("[data-key='life-P1']").click()
    detail = " ".join(page.locator(".timeline-detail").inner_text().split())
    page.locator("[data-key=timeline-side-0]").click()
    listed = " ".join(page.locator(".timeline-all").inner_text().split())
    for where, said in (("the life", detail), ("the list", listed)):
        if watch not in said or "Noted" in said:
            look.fail("noted", f"{where} tells the watch as {said!r}")
    page.context.close()


# Each arrangement of the people around one person, and the lines their tree may draw for it. A line is named by
# how sure it looks: "open" has a gap and nothing that holds it, "root" is the one bar that opens into two parents.
FATHER, MOTHER, SURE, SAID = "father", "mother", "confirmed", "family"
LINES = {
    "both parents confirmed": ([(FATHER, SURE), (MOTHER, SURE)], [], [SURE, SURE, "root"], []),
    "one of two only probable": ([(FATHER, SURE), (MOTHER, "probable")], [], [SURE, "probable", "root"], []),
    "both only probable": ([(FATHER, "probable"), (MOTHER, "probable")], [], ["probable", "probable", "root"], []),
    "both parents open": ([(FATHER, "uncertain"), (MOTHER, "uncertain")], [], ["open", "open", "open root"], []),
    "open and the family's word": ([(FATHER, "uncertain"), (MOTHER, SAID)], [], ["open", SAID, "root"], []),
    "from the family": ([(FATHER, "vouched"), (MOTHER, "vouched")], [], ["vouched", "vouched", "root"], []),
    "one parent only": ([(MOTHER, SURE)], [], [SURE], []),
    "no parent at all": ([], [], [], []),
    "a parent with no role": ([(None, SURE)], [], [], []),
    "two candidates": ([(FATHER, "probable"), (FATHER, "uncertain"), (MOTHER, SURE)], [], ["open", SURE, "root"], []),
    "two candidates, one the family's": ([(FATHER, "probable"), (FATHER, "vouched")], [], ["vouched"], []),
    "a rating the page does not know": ([(FATHER, "hearsay"), (MOTHER, SURE)], [], ["open", SURE, "root"], []),
    "an unknown beside a confirmed one": ([(FATHER, SURE), (FATHER, "hearsay")], [], ["open"], []),
    "every kind of line": (
        [(FATHER, "uncertain"), (MOTHER, "probable")],
        [SURE, "probable", "vouched"],
        ["open", "probable", "root"],
        [SURE, "probable", "vouched"],
    ),
    "three children": ([], [SURE, "probable", "vouched"], [], [SURE, "probable", "vouched"]),
    "four children, two to a line": ([], [SURE, SURE, "probable", SURE], [], ["probable", SURE]),
    "five children confirmed": ([], [SURE] * 5, [], [SURE]),
    "five children, one probable": ([], [SURE] * 4 + ["probable"], [], ["probable"]),
    "five children, one the family's": ([], ["probable", "vouched", SURE, SURE, SURE], [], ["vouched"]),
    "five children, one open": ([], ["vouched", "uncertain", SURE, SURE, SURE], [], ["open"]),
}

# A proof page for each kind of link and rating. Only a confirmed link that a second agent checked
# carries the band beside "Checked by".
PROOFS = (
    ("parent", "confirmed", True, 1),
    ("marriage", "confirmed", True, 1),
    ("sibling", "confirmed", True, 1),
    ("parent", "confirmed", False, 0),
    ("parent", "probable", True, 0),
    ("parent", "uncertain", True, 0),
    ("parent", "family", True, 0),
    ("parent", "vouched", True, 0),
    ("parent", "rejected", True, 0),
    ("fact", "confirmed", True, 0),
)


def proofs(data):
    """The page's data with one claim for each entry in PROOFS, all about the first two people."""
    child, parent = (p["id"] for p in data["people"][:2])
    claims = []
    for at, (kind, rating, reviewed, _) in enumerate(PROOFS, 1):
        claim = dict(id=f"C{at}", kind=kind, person=child, other=None if kind == "fact" else parent, rating=rating)
        claim.update(role="father" if kind == "parent" else None, event="", date="", place="", reason="", evidence=[])
        claim["summary"] = "Ada Quillfeather and Bram Quillfeather."
        claim["review"] = {"reviewer": "reviewer-1", "date": "2026-12-01"} if reviewed else None
        claims.append(claim)
    return dict(data, claims=claims)


def accounts(look, folder):
    """What a survey finds in a printed history is told as that, and never counted as a record."""
    case = Case.create(folder / "accounts", "Accounts", "Ada Quillfeather")
    board = Board(case)
    board.set_person("P1", {"born": "1862, England", "life": "deceased"})
    for role, name, access in (("father", "Bram Quillfeather", "testimony"), ("mother", "Odile Marrowby", "copy")):
        key = board.add("people", dict(name=name, aliases=[], born="1830, England", life="deceased"))["id"]
        said = dict(kind="parent", person="P1", other=key, role=role, rating="uncertain", summary=f"{name}, {role}")
        claim = board.add("claims", said)["id"]
        source = board.add("sources", {"citation": f"Printed in 1903, {role}"})["id"]
        board.add_reading(claim, dict(source=source, where="p. 11", says=name, stance="supports", access=access))
    page = look.open(site.build(case, board), 1440)
    account = "An account, not a record"
    for address, words, never in (
        ("#/", ("1 link found only in a printed history",), "2 links found only"),
        ("#/proof/C1", ("No record supports it yet.", account), "1 separate record"),
        ("#/proof/C2", ("1 separate record supports it.",), account),
        ("#/person/P2", ("No record yet",), "1 separate record"),
    ):
        page.evaluate("hash => { location.hash = hash }", address)
        page.wait_for_timeout(60)
        text = page.locator("main").inner_text()
        for missing in [w for w in words if w not in text]:
            look.fail("accounts", f"{address} does not say {missing!r}")
        if never in text:
            look.fail("accounts", f"{address} should not say {never!r}")
    page.context.close()


# Who the family's copy says it names: how many are living, how many may be, and the words for that.
NAMED = (
    (0, 0, "no living people."),
    (0, 1, "no living people and 1 person who may be living."),
    (1, 0, "1 living person."),
    (2, 3, "2 living people and 3 people who may be living."),
)


# For each fork: whether it is the one under the parents, and its lines, each named by what is seen on it and not by
# its class alone: a band and how thick it is, speech marks, or a gap in the bar. A line is "broken" unless its bar is
# drawn all the way from one person to the other.
DRAWN = """() => [...document.querySelectorAll('.pedigree .fork')].map(fork => {
  const ground = getComputedStyle(fork.closest('.sheet')).backgroundColor
  const whole = line => {
    const parts = [...line.querySelectorAll('.way i')].map(i => [i.getBoundingClientRect(), getComputedStyle(i)])
      .filter(([, style]) => style.display !== 'none')
    const sides = ['Top', 'Right', 'Bottom', 'Left'].map(side => `border${side}Width`)
    const strokes = style => sides.filter(side => parseFloat(style[side]) > 2)
    const most = side => Math.max(...parts.map(([box]) => box[side]))
    const least = side => Math.min(...parts.map(([box]) => box[side]))
    return parts.length > 0 && parts.every(([, style]) => strokes(style).length === parts.length)
      && most('left') <= least('right') && most('top') <= least('bottom')
      && Math.abs(most('bottom') - least('top') - fork.clientHeight) < 1
  }
  const lines = [...fork.querySelectorAll('.line')].map(line => {
    const hold = line.querySelector('.hold'), on = getComputedStyle(hold), said = hold.querySelector('.words path')
    const bar = getComputedStyle(line.querySelector('.near')), band = !said && on.backgroundColor !== ground
    const gap = !said && !band && hold.getBoundingClientRect().height > 2 * parseFloat(bar.borderLeftWidth)
    return {
      name: !whole(line) ? 'broken' : gap ? 'open' : line.classList[1], bar: bar.borderLeftColor, said: Boolean(said),
      band: band ? on.backgroundColor : '', thick: band ? hold.getBoundingClientRect().height : 0,
    }
  })
  const root = fork.querySelector('.root')
  const shared = root && (root.classList.contains('open') ? 'open root' : 'root')
  if (root) lines.push({ name: shared, bar: getComputedStyle(root).backgroundColor, said: false, band: '', thick: 0 })
  return [fork.previousElementSibling.matches('.two'), lines]
})"""

# What holds each link in the round view.
HELD = """() => Object.fromEntries([...document.querySelectorAll('main .sky .strand')].map(strand => {
  const band = strand.querySelector('.band'), said = strand.querySelector('.said')
  const [one, two] = [...strand.querySelectorAll('.bar')].map(bar => bar.getBBox())
  const gap = Boolean(two) && two.x - one.x - one.width > 2 * one.height
  return [strand.classList[1], { said: Boolean(said), thick: band ? band.getBoundingClientRect().width : 0, gap }]
}))"""


def arranged(data):
    """The page's data with one person for each arrangement, each with relatives of their own."""
    blank = dict(data["people"][0], born="", died="", facts=[], generation=None, branch=0)
    blank.update(life="deceased", parents=[], children=[], spouses=[], siblings=[])
    people = []

    def add(name, **more):
        people.append(dict(blank, id=f"P{len(people) + 1}", name=name, **more))
        return people[-1]["id"]

    chosen = {}
    for label, (parents, children, _, _) in LINES.items():
        chosen[label] = add("Ada Quillfeather")
        me = people[-1]
        me["parents"] = [
            {"id": add(f"{'Bram' if role == FATHER else 'Odile'} Quillfeather"), "role": role, "rating": rating}
            for role, rating in parents
        ]
        me["children"] = [{"id": add("Cosima Marrowby"), "rating": rating} for rating in children]
        for row in me["parents"] + me["children"]:
            row["claim"] = None
    return dict(data, people=people, root="P1"), chosen


def ranked_alike(look, path, data, styles):
    """The round view ranks the ratings as the tree does: a broad band, a thin one, the family's word, a gap."""

    def rank(line):
        return 1 + line["thick"] if line["thick"] else int(line["said"])

    tree = {("uncertain" if name == "open" else name): rank(line) for name, line in styles.items()}
    rated = ("confirmed", "probable", "vouched", "family", "uncertain")
    people = data["people"][: len(rated) + 1]
    lines = [
        dict(number=n, generation=n.bit_length() - 1, person=p["id"], claim=None, rating=rating, weakest=rating)
        for n, (p, rating) in enumerate(zip(people, (None,) + rated), 1)
    ]
    alone = dict(data, lines=lines, questions=[], root=people[0]["id"])
    (path.parent / "data.js").write_text(site.script(alone), encoding="utf-8")
    page = look.open(path, 1440)
    page.evaluate("location.hash = '#/radar'")
    page.wait_for_timeout(80)
    held = page.evaluate(HELD)
    page.context.close()
    round_view = {rating: rank(line) for rating, line in held.items()}
    for rating, line in held.items():
        if not (line["thick"] or line["gap"]):
            look.fail("ranks", f"{rating}: the round view draws no band and no gap, so the link looks whole: {held}")
    for one, two in itertools.combinations(rated, 2):
        here, there = (side.get(one, -1) - side.get(two, -1) for side in (tree, round_view))
        if (here > 0) - (here < 0) != (there > 0) - (there < 0):
            look.fail("ranks", f"{one} and {two}: the tree and the round view disagree: {held}")


def links(look, folder):
    """A line in the tree says how sure its link is, and never looks surer than the words on the cards."""
    case, board = site_data.new(folder / "links")
    path = site.build(case, board)
    data, chosen = arranged(site.data(case, board))
    data = proofs(data)
    (path.parent / "data.js").write_text(site.script(data), encoding="utf-8")
    pictured = ("every kind of line", "both parents confirmed", "one parent only")
    views = [(label.split()[0], f"#/pedigree/{chosen[label]}") for label in pictured]
    look.views("links", path, views + [("proof", "#/proof/C1")])

    page = look.open(path, 1440)
    for at, (kind, rating, reviewed, banded) in enumerate(PROOFS, 1):
        page.evaluate("hash => { location.hash = hash }", f"#/proof/C{at}")
        page.wait_for_timeout(60)
        found = page.locator("main .side-note h2 .checked").count()
        if (found, page.locator("main .checked").count()) != (banded, banded):
            look.fail("checked by", f"a {rating} {kind}, reviewed {reviewed}, carries {found}")
    page.context.close()

    relatives = folder / "links-relatives" / "copy"
    site.share(case, board, relatives)
    for copy, address in (("the family's", path), ("the relatives'", relatives / "index.html")):
        page = look.open(address, 390)
        foot = page.locator("#foot").inner_text()
        if "Made with Kinsmith" not in foot:
            look.fail("footer", f"{copy} copy does not say what made it: {foot!r}")
        page.context.close()

    for living, unsure, words in NAMED:
        counts = dict(data["counts"], living=living, unsure=unsure)
        (path.parent / "data.js").write_text(site.script(dict(data, counts=counts)), encoding="utf-8")
        page = look.open(path, 1440)
        said = page.locator("#foot p").first.inner_text()
        if said != f"Private. This names {words}":
            look.fail("footer", f"{living} living and {unsure} who may be: {said!r}")
        page.context.close()

    for scheme in SCHEMES:
        page = look.open(path, 1440, scheme)
        styles = {}
        for label, (_, _, above, below) in LINES.items():
            page.evaluate("hash => { location.hash = hash }", f"#/pedigree/{chosen[label]}")
            page.wait_for_timeout(60)
            found = {True: [], False: []}
            for up, lines in page.evaluate(DRAWN):
                found[up] = [line["name"] for line in lines]
                for line in lines:
                    styles[line["name"]] = line
            if (found[True], found[False]) != (above, below):
                look.fail("lines", f"{label}: drew {found[True]} above and {found[False]} below")
        named = (SURE, "probable", SAID, "vouched", "open", "root", "open root")
        if set(named) <= set(styles):
            sure, thin, told, word, gap, root, unsure = (styles[name] for name in named)
            apart = sure["band"] == thin["band"] != "" and sure["thick"] > 2 * thin["thick"] > 0
            apart = apart and told["said"] and word["said"] and not (told["band"] or word["band"])
            apart = apart and not (gap["band"] or gap["said"]) and gap["bar"] != sure["bar"]
            if not (apart and root["bar"] == sure["bar"] != sure["band"] and unsure["bar"] == gap["bar"]):
                look.fail("lines", f"{scheme}: the lines do not look apart: {styles}")
        else:
            look.fail("lines", f"{scheme}: the lines are not named by their state: {sorted(map(str, styles))}")
        page.context.close()

    ranked_alike(look, path, data, styles)


# The menu in full. The timeline, the stories and the stats are there only while they have something to show.
MENU = ["Home", "Tree", "Timeline", "Stories", "People", "Sources", "Stats", "Research"]
NEWER = {"events": "Timeline", "stories": "Stories", "stats": "Stats"}


def to(page, address):
    page.evaluate("hash => { location.hash = hash }", address)
    page.wait_for_timeout(60)


def menu(page):
    return [entry.inner_text() for entry in page.locator(".mast nav a").all() if entry.is_visible()]


def counted(folder):
    """A few invented ancestors with a link rated each way, one record read twice and some searches. The numbers in
    `by_hand` were counted from this list.
    """
    make = site_data.Maker(folder, 8)
    names = ("Ada Quillfeather", "Tobias Quillfeather", "Wenna Marrowby", "Silas Quillfeather", "Odile Thistlewood")
    names += ("Ada Thistlewood", "Bram Marrowby", "Caspar Quillfeather")
    for i, name in enumerate(names):
        make.person(name, 2 if i else 0, dates=not i)
    register = make.source("Parish register of Nether Sallow, 1820", url="https://records.example.org/1")
    index = make.source("Printed index to that register", copy_of=register)
    will = make.source("Will of Silas Quillfeather, proved 1851")
    told = make.source("Told by a relative at the kitchen table")
    stone = make.source("Gravestone at Thistle End", url="https://stones.example.net/4")
    links = (
        ("P1", "P2", "father", "confirmed", (register, index)),
        ("P1", "P3", "mother", "probable", (register,)),
        ("P2", "P4", "father", "confirmed", (will,)),
        ("P4", "P8", "father", "confirmed", (stone,)),
        ("P2", "P5", "mother", "uncertain", (will,)),
        ("P2", "P6", "mother", "uncertain", (stone,)),
        ("P3", "P7", "father", "family", (told,)),
    )
    for child, parent, role, rating, sources in links:
        access = "testimony" if rating == "family" else "original"
        rows = [make.reading(source, "p. 1", "Named there.", access=access) for source in sources]
        make.claim("parent", child, rating, f"{parent} is the {role} of {child}", rows, other=parent, role=role)
    board = make.save()
    make.searches(board, 7)
    return make.case, board


def by_hand(data):
    """The `stats` of the family in `counted`, in the shape the page data has them."""

    def row(generation, places, **filled):
        found = {rating: filled.get(rating, []) for rating in ("confirmed", "probable", "uncertain", "family")}
        return dict(generation=generation, places=places, open=places - sum(map(len, found.values())), **found)

    def grouped(name_of):
        records, found = {}, {}
        for source in sorted(data["sources"], key=lambda s: s["id"] != s["record"]):
            records.setdefault(source["record"], []).append(source)
        for key, same in records.items():
            found.setdefault(name_of(same), []).append(key)
        return [{"name": name, "sources": keys} for name, keys in sorted(found.items(), key=lambda g: -len(g[1]))]

    def site_of(same):
        return next((s["url"].split("/")[2] for s in same if s["url"]), "No web address")

    shown = {c["id"] for c in data["claims"] if not c.get("bare")}
    stats = {
        "links": [key for key in ("C1", "C2", "C3", "C4") if key in shown],
        "reach": [
            {"branch": 0, "generations": [row(1, 2, confirmed=[2], probable=[3])]},
            {"branch": 1, "generations": [row(2, 1, confirmed=[4]), row(3, 2, confirmed=[8])]},
            {"branch": 2, "generations": [row(2, 1, uncertain=[5]), row(3, 2)]},
            {"branch": 3, "generations": [row(2, 1, family=[6]), row(3, 2)]},
            {"branch": 4, "generations": [row(2, 1), row(3, 2)]},
        ],
        "kinds": grouped(lambda same: same[0]["kind"]),
        "sites": grouped(site_of),
    }
    if not data["share"]:
        results = [search["result"] for search in data["searches"]]
        stats["growth"] = [{"day": "2026-12-28", "links": ["C1", "C2", "C3"]}, {"day": "2026-12-30", "links": ["C4"]}]
        stats["searches"] = {r: results.count(r) for r in ("found", "partial", "absent", "unreadable", "blocked")}
        asked = [q["id"] for q in data["questions"]]
        stats["reviews"] = {"passed": [asked[0], asked[0], asked[1]], "returned": [asked[1]], "taken_back": []}
    return stats


def follow(look, page, where):
    """Each number on the stats page and each cell of its figure leads to a list, as long as it says. Returns
    how many were followed.
    """
    to(page, "#/stats")
    page.wait_for_selector("main .stats-head")  # a long page can take longer to draw than `to` waits
    numbers = page.locator("main a:has(b), main a.stats-cell").evaluate_all(
        "all => all.map(a => [a.getAttribute('data-key'), a.getAttribute('href'), a.classList.contains('stats-cell')"
        " ? String(a.querySelectorAll('.mark').length) : a.querySelector('b').textContent])"
    )
    followed = 0
    for key, href, shown in numbers:
        if key == "st-earliest":
            continue
        to(page, "#/stats")
        page.wait_for_selector("main .stats-head")
        page.evaluate("document.querySelectorAll('main details').forEach(part => (part.open = true))")
        page.locator(f"main a[data-key='{key}']").click()
        page.wait_for_timeout(60)
        n = int(shown.replace(",", ""))
        if href == "#/people":
            found = page.evaluate("Number(document.querySelector('main .head .aside').textContent.split(' ')[0])")
        else:
            # A long list also grows by itself and takes its button with it, so the button is pressed inside the page.
            while page.evaluate("Boolean(document.querySelector('main .list > button'))"):
                page.evaluate("document.querySelector('main .list > button')?.click()")
            found = page.locator("main .list .rows > li:not(.group)").count()
        if found != n:
            look.fail(where, f"{href} is shown as {n} and lists {found}")
        if page.locator("main h1").inner_text() == "Not in this tree":
            look.fail(where, f"{href} leads nowhere")
        followed += 1
    to(page, "#/stats")
    return followed


def figure(page):
    """The cells of the figure, the top row first: {"side-generation": [its signs, what is written beside them]}."""
    return dict(
        page.locator("main .stats-tree td[data-place]").evaluate_all(
            "all => all.map(cell => [cell.dataset.place, ["
            "[...cell.querySelectorAll('.mark')].map(sign => sign.classList[1].slice(2)),"
            " cell.querySelector('.stats-of, .stats-yet')?.textContent || '']])"
        )
    )


def small_targets(page, least):
    return page.locator("main a, main summary").evaluate_all(
        "(all, least) => all.filter(a => a.checkVisibility()).map(a => [a.textContent.trim().slice(0, 30),"
        " a.getBoundingClientRect()]).filter(([, box]) => box.height < least || box.width < 24)"
        ".map(([words, box]) => `${words} ${Math.round(box.width)} by ${Math.round(box.height)}`)",
        least,
    )


def born_in(person, years):
    """The person as if this birth were the one beside their name."""
    if person["id"] not in years:
        return person
    row = {"event": "birth", "date": years[person["id"]], "mark": "uncertain", "claim": None}
    return dict(person, born_short=row["date"], years=[row, *(y for y in person["years"] if y["event"] != "birth")])


def earliest_year(look, path, data):
    """The page behind the earliest year lists each date that carries it, and no record: a year in a citation is that of
    a collection, an image or a film. A claim that the copy for relatives left nothing else of has no page of its own,
    so it leads to the person."""
    cited = dict(data["sources"][0], id="S901", citation="Births of Nether Sallow, 1712-1975, database")
    bare = dict(
        data["claims"][0], id="C901", kind="fact", event="birth", person="P2", other=None, role=None, summary=""
    )
    bare.update(date="1712", date_short="1712", reason="", evidence=[], less=True, bare=True, rating="confirmed")
    other = dict(bare, id="C902", person="P3", rating="uncertain")  # another birth of P3 stands beside their name
    more = dict(data, sources=[*data["sources"], cited], claims=[*data["claims"], bare, other], revision="year")
    more["people"] = [born_in(one, {"P2": "1712", "P3": "about 1799"}) for one in data["people"]]
    next(p for p in more["people"] if p["id"] == "P2")["years"][0].update(claim="C901", mark=None)
    more["earliest"] = {"year": "1712", "proved": True}
    (path.parent / "data.js").write_text(site.script(more), encoding="utf-8")
    page = look.open(path, 1440)
    to(page, "#/stats/earliest")
    rows = page.locator("main .list .rows > li a").evaluate_all("all => all.map(a => a.getAttribute('href'))")
    if rows != ["#/person/P2"]:
        look.fail("earliest", f"the page behind the earliest year leads to {rows}")
    page.context.close()


def no_record(look, path, data):
    """The picture of a place is in no count of records and in no list behind one. The sources name it apart."""
    seen = dict(data["sources"][0], id="S900", record="S900", kind="Pictures of places", picture=True, claims=[])
    seen["citation"] = f"The mill at Nether Sallow, engraved in {data['earliest']['year'].split()[-1]}"
    (path.parent / "data.js").write_text(
        site.script(dict(data, sources=[*data["sources"], seen], revision="seen")), encoding="utf-8"
    )
    page = look.open(path, 1440)
    for address in ("#/stats/records", "#/stats/earliest"):
        to(page, address)
        text = page.locator("main .list").inner_text()
        if "engraved" in text or not page.locator("main .list .rows > li").count():
            look.fail("pictures", f"{address} lists the picture of a place, or nothing: {text!r}")
    to(page, "#/sources")
    head = page.locator("main .head .aside").inner_text()
    if "4 separate records" not in head or "1 picture of a place" not in head:
        look.fail("pictures", f"the head of the sources says {head!r}")
    kinds = page.locator("main .tools select[data-key='sources-kind']")
    if "Pictures of places" not in kinds.locator("option").all_inner_texts():
        look.fail("pictures", "the pictures of places are not a kind of their own")
    else:
        kinds.select_option("Pictures of places")
        page.wait_for_timeout(60)
        rows = page.locator("main .rows > li:has(a, button, summary)").all_inner_texts()
        if len(rows) != 1 or "engraved" not in rows[0]:
            look.fail("pictures", f"the kind for pictures of places holds {rows}")
    page.context.close()
    (path.parent / "data.js").write_text(site.script(data), encoding="utf-8")


def stats_page(look, folder):
    """The stats: every number leads to what it counts, the places match a count made by hand, and the copy for
    relatives and a case with nothing yet are told apart.
    """
    case, board = counted(folder / "counted")
    path, relatives = site.build(case, board), folder / "counted-relatives" / "copy"
    site.share(case, board, relatives)
    data, copy = site.data(case, board), site.share_data(case, board)
    data, copy = dict(data, stats=by_hand(data)), dict(copy, stats=by_hand(copy))
    born = {"P2": "1801", "P3": "about 1799", "P4": "1770"}
    data = dict(data, people=[born_in(one, born) for one in data["people"]])
    for place, found in ((path, data), (relatives / "index.html", copy)):
        (place.parent / "data.js").write_text(site.script(found), encoding="utf-8")
    views = [("stats", "#/stats"), ("searched", "#/research/found"), ("records", "#/stats/records")]
    look.views("counted", path, views)
    look.views("counted-shared", relatives / "index.html", [("stats", "#/stats")])

    earliest_year(look, path, data)
    no_record(look, path, data)
    page = look.open(path, 1440)
    to(page, "#/stats")
    head = page.locator("main .stats-head b").all_inner_texts()
    if len(head) != 4 or head[:3] != ["8", "4", "4"] or data["counts"]["records"] != 4:
        look.fail("stats", f"the four numbers are {head}, with {data['counts']['records']} records")
    # One figure: the oldest generation on top as in the tree, a sign for each ancestor found, and no dashes.
    empty, only = [[], ""], lambda *signs: [list(signs), ""]
    wanted = {
        "1-3": [["confirmed"], "1 of 2"], "2-3": empty, "3-3": empty, "4-3": empty,
        "1-2": only("confirmed"), "2-2": only("uncertain"), "3-2": only("family"), "4-2": [[], "Not found yet"],
        "0-1": only("confirmed", "probable"),
    }  # fmt: skip
    if list(figure(page).items()) != list(wanted.items()):
        look.fail("stats", f"the figure holds {figure(page)}")
    years = page.locator("main .stats-tree tbody th").evaluate_all(
        "all => all.map(row => row.querySelector('small')?.textContent || '')"
    )
    if years != ["", "born 1770", "born about 1799 to 1801"]:
        look.fail("stats", f"the rows say these years: {years}")
    # "After" and "before" are never told as "about", alone or at one end of a stretch.
    limits = {"P2": "after 1801", "P3": "about 1799", "P4": "before 1770"}
    people = [born_in(one, limits) for one in data["people"]]
    bounded = dict(data, people=people)
    (path.parent / "data.js").write_text(site.script(bounded), encoding="utf-8")
    other = look.open(path, 1440)
    to(other, "#/stats")
    said = other.locator("main .stats-tree tbody th").evaluate_all(
        "all => all.map(row => row.querySelector('small')?.textContent || '')"
    )
    if said != ["", "born before 1770", "born about 1799 to after 1801"]:
        look.fail("stats", f"a limit is not kept in the years of a generation: {said}")
    other.context.close()
    (path.parent / "data.js").write_text(site.script(data), encoding="utf-8")
    spoken = page.locator("main a.stats-cell").evaluate_all("all => all.map(cell => cell.ariaLabel)")
    if not all(spoken) or len(set(spoken)) != len(spoken):
        look.fail("stats", f"a cell has no name of its own: {spoken}")
    grown = page.locator("main section:has(h2:text('How it grew'))")
    said = " ".join(grown.inner_text().split())
    if grown.locator(".stats-tallies").count() or "3 links established on 28 December 2026 and 1 on 30" not in said:
        look.fail("stats", f"two days are not said in one line: {said!r}")
    # One review for each time a question was looked at, so these count reviews and not questions.
    said = [page.locator(f"main [data-key='st-review-{n}'] .stats-n").inner_text() for n in ("passed", "returned")]
    if said != ["3 reviews", "1 review"]:
        look.fail("stats", f"the reviews are counted as {said}")
    for key in ("st-kind", "st-site"):
        groups = page.locator(f"main a[data-key^='{key}']").evaluate_all(
            "all => all.map(a => [a.querySelector('b').textContent, a.querySelectorAll('.stats-marks i').length])"
        )
        groups = [(int(n), marks) for n, marks in groups]
        if sum(n for n, _ in groups) != 4 or any(n != marks for n, marks in groups):
            look.fail("stats", f"{key}: numbers and marks are {groups} for 4 records")
    if follow(look, page, "stats") < 15:
        look.fail("stats", "fewer numbers can be followed than the page has")
    for address, words in (
        ("#/stats/place.2.2", "Odile Thistlewood"),
        ("#/stats/place.2.2", "Ada Thistlewood"),
        ("#/stats/place.2.2", "Not settled"),
        ("#/stats/place.1.3", "Confirmed"),
        ("#/stats/earliest", "Will of Silas Quillfeather"),
    ):
        to(page, address)
        if address.endswith("earliest"):
            words = data["earliest"]["year"].split()[-1]
        if words not in page.locator("main .list").inner_text():
            look.fail("stats", f"{address} does not list {words!r}")
    for result in ("found", "absent"):
        to(page, f"#/research/{result}")
        kinds = page.locator("main .list .rows > li").evaluate_all("all => all.map(row => row.className)")
        if not kinds or set(kinds) != {f"search {result}"}:
            look.fail("stats", f"the search log narrowed to {result} shows {kinds}")
    to(page, "#/research")
    if page.locator("main h2", has_text="Recent searches").count() != 1:
        look.fail("stats", "the research page without a filter is not itself")
    to(page, "#/stats/place.9.9")
    if page.locator("main h1").inner_text() != "Not in this tree":
        look.fail("stats", "a list that is not there is not said to be missing")
    to(page, "#/stats")
    for name in small_targets(page, 24):
        look.fail("stats", f"too small to press: {name}")

    page.locator("main a[data-key='st-c-1-3']").focus()
    page.evaluate("scrollTo(0, 200)")
    where = "[location.hash, scrollY, document.activeElement.dataset.key]"
    before = page.evaluate(where)
    (path.parent / "data.js").write_text(site.script(dict(data, revision="after")), encoding="utf-8")
    page.locator(".news.show").wait_for(timeout=12000)
    if page.evaluate(where) != before:
        look.fail("stats", f"new data moved the reader: {before} became {page.evaluate(where)}")
    page.context.close()

    def row(side, generation, found):
        first = (side + 3) * 2 ** (generation - 2)
        cell = dict(generation=generation, places=2 ** (generation - 2), probable=[], family=[], confirmed=[])
        return dict(cell, uncertain=list(range(first, first + found)), open=cell["places"] - found)

    deep = [{"branch": 0, "generations": [data["stats"]["reach"][0]["generations"][0]]}]
    for side, found in ((1, (1, 2, 4, 7, 11, 30, 12, 6, 3)), (2, (1, 2, 4, 6, 6, 6, 6)), (3, (1, 2)), (4, (1, 2))):
        deep.append({"branch": side, "generations": [row(side, i + 2, n) for i, n in enumerate(found)]})
    days = [("2026-12-26", ["C1"]), ("2026-12-28", ["C2", "C3"]), ("2026-12-30", ["C4"])]
    large = dict(data["stats"], reach=deep, growth=[{"day": day, "links": links} for day, links in days])
    unsure = dict(data, stats=large, earliest={"year": "about 1594", "proved": False})
    # Years on every row, in their longest form: they are what makes the rows of a real family tall.
    born = {"P5": "about 1594", "P6": "1627"}
    unsure["people"] = [born_in(one, born) for one in data["people"]]
    lines = [dict(data["lines"][0], generation=g, number=2**g, person=who) for g in range(1, 11) for who in born]
    unsure["lines"] = data["lines"] + lines
    (path.parent / "data.js").write_text(site.script(unsure), encoding="utf-8")
    page = look.open(path, 1440)
    to(page, "#/stats")
    page.wait_for_selector("main .stats-head")
    cells = figure(page)
    notes = [cells.get(place, [None, None])[1] for place in ("1-5", "1-7")]
    if notes != ["7 of 8", ""]:
        look.fail("stats large", f"a row near its end and one of 32 places say {notes}")
    box = page.locator("main .stats-tree").bounding_box() if page.locator("main .stats-tree").count() else None
    if not box or box["height"] > 900 or len(cells) != 9 * 4 + 1:
        look.fail("stats large", f"ten generations are not one figure on one screen: {box}, {len(cells)} cells")
    year = page.locator("main [data-key='st-earliest']")
    label = year.locator("span").inner_text()
    if label != "earliest year" or not year.locator(".mark.r-uncertain").count():
        look.fail("stats large", f"a year nothing settled carries is labelled {label!r}")
    if re.search(r"\bproved\b", page.locator("main").inner_text()):
        look.fail("stats large", "the page says proved")
    year.click()
    page.wait_for_timeout(60)
    if "Not settled" not in page.locator("main").inner_text():
        look.fail("stats large", "the list behind the year does not say why it is open")
    to(page, "#/stats")
    totals = page.locator("main .stats-growth .stats-n b").all_inner_texts()
    if totals != ["1", "3", "4"]:
        look.fail("stats large", f"three days do not climb: {totals}")
    follow(look, page, "stats large")
    page.context.close()
    page = look.open(path, 390)
    to(page, "#/stats")
    page.wait_for_selector("main .stats-head")
    wide = page.evaluate("document.querySelector('main .stats-tree')?.getBoundingClientRect().right")
    if not wide or wide > 390 or page.locator("main .stats-sides-key").is_hidden():
        look.fail("stats phone", f"the figure ends at {wide}px, or nothing says which sign is which side")
    for name in small_targets(page, 44):
        look.fail("stats phone", f"under 44 pixels: {name}")
    tall = page.evaluate("document.querySelector('main .stats-tree')?.getBoundingClientRect().height")
    if not tall or tall > 844:
        look.fail("stats phone", f"ten generations take {tall}px, more than the screen of a phone")
    for place, many in (("1-8", "twelve"), ("2-7", "six")):
        signs = page.locator(f"main [data-place='{place}'] .mark")
        lines = len(set(signs.evaluate_all("all => all.map(sign => sign.getBoundingClientRect().top)")))
        if lines != 1:
            look.fail("stats phone", f"{many} signs of one cell stand on {lines} lines")
    page.context.close()

    # A long list of websites is folded after the eighth, and what is folded away is still there.
    many = [{"name": f"site-{n}.example.org", "sources": ["S1"]} for n in range(12)]
    folded = dict(data, stats=dict(data["stats"], sites=many))
    (path.parent / "data.js").write_text(site.script(folded), encoding="utf-8")
    page = look.open(path, 1440)
    to(page, "#/stats")
    words = page.locator("main summary").all_inner_texts()
    if words != ["4 more websites"] or page.locator("main a[data-key^='st-site']:visible").count() != 8:
        look.fail("stats", f"twelve websites are folded as {words}")
    else:
        page.locator("main summary").click()
        page.locator("main a[data-key='st-site-site-11.example.org']").click()
        page.wait_for_timeout(60)
        if page.locator("main .list .rows > li").count() != 1:
            look.fail("stats", "a folded website does not lead to its record")
    page.context.close()

    page = look.open(path, 390)
    to(page, "#/stats")
    for name in small_targets(page, 44):
        look.fail("stats phone", f"under 44 pixels: {name}")
    page.context.close()

    page = look.open(relatives / "index.html", 1440)
    to(page, "#/stats")
    text = page.locator("main").inner_text()
    for words in ("How it grew", "What was looked for", "What the second agent did"):
        if words in text:
            look.fail("stats shared", f"the copy for relatives has {words!r}")
    follow(look, page, "stats shared")
    to(page, "#/research/found")
    if page.locator("main .searches").count():
        look.fail("stats shared", "the copy for relatives shows searches")
    for address in ("#/stats/review.passed", "#/stats/day.2026-12-28"):
        to(page, address)
        if page.locator("main h1").inner_text() != "Not in this tree":
            look.fail("stats shared", f"{address} is there in the copy for relatives")
    page.context.close()

    case, board = site_data.new(folder / "nothing")
    path, data = site.build(case, board), site.data(case, board)
    empty_reach = [{"branch": 0, "generations": [dict(generation=1, places=2, open=2)]}]
    empty_reach += [{"branch": n, "generations": [dict(generation=2, places=1, open=1)]} for n in (1, 2, 3, 4)]
    for side in empty_reach:
        side["generations"][0].update(confirmed=[], probable=[], uncertain=[], family=[])
    nothing = {"links": [], "reach": empty_reach, "kinds": [], "sites": [], "growth": []}
    nothing["searches"] = dict.fromkeys(("found", "partial", "absent", "unreadable", "blocked"), 0)
    nothing["reviews"] = {"passed": [], "returned": [], "taken_back": []}
    (path.parent / "data.js").write_text(site.script(dict(data, stats=nothing)), encoding="utf-8")
    look.views("nothing", path, [("stats", "#/stats")])
    page = look.open(path, 1440)
    to(page, "#/stats")
    if page.locator("main .empty").count() != 5 or page.locator("main .stats-tree").count():
        look.fail("stats nothing", f"{page.locator('main .empty').count()} parts say what will appear, not 5")
    follow(look, page, "stats nothing")
    page.context.close()


def framed(look, folder):
    """The timeline, the stories and the stats: their entries, addresses and small pieces on other pages."""
    case, board = site_data.big(folder / "framed", size=60)
    path, relatives = site.build(case, board), folder / "framed-relatives" / "copy"
    site.share(case, board, relatives)
    data, copy = (site_data.viewed(found) for found in (site.data(case, board), site.share_data(case, board)))
    for name, place, found in (("framed", path, data), ("framed-shared", relatives / "index.html", copy)):
        (place.parent / "data.js").write_text(site.script(found), encoding="utf-8")
        newest, year = found["stories"][0], found["events"][len(found["events"]) // 2]["first"]
        views = [("home", "#/"), ("timeline", "#/timeline"), ("year", f"#/timeline/{year}"), ("stats", "#/stats")]
        views += [("stories", "#/stories"), ("story", f"#/story/{newest['id']}")]
        look.views(name, place, views + [("person", f"#/person/{newest['people'][0]}")])
        joined(look, name, place, found)
    menu_fits(look, path)
    left_out(look, path, data)
    arrives(look, path, data)


# Drawn by the script, so nothing is fetched: width and height of a landscape, a portrait, a panorama, a very small one.
SHAPES = {"land": (1600, 1000), "tall": (600, 900), "wide": (1800, 450), "tiny": (120, 90)}


def draw_pictures(folder):
    folder.mkdir(parents=True, exist_ok=True)
    for name, (w, h) in SHAPES.items():
        sun = f'<circle cx="{w * 0.76}" cy="{h * 0.24}" r="{h * 0.09}" fill="#f7f4e8"/>'
        hills = [
            ("#9a978c", f"M0 {h * 0.62} Q{w * 0.25} {h * 0.38} {w * 0.5} {h * 0.6} T{w} {h * 0.52} V{h} H0 Z"),
            ("#5d5b52", f"M0 {h * 0.78} Q{w * 0.35} {h * 0.64} {w * 0.7} {h * 0.8} T{w} {h * 0.74} V{h} H0 Z"),
            ("#34332e", f"M{w * 0.2} {h * 0.74} V{h * 0.6} L{w * 0.26} {h * 0.53} L{w * 0.32} {h * 0.6} V{h * 0.74} Z"),
        ]
        drawing = (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
            f'<rect width="{w}" height="{h}" fill="#d9d6cc"/>{sun}'
            + "".join(f'<path d="{d}" fill="{fill}"/>' for fill, d in hills)
            + "</svg>"
        )
        (folder / f"{name}.svg").write_text(drawing, encoding="utf-8")


def picture(shape, kind, after, caption):
    w, h = SHAPES[shape]
    return {
        "file": f"pictures/{shape}.svg",
        "width": w,
        "height": h,
        "kind": kind,
        "caption": caption,
        "credit": "Drawn for this test. Free to use.",
        "words": f"A drawing of hills, {shape}.",
        "after": after,
        "source": "S999",  # no record of the page's, as in a copy for relatives
    }


def tales(data):
    """Three stories, newest first, with what `viewed` has not: doubt, the family's word, no side, years or place."""
    claims, people = {c["id"]: c for c in data["claims"]}, {p["id"]: p for p in data["people"]}

    def said(key, text, claim=True, reading=True):
        first = claims[key]["evidence"][0]
        readings = [{"source": first["source"], "says": first["says"]}] if reading else []
        return {"text": text, "claims": [key] if claim else [], "readings": readings}

    def tale(number, rating, key, title, side, first, last, place):
        who = [claims[key]["person"], claims[key]["other"]]
        return {
            "id": f"T{number}",
            "title": title,
            "place": place,
            "people": who,
            "opening": said(key, f"{people[who[0]]['name']} is named in an old register."),
            "paragraphs": [
                [said(key, "The link is in the parish book.", reading=False), said(key, "One line says more.", False)],
                [said(key, "That is all the entry holds.")],
            ],
            "unknown": [said("C8", "No record says who the other parent was.", reading=False)],
            "branch": side,
            "first": first,
            "last": last,
            "rating": rating,
            "review": {"reviewer": "reviewer-77", "date": "2026-12-30"},
        }

    found = [
        tale(3, "confirmed", "C9", "The register at Nether Sallow", 2, 1860, 1891, "Nether Sallow"),
        tale(2, "probable", "C7", "A marriage and two names", 1, 1874, 1874, "Thistle End"),
        tale(1, "family", "C12", "What the family told", None, None, None, ""),
    ]
    # A sentence that quotes one record and rests on a link that stands on another.
    found[0]["paragraphs"][1][0]["readings"] = said("C7", "")["readings"]
    found[0]["pictures"] = [
        picture("land", "place", 0, said("C9", "Nether Sallow from the mill road, about 1890.")),
        picture("tall", "family", 1, said("C9", "The portrait kept with the register.")),
        picture("wide", "record", 2, said("C9", "The page of the register, across both leaves.")),
    ]
    found[0]["pictures"][0]["source"] = data["sources"][0]["id"]
    found[1]["pictures"] = [
        picture("tiny", "family", 0, said("C7", "A stamp-sized print of the couple.")),
        picture("land", "place", 1, said("C7", "Thistle End as it was.")),
    ]
    return found


def stories_pages(look, folder):
    """The list and the reading page: a sentence opens its record by mouse, finger and key, and stays open."""
    case, board = site_data.big(folder / "tales", size=60)
    path, relatives = site.build(case, board), folder / "tales-relatives" / "copy"
    site.share(case, board, relatives)
    data = site_data.viewed(site.data(case, board))
    for claim in data["claims"]:
        claim["reason"] = "REASONWORD " + claim.get("reason", "")
    data = dict(data, stories=tales(data), stories_out=1, stories_why="1 story is not shown now: something changed.")
    file = path.parent / "data.js"
    draw_pictures(path.parent / "pictures")
    file.write_text(site.script(data), encoding="utf-8")
    views = [("list", "#/stories")] + [(s["id"], f"#/story/{s['id']}") for s in data["stories"]]
    look.views("tales", path, views)
    pictured(look, path, data)
    listed_stories(look, path, data)
    for width, touch in ((1440, False), (390, True)):
        pressed(look, path, data, width, touch)
    printed(look, path, data)
    runs_beside(look, path, data)
    stays_open(look, path, data)
    told_in_history(look, path, data)
    sources_say(look, path, data)
    none_to_read(look, path, data)
    for_relatives(look, relatives / "index.html", site_data.viewed(site.share_data(case, board)), case)


def sentences(story):
    """In reading order: a picture's caption is read where the picture stands."""

    def captions(after):
        return [p["caption"] for p in story.get("pictures", []) if p["after"] == after]

    body = [s for n, paragraph in enumerate(story["paragraphs"], 1) for s in [*paragraph, *captions(n)]]
    return [story["opening"], *captions(0), *body, *story["unknown"]]


BOXES = """() => {
    const box = e => {
        const r = e.getBoundingClientRect()
        return {x: r.x, y: r.y, w: r.width, h: r.height, r: r.right, b: r.bottom}
    }
    return {
        figures: [...document.querySelectorAll('main .story-picture')].map(f => {
            const img = f.querySelector('img')
            const shown = img && img.checkVisibility()
            return {...box(f), img: shown ? box(img) : null, fit: shown ? getComputedStyle(img).objectFit : '',
                broken: shown && img.complete && !img.naturalWidth, alt: img ? img.alt : '', text: f.innerText}
        }),
        pars: [...document.querySelectorAll('main .story-text .story-par')].map(box),
        opening: box(document.querySelector('main .story-opening')),
        sideways: document.querySelector('main').scrollWidth - document.querySelector('main').clientWidth,
    }
}"""


def pictured(look, path, data):
    """Pictures: the first one large under the opening, the others beside their paragraph, none cropped or broken."""
    first, small = data["stories"][0], data["stories"][1]
    for width in (1440, 390):
        name = f"pictured {width}"
        page = look.open(path, width)
        to(page, f"#/story/{first['id']}")
        page.wait_for_function("[...document.querySelectorAll('main img')].every(i => i.complete)")
        found = page.evaluate(BOXES)
        figures, pars = found["figures"], found["pars"]
        if len(figures) != len(first["pictures"]) or not all(f["img"] for f in figures):
            look.fail(name, f"{len(figures)} of {len(first['pictures'])} pictures are shown")
            page.context.close()
            continue
        for shown, asked in zip(figures, first["pictures"]):
            img, ratio = shown["img"], asked["width"] / asked["height"]
            if abs(img["w"] / img["h"] - ratio) > 0.02 * ratio or shown["fit"] == "cover":
                look.fail(name, f"{asked['file']} is cropped or stretched: {img['w']}x{img['h']}")
            if shown["alt"] != asked["words"] or asked["credit"] not in shown["text"]:
                look.fail(name, f"{asked['file']} lacks its words or its credit")
            if ("Not the family" in shown["text"]) != (asked["kind"] == "place"):
                look.fail(name, f"{asked['file']}, kind {asked['kind']}, says wrongly whether it shows the family")
            if img["r"] > width:
                look.fail(name, f"{asked['file']} runs off the page")
        lead = figures[0]
        if not (found["opening"]["b"] <= lead["y"] + 1 and lead["b"] <= pars[0]["y"] + 1):
            look.fail(name, "the first picture does not stand between the opening and the first paragraph")
        if lead["img"]["y"] >= WIDTHS[width] * 0.75:
            look.fail(name, f"the first picture starts {lead['img']['y']} down, out of the first sight of the story")
        if width == 1440:
            if lead["img"]["w"] < pars[0]["w"] * 1.3 or lead["img"]["h"] > WIDTHS[width]:
                size = f"{lead['img']['w']}x{lead['img']['h']}"
                look.fail(name, f"the first picture is {size}, the text {pars[0]['w']} wide")
            for shown, par in zip(figures[1:], pars):
                if shown["x"] < par["r"] or abs(shown["y"] - par["y"]) > 40:
                    look.fail(name, "a picture does not stand beside its paragraph")
        else:
            for shown, par, after in zip(figures[1:], pars, pars[1:]):
                if not (par["b"] <= shown["y"] + 1 and shown["b"] <= after["y"] + 1):
                    look.fail(name, "on a phone a picture does not follow its paragraph")
        caption = page.locator("main .story-picture [aria-expanded]").first
        caption.click()
        says = first["pictures"][0]["caption"]["readings"][0]["says"]
        if says not in page.locator(f"#{caption.get_attribute('aria-controls')}").inner_text():
            look.fail(name, "pressing a caption does not show its record")
        credits = page.locator("main .story-credit").evaluate_all(
            "all => all.map(c => c.querySelector('a')?.getAttribute('href') || '')"
        )
        if credits != [f"#/sources/{first['pictures'][0]['source']}", "", ""]:
            look.fail(name, f"a credit should lead to its source only when the page has that record: {credits}")
        record = page.locator(f"#{caption.get_attribute('aria-controls')}").bounding_box()
        if page.locator("main .story-credit").first.bounding_box()["y"] > record["y"]:
            look.fail(name, "an open record stands between a picture and its credit")
        caption.click()
        heads = page.locator("main aside h2").evaluate_all("all => all.map(h => h.getBoundingClientRect().top)")
        if width == 1440 and max(heads) - min(heads) > 2:
            look.fail(name, f"the two columns under the story do not start level: {heads}")
        look.check(page, f"tales pictured {width} light")
        look.picture(page, f"tales-pictured-{width}-light")

        to(page, f"#/story/{small['id']}")
        tiny = page.evaluate(BOXES)["figures"][0]
        if not tiny["img"] or tiny["img"]["w"] > small["pictures"][0]["width"] + 1:
            look.fail(name, f"a very small picture is blown up: {tiny['img']}")
        page.context.close()
    unopened(look, path, data)
    pictured_elsewhere(look, path, data)


RUN = """() => {
    const box = e => {
        const r = e.getBoundingClientRect()
        return {x: r.x, y: r.y, w: r.width, h: r.height, r: r.right, b: r.bottom}
    }
    const pars = [...document.querySelectorAll('main article > .story-par')]
    return {
        pars: pars.map(box),
        picture: box(document.querySelector('main article .story-picture')),
        unknown: box(document.querySelector('main article > section h2')),
        below: box(document.querySelector('main aside')),
        record: [...document.querySelectorAll('main article .story-ground:not([hidden])')].map(box)[0],
    }
}"""


def runs_beside(look, path, data):
    """A picture taller than its paragraph: the story goes on beside it, and nothing is laid over anything."""
    file = path.parent / "data.js"
    story = data["stories"][0]
    lead, tall = (next(p for p in story["pictures"] if p["after"] == after) for after in (0, 1))
    for after, width in itertools.product((1, 2), (768, 1024, 1440)):
        name = f"runs beside paragraph {after}, {width}"
        one = {**story, "pictures": [lead, dict(tall, after=after)]}
        file.write_text(site.script(dict(data, stories=[one], revision=name)), encoding="utf-8")
        page = look.open(path, width)
        to(page, f"#/story/{story['id']}")
        page.wait_for_function("[...document.querySelectorAll('main img')].every(i => i.complete)")
        for pressed_first in (False, True):
            if pressed_first:
                page.locator("main article > .story-par [aria-expanded]").first.click()
            found = page.evaluate(RUN)
            first, second = found["pars"][:2]
            own = found["pars"][after - 1]
            picture, unknown = found["picture"], found["unknown"]
            if width < 861:
                next_part = second if after == 1 else unknown
                if not (own["b"] <= picture["y"] + 1 and picture["b"] <= next_part["y"] + 1):
                    look.fail(name, "in one column the picture does not stand between its paragraph and the next")
                continue
            if second["y"] - first["b"] > 24:
                look.fail(name, f"the next paragraph waits {second['y'] - first['b']:.0f}px for the picture to end")
            if unknown["y"] - second["b"] > 90:
                look.fail(name, f"what the records do not say waits {unknown['y'] - second['b']:.0f}px")
            if abs(picture["y"] - own["y"]) > 4:
                look.fail(name, f"the picture starts {picture['y'] - own['y']:.0f}px from its paragraph")
            words = [first, second, unknown, *([found["record"]] if pressed_first else [])]
            if any(part["r"] > picture["x"] for part in words):
                look.fail(name, "words or a record lie under the picture")
            if found["below"]["y"] < picture["b"]:
                look.fail(name, "what stands under the story runs into the picture")
        look.check(page, f"tales runs beside {width} light")
        page.context.close()
    file.write_text(site.script(data), encoding="utf-8")


def unopened(look, path, data):
    """A picture that cannot be opened leaves its caption and its words, and no broken sign."""
    file, before = path.parent / "data.js", len(look.problems)
    small = data["stories"][1]
    gone = dict(small["pictures"][1], file="pictures/gone.svg")
    broken = {**small, "pictures": [gone]}
    file.write_text(site.script(dict(data, stories=[broken])), encoding="utf-8")
    page = look.open(path, 1440)
    for address in (f"#/story/{broken['id']}", "#/stories", "#/"):
        to(page, address)
        page.wait_for_function('!document.querySelector("main img[src*=gone]")', timeout=4000)
    to(page, f"#/story/{broken['id']}")
    text = page.locator("main .story-picture").inner_text()
    if gone["words"] not in text or gone["caption"]["text"] not in text:
        look.fail("unopened", f"a picture that cannot be opened leaves {text!r}")
    page.context.close()
    # The browser's own note that the file is not there is what this asks for.
    look.problems[before:] = [p for p in look.problems[before:] if "ERR_FILE_NOT_FOUND" not in p]
    file.write_text(site.script(data), encoding="utf-8")


def pictured_elsewhere(look, path, data):
    """A small picture in the list and on Home; without one they stay whole. And the story on paper."""
    file = path.parent / "data.js"
    page = look.open(path, 1440)
    for story in data["stories"]:
        to(page, "#/stories")
        row = page.locator(f"main a[href='#/story/{story['id']}']").first
        if bool(row.locator("img").count()) != bool(story.get("pictures")):
            look.fail("pictured list", f"{story['id']} has {row.locator('img').count()} pictures in the list")
    to(page, "#/")
    home = page.locator(".stories-home")
    shot, words = home.locator("img"), home.inner_text()
    if not shot.count() or shot.bounding_box()["width"] < 300 or "Not the family" not in words:
        look.fail("pictured home", "the newest story's picture is small on Home, or can be taken for the family")
    apart = home.locator(".stories-words").bounding_box()["x"] - sum(shot.bounding_box()[k] for k in ("x", "width"))
    if apart > 64:
        look.fail("pictured home", f"the words of the newest story stand {apart} from its picture")
    look.picture(page, "tales-pictured-home-1440-light")
    plain = [{**s, "pictures": []} for s in data["stories"]]
    for stories in (data["stories"], plain):
        later = dict(data, stories=stories, revision=str(len(stories[0]["pictures"])))
        file.write_text(site.script(later), encoding="utf-8")
        page.reload()
        to(page, "#/")
        right = page.locator(".stories-home .title").bounding_box()
        frame = page.locator("main").bounding_box()
        reach = max(e["x"] + e["width"] for e in (right, page.locator(".stories-home a").first.bounding_box()))
        if reach < frame["x"] + frame["width"] * 0.6:
            look.fail("pictured home", "half of the newest story's place on Home is empty")
    file.write_text(site.script(data), encoding="utf-8")
    page.reload()
    to(page, f"#/story/{data['stories'][0]['id']}")
    page.emulate_media(media="print")
    kept = page.locator("main .story-picture").evaluate_all(
        "all => all.map(f => [getComputedStyle(f).breakInside, f.querySelector('img').checkVisibility(), f.innerText])"
    )
    credits = [p["credit"] for p in data["stories"][0]["pictures"]]
    if len(kept) != len(credits) or any(
        inside != "avoid" or not seen or credit not in said for (inside, seen, said), credit in zip(kept, credits)
    ):
        look.fail("pictured print", f"on paper the pictures are {kept}")
    page.context.close()


def listed_stories(look, path, data):
    page = look.open(path, 1440)
    to(page, "#/stories")
    text = page.locator("main").inner_text()
    wanted = ["1860 to 1891", "Nether Sallow", "1874", "probable", "family", data["stories_why"]]
    wanted += [s["title"] for s in data["stories"]]
    missing = [words for words in wanted if words.lower() not in text.lower()]
    if missing or "null" in text:
        look.fail("list", f"the list of stories lacks {missing}, or says null: {'null' in text}")
    if page.locator("main h2").count() < 3:
        look.fail("list", "the stories are not listed by side of the family")
    to(page, "#/")
    newest = page.locator("main a[href^='#/story/']").first.get_attribute("href")
    if newest != f"#/story/{data['stories'][0]['id']}":
        look.fail("list", f"Home offers {newest} and not the newest story")
    for story, others in (("T2", {"T3"}), ("T3", {"T2", "T1"}), ("T1", {"T3"})):  # by side: T2, T3, then no side
        to(page, f"#/story/{story}")
        turns = page.locator("main .story-turn a").evaluate_all("all => all.map(a => a.hash.split('/')[2])")
        if set(turns) != others:
            look.fail("list", f"{story} has {turns} before and after it")
    for story, word, expected in (("T3", "probable", False), ("T2", "probable", True), ("T1", "family", True)):
        to(page, f"#/story/{story}")
        head = page.locator("main .story-head").inner_text().lower()
        if (word in head) != expected:
            look.fail("doubt", f"above {story} the word {word!r} is {'missing' if expected else 'there'}")
        if "null" in page.locator("main").inner_text() or "reviewer-77" in page.content():
            look.fail("doubt", f"{story} says null or names the reviewer")
        if "REASONWORD" in page.content():
            look.fail("doubt", f"{story} repeats a reviewer's reason")
    page.context.close()


def pressed(look, path, data, width, touch):
    name = f"pressed {width}"
    page = look.open(path, width, has_touch=touch)
    story = data["stories"][0]
    to(page, f"#/story/{story['id']}")
    all_of_them = page.locator("main [aria-expanded]")
    if all_of_them.count() != len(sentences(story)):
        look.fail(name, f"{all_of_them.count()} of {len(sentences(story))} sentences can be pressed")
    says = story["opening"]["readings"][0]["says"]
    hidden = page.locator("main").inner_text()
    if says in hidden or page.locator("main [aria-expanded=true]").count():
        look.fail(name, "a record is shown before anything was pressed")
    small = all_of_them.evaluate_all(
        "all => all.filter(a => [...a.getClientRects()].some(r => r.height < 24)).map(a => a.textContent)"
    )
    if small:
        look.fail(name, f"sentences under 24 pixels high: {small}")
    first = all_of_them.first
    ground = page.locator(f"#{first.get_attribute('aria-controls') or 'none'}")
    first.tap() if touch else first.click()
    if first.get_attribute("aria-expanded") != "true" or says not in ground.inner_text():
        look.fail(name, "pressing the first sentence does not show its record's words")
    if not ground.locator("a[href='#/proof/C9']").count():
        look.fail(name, "the record under a sentence does not lead to the proof")
    look.check(page, f"tales pressed {width} light")
    look.picture(page, f"tales-pressed-{width}-light")
    first.tap() if touch else first.click()
    if first.get_attribute("aria-expanded") != "false" or ground.is_visible():
        look.fail(name, "pressing again does not put the record away")

    both = story["paragraphs"][1][0]
    last = all_of_them.nth(sentences(story).index(both))
    last.click()
    under = page.locator(f"#{last.get_attribute('aria-controls')}").inner_text()
    of_the_link = next(c for c in data["claims"] if c["id"] == both["claims"][0])["evidence"][0]["says"]
    if both["readings"][0]["says"] not in under or of_the_link not in under or "Speaks against" in under:
        look.fail(name, "under a sentence with a quote and a link, a record it rests on is missing or misnamed")
    last.click()

    second = all_of_them.nth(sentences(story).index(story["paragraphs"][0][0]))  # one in the text, not a caption
    second.focus()
    for key, expected in (("Enter", "true"), ("Space", "false"), ("Enter", "true")):
        page.keyboard.press(key)
        if second.get_attribute("aria-expanded") != expected:
            look.fail(name, f"after {key} the sentence is expanded={second.get_attribute('aria-expanded')}")
    page.keyboard.press("Tab")
    inside = "Boolean(document.activeElement.closest('.story-ground'))"
    if not page.evaluate(inside):
        look.fail(name, "Tab does not lead from an open sentence into its record")
    page.keyboard.press("Escape")
    if second.get_attribute("aria-expanded") != "false" or not second.evaluate("a => a === document.activeElement"):
        look.fail(name, "Escape does not close the record and give the focus back to its sentence")
    page.context.close()


def printed(look, path, data):
    page = look.open(path, 1440)
    story = data["stories"][0]
    to(page, f"#/story/{story['id']}")
    page.emulate_media(media="print")  # the heading still has the focus the page gave it
    if page.locator("main h1").evaluate("h => getComputedStyle(h).outlineStyle") != "none":
        look.fail("printed", "the box around the focused heading is printed")
    page.emulate_media(media="screen")
    page.locator("main [aria-expanded]").first.click()
    page.emulate_media(media="print")
    if page.locator("main .story-ground").first.is_visible() or page.locator("main .story-turn").is_visible():
        look.fail("printed", "an open record or the way to other stories is printed inside the story")
    notes = page.locator("main .story-records").inner_text()
    says = {r["says"] for s in sentences(story) for r in s["readings"]}
    if [words for words in says if words not in notes]:
        look.fail("printed", "the records at the end do not give the words the story rests on")
    numbers = page.locator("main .story-note").evaluate_all(
        "all => all.filter(a => a.checkVisibility()).map(a => a.textContent)"
    )
    entries = page.locator("main .story-records > ol > li").count()
    used = {int(n) for text in numbers for n in text.split(",")}
    jumbled = [text for text in numbers if text != ",".join(sorted(text.split(","), key=int))]
    if len(numbers) != len(sentences(story)) or used != set(range(1, entries + 1)) or jumbled:
        look.fail("printed", f"sentences are marked {numbers} for {entries} records")
    look.picture(page, "tales-printed")
    page.emulate_media(media="screen")
    if page.locator("main .story-note").first.is_visible():
        look.fail("printed", "the numbers of the notes are on the screen")
    page.context.close()


def stays_open(look, path, data):
    """New data arrives while a record is open: it stays open, with the focus where it was."""
    file = path.parent / "data.js"
    page = look.open(path, 1440)
    to(page, f"#/story/{data['stories'][0]['id']}")
    third = page.locator("main [aria-expanded]").nth(2)
    third.click()
    third.focus()
    page.evaluate("scrollTo(0, 200)")
    shown = "document.querySelectorAll('main [aria-expanded=true]').length"
    where = "[scrollY, document.activeElement.textContent, " + shown + "]"
    before = page.evaluate(where)
    file.write_text(site.script(dict(data, revision="later", built="later that day")), encoding="utf-8")
    page.locator("#foot", has_text="later that day").wait_for(timeout=12000)
    if before[2] != 1 or page.evaluate(where) != before:
        look.fail("stays open", f"{before} became {page.evaluate(where)}")
    page.context.close()
    file.write_text(site.script(data), encoding="utf-8")


def told_in_history(look, path, data):
    """A story's steps in the research history: plain words and a way to the story, never to a question."""
    file = path.parent / "data.js"

    def step(at, action, story, note=""):
        step = {"at": at, "action": action, "question": story, "title": f"Title of {story}", "note": note}
        return dict(step, agent="agent-5", by="agent-5")

    steps = [
        step(1798700006, "story-pass", "T3"),
        step(1798700005, "story-return", "T2", "the second sentence adds a motive"),
        step(1798700004, "story-submit", "T2"),
        step(1798700003, "story-start", "T2"),
        step(1798700002, "story-stop", "T8"),
        step(1798700001, "story-skip", "T9"),
        step(1798700000, "story-wanted", "T7"),
    ]
    file.write_text(site.script(dict(data, activity=steps)), encoding="utf-8")
    page = look.open(path, 1440)
    to(page, "#/research")
    history = page.locator("main .activity")
    text = history.inner_text() if history.count() else ""
    wanted = ["Title of T7", "Title of T8", "Title of T9", "adds a motive", "sent", "passed"]
    missing = [words for words in wanted if words not in text]
    if missing or "story-" in text:
        look.fail("history", f"the steps of stories are told as {text!r}")
    links = page.locator("main .activity a").evaluate_all("all => all.map(a => a.getAttribute('href'))")
    if sorted(links) != ["#/story/T2", "#/story/T3"]:
        look.fail("history", f"the steps of stories lead to {links}")
    page.context.close()
    file.write_text(site.script(data), encoding="utf-8")


def sources_say(look, path, data):
    """A source's page names the stories that show it or tell from it, and only stories that are on the page."""
    file = path.parent / "data.js"
    first, second, third = data["stories"]
    unused = dict(data["sources"][0], id="S900", record="S900", claims=[], citation="A photograph of the mill")
    spare = dict(unused, id="S901", record="S901", citation="A paper nobody has used")
    shows = dict(first, pictures=[dict(first["pictures"][0], source="S900"), *first["pictures"][1:]])
    reads = dict(second, opening=dict(second["opening"], readings=[{"source": "S900", "says": "The mill"}]))
    given = dict(data, sources=[*data["sources"], unused, spare], stories=[shows, reads, third])
    # A record that links rest on, quoted by the first story.
    quoted = first["opening"]["readings"][0]["source"]
    shown, told = f"Shown in the story “{first['title']}”", f"Told in the story “{second['title']}”"

    def card(page, source):
        to(page, f"#/source/{source}")
        found = page.locator("main .picked")
        return found.inner_text(), found.locator("a[href^='#/story/']").evaluate_all("all => all.map(a => a.hash)")

    file.write_text(site.script(given), encoding="utf-8")
    page = look.open(path, 1440)
    text, links = card(page, "S900")
    if shown not in text or told not in text or "Nothing rests" in text:
        look.fail("sources", f"the page of a picture that two stories use says {text!r}")
    if sorted(links) != sorted([f"#/story/{first['id']}", f"#/story/{second['id']}"]):
        look.fail("sources", f"the stories on a source's page lead to {links}")
    text, links = card(page, "S901")
    if "Nothing rests on this source yet" not in text or links:
        look.fail("sources", f"the page of an unused source says {text!r}")
    text, links = card(page, quoted)
    if f"Told in the story “{first['title']}”" not in text or "Shown in" in text:
        look.fail("sources", f"the page of a record that a story quotes says {text!r}")
    if not page.locator("main .picked a[href^='#/proof/']").count():
        look.fail("sources", "the links that rest on a source are gone from its page")
    page.context.close()

    # As in a copy for relatives that leaves the first story out: its source says nothing of it.
    file.write_text(site.script(dict(given, stories=[reads, third])), encoding="utf-8")
    page = look.open(path, 1440)
    text, links = card(page, "S900")
    if first["title"] in text or told not in text or links != [f"#/story/{second['id']}"]:
        look.fail("sources", f"a story that is not on the page is named on a source's page: {text!r}")
    page.context.close()
    file.write_text(site.script(data), encoding="utf-8")


def none_to_read(look, path, data):
    """Every story waits for another look: the entry stays, and the page says why there is nothing."""
    file = path.parent / "data.js"
    why = "2 stories are not shown now: something changed."
    file.write_text(site.script(dict(data, stories=[], stories_out=2, stories_why=why)), encoding="utf-8")
    page = look.open(path, 1440)
    to(page, "#/stories")
    if "Stories" not in menu(page) or why not in page.locator("main").inner_text():
        look.fail("none", "with every story held back, the page does not say so")
    look.check(page, "tales none 1440 light")
    look.picture(page, "tales-none-1440-light")
    page.context.close()
    file.write_text(site.script(data), encoding="utf-8")


def for_relatives(look, path, data, case):
    """The copy for relatives: nothing about a living person on the pages of stories, and no name of a reviewer."""
    (path.parent / "data.js").write_text(site.script(data), encoding="utf-8")
    living = [p["name"] for p in case.tree()["people"] if p["life"] == "living"]
    page = look.open(path, 1440)
    pages = [("#/", ".stories-home"), ("#/stories", "main")]
    for address, part in pages + [(f"#/story/{s['id']}", "main") for s in data["stories"]]:
        to(page, address)
        shown = page.locator(part)
        found = [name for name in living if name in shown.inner_text()]
        if found or "reviewer-" in shown.inner_html():
            look.fail("relatives", f"{address} names {found} or a reviewer")
    to(page, "#/stories")
    if data["stories_why"] not in page.locator("main").inner_text():
        look.fail("relatives", "the copy does not say that a story is left out")
    for person in (p["id"] for p in data["people"] if p["name"] == "Living person"):
        to(page, f"#/person/{person}")
        if page.locator("main a[href^='#/story/']").count():
            look.fail("relatives", "a living person's page leads to a story")


# Lives for the timeline: the side, whether the link is settled, and what happened in words.
LIVES = {
    "exact": (1, True, (("birth", "1800"), ("death", "1870"), ("residence", "1890"))),
    "rough": (1, True, (("birth", "about 1820"), ("migration", "1840"), ("death", "about 1880"))),
    "wed": (1, True, (("baptism", "1805"), ("burial", "1860"))),
    "born": (2, True, (("birth", "1830"),)),
    "died": (2, True, (("death", "1900"),)),
    "open": (2, False, (("birth", "1840"), ("death", "1890"))),
    "worked": (0, True, (("birth", "1850"), ("occupation", "1880"))),
    "seen": (0, True, (("marriage", "1872"),)),
    "limits": (0, True, (("birth", "before 1850"), ("death", "after 1891"))),
    "living": (0, True, (("birth", "1950"),)),
}
# For each: the years drawn solid, those over which a rough end fades, and the ends that no record sets.
LIFE_YEARS = {
    "exact": ((1800, 1870), None, ""),
    "rough": ((1825, 1875), (1815, 1885), ""),
    "wed": ((1805, 1860), None, ""),
    "born": ((1830, None), None, "after"),
    "died": ((None, 1900), None, "before"),
    "open": ((1840, 1890), None, ""),
    "worked": ((1850, 1880), None, "after"),
    "seen": ((None, None), None, "before after"),
    "limits": ((1850, 1891), None, "before after"),
    "living": ((1950, None), None, ""),
}
# Not in the direct line, so folded under their sides until somebody opens them.
FOLDED = ["exact", "born", "died", "open", "worked"]
BARS = """() => Object.fromEntries([...document.querySelectorAll('[data-life]')].map(row => {
  const span = name => {
    const found = [...row.querySelectorAll(name)].map(n => n.getBoundingClientRect())
    return found.length ? [Math.min(...found.map(b => b.left)), Math.max(...found.map(b => b.right))] : null
  }
  const box = row.getBoundingClientRect(), solid = row.querySelector('.timeline-solid')
  const open = [...row.querySelectorAll('.timeline-fade.open')]
  return [row.dataset.life, {
    sure: span('.timeline-solid'), doubt: span('.timeline-fade:not(.open)'),
    open: ['before', 'after'].filter(way => open.some(n => n.classList.contains(way))).join(' '),
    box: [box.left, box.top, box.right, box.bottom], lane: row.closest('[data-branch]').dataset.branch,
    fill: solid && getComputedStyle(solid).backgroundColor,
    ink: getComputedStyle(row.querySelector('.timeline-who')).color,
    words: row.querySelector('.timeline-who').textContent, age: row.querySelector('.timeline-age').textContent,
    alive: row.classList.contains('here'), may: row.classList.contains('may'),
    marks: [...row.querySelectorAll('[data-mark]')].map(m => m.dataset.mark),
  }]
}))"""
TICKS = """() => [...document.querySelectorAll('.timeline-tick')].map(t => {
  const box = t.getBoundingClientRect()
  return [+t.dataset.year, box.left + box.width / 2]
})"""


def known_lives(data):
    """The people who live the lives of LIVES, and their events with the years that `dates.read` gives their words."""
    on = {side: [p for p in data["people"] if p["branch"] == side] for side in (0, 1, 2)}
    who, events = {}, []
    for key, (side, sure, happened) in LIVES.items():
        person = who[key] = on[side].pop()
        person["life"] = "living" if key == "living" else "deceased"
        for what, words in happened:
            read = dates.read(words, census=True)
            row = {"id": f"{key}-{what}", "what": what, "people": [person["id"]], "branch": side, "sure": sure}
            row.update(first=read.first, last=read.last, date=words, place=f"Sallow Ford {len(events)}", claim=None)
            events.append(row)
    wedding = next(e for e in events if e["id"] == "seen-marriage")
    early = dict(wedding, id="wed-marriage", first=1825, last=1825, date="1825", place="Sallow Ford Church")
    early.update(people=[who["exact"]["id"], who["wed"]["id"]], branch=1)
    events.append(early)
    return who, events


def spans_of(data, events, mothers=None):
    """What chronicle.py makes of these events, where nobody has parents but those named here: {child: mother}."""
    links = {child: [dict(id=mother, role="mother", rating="confirmed")] for child, mother in (mothers or {}).items()}
    people = [dict(p, parents=links.get(p["id"], [])) for p in data["people"]]
    return chronicle.spans(dict(data, people=people), events)


def year_of(event):
    """The year a step or a press leads to: the year, the middle of a rough one, or the one limit there is."""
    first, last = event["first"] or event["last"], event["last"] or event["first"]
    return (first + last) // 2


# The first look at the picture: its names, the sorts of mark in it, what touches what, and the smallest letters.
CALM = """() => {
  const seen = node => {
    const b = node.getBoundingClientRect()
    return b.width && b.bottom > 0 && b.top < innerHeight && node.checkVisibility({ visibilityProperty: true })
  }
  const all = name => [...document.querySelectorAll('.timeline-chart ' + name)].filter(seen)
  const own = node => node.closest('[data-life]')?.dataset.life
  const boxed = node => {
    const words = document.createRange()
    words.selectNodeContents(node)
    const b = (node.getBBox || !node.textContent ? node : words).getBoundingClientRect()
    return { own: own(node), what: node.textContent, l: b.left, r: b.right, t: b.top, b: b.bottom }
  }
  const names = all('.timeline-who').map(boxed)
  const marks = all('.timeline-solid, .timeline-fade, .timeline-dot, .timeline-rise path')
  const look = node => {
    const s = getComputedStyle(node)
    if (node.getBBox) return s.stroke === 'none' && s.fillOpacity === '1' ? s.fill : 'drawn otherwise'
    return s.backgroundImage === 'none' ? s.backgroundColor : 'fades out'
  }
  const touch = (a, b) => a.own !== b.own && a.l < b.r - 1 && b.l < a.r - 1 && a.t < b.b - 1 && b.t < a.b - 1
  const bars = marks.map(boxed).filter(bar => bar.own)
  const touching = names.flatMap((name, i) => [...names.slice(i + 1), ...bars].filter(other => touch(name, other))
    .map(other => `${name.what} and ${other.what || 'a bar'}`))
  const said = node => [...node.childNodes].some(n => n.nodeType === 3 && n.textContent.trim())
  const letters = [...document.querySelectorAll('main *')].filter(n => said(n) && seen(n) && !n.closest('.timeline-sr'))
  return {
    names: names.length, sorts: [...new Set(marks.map(look))], touching,
    letters: Math.min(...letters.map(node => parseFloat(getComputedStyle(node).fontSize))),
    named: Math.min(...all('.timeline-who').map(node => parseFloat(getComputedStyle(node).fontSize))),
    cut: all('.timeline-who').filter(n => /…$/.test(n.textContent) || n.scrollWidth > n.clientWidth + 1)
      .map(n => n.textContent),
  }
}"""


# The hill as it is drawn: the years it stands on, its height in the year that is shown, and where the line crosses.
HILL = """() => {
  const rise = document.querySelector('.timeline-rise svg'), all = [...rise.querySelectorAll('path')]
  const box = rise.getBoundingClientRect(), { width, height } = rise.viewBox.baseVal
  const lines = [...document.querySelectorAll('.timeline-line')].map(n => n.getBoundingClientRect())
    .filter(b => b.width)
  const middle = lines.map(b => b.left + b.width / 2), x = (middle[0] - box.left) / box.width * width
  const high = path => Array.from({ length: height }, (_, n) => n)
    .filter(n => path.isPointInFill(new DOMPoint(Math.round(x), height - n - 0.75))).length
  const here = [...document.querySelectorAll('.timeline-life.here')]
  const track = [...document.querySelectorAll('.timeline-track')].map(n => n.getBoundingClientRect()).find(b => b.width)
  return {
    lines: middle, high: all.map(high), tones: all.map(path => getComputedStyle(path).fill), tall: box.height,
    here: [here.length, here.filter(n => !n.querySelector(':scope > .timeline-sign').matches('.unsure')).length],
    off: track ? Math.max(Math.abs(track.left - box.left), Math.abs(track.right - box.right)) : 0,
  }
}"""
# Who is alive in the year that is shown and in sight, below what stays at the top of the screen.
INSIGHT = """() => {
  const top = document.querySelector('.timeline-axis').getBoundingClientRect().bottom
  const seen = b => b.height && b.bottom > top && b.top < innerHeight
  return [...document.querySelectorAll('.timeline-life.here')].filter(n => seen(n.getBoundingClientRect())).length
}"""


def address(page):
    """Where the page is, asked of the page: Playwright hears of a new address a moment later."""
    return page.evaluate("location.hash")


def swipe(page, one, two):
    """A finger that goes from one place to another, as the browser itself gets it."""
    hand = page.context.new_cdp_session(page)
    hand.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": one[0], "y": one[1]}]})
    for n in range(1, 13):
        at = {"x": one[0] + (two[0] - one[0]) * n / 12, "y": one[1] + (two[1] - one[1]) * n / 12}
        hand.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [at]})
        page.wait_for_timeout(16)
    hand.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
    page.wait_for_timeout(250)


def calm(look, folder):
    """The timeline at first sight: few names, few sorts of mark, nothing that touches, and room on every screen."""
    case, board = site_data.big(folder / "timeline-calm", size=60)
    path = site.build(case, board)
    page = look.open(path, 1440)

    def wrong(what):
        look.fail("timeline at first sight", what)

    took = page.evaluate("""async () => {
      const start = performance.now()
      location.hash = '#/timeline'
      await new Promise(done => addEventListener('hashchange', done, { once: true }))
      document.querySelector('main').getBoundingClientRect()
      return performance.now() - start
    }""")
    if took > 300:
        wrong(f"it takes {took:.0f} ms to open")
    page.set_viewport_size({"width": 1440, "height": 900})
    page.wait_for_timeout(150)
    seen = page.evaluate(CALM)
    if not 6 <= seen["names"] <= 16:
        wrong(f"{seen['names']} names are in the first screen")
    if not 1 < len(seen["sorts"]) <= 3:
        wrong(f"the picture has {len(seen['sorts'])} sorts of mark: {seen['sorts']}")
    if seen["touching"]:
        wrong(f"{len(seen['touching'])} names touch a name or a bar of somebody else: {seen['touching'][:3]}")
    if seen["letters"] < 13 or seen["named"] < 15:
        wrong(f"the smallest letters are {seen['letters']} px, and names are {seen['named']} px")
    if seen["cut"]:
        wrong(f"names are cut: {seen['cut']}")
    lines = page.locator("main p").evaluate_all(
        """(all, top) => all.filter(p => p.checkVisibility() && !p.closest('.timeline-panel')
          && p.getBoundingClientRect().top < top).length""",
        page.locator(".timeline-axis").bounding_box()["y"],
    )
    if lines > 1:
        wrong(f"{lines} paragraphs of explanation stand before the picture")
    for width, height in ((390, 844), (768, 1024), (1024, 768), (1440, 900)):
        page.set_viewport_size({"width": width, "height": height})
        page.wait_for_timeout(100)
        wide = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        tall = page.evaluate("document.documentElement.scrollHeight") / height
        if wide > 0 or (width == 390 and tall > 3.3):
            wrong(f"at {width} it scrolls sideways by {wide}px and is {tall:.1f} screens long")
        if page.evaluate(CALM)["touching"] or page.evaluate(CALM)["cut"]:
            wrong(f"at {width} names touch or are cut: {page.evaluate(CALM)}")

    # The hill stands on the years of the rows, and is as high in each year as the number in its sentence.
    slider = page.locator("[role=slider]")
    first, last = (int(slider.get_attribute(f"aria-value{end}")) for end in ("min", "max"))
    away, places = [], set()
    for year in [*range(first, last, 7), last]:
        to(page, f"#/timeline/{year}")
        hill, said = page.evaluate(HILL), re.search(r", (\d+) of", panel(page))
        many = int(said[1]) if said else 0
        if hill["high"] != [many, hill["here"][1]] or hill["here"][0] != many:
            wrong(f"in {year} the hill is {hill['high']} high, {hill['here']} rows are alive, and it says {many}")
        if hill["off"] > 0.5 or len(hill["lines"]) != 2 or abs(hill["lines"][0] - hill["lines"][1]) > 0.5:
            wrong(f"in {year} the hill is not on the years of the rows: {hill}")
        way = page.locator(".timeline-seek")
        if way.is_visible() != (many > 0 and not page.evaluate(INSIGHT)):
            wrong(f"in {year} {page.evaluate(INSIGHT)} of {many} alive are in sight, and the way to them is wrong")
        if way.is_visible():
            away.append(year)
        if page.evaluate("scrollY"):
            wrong(f"{year} scrolls the page by itself")
        places.add(round(page.locator(".timeline-rise").bounding_box()["y"]))
    if not 80 <= hill["tall"] <= 110 or hill["tones"] != [
        page.locator(f".timeline-solid{kind}").first.evaluate("n => getComputedStyle(n).backgroundColor")
        for kind in (".doubt", ":not(.doubt)")  # a settled link alone does not make a bar dark
    ]:
        wrong(f"the hill is {hill['tall']}px high in {hill['tones']}, not in the two tones of the rows")
    if len(places) > 1:
        wrong(f"the hill moves up and down while the year goes along it: {sorted(places)}")
    if not away:
        wrong("there is no year here whose living are all out of sight, so the way to them is not tried")
    for year in away[:1] + away[-1:]:
        to(page, f"#/timeline/{year}")
        page.evaluate("scrollTo(0, 0)")
        page.wait_for_timeout(60)
        page.locator(".timeline-seek").click()
        page.wait_for_timeout(60)
        if not page.evaluate(INSIGHT) or page.locator(".timeline-seek").is_visible():
            wrong(f"the way to those alive in {year} leads to nobody")
        if not page.evaluate("document.activeElement.closest('.timeline-life.here, .timeline-fold') !== null"):
            wrong(f"the way to those alive in {year} leaves the focus behind")
    # What stays at the top: the hill too where the screen is high enough, and never so much that the rows have no room.
    for height, stays in ((900, True), (720, False)):
        page.set_viewport_size({"width": 1440, "height": height})
        page.evaluate("scrollTo(0, 1100)")
        page.wait_for_timeout(100)
        hill, axis = page.locator(".timeline-rise").bounding_box(), page.locator(".timeline-axis").bounding_box()
        menu = page.locator(".mast").bounding_box()
        if (hill["y"] >= menu["y"] + menu["height"] + 4) != stays or not 0 < axis["y"] + axis["height"] < height * 0.4:
            wrong(f"at {height} the hill is at {hill['y']:.0f}px and the years at {axis['y']:.0f}px")
    page.context.close()

    # A finger on a phone: along the hill or the handle it moves the year, and down the hill it moves the page.
    page = look.open(path, 390, has_touch=True, is_mobile=True)
    page.set_viewport_size({"width": 390, "height": 844})
    to(page, f"#/timeline/{first + 40}")
    for part in (".timeline-hill", ".timeline-year"):
        box, before = page.locator(part).bounding_box(), address(page)
        x, y = page.evaluate(HILL)["lines"][0], box["y"] + box["height"] / 2
        swipe(page, (x, y), (x + 90, y + 6))
        if address(page) == before or page.evaluate("scrollY") or str(address(page)[-4:]) not in panel(page):
            wrong(f"a finger along {part} leads from {before[-4:]} to {address(page)[-4:]}, or scrolls the page")
    box, before = page.locator(".timeline-hill").bounding_box(), address(page)
    swipe(page, (200, box["y"] + box["height"] - 10), (204, box["y"] - 200))
    if address(page) != before or not page.evaluate("scrollY"):
        wrong(f"a finger down the hill leads from {before[-4:]} to {address(page)[-4:]} and does not scroll")
    page.context.close()


def contrast(one, two):
    """How far two colours of the page stand apart, as WCAG counts it: 1 is not at all."""

    def light(colour):
        parts = [int(n) / 255 for n in re.findall(r"\d+", colour)[:3]]
        return sum(
            k * (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
            for k, c in zip((0.2126, 0.7152, 0.0722), parts)
        )

    high, low = sorted((light(one), light(two)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def panel(page):
    """What the year says, as it is seen."""
    return re.sub(r"\s+", " ", page.locator(".timeline-panel").inner_text())


def timeline(look, folder):
    """A bar for each life, a year that says who was alive and what happened, and the same as a list."""
    case, board = site_data.big(folder / "timeline", size=40)
    path = site.build(case, board)
    data = site_data.viewed(site.data(case, board))
    who, events = known_lives(data)
    ids = {key: person["id"] for key, person in who.items()}
    name = {p["id"]: p["name"] for p in data["people"]}
    claim = next(c for c in data["claims"] if c["kind"] == "parent")
    next(e for e in events if e["id"] == "exact-birth")["claim"] = claim["id"]
    nobody = [p["id"] for p in data["people"] if p["id"] not in ids.values()][:3]
    data.update(events=events, undated=nobody, spans=spans_of(data, events))
    (path.parent / "data.js").write_text(site.script(data), encoding="utf-8")
    now = int(data["built"][:4])

    def wrong(what):
        look.fail("timeline", what)

    page = look.open(path, 1440)
    to(page, "#/timeline/1872")
    if page.locator("[data-mark]").count() or page.locator(".timeline-detail").count():
        wrong("the picture shows events before anybody presses a life")
    folds = page.locator(".timeline-folded")
    said = folds.all_inner_texts()
    unseen = [key for key in ids if not page.locator(f"[data-life='{ids[key]}']").is_visible()]
    if unseen != FOLDED or said != ["and 1 more", "3 people", "and 1 more"]:
        wrong(f"{unseen} are folded away, and it says {said}")
    for lane in ("1", "2", "0"):
        page.locator(f"[data-key=timeline-folded-{lane}]").click()
        if page.evaluate("document.activeElement.dataset.key") != f"timeline-folded-{lane}":
            wrong("opening a side loses the focus")
    bars, ticks = page.evaluate(BARS), page.evaluate(TICKS)
    if sorted(bars) != sorted(ids.values()) or len(ticks) < 2 or any(b["box"][3] <= b["box"][1] for b in bars.values()):
        wrong(f"the picture has the lives of {sorted(bars)}, not of {sorted(ids.values())}")
        page.context.close()
        return
    lanes = page.locator(".timeline-lane").evaluate_all("rows => rows.map(r => r.dataset.branch)")
    if lanes != ["1", "2", "0"]:
        wrong(f"the lanes are {lanes}: one for each side that has anything, the nearest family last")
    scale = (ticks[-1][1] - ticks[0][1]) / (ticks[-1][0] - ticks[0][0])

    def x(year):
        return ticks[0][1] + (year - ticks[0][0]) * scale

    def near(at, year):
        return abs(at - x(year)) <= 4

    for key, (solid, light, broken) in LIFE_YEARS.items():
        bar = bars[ids[key]]
        solid = (solid[0], now) if key == "living" else solid
        settled = "Not settled." not in bar["words"]
        if bar["lane"] != str(LIVES[key][0]) or settled != LIVES[key][1] or name[ids[key]] not in bar["words"]:
            wrong(f"{key} is in lane {bar['lane']}, settled {settled}, named {bar['words']!r}")
        for end, year in enumerate(solid):
            if year and not (bar["sure"] and near(bar["sure"][end], year)):
                wrong(f"{key}: the solid bar does not end at {year}: {bar['sure']} and x is {x(year):.0f}")
        if light and not (bar["doubt"] and near(bar["doubt"][0], light[0]) and near(bar["doubt"][1], light[1])):
            wrong(f"{key}: the rough ends do not reach over {light}: {bar['doubt']}")
        if not light and bar["doubt"]:
            wrong(f"{key} has a rough end and no rough date")
        if bar["open"] != broken:
            wrong(f"{key} fades out {bar['open']!r}, not {broken!r}")
    short = bars[ids["born"]]["sure"]
    if short[1] - short[0] > 6:
        wrong(f"a life with one date is solid over more than that year: {short}")
    if bars[ids["exact"]]["fill"] == bars[ids["open"]]["fill"]:
        wrong("a settled link and one that is not are filled alike")
    for scheme in ("dark", "light"):
        page.emulate_media(color_scheme=scheme)
        ground = page.evaluate("getComputedStyle(document.documentElement).backgroundColor")
        for key in ("exact", "open"):
            ratio = contrast(page.evaluate(BARS)[ids[key]]["fill"], ground)
            if ratio < 3:
                wrong(f"in {scheme} the bar of {key} stands {ratio:.1f} to 1 against the ground")
    for one, two in itertools.combinations(bars.values(), 2):
        a, b = one["box"], two["box"]
        if a[0] < b[2] - 1 and b[0] < a[2] - 1 and a[1] < b[3] - 1 and b[1] < a[3] - 1:
            wrong(f"two lives touch: {one['words']} and {two['words']}")

    # The events of a life, with their words, once it is pressed.
    for key, want in (("exact", "wed-marriage"), ("wed", "wed-marriage"), ("rough", "rough-migration")):
        page.locator(f"[data-key='life-{ids[key]}']").click()
        marks = page.locator("[data-mark]").evaluate_all("rows => rows.map(r => r.dataset.mark)")
        told = page.locator(".timeline-detail [data-event]").evaluate_all("rows => rows.map(r => r.dataset.event)")
        mine = [e["id"] for e in events if ids[key] in e["people"]]
        if want not in marks or not set(marks) <= set(mine) or sorted(told) != sorted(mine):
            wrong(f"{key}, pressed, is marked with {marks} and told as {told}, not {mine}")
        if not page.locator(f".timeline-detail a[href='#/person/{ids[key]}']").count():
            wrong(f"{key}, pressed, does not lead to the person")
    said = page.locator(".timeline-detail").inner_text()
    if "about 1820" not in said or "not settled" in said:
        wrong(f"the life with rough dates is told as {said!r}")
    page.locator(f"[data-key='life-{ids['open']}']").click()
    if "not settled" not in page.locator(".timeline-detail").inner_text():
        wrong("a pressed life whose link is not settled does not say so")
    page.keyboard.press("Escape")
    if page.locator(".timeline-detail").count() or not page.evaluate("document.activeElement.dataset.key || ''"):
        wrong("Escape does not put the pressed life away, or loses the focus")

    heading = page.locator(".timeline-panel h2")

    def people(mark):
        found = page.evaluate(BARS)
        return sorted(key for key in ids if found[ids[key]][mark])

    alive, may, bars = people("alive"), people("may"), page.evaluate(BARS)
    if alive != ["limits", "open", "rough", "seen", "worked"] or may:
        wrong(f"1872 has alive {alive} and perhaps {may}")
    if heading.inner_text() != "In 1872, 5 of the family were alive.":
        wrong(f"1872 is told as {heading.inner_text()!r}")
    if len({bars[ids[key]]["ink"] for key in alive}) != 1 or any(
        bars[ids[key]]["ink"] == bars[ids["open"]]["ink"] or bars[ids[key]]["age"] for key in set(ids) - set(alive)
    ):
        wrong("the names of those alive in 1872 are not told from the others, or the others have an age")
    if "about 52" not in bars[ids["rough"]]["age"] or bars[ids["limits"]]["age"] != "alive":
        wrong(f"the ages are {bars[ids['rough']]['age']!r} and {bars[ids['limits']]['age']!r}")
    # A baptism can be long after the birth, so an age counted from one is "about".
    to(page, "#/timeline/1840")
    ages = [page.evaluate(BARS)[ids[key]]["age"] for key in ("exact", "wed")]
    if ages != ["aged 40", "aged about 35"]:
        wrong(f"in 1840 a life known by its birth and one known by its baptism are aged {ages}")
    to(page, "#/timeline/1880")
    alive, may = people("alive"), people("may")
    if alive != ["limits", "open", "worked"] or may != ["rough"]:
        wrong(f"1880 has alive {alive} and perhaps {may}")
    if page.evaluate(BARS)[ids["rough"]]["age"] != "perhaps" or "1 more may" not in panel(page):
        wrong(f"nobody says that one more may have been alive in 1880: {panel(page)!r}")
    if "2 of these 3 are settled" not in panel(page):
        wrong(f"1880 does not say how many are settled: {panel(page)!r}")
    to(page, "#/timeline/1825")
    listed = page.locator(".timeline-panel [data-event]").evaluate_all("rows => rows.map(r => r.dataset.event)")
    if listed != ["wed-marriage", "rough-birth"]:
        wrong(f"1825 tells {listed}: what surely happened in it is first")
    if f"{name[ids['exact']]} and {name[ids['wed']]} married" not in panel(page) or "about 1820" not in panel(page):
        wrong(f"1825 is told as {panel(page)!r}")

    # The hill counts whom the sentence counts, so also those who are known by one date and alive in that year alone.
    for year, key, many in ((1830, "born", 4), (1872, "seen", 5), (1900, "died", 1)):
        to(page, f"#/timeline/{year}")
        hill, said = page.evaluate(HILL), panel(page)
        if key not in people("alive") or hill["high"][0] != many or not re.match(rf"In {year}, {many} of the", said):
            wrong(f"in {year}, with {key}, the hill is {hill['high']} high, and it says {said[:50]!r}")

    # It opens near the present: in the last year in which nearly as many were alive as ever, five where that is six.
    page.goto(path.as_uri() + "#/timeline")
    page.reload()
    page.wait_for_selector(".timeline-panel h2")
    if heading.inner_text() != "In 1872, 5 of the family were alive.":
        wrong(f"the page opens {heading.inner_text()!r}")
    # A crowd that only old trees have put into another century does not move it there.
    one, crowd = data["spans"][0], [f"P{number}" for number in range(901, 913)]
    old = dict(
        one, alive=[1600, 1660], settled=None, first=1600, last=1660, open=[False, False], sure=False, children=[]
    )
    someone = dict(next(p for p in data["people"] if p["id"] == one["person"]), years=[])
    more = dict(data, spans=[*data["spans"], *(dict(old, person=key) for key in crowd)], revision="crowd")
    more["people"] = [*data["people"], *(dict(someone, id=key, name=f"Old {key}") for key in crowd)]
    (path.parent / "data.js").write_text(site.script(more), encoding="utf-8")
    page.reload()
    page.wait_for_selector(".timeline-panel h2")
    if not re.match(r"In 18\d\d, ", heading.inner_text()):
        wrong(f"with twelve unsettled lives of the 1600s the page opens {heading.inner_text()!r}")
    (path.parent / "data.js").write_text(site.script(data), encoding="utf-8")
    page.goto(path.as_uri() + "#/timeline")
    page.reload()
    page.wait_for_selector(".timeline-panel h2")

    slider = page.locator(".timeline-year[role=slider]")

    def shown():
        return address(page).rsplit("/", 1)[-1], heading.inner_text().split(",")[0]

    def at(year):
        return str(year), f"In {year}"

    to(page, "#/timeline/1800")
    line = page.locator(".timeline-panel")
    if (
        not line.locator(f"[data-event=exact-birth] a[href='#/proof/{claim['id']}']").count()
        or not line.locator(f"a[href='#/person/{ids['exact']}']").count()
    ):
        wrong(f"the sentence of an event does not lead to the person and the proof: {line.inner_text()!r}")
    if slider.get_attribute("aria-valuenow") != "1800":
        wrong(f"the year is given as {slider.get_attribute('aria-valuenow')!r}")
    stops = sorted({year_of(e) for e in events})
    slider.focus()
    keys = [("ArrowRight", 1801), ("ArrowUp", 1802), ("PageUp", 1812), ("PageDown", 1802), ("ArrowDown", 1801)]
    for key, want in [*keys, ("ArrowLeft", 1800), ("ArrowLeft", 1800), ("End", now), ("Home", 1800)]:
        page.keyboard.press(key)
        focused = page.evaluate("document.activeElement.getAttribute('role')")
        if shown() != at(want) or focused != "slider":
            wrong(f"{key} leads to {shown()} and not {want}, with the focus on {focused}")
    page.keyboard.press("ArrowRight")
    if slider.get_attribute("aria-valuetext") != "1801, 1 alive" or page.locator("[role=slider]").count() != 1:
        wrong(f"the year is read out as {slider.get_attribute('aria-valuetext')!r}")
    previous = page.locator("[data-key=timeline-before]")
    previous.click()
    if shown() != at(stops[0]) or previous.get_attribute("aria-disabled") != "true":
        wrong(f"before the first year, previous leads to {shown()}")
    page.locator("[data-key=timeline-after]").focus()
    page.keyboard.press("Enter")
    if shown() != at(stops[1]) or page.evaluate("document.activeElement.dataset.key") != "timeline-after":
        wrong(f"next leads to {shown()} and not {stops[1]}, or loses the focus")

    # Dragged, the year follows the hand and nothing below it moves. Beside the bars a press is for the year there.
    to(page, "#/timeline/1872")
    ticks, row = page.evaluate(TICKS), page.locator(f"[data-life='{ids['rough']}']")
    scale = (ticks[-1][1] - ticks[0][1]) / (ticks[-1][0] - ticks[0][0])
    box, top = slider.bounding_box(), row.bounding_box()["y"]
    grip, high = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(grip, high)
    page.mouse.down()
    page.mouse.move(grip - 20 * scale, high, steps=8)
    held = heading.inner_text(), row.bounding_box()["y"]
    page.mouse.up()
    year = int(address(page).rsplit("/", 1)[-1])
    if abs(year - 1852) > 1 or f"In {year}," not in held[0] or abs(held[1] - top) > 1:
        wrong(f"dragged by 20 years from 1872, the page is at {address(page)[-14:]}, said {held[0]!r} and moved")
    if page.evaluate("document.activeElement.getAttribute('role')") != "slider":
        wrong("after a drag the arrow keys do not go on from there")
    page.mouse.click(x(1951), row.bounding_box()["y"] + 5)
    if shown() != at(1950):
        wrong(f"a press beside the bars, a year off a dated one, leads to {shown()}")
    # A press on a bar is for that life and leaves the year alone. It stays pressed when the year moves on.
    page.locator(f"[data-life='{ids['rough']}'] .timeline-solid").click(position={"x": 8, "y": 3})
    pressed = page.locator(".timeline-life.pressed")
    held = page.evaluate("document.activeElement.dataset.key")
    if pressed.count() != 1 or shown() != at(1950) or held != f"life-{ids['rough']}":
        wrong(f"a press on a bar presses {pressed.count()} lives in {shown()}, with the focus on {held}")
    slider.focus()
    page.keyboard.press("Home")
    ground = pressed.evaluate_all("rows => rows.map(r => [r.dataset.life, getComputedStyle(r, '::before').content])")
    if ground != [[ids["rough"], '""']] or not page.locator(".timeline-detail").is_visible():
        wrong(f"a pressed life is not marked in another year: {ground}")
    page.keyboard.press("Escape")
    page.emulate_media(media="print")
    if heading.bounding_box()["width"] < 100 or page.locator(".timeline-handle button").first.is_visible():
        wrong("on paper the year does not fit on one line, or it has buttons")
    page.emulate_media(media="screen")

    # The list: closed by side, with how many links are settled said once.
    to(page, "#/timeline/1872")
    sides = page.locator("details.timeline-side[data-branch]")
    opened = sides.evaluate_all("found => found.map(d => [d.dataset.branch, d.open])")
    if opened != [["1", False], ["2", False], ["0", False]]:
        wrong(f"the list is {opened}")
    listed = sides.evaluate_all(
        "found => found.map(d => [...d.querySelectorAll('[data-event]')].map(r => r.dataset.event))"
    )
    order = [sorted(e["id"] for e in events if e["branch"] == side) for side in (1, 2, 0)]
    if [sorted(rows) for rows in listed] != order:
        wrong(f"the list holds {listed}")
    said = page.locator("details.timeline-side .timeline-settled").all_text_contents()
    if len(said) != 1 or name[ids["open"]] not in said[0]:
        wrong(f"what is not settled is said as {said}")
    rows = page.locator(".timeline-side li, .timeline-who").evaluate_all("""rows => rows.map(row => {
      const seen = row.cloneNode(true)
      for (const hidden of seen.querySelectorAll('.timeline-sr')) hidden.remove()
      return [row.textContent.includes('Not settled'), seen.textContent.toLowerCase().includes('settled')]
    })""")
    if any(seen for _, seen in rows) or not any(read for read, _ in rows):
        wrong("rows say in sight that a link is not settled, or a screen reader is not told")

    asked = page.locator("[data-key=timeline-undated]")
    named = page.locator(".timeline-undated li")
    if "3 people" not in asked.inner_text() or named.count() != 3 or named.first.is_visible():
        wrong(f"{asked.inner_text()!r} leads to {named.count()} names, or they are open at once")
    asked.click()
    if not named.first.is_visible():
        wrong("the people without a date do not open")
    to(page, f"#/person/{ids['seen']}")
    page.locator("main a[href='#/timeline/1872']").first.click()
    page.wait_for_selector(".timeline-life.pressed")
    page.wait_for_timeout(150)
    pressed = page.locator(".timeline-life.pressed")
    top = pressed.bounding_box()["y"]
    if pressed.get_attribute("data-life") != ids["seen"] or not 0 <= top < 1000:
        wrong(f"a person's page does not lead to their life, pressed and in sight: {top}")
    page.keyboard.press("Escape")

    # New data while somebody reads: the year, the focus and an opened side stay, and the new event is there.
    to(page, "#/timeline/1872")
    page.locator("[data-key=timeline-side-2]").click()
    sides.nth(1).locator("a").first.focus()
    reading = page.evaluate("document.activeElement.dataset.key")
    later = dict(events[0], id="later", what="residence", first=1845, last=1845, date="1845")
    newer = dict(data, events=[*events, later], spans=spans_of(data, [*events, later]), revision="later")
    (path.parent / "data.js").write_text(site.script(newer), "utf-8")
    page.locator(".timeline-rows [data-event=later]").wait_for(timeout=12000, state="attached")
    still = page.evaluate("document.activeElement.dataset.key")
    if shown() != at(1872) or still != reading or not sides.nth(1).evaluate("d => d.open"):
        wrong(f"new data moved the reader to {shown()} from {reading} to {still}, or shut what was open")

    # A mother without a date of her own is there in the year of the birth. A record that is not settled makes a life
    # longer only as not settled: in the other tone, and outside the number of the settled.
    mother, home = nobody[0], dict(events[0], id="home", what="residence", first=1865, last=1865, date="1865")
    home.update(people=[ids["born"]], branch=2, sure=False)
    more = [*events, home]
    newer = dict(data, events=more, spans=spans_of(data, more, {ids["worked"]: mother}), revision="more")
    (path.parent / "data.js").write_text(site.script(newer), "utf-8")
    page.locator(".timeline-rows [data-event=home]").wait_for(timeout=12000, state="attached")
    shut = page.locator(".timeline-folded[aria-expanded=false]")
    while shut.count():
        shut.first.click()
    for year, many in ((1850, [8, 6]), (1851, [7, 5])):
        to(page, f"#/timeline/{year}")
        bars, hill, said = page.evaluate(BARS), page.evaluate(HILL), panel(page)
        if hill["high"] != many or hill["here"] != many or f"{many[1]} of these {many[0]} are settled" not in said:
            wrong(f"in {year} the hill is {hill['high']} high, {hill['here']} rows are alive, and it says {said!r}")
        if bars[mother]["alive"] != (year == 1850) or bars[mother]["open"] != "before after":
            wrong(f"in {year} the mother of a child born in 1850 is {bars[mother]}")
    parts = page.locator(f"[data-life='{ids['born']}'] .timeline-solid").evaluate_all(
        "all => all.map(n => [getComputedStyle(n).backgroundColor, n.getBoundingClientRect().right])"
    )
    fills = [bars[ids[key]]["fill"] for key in ("exact", "open")]
    if [part[0] for part in parts] != fills or not (near(parts[0][1], 1830) and near(parts[1][1], 1865)):
        wrong(f"a life that only an unsettled record makes longer is drawn as {parts}, not in {fills}")
    page.locator(f"[data-key='life-{mother}']").click()
    told = page.locator(".timeline-detail").inner_text()
    if f"Birth of {name[ids['worked']]}" not in told or "1850" not in told:
        wrong(f"a mother, pressed, does not say which birth shows her alive: {told!r}")
    page.keyboard.press("Escape")
    # Every link is settled now, and one record is not. The key above the picture still names its tone.
    more = [*(dict(e, sure=True) for e in events), dict(home, id="only")]
    newer = dict(data, events=more, spans=spans_of(data, more), revision="only")
    (path.parent / "data.js").write_text(site.script(newer), "utf-8")
    page.locator(".timeline-rows [data-event=only]").wait_for(timeout=12000, state="attached")
    if page.locator(".timeline-life.unsure").count() or page.locator(".timeline-key .unsure").count() != 1:
        wrong("the key above the picture does not name the tone of a record that is not settled")

    # Nothing is settled, as with a family tree file that has just come in. That is said where the number would be.
    more = [*(dict(e, sure=False) for e in events), dict(home, id="bare")]
    newer = dict(data, events=more, spans=spans_of(data, more), revision="bare")
    (path.parent / "data.js").write_text(site.script(newer), "utf-8")
    page.locator(".timeline-rows [data-event=bare]").wait_for(timeout=12000, state="attached")
    for year, want in ((1880, "None of these 3 is settled."), (1900, "That one is not settled.")):
        to(page, f"#/timeline/{year}")
        if want not in panel(page):
            wrong(f"with nothing settled, {year} does not say {want!r}: {panel(page)!r}")
    # Links can be settled while no date is, where the dates were only typed. Nothing is drawn dark then.
    rough = dict(events[0], id="only-about", people=[nobody[2]], first=1745, last=1755, date="about 1750", sure=False)
    more = [*newer["events"], rough]
    spans = [dict(span, sure=True) for span in spans_of(data, more)]
    linked = dict(newer, events=more, spans=spans, revision="linked")
    (path.parent / "data.js").write_text(site.script(linked), "utf-8")
    page.locator(".timeline-life.unsure").first.wait_for(timeout=12000, state="detached")
    dark = page.locator(".timeline-solid:not(.doubt), .timeline-fade:not(.doubt)").count()
    key = page.locator(".timeline-key li").evaluate_all("items => items.map(li => li.textContent)")
    if dark or "Settled" in key or "Not settled yet" not in key:
        wrong(f"with links settled and no date, {dark} stretches are drawn dark and the key says {key}")

    # Born in 1700 and last heard of in 1890, with no death: 190 is no age to tell.
    old = dict(events[0], id="old-birth", people=[nobody[1]], first=1700, last=1700, date="1700")
    more = [*events, old, dict(old, id="old-home", what="residence", first=1890, last=1890, date="1890")]
    newer = dict(data, events=more, spans=spans_of(data, more), revision="old")
    (path.parent / "data.js").write_text(site.script(newer), "utf-8")
    page.locator(".timeline-rows [data-event=old-birth]").wait_for(timeout=12000, state="attached")
    for year, want in ((1800, "aged 100"), (1889, "alive")):
        to(page, f"#/timeline/{year}")
        if page.evaluate(BARS)[nobody[1]]["age"] != want:
            wrong(f"in {year}, born in 1700, the age is {page.evaluate(BARS)[nobody[1]]['age']!r}, not {want!r}")

    # On a phone: how many were alive to move along, the year, and then the people of that year with their ages.
    page.set_viewport_size({"width": 390, "height": 844})
    to(page, "#/timeline/1880")
    page.evaluate("scrollTo(0, 0)")
    page.wait_for_timeout(150)
    seen = sorted(key for key in ids if page.locator(f"[data-life='{ids[key]}']").is_visible())
    if seen != ["limits", "open", "rough", "worked"] or page.locator(".timeline-solid").first.is_visible():
        wrong(f"on a phone 1880 shows {seen}, or bars")
    wide = page.evaluate("(m => m.scrollWidth - m.clientWidth)(document.querySelector('main'))")
    hill, handle = page.locator(".timeline-hill").bounding_box(), page.locator(".timeline-handle").bounding_box()
    if wide > 0 or not hill or not hill["y"] < handle["y"] < heading.bounding_box()["y"] < 844:
        wrong(f"on a phone the content is {wide}px too wide, or the year is not between the hill and what it says")
    tight = page.locator(".timeline-handle button, .timeline-handle [role=slider], .timeline-who").evaluate_all(
        """found => found.map(b => b.getBoundingClientRect())
          .filter(b => b.width && Math.min(b.width, b.height) < 44).length"""
    )
    if tight:
        wrong(f"on a phone {tight} things to press are smaller than 44px")
    page.mouse.click(hill["x"] + hill["width"] * 0.3, hill["y"] + 40)
    if shown()[0] == "1880" or shown() != at(shown()[0]):
        wrong(f"a press on the hill leaves the year at {shown()}")
    to(page, "#/timeline/1872")
    page.locator(f"[data-key='life-{ids['rough']}']").click()
    told = page.locator(".timeline-detail")
    if not told.is_visible() or not told.locator(f"a[href='#/person/{ids['rough']}']").count():
        wrong("a press on a name does not say on a phone what happened in that life")
    elif not 0 <= told.bounding_box()["y"] < 844 - 60:
        wrong(f"on a phone the answer to a press is out of sight, at {told.bounding_box()['y']:.0f}px")
    if page.evaluate("document.activeElement.dataset.key") != f"life-{ids['rough']}":
        wrong("a press on a name loses the focus")
    page.keyboard.press("Escape")
    if told.count():
        wrong("Escape does not put the answer away on a phone")
    page.context.close()

    # The copy for relatives: nothing of anyone living, in the picture or in words.
    case, board = site_data.big(folder / "timeline-shared", size=30)
    relatives = folder / "timeline-relatives" / "copy"
    site.share(case, board, relatives)
    living = [p for p in site.data(case, board)["people"] if p["life"] == "living"]
    shared = site_data.viewed(site.share_data(case, board))
    # chronicle.py does not call the living undated in this copy: nobody has left them so.
    shared["undated"] = [p["id"] for p in shared["people"] if p["id"] in shared["undated"] and p["life"] != "living"]
    (relatives / "data.js").write_text(site.script(shared), encoding="utf-8")
    page = look.open(relatives / "index.html", 1440)
    to(page, "#/timeline")
    text = page.locator("main").text_content()
    found = [p["name"] for p in living if p["name"] in text] + (["Living person"] if "Living person" in text else [])
    drawn = set(page.evaluate(BARS))
    if not living or found or not drawn or drawn & {p["id"] for p in living}:
        look.fail("timeline", f"the copy for relatives shows {found} of {len(living)} living")
    page.context.close()


def joined(look, name, path, data):
    """Every way into the three pages, and what each of them says."""
    page = look.open(path, 1440)
    entries = MENU[:-1] if data["share"] else MENU
    if menu(page) != entries:
        look.fail(name, f"the menu has {menu(page)}")
    newest, event = data["stories"][0], data["events"][0]
    pages = (
        ("#/timeline", "Timeline", "who was alive together"),
        (f"#/timeline/{event['first']}", "Timeline", event["place"]),
        ("#/stats", "Stats", data["stats"]["kinds"][0]["name"]),
        ("#/stories", "Stories", newest["title"]),
        (f"#/story/{newest['id']}", "Stories", newest["opening"]["text"]),
    )
    for address, entry, words in pages:
        to(page, address)
        here = page.locator(".mast nav [aria-current]").all_inner_texts()
        if here != [entry] or words not in page.locator("main").inner_text():
            look.fail(name, f"{address} is marked as {here} and says {words!r}: {words in page.content()}")
        if page.evaluate("document.activeElement.tagName") != "H1":
            look.fail(name, f"{address} does not put the focus on its heading")
    for address, _, words in reversed(pages[:-1]):
        page.go_back()
        page.wait_for_timeout(60)
        if not page.url.endswith(address) or words not in page.locator("main").inner_text():
            look.fail(name, f"Back leads to {page.url[-30:]} and not to {address}")

    person, story = newest["people"][0], f"#/story/{newest['id']}"
    for address, targets in (
        ("#/", (story, "#/stats")),
        (f"#/person/{person}", (story, "#/timeline/")),
        (f"#/timeline/{newest['first']}", (story,)),
    ):
        to(page, address)
        for target in targets:
            if not page.locator(f"main a[href^='{target}']").count():
                look.fail(name, f"nothing on {address} leads to {target}")
    to(page, "#/story/T99")
    if page.locator("main h1").inner_text() != "Not in this tree":
        look.fail(name, "a story that is not there is not said to be missing")
    page.keyboard.press("/")
    page.keyboard.type("thistle mill " + newest["title"].split()[-1])
    page.keyboard.press("Enter")
    page.wait_for_timeout(80)
    if not page.url.endswith(story):
        look.fail(name, f"the finder does not open a story by its title: {page.url[-30:]}")
    page.context.close()


def menu_fits(look, path):
    """All eight entries can be seen and pressed at every width, and none lies on another or on the name beside them."""
    for width in (320, 360, 390, 560, 700, 701, 860, 1024, 1100, 1101, 1440):
        page = look.open(path, width)
        found = page.evaluate("""() => {
          const boxes = [...document.querySelectorAll('.brand, .seek, .mast nav a')].map(x => x.getBoundingClientRect())
          const past = (a, b) => a.right <= b.left + 1 || a.bottom <= b.top + 1
          return {
            clash: boxes.some((a, i) => boxes.slice(i + 1).some(b => !past(a, b) && !past(b, a))),
            out: boxes.some(a => a.left < 0 || a.right > document.documentElement.clientWidth),
            low: Math.min(...boxes.slice(1).map(a => a.height)),
          }
        }""")
        if menu(page) != MENU or found["clash"] or found["out"] or found["low"] < 44:
            look.fail("menu", f"at {width} pixels: {found}, {menu(page)}")
        page.context.close()


def left_out(look, path, data):
    """A case written by an older version, and a page whose script is not there: no entry and no error."""
    file = path.parent / "data.js"
    for key, entry in NEWER.items():
        file.write_text(site.script({name: value for name, value in data.items() if name != key}), encoding="utf-8")
        page = look.open(path, 1440)
        if menu(page) != [name for name in MENU if name != entry]:
            look.fail("left out", f"without {key} the menu has {menu(page)}")
        for address in ("#/" + entry.lower(), "#/person/P1", "#/timeline/1862"):
            to(page, address)
            if page.locator(f"main a[href^='#/{entry.lower()}']").count():
                look.fail("left out", f"without {key}, {address} leads to it")
        to(page, "#/" + entry.lower())
        if page.locator("main .cover").count() != 1:
            look.fail("left out", f"without {key}, its address does not lead to the home page")
        page.context.close()
    file.write_text(site.script(data), encoding="utf-8")
    script = path.parent / "stories.js"
    whole = script.read_text(encoding="utf-8")
    script.write_text("", encoding="utf-8")
    page = look.open(path, 1440)
    if menu(page) != [name for name in MENU if name != "Stories"]:
        look.fail("left out", f"without its script the menu has {menu(page)}")
    page.context.close()
    script.write_text(whole, encoding="utf-8")


def arrives(look, path, data):
    """The first story comes in while somebody reads the timeline: its entry appears, and the reader stays put."""
    file = path.parent / "data.js"
    file.write_text(site.script(dict(data, stories=[], revision="before")), encoding="utf-8")
    page = look.open(path, 1440)
    year = data["events"][-1]["first"]
    to(page, f"#/timeline/{year}")
    page.evaluate("scrollTo(0, 300)")
    page.locator("main a:visible").last.focus()
    where = "[location.hash, scrollY, document.activeElement.dataset.key]"
    before, first = page.evaluate(where), menu(page)
    file.write_text(site.script(dict(data, revision="after")), encoding="utf-8")
    page.locator(".mast nav a", has_text="Stories").wait_for(timeout=12000)
    if "Stories" in first or not before[2] or page.evaluate(where) != before:
        look.fail("arrives", f"{first}, and {before} became {page.evaluate(where)}")
    to(page, f"#/source/{data['sources'][0]['id']}")
    opened = page.locator(".picked details[open]")
    first = opened.count()
    file.write_text(site.script(dict(data, stories=[], revision="later")), encoding="utf-8")
    page.locator(".mast nav a", has_text="Stories").wait_for(state="hidden", timeout=12000)
    if (first, opened.count()) != (1, 1):
        look.fail("arrives", f"the source that was asked for is open {first} times, and then {opened.count()}")
    page.context.close()


# A reading as it is stored; what stands between quotation marks; what stands beside it as a remark.
REMARKS = (
    ("Quilfether [so spelled] A., 34, miller", ["Quilfether", "A., 34, miller"], ["[so spelled]"]),
    ("Bram, born LC [Lower Canada]; Ada, 39", ["Bram, born LC", "Ada, 39"], ["[Lower Canada]"]),
    ("Ada, wife of Bram (her parents are not named)", ["Ada, wife of Bram"], ["(her parents are not named)"]),
    ("Ada (née Marrowby), of the mill (1782\u20131862)", ["Ada (née Marrowby), of the mill (1782\u20131862)"], []),
    ("Ada, s. Sam[ue]ll, 172[0]", ["Ada, s. Sam[ue]ll, 172[0]"], []),
    ("They were wed (by Rev. Silas Mossop at the mill)", ["They were wed (by Rev. Silas Mossop at the mill)"], []),
    ("[Our summary: a letter names Ada]", [], ["[Our summary: a letter names Ada]"]),
    ("Ada's page [p. 51:] Bram, miller [torn].", ["Ada's page", "Bram, miller"], ["[p. 51:]", "[torn]"]),
    ("Ada and Bram", ["Ada and Bram"], []),
)


def remarks(look, folder):
    """What the reader of a record added in brackets is not shown as the record's own words."""
    case, board = site_data.new(folder / "remarks")
    path = site.build(case, board)
    people = [dict(site.data(case, board)["people"][0], id=who) for who in ("P1", "P2")]
    data = proofs(dict(site.data(case, board), people=people))
    reading = {"where": "p. 4", "stance": "supports", "access": "original"}
    data["claims"][0]["evidence"] = [dict(reading, source=f"S{n}", says=says) for n, (says, _, _) in enumerate(REMARKS)]
    (path.parent / "data.js").write_text(site.script(data), encoding="utf-8")
    page = look.open(path, 1440)
    to(page, "#/proof/C1")
    shown = page.locator(".reading").all()
    if len(shown) != len(REMARKS):
        look.fail("remarks", f"{len(shown)} readings are shown and not {len(REMARKS)}")
    for one, (says, words, added) in zip(shown, REMARKS):
        found = [[x.strip() for x in one.locator(part).all_text_contents()] for part in ("q", ".remark")]
        if found != [words, added]:
            look.fail("remarks", f"{says!r} is shown as {found}")
    look.picture(page, "remarks-1440-light")
    page.context.close()


def sent_back(look, folder):
    """While a reviewer's objection waits for an answer, the proof says so first, in the reviewer's words."""
    case, board = site_data.new(folder / "sent-back")
    path = site.build(case, board)
    people = [dict(site.data(case, board)["people"][0], id=who) for who in ("P1", "P2")]
    data = proofs(dict(site.data(case, board), people=people))
    question = dict(data["questions"][0], claims=["C1"])
    first, rest = "The entry on page 4 names another mother.", "Read the next page as well. " * 12
    for status, words, says in (
        ("ready", {"by": "reviewer-2", "note": f"{first} {rest}"}, True),
        ("active", {"by": "reviewer-2", "note": first}, True),
        ("waiting", {"by": "reviewer-2", "note": first}, True),
        ("submitted", {"by": "reviewer-2", "note": first}, False),  # answered: a reviewer has it now
        ("stale", {"by": "reviewer-2", "note": first}, False),
        ("ready", None, False),
    ):
        questions = [dict(question, status=status, sent_back=words)]
        (path.parent / "data.js").write_text(site.script(dict(data, questions=questions)), encoding="utf-8")
        page = look.open(path, 390 if words and rest in words["note"] else 1440)
        to(page, "#/proof/C1")
        notice = page.locator(".sent-back")
        if notice.count() != int(says):
            look.fail("sent back", f"{status}, {words}: {notice.count()} notices")
        elif says:
            above = notice.bounding_box()["y"] < page.locator("main h1").bounding_box()["y"]
            if not above or first not in notice.inner_text() or not notice.locator("a[href^='#/question/']").count():
                look.fail("sent back", f"{status}: above the heading {above}, and it says {notice.inner_text()!r}")
            if rest.strip() in notice.text_content() and rest.strip() in notice.inner_text():
                look.fail("sent back", "a long objection pushes the heading off the screen")
            look.picture(page, f"sent-back-{status}")
        to(page, "#/proof/C2")
        if page.locator(".sent-back").count():
            look.fail("sent back", "a claim of no question that was sent back says that it was")
        page.context.close()


def first_screen(look, name, path):
    """A phone shows the cover and the start of what comes after it."""
    page = look.open(path, 390)
    bottom = page.evaluate("document.querySelector('main h2')?.getBoundingClientRect().bottom")
    if not bottom or bottom > 844:
        look.fail(name, f"the first screen of a phone ends at the cover: the next heading ends at {bottom}px")
    page.context.close()


def large(look, folder):
    """500 people and 3,000 sources must open in under a second and filter without lag."""
    case, board = site_data.big(folder / "large", size=500, sources=3000)
    started = time.time()
    path = site.build(case, board)
    size = (path.parent / "data.js").stat().st_size / 1e6
    print(f"large case: built in {time.time() - started:.2f}s, data.js {size:.1f} MB")
    for name, address in (("home", "#/"), ("radar", "#/radar"), ("people", "#/people"), ("sources", "#/sources")):
        context = look.browser.new_context(viewport={"width": 1440, "height": 1000})
        page = context.new_page()
        page.on("pageerror", lambda e: look.fail("large", f"page error: {e}"))
        started = time.time()
        page.goto(path.as_uri() + address)
        page.wait_for_selector("main h1")
        page.evaluate("new Promise(done => requestAnimationFrame(() => setTimeout(done, 0)))")
        opened = time.time() - started
        print(f"large {name}: open {opened:.2f}s")
        if opened > 1:
            look.fail("large", f"{name} took {opened:.2f}s to open")
        if page.query_selector("main .tools input"):
            spent = page.evaluate(
                """() => ['q', 'qu', 'quill', ''].map(words => {
                    const input = document.querySelector('main .tools input'), started = performance.now()
                    input.value = words; input.dispatchEvent(new Event('input')); document.body.offsetHeight
                    return Math.round(performance.now() - started) })"""
            )
            print(f"large {name}: filter {spent} ms")
            if max(spent) > 150:
                look.fail("large", f"{name} filter took {max(spent)} ms")
        look.check(page, f"large {name}")
        look.picture(page, f"large-{name}-1440-light", full=False)
        context.close()


# The pictures of the front page, in its order: the page's address, worked out from the demo's own data, what is pressed
# on it, then where in it the picture starts and where it ends. One with a photograph is a JPEG, or it would be too big.
FRONT = {
    "proof.png": (
        "'#/proof/' + KIN.claims.find(c => c.summary === 'Tobias of the mill is the father of Bram').id",
        None,
        ".verdict",
        ".witnesses",
    ),
    "gap.png": (
        "'#/question/' + KIN.questions.find(q => q.title === 'Who was the father of Wenna Quillfeather?').id",
        None,
        ".question-head",
        ".checklist > li",
    ),
    "story.jpg": (
        "'#/story/' + KIN.stories.find(s => s.title === 'A patch of sole leather').id",
        ".story-sentence:has-text('patched herself')",
        ".story-text > .story-par:has-text('patched herself')",
        ".story-side",
    ),
    "home.png": ("'#/'", None, ".cover", ".cover"),
    # It opens in 1891: the grandfather's last year, and the most of the family alive at once.
    "timeline.png": (
        "'#/timeline'",
        ".timeline-fold:has-text('and 1 more') button",
        ".timeline-panel",
        ".timeline-lanes",
    ),
    "stats.png": ("'#/stats'", None, ".stats-head", "table"),
}


def front():
    """What a visitor sees on the front page: the demo family's own pages at twice the size, light and dark."""
    docs = ROOT / "docs"
    made = set()
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as play:
        folder = Path(temp).resolve() / "demo"
        with contextlib.redirect_stdout(io.StringIO()):
            if demo.play(str(folder)):
                return "the demo did not run through"
        look = Look(play.chromium.launch(channel="chrome"), docs)
        for scheme in SCHEMES:
            # 1000 wide: two columns, and still easy to read where the front page shows it 800 wide.
            page = look.open(folder / "site" / "index.html", 1000, scheme, device_scale_factor=2)
            for name, (address, press, first, last) in FRONT.items():
                page.evaluate(f"location.hash = {address}")
                page.wait_for_selector(first)
                if press:
                    page.locator(press).first.click()
                page.evaluate("Promise.all([...document.images].map(image => image.decode()))")
                page.mouse.move(0, 0)  # so that nothing is drawn as pointed at
                page.evaluate("document.activeElement.blur(); scrollTo(0, 0)")
                top, end = page.locator(first).first.bounding_box(), page.locator(last).first.bounding_box()
                y = top["y"] - 12
                around = dict(x=6, y=y, width=988, height=end["y"] + end["height"] + 12 - y)
                picture = docs / name.replace(".", f"-{scheme}.")
                how = {"type": "jpeg", "quality": 80} if picture.suffix == ".jpg" else {}
                page.screenshot(path=str(picture), full_page=True, clip=around, animations="disabled", **how)
                made.add(f"docs/{picture.name}")
                size = picture.stat().st_size
                print(f"docs/{picture.name}: {around['width']} by {around['height']:.0f}, {size / 1000:.0f} KB")
                if size >= 400_000:
                    look.fail(picture.name, "is 400 KB or more")
            page.context.close()
        look.browser.close()
    shown = set(re.findall(r'"(docs/[^"/]+[.](?:png|jpg))"', (ROOT / "README.md").read_text(encoding="utf-8")))
    there = {f"docs/{path.name}" for path in docs.iterdir() if path.suffix in (".png", ".jpg")}
    for name in sorted((shown | there) ^ made | (shown ^ made)):
        look.fail(name, "is not made here, in docs/ and in README.md alike")
    for problem in look.problems:
        print("PROBLEM", problem)
    return int(bool(look.problems))


def main(out):
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as play:
        folder = Path(temp).resolve()
        browser = play.chromium.launch(channel="chrome")
        look = Look(browser, out)

        case, board = site_data.big(folder / "big")
        path = site.build(case, board)
        data = site.data(case, board)
        look.views("big", path, big_views(data))

        new, plain = site_data.new(folder / "new")
        question = site.data(new, plain)["questions"][0]["id"]
        views = [("home", "#/"), ("radar", "#/radar"), ("tree", "#/pedigree"), ("research", "#/research")]
        views += [("question", f"#/question/{question}"), ("person", "#/person/P1"), ("sources", "#/sources")]
        look.views("new", site.build(new, plain), views)

        odd, unplain = site_data.hostile(folder / "hostile")
        views = [("home", "#/"), ("radar", "#/radar/P2"), ("tree", "#/pedigree/P1"), ("person", "#/person/P1")]
        views += [("proof", "#/proof/C1"), ("people", "#/people"), ("sources", "#/source/S1")]
        views += [("research", "#/research")]
        look.views("hostile", site.build(odd, unplain), views)

        relatives = folder / "relatives" / "copy"
        site.share(case, board, relatives)
        shared = site.data(case, board)
        root = shared["root"]
        look.views("shared", relatives / "index.html", [("home", "#/"), ("tree", f"#/pedigree/{root}")])

        path_of_twins = twins(folder / "twins")
        look.views("twins", path_of_twins, [("home", "#/")])

        behaviour(look, case, board, path)
        polish(look, folder)
        finished(look, folder)
        could_be_read(look, folder)
        both_parents(look, folder)
        links(look, folder)
        accounts(look, folder)
        stats_page(look, folder)
        newcomer(look, folder)
        imported(look, folder / "imported")
        found_years(look, folder / "found-years")
        noted(look, folder / "noted")
        framed(look, folder)
        remarks(look, folder)
        sent_back(look, folder)
        stories_pages(look, folder)
        calm(look, folder)
        timeline(look, folder)
        first_screen(look, "big phone", path)
        first_screen(look, "ended phone", folder / "ended" / "site" / "index.html")
        large(look, folder)
        browser.close()
    for problem in dict.fromkeys(look.problems):
        print("PROBLEM", problem)
    print(f"{look.pictures} pictures in {out}")
    print(f"{len(set(look.problems))} problems" if look.problems else "Clean")
    return int(bool(look.problems))


if __name__ == "__main__":
    if sys.argv[1:] == ["--front"]:
        sys.exit(front())
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "pictures"))
