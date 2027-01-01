"""Save one public page or picture into the case, after every check that could refuse it.

Nothing is followed but redirects, and each new address passes the same checks: https, the list of record
sites, no living person's name, a public network address and the site's robots.txt (RFC 9309).
"""

import http.client
import ipaddress
import json
import os
import re
import socket
import ssl
import time
from html.parser import HTMLParser
from itertools import dropwhile
from urllib.parse import quote, unquote, urljoin, urlsplit

from . import decode
from .archives import (
    AGENT,
    OTHER_ADDRESSES,
    SITES,
    allowed,
    bare_host,
    keep_delay,
    keep_requests,
    main_address,
    requests,
    sites,
    wait,
)
from .case import Refused, digest, fold, no_link, require
from .privacy import refuse_living

MAX_BYTES = 25 * 1024 * 1024
MAX_ROBOTS = 500 * 1024
HOPS, TIMEOUT, DEADLINE = 5, 30, 120
REDIRECTS = (301, 302, 303, 307, 308)
SAFE = "/%:@!$&'()*+,;=-._~?[]"
NAT64 = ipaddress.ip_network("64:ff9b::/96")
# Agents that run this kit or answer for a person. What a site's robots.txt bars to them is barred to this program.
# Names that only collect training text are not here.
AI_AGENTS = tuple(
    "claudebot claude-user claude-searchbot claude-web anthropic-ai gptbot chatgpt-user oai-searchbot "
    "perplexitybot perplexity-user".split()
)
LONGEST = 60  # seconds: the longest Crawl-delay that is waited out
# Where a kept or passed-on copy of another site's page is read, with that page's address inside the copy's.
COPIES = ("web.archive.org", "wayback.archive-it.org", "arquivo.pt", "webarchive.loc.gov")
COPIES += ("webarchive.nationalarchives.gov.uk", "timetravel.mementoweb.org", "webcache.googleusercontent.com")
COPIES += ("wayback.archive.org", "r.jina.ai")
SHORT = tuple(f"archive.{end}" for end in ("today", "ph", "is", "md", "li", "vn", "fo"))  # some say nothing
ARCHIVE_WORDS = re.compile(r"web|save|screenshot|all|wayback|ukgwa|memento|newest|oldest|\*|\d[\d*]{0,13}[a-z]{0,2}_?")
MAGIC = (
    (b"%PDF-", ".pdf"),
    (b"\xff\xd8\xff", ".jpg"),
    (b"\x89PNG\r\n\x1a\n", ".png"),
    (b"II*\x00", ".tif"),
    (b"MM\x00*", ".tif"),
    (b"II+\x00", ".tif"),
    (b"MM\x00+", ".tif"),
    (b"\x00\x00\x00\x0cjP  \r\n\x87\n", ".jp2"),
    (b"\xff\x4f\xff\x51", ".j2k"),
)


SEVERAL = 3  # sites out of reach before that is not about one site


class _Gone(Refused):
    """A site that is not there to be asked, which is not a site that said no."""


def copy_of(url):
    """The address of the page that this one is a copy of, "" if it is a copy that does not say, else None."""
    parts = urlsplit(url)
    host = _host(parts.hostname)
    if host not in COPIES + SHORT or parts.path in ("", "/", "/robots.txt") and not parts.query:
        return None
    asked = parts.path + (f"?{parts.query}" if parts.query else "")
    asked = unquote(asked).lstrip("/")
    found = re.search(r"(?:cache:(?:[\w-]{12}:)?(?:https?:/+)?|https?:/+)(.+)", asked, re.I)
    if not found:
        words = asked.split("/")
        rest = list(dropwhile(ARCHIVE_WORDS.fullmatch, words))
        if len(rest) == len(words) or not rest or "." not in rest[0]:
            return "" if host in SHORT else None
    return "https://" + (found[1] if found else "/".join(rest)).replace(" ", "%20")


class _Pinned(http.client.HTTPSConnection):
    """Connect to the address that was checked, while asking for the certificate of the name."""

    def __init__(self, host, port, address):
        super().__init__(host, port, timeout=TIMEOUT)
        self.address, self.tls = address, ssl.create_default_context()

    def connect(self):
        plain = socket.create_connection((self.address, self.port), self.timeout)
        self.sock = self.tls.wrap_socket(plain, server_hostname=self.host)


class Net:
    """The real network. Tests pass their own in its place."""

    sites = SITES
    clock = staticmethod(time.time)
    sleep = staticmethod(time.sleep)

    def resolve(self, host, port):
        return list(dict.fromkeys(row[4][0] for row in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)))

    def get(self, host, port, target, address, headers, limit):
        """(status, headers, body). The body is None if it is longer than the limit."""
        connection = _Pinned(host, port, address)
        try:
            connection.request("GET", target, headers=headers)
            response = connection.getresponse()
            found = {key.lower(): value for key, value in response.getheaders()}
            declared = int(found["content-length"]) if found.get("content-length", "").isdigit() else None
            if declared is not None and declared > limit:
                return response.status, found, None
            body = _read(response, limit)
            if declared is not None and len(body) < min(declared, limit):
                raise http.client.IncompleteRead(body)
            return response.status, found, body if len(body) <= limit else None
        finally:
            connection.close()


def _read(response, limit):
    body, stop = bytearray(), time.monotonic() + DEADLINE
    while len(body) <= limit:
        piece = response.read(65536)
        if not piece:
            break
        body += piece
        if time.monotonic() > stop:
            raise socket.timeout("the site sent too slowly")
    return bytes(body)


def _host(name):
    """The name as it will be looked up, so that no other spelling of it slips past the rules."""
    try:
        host = (name or "").encode("idna").decode("ascii").lower().rstrip(".")
    except UnicodeError:
        host = ""
    require(re.fullmatch(r"[a-z0-9_:.-]+", host), "The address has no usable site name")
    return host


def policy(url, path=SITES):
    """The rule for a site: {"host", "name", "access"}. The longest listed host that matches decides."""
    try:
        name = urlsplit(url).hostname
    except ValueError:
        raise Refused("That is not a web address") from None
    host = _host(name)
    listed = sites(path)
    matches = [s for s in listed if f".{host}".endswith("." + s["host"].lower())]
    if not matches:  # another country's address of a site on the list
        for main, others in OTHER_ADDRESSES.items():
            if any(f".{host}".endswith("." + other) for other in others):
                matches = [s for s in listed if s["host"] == main]
    if not matches:
        return {"host": host, "name": host, "access": "unlisted"}
    site = max(matches, key=lambda s: len(s["host"]))
    return {"host": host, "name": site["name"], "access": site["access"]}


def _public(address):
    ip = ipaddress.ip_address(address.split("%")[0])
    if ip.version == 6:
        if ip in NAT64:
            return _public(str(ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)))
        if ip.is_site_local or ip.sixtofour or ip.teredo or ip.ipv4_mapped:
            return False
    return ip.is_global and not (ip.is_multicast or ip.is_reserved)


def _onward(url, location):
    """Where a redirect leads."""
    try:
        return urljoin(url, location)
    except ValueError:
        raise Refused("The site redirected to something that is not a web address, so nothing was saved") from None


class _Visit:
    """One save: the network, the case it is remembered in, and who must not be named."""

    def __init__(self, net, case, board, tree):
        self.net, self.case, self.board, self.tree, self.robots = net, case, board, tree, {}
        self.answered = False  # whether any site has, so the web can be reached

    def check(self, url):
        """(host, port, path with query) of an address that may be asked for."""
        require(url.isprintable() and " " not in url and "\\" not in url, "Give one web address without spaces")
        try:
            parts = urlsplit(url)
            port = parts.port or 443
        except ValueError:
            raise Refused("That is not a web address") from None
        require(parts.scheme == "https", "Only https addresses are fetched")
        require(parts.username is None and parts.password is None, "Leave names and passwords out of the address")
        host = _host(parts.hostname)
        site = policy(url, self.net.sites)
        if site["access"] not in ("open", "unlisted"):
            self.turned_away(host, "needs a sign-in or does not allow automated visits")
        require(
            site["access"] in ("open", "unlisted"),
            f"{site['name']} needs a sign-in or does not allow automated visits, so it was not opened. "
            "Open it in your own browser and save the page into the case",
        )
        refuse_living(self.tree, url)
        self.original(url)
        query = "?" + quote(parts.query, safe=SAFE) if parts.query else ""
        return host, port, quote(parts.path or "/", safe=SAFE) + query

    def original(self, url):
        """A copy is read only where the page itself could be asked for: a refusal is not worked around."""
        page = copy_of(url)
        if page is None:
            return
        require(page, "This copy does not say which page it is of, so it was not opened. Open it in your own browser")
        try:
            parts = urlsplit(page)
            host, port = _host(parts.hostname), parts.port or 443
        except ValueError:
            raise Refused("That is not a web address") from None
        said = (
            f"This is a copy of a page on {host}, which is closed to agents or has refused in this case, "
            "so the copy was not opened either. Open it in your own browser"
        )
        require(policy(page, self.net.sites)["access"] in ("open", "unlisted") and not self.has_refused(host), said)
        try:
            _, port, target = self.check(page.replace(":80", "", 1) if port == 80 else page)
            require(all(_allowed(rules, target) for rules in self.rules(host, port)[0]), said)
        except _Gone:
            pass  # there is nobody left to ask

    def has_refused(self, host):
        """Whether this site, or one it is part of, has turned the program away in this case."""
        mine, refused = "." + main_address(bare_host(host)), requests(self.case).get("refused", {})
        return any(mine.endswith("." + main_address(bare_host(other))) for other in refused)

    def request(self, host, port, target):
        try:
            addresses = self.net.resolve(host, port)
        except (OSError, UnicodeError):
            raise _Gone(f"{host} could not be found. Nothing was saved") from None
        require(
            addresses and all(map(_public, addresses)),
            f"{host} points to this computer or a private network, so it was not opened",
        )
        wait(self.case, self.board, host, self.net.sites, self.net.clock, self.net.sleep)
        headers = {"User-Agent": AGENT, "Accept": "text/html,application/pdf,image/*,text/plain,*/*;q=0.1"}
        failure = None
        for address in addresses:
            try:
                status, found, body = self.net.get(host, port, target, address, headers, MAX_BYTES)
            except (OSError, http.client.HTTPException) as error:
                failure = type(error).__name__
                continue
            self.answered = True
            # Nothing packed was asked for. Read as it came, a packed robots.txt would look like no rules.
            require(
                status != 200 or found.get("content-encoding", "identity").lower() == "identity",
                f"{host} sent a packed answer that was not asked for, so nothing was saved",
            )
            return status, found, body
        raise _Gone(f"{host} could not be reached ({failure}). Nothing was saved")

    def turned_away(self, host, why):
        """Kept with the times of the requests, so that a later brief can name the site."""
        with self.board.tx():
            held = requests(self.case)
            held["refused"] = dict(held.get("refused", {}), **{host: why})
            keep_requests(self.case, held)

    def rules(self, host, port):
        if (host, port) not in self.robots:
            site = f"[{host}]" if ":" in host else host
            site += "" if port == 443 else f":{port}"
            found = self.robots[host, port] = self._read_rules(f"https://{site}/robots.txt")
            keep_delay(self.case, self.board, host, min(found[1], LONGEST))
        return self.robots[host, port]

    def _read_rules(self, url):
        for _ in range(HOPS + 1):
            host, port, target = self.check(url)
            status, headers, body = self.request(host, port, target)
            if status in REDIRECTS and headers.get("location"):
                url = _onward(url, headers["location"])
                continue
            if status == 200 and body is not None:
                return _rules(body[:MAX_ROBOTS].decode("utf-8-sig", errors="replace"))
            # A site without the file allows everything. One that will not show it, or is failing, does not.
            if 400 <= status < 500 and status not in (401, 403, 429):
                return _rules("")
            if status in (401, 403):
                self.turned_away(host, f"answered {status}")
            raise Refused(f"{host} answered {status} when asked for its robots.txt, so nothing was fetched")
        raise Refused("robots.txt redirected too many times, so nothing was fetched")

    def fetch(self, url):
        self.status = None  # of the last answer, so that a caller can tell a missing page from a refusal
        for _ in range(HOPS + 1):
            host, port, target = self.check(url)
            allowing, delay = self.rules(host, port)
            require(
                delay <= LONGEST,
                f"{host} asks programs to wait {delay:g} seconds between requests, more than the {LONGEST} this "
                "program waits, so nothing was fetched. Open it in your own browser",
            )
            require(
                all(_allowed(rules, target) for rules in allowing),
                f"The robots.txt of {host} does not allow this page. Open it in your own browser",
            )
            status, headers, body = self.request(host, port, target)
            self.status = status
            if status in REDIRECTS and headers.get("location"):
                url = _onward(url, headers["location"])
                continue
            if status in (401, 403):
                self.turned_away(host, f"answered {status}")
            require(status == 200, f"{host} answered {status}. Nothing was saved. Do not work around a refusal")
            require(body is not None and len(body) <= MAX_BYTES, "The file is over 25 MB, so it was not saved")
            return url, headers, body
        raise Refused("The address redirected too many times. Nothing was saved")


def visit(case, board, opener=None):
    """The checks and the network for one command's fetches."""
    return _Visit(opener or Net(), case, board, case.valid_tree())


def signature(body):
    """The ending for a picture or a PDF, told from how the file begins, or None."""
    if body[:4] == b"RIFF" and body[8:12] == b"WEBP":
        return ".webp"
    return next((suffix for start, suffix in MAGIC if body.startswith(start)), None)


def _rules(text):
    """([rules], delay) from a robots.txt. A page must be allowed by each list of (allow, pattern).

    A group that names kinsmith decides alone. Without one, the group for everyone counts, and so does the group of
    each AI agent in AI_AGENTS. The delay is the longest Crawl-delay said to any of those that count.
    """
    groups, naming, waits, asking, asked = [], False, {}, set(), True
    for line in text.splitlines():
        key, colon, value = line.split("#")[0].partition(":")
        key, value = key.strip().lower(), value.strip()
        if colon and key == "user-agent":
            agent = value.lower().split("/")[0]
            if not naming:
                groups.append((set(), []))
            groups[-1][0].add(agent)
            naming = True
            asking, asked = set() if asked else asking, False
            asking.add(agent)
        elif colon and key in ("allow", "disallow"):
            if groups:
                groups[-1][1].append((key == "allow", value))
            naming, asked = False, True
        elif colon and key == "crawl-delay":
            # RFC 9309 does not define it, so it ends no group of rules. The wait is for the names just above it.
            asked = True
            if re.fullmatch(r"\d+(\.\d+)?", value):
                waits.update({agent: max(float(value), waits.get(agent, 0)) for agent in asking})
    named = set().union(*(agents for agents, _ in groups))
    counted = ["kinsmith"] if "kinsmith" in named else [agent for agent in ("*", *AI_AGENTS) if agent in named]
    said = [[rule for agents, rules in groups if agent in agents for rule in rules] for agent in counted]
    return said, max((waits.get(agent, 0) for agent in counted), default=0)


def _allowed(rules, target):
    """The longest matching pattern decides, and Allow wins a tie."""
    path = quote(unquote(target), safe=SAFE)
    matching = [(len(p), allow) for allow, p in rules if p and _matches(quote(unquote(p), safe=SAFE), path)]
    return max(matching, default=(0, True))[1]


def _matches(pattern, path):
    """A robots.txt pattern: * is any run of characters and a final $ is the end."""
    ending = pattern.endswith("$")
    first, *rest = (pattern[:-1] if ending else pattern).split("*")
    if not path.startswith(first):
        return False
    at = len(first)
    for place, piece in enumerate(rest, 1):
        if ending and place == len(rest):
            return path.endswith(piece) and len(path) - len(piece) >= at
        at = path.find(piece, at)
        if at < 0:
            return False
        at += len(piece)
    return not ending or at == len(path)


def _kind(body, content_type):
    """(ending for the file name, the file of words to search, or None). Decided by what the file holds."""
    require(body, "The answer was empty. Nothing was saved")
    suffix = signature(body)
    if suffix:
        return suffix, None
    text, sure = _decode(body, content_type)
    require(text is not None, "This kind of file is not saved. Pages, plain text, PDF and pictures are")
    if not re.search(r"<!doctype html|<html|<head|<body", text[:4096], re.I):
        words = _full_text(text)
        if words:
            return ".json", _searched(words, sure)
        if sure and decode.decode(body) != (text, True):  # plain text that only the headers say how to read
            return ".orig", _searched(text, sure)
        return ".txt", None
    words = _readable(text)
    require(words, "The page has no words to read, perhaps because it needs a browser. Nothing was saved")
    return ".html", _searched(words, sure)


def _full_text(text):
    """The words in an answer of the Library of Congress's text service, which holds them in JSON."""
    try:
        words = "".join(row["full_text"].rstrip("\n") + "\n" for row in json.loads(text).values())
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
        return None
    return words if words.strip() else None


def _decode(body, content_type):
    """(the text of a file, whether its character set is sure), or (None, False) if it is not text."""
    text, sure = decode.decode(body, decode.declared(body, content_type))
    return (None, False) if text is None or decode.CONTROLS.search(text) else (text, sure)


def _searched(words, sure):
    """The bytes of the file that search reads. A guess stays one, and search is told that it is."""
    return words.encode("utf-8") if sure else decode.GUESS + words.encode("cp1252", "xmlcharrefreplace")


class _Words(HTMLParser):
    SKIP = ("script", "style", "noscript", "template", "svg")
    BREAK = tuple("title p pre div br li tr table h1 h2 h3 h4 h5 h6 section article".split())

    def __init__(self):
        super().__init__()
        self.found, self.skipping, self.verbatim = [], 0, 0  # inside <pre>, where a line break is one

    def handle_starttag(self, tag, attrs):
        self.skipping += tag in self.SKIP
        self.verbatim += tag == "pre"
        self.found.append("\n" if tag in self.BREAK else " ")

    def handle_endtag(self, tag):
        self.skipping -= tag in self.SKIP and self.skipping > 0
        self.verbatim -= tag == "pre" and self.verbatim > 0
        self.found.append("\n" if tag in self.BREAK else " ")

    def handle_data(self, data):
        if not self.skipping:
            self.found.append(data if self.verbatim else data.replace("\n", " "))


def _readable(text):
    parser = _Words()
    try:
        parser.feed(text)
        parser.close()
    except (AssertionError, ValueError):
        raise Refused("The page is too broken to read. Nothing was saved") from None
    lines = (" ".join(line.split()) for line in "".join(parser.found).split("\n"))
    return "".join(line + "\n" for line in lines if line)


def _keep(folder, stem, files):
    """Write new files under one name that nothing else has, readable only by their owner."""
    no_link(folder).mkdir(mode=0o700, exist_ok=True)
    number, name = 1, stem
    while any(folder.glob(name + ".*")):
        number += 1
        name = f"{stem}-{number}"
    paths = []
    for suffix, data in files:
        paths.append(folder / (name + suffix))
        with os.fdopen(os.open(paths[-1], os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as out:
            out.write(data)
    return paths


def refusals(case, tree):
    """[(site, why)] for the sites that turned the program away in this case and have never given it a page."""
    found = requests(case).get("refused", {})
    gave = {bare_host(s["url"]) for s in tree["sources"] if s.get("url")}
    signed_in = allowed(tree)  # the owner lets an agent read these in their own browser
    return [
        (host, why)
        for host, why in sorted(found.items())
        if bare_host(host) not in gave
        and not any(f".{main_address(bare_host(host))}".endswith("." + site) for site in signed_in)
    ]


def _keep_unreached(case, board, site=None):
    """Keep which sites could not be reached since one last answered. With no `site`, one just has."""
    with board.tx():
        held = requests(case)
        before = held.get("unreached", [])
        after = sorted({*before, site}) if site else []
        if after != before:
            keep_requests(case, dict(held, unreached=after))


def untold_offline(case, board):
    """Whether the owner is now to be told that no copies are being kept. True once in a case."""
    with board.tx():
        held = requests(case)
        if held.get("told_offline") or len(held.get("unreached", ())) < SEVERAL:
            return False
        keep_requests(case, dict(held, told_offline=True))
        return True


def save(case, board, url, citation, copy_of=None, opener=None):
    """Fetch one page into documents/ and add it as a source. Returns the source."""
    net, citation = opener or Net(), citation.strip()
    url = re.sub(r"^http://", "https://", url, flags=re.I)  # nothing is ever sent unencrypted
    require(citation, "Say what this page is, as a citation")
    tree = case.valid_tree()
    require(not copy_of or any(s["id"] == copy_of for s in tree["sources"]), f"There is no source {copy_of}")
    visit, missed = _Visit(net, case, board, tree), None
    try:
        final, headers, body = visit.fetch(url)
    except _Gone:
        missed = urlsplit(url).hostname
        raise
    finally:
        if visit.answered:
            _keep_unreached(case, board)
        elif missed:
            _keep_unreached(case, board, main_address(bare_host(_host(missed))))
    suffix, words = _kind(body, headers.get("content-type", ""))
    # A page is kept as it came, and as words that search can read. The words are the source's file.
    files = [(suffix, body)] + ([(".txt", words)] if words else [])
    today = time.strftime("%Y-%m-%d", time.localtime(net.clock()))
    slug = "-".join(fold(citation).split()).encode()[:60].decode(errors="ignore").strip("-")
    paths = _keep(case.folder / "documents", f"{today}-{slug or 'page'}", files)
    row = {"citation": citation, "url": final, "file": f"documents/{paths[-1].name}"}
    row.update(sha256=digest(files[-1][1]), opened=today)
    if copy_of:
        row["copy_of"] = copy_of
    try:
        return board.add("sources", row)
    except BaseException:
        for path in paths:
            path.unlink()
        raise
