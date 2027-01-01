import gzip
import hashlib
import http.client
import io
import json
import socket
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kinsmith import archives, fetch, index, steps
from kinsmith.board import Board
from kinsmith.case import Case, Refused
from tests.family import tree

SITES = Path(__file__).parent / "sites.json"
PAGE = b"""<!doctype html><html><head><title>Nether Sallow baptisms</title><style>p {color: red}</style>
<script>var secret = 1;</script></head><body><h1>Baptisms 1889</h1><table><tr><td>14</td><td>Ada</td></tr></table>
<p>Daughter of Bram &amp; Odile</p></body></html>"""
PDF = b"%PDF-1.7\n1 0 obj << >> endobj\n%%EOF\n"


class Web:
    """A pretend internet: addresses answer as given, and every request is noted."""

    sites = SITES

    def __init__(self, pages=None, hosts=None):
        self.pages, self.hosts = pages or {}, hosts or {}
        self.asked, self.addresses, self.slept = [], [], []
        self.now = 1_800_000_000.0

    def clock(self):
        return self.now

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.now += seconds

    def resolve(self, host, port):
        return self.hosts.get(host, ["93.184.216.34"])

    def get(self, host, port, target, address, headers, limit):
        url = f"https://{host}{target}"
        self.asked.append(url)
        self.addresses.append(address)
        self.headers = headers
        if url not in self.pages:
            return (404, {}, b"not here") if target == "/robots.txt" else (200, {"content-type": "text/html"}, PAGE)
        status, found, body = self.pages[url]
        return status, found, None if len(body) > limit else body


def redirect(to):
    return 302, {"location": to}, b""


def robots(text):
    return 200, {"content-type": "text/plain"}, text.encode()


class Setup(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.case = Case.create(Path(temp.name) / "mine", "Mine", "Ada Quillfeather")
        data = tree()
        data["people"] += [
            {"id": "P6", "name": "Ilse Quillfeather", "aliases": ["Ilse Marrowby"], "life": "living"},
            {"id": "P7", "name": "Søren Kimber", "aliases": [], "life": "living"},
        ]
        self.case.write_tree(data)
        self.board = Board(self.case)

    def save(self, web, url="https://example.org/register", citation="Nether Sallow baptisms, 1889", **extra):
        return fetch.save(self.case, self.board, url, citation, opener=web, **extra)

    def documents(self):
        return sorted(p.name for p in (self.case.folder / "documents").iterdir())

    def refused(self, web, url="https://example.org/register", says="", **extra):
        with self.assertRaises(Refused) as raised:
            self.save(web, url, **extra)
        self.assertIn(says, str(raised.exception))
        self.assertEqual(self.documents(), [], "nothing is kept after a refusal")
        self.assertEqual(len(self.case.tree()["sources"]), 3)
        return str(raised.exception)


class Saving(Setup):
    def test_a_page_is_kept_with_readable_words_and_becomes_a_source(self):
        web = Web()
        source = self.save(web)
        names = self.documents()
        self.assertEqual([Path(n).suffix for n in names], [".html", ".txt"])
        self.assertEqual({Path(n).stem for n in names}, {Path(source["file"]).stem})
        self.assertRegex(Path(source["file"]).name, r"^\d{4}-\d\d-\d\d-nether-sallow-baptisms-1889\.txt$")
        words = (self.case.folder / source["file"]).read_text(encoding="utf-8")
        for expected in ("Nether Sallow baptisms", "Baptisms 1889", "14 Ada", "Daughter of Bram & Odile"):
            self.assertIn(expected, words)
        self.assertNotIn("secret", words)
        self.assertNotIn("color", words)
        self.assertEqual((self.case.folder / "documents" / names[0]).read_bytes(), PAGE)
        self.assertEqual(source["sha256"], hashlib.sha256((self.case.folder / source["file"]).read_bytes()).hexdigest())
        self.assertEqual((source["id"], source["url"]), ("S4", "https://example.org/register"))
        self.assertRegex(source["opened"], r"^\d{4}-\d\d-\d\d$")
        self.assertEqual(self.case.tree()["sources"][-1], source)
        for name in names:
            self.assertEqual((self.case.folder / "documents" / name).stat().st_mode & 0o077, 0)
        self.assertEqual(web.asked, ["https://example.org/robots.txt", "https://example.org/register"])
        self.assertRegex(web.headers["User-Agent"], r"^kinsmith/\S+ \(personal family history tool\)$")

    def test_a_book_set_out_line_by_line_keeps_its_lines(self):
        body = (
            b"<html><body><h1>Vital records</h1><pre>Quillfeather, Ada,\ndau. of Bram,   1889.\n\nTarrock, Odile.</pre>"
        )
        web = Web({"https://example.org/register": (200, {}, body + b"<p>One\nparagraph</p></body></html>")})
        words = (self.case.folder / self.save(web)["file"]).read_text(encoding="utf-8")
        self.assertIn("Vital records\nQuillfeather, Ada,\ndau. of Bram, 1889.\nTarrock, Odile.\nOne paragraph\n", words)

    def test_the_kind_of_file_is_read_from_its_content(self):
        for body, suffix in (
            (PDF, ".pdf"),
            (b"\xff\xd8\xff\xe0 jpeg", ".jpg"),
            (b"\x89PNG\r\n\x1a\n png", ".png"),
            (b"II*\x00 tiff", ".tif"),
            (b"MM\x00* tiff", ".tif"),
            (b"\x00\x00\x00\x0cjP  \r\n\x87\n jp2", ".jp2"),
            (b"RIFF\x10\x00\x00\x00WEBPVP8 ", ".webp"),
            (b"Ada, daughter of Bram\n", ".txt"),
        ):
            web = Web({"https://example.org/page.html": (200, {"content-type": "text/html"}, body)})
            source = self.save(web, "https://example.org/page.html", f"Item {suffix} {len(body)}")
            self.assertEqual(Path(source["file"]).suffix, suffix, body)
            self.assertEqual((self.case.folder / source["file"]).read_bytes(), body)

    def test_two_saves_never_overwrite_each_other(self):
        first = self.save(Web())
        second = self.save(Web(), copy_of=first["id"])
        self.assertNotEqual(first["file"], second["file"])
        self.assertEqual(second["copy_of"], first["id"])
        self.assertEqual(len(self.documents()), 4)

    def test_a_missing_original_is_said_before_anything_is_fetched(self):
        web = Web()
        self.refused(web, says="S9", copy_of="S9")
        self.assertEqual(web.asked, [])

    def test_requests_to_one_site_are_three_seconds_apart_even_across_runs(self):
        web = Web()
        self.save(web)
        self.assertEqual(web.slept, [3.0])
        later = Web()
        later.now = web.now + 1
        self.save(later, citation="Again")
        self.assertEqual(later.slept, [2.0, 3.0])
        elsewhere = Web()
        elsewhere.now = later.now
        self.save(elsewhere, "https://example.net/a", "Elsewhere")
        self.assertEqual(elsewhere.slept, [3.0])


class Pace(Setup):
    """The Library of Congress asks programs for ten requests a minute at most, on all its addresses together."""

    def test_a_site_that_asks_for_longer_gaps_gets_them_on_all_its_addresses(self):
        web = Web()
        web.sites = archives.SITES
        self.save(web, "https://www.loc.gov/item/1/")
        self.assertEqual(web.slept, [6.0])
        later = Web()
        later.sites, later.now = web.sites, web.now + 1
        self.save(later, "https://tile.loc.gov/text-services/a", "Again")
        self.assertEqual(later.slept, [5.0, 6.0])

    def test_a_search_that_is_sent_waits_its_turn_behind_a_save(self):
        web = Web()
        web.sites = archives.SITES
        self.save(web, "https://www.loc.gov/item/1/")
        waited = []
        now = web.now + 1
        archives.wait(self.case, self.board, "www.loc.gov", clock=lambda: now, sleep=waited.append)
        self.assertEqual(waited, [5.0])

    def test_the_words_of_a_text_service_answer_are_what_is_searched(self):
        answer = {"/service/x.xml": {"full_text": "RETREATING ROBBERS.\nThey stop near\nQuillford."}}
        url = "https://example.org/text?full_text=1"
        web = Web({url: (200, {"content-type": "application/json"}, json.dumps(answer).encode())})
        source = self.save(web, url)
        kept = (self.case.folder / source["file"]).read_text(encoding="utf-8")
        self.assertEqual(kept, "RETREATING ROBBERS.\nThey stop near\nQuillford.\n")
        self.assertEqual([name.rsplit(".", 1)[1] for name in self.documents()], ["json", "txt"])

    def test_other_json_is_kept_as_it_came(self):
        for number, body in enumerate((b'{"a": {"full_text": ""}}', b"{not json", b"[1]", b'{"a": 1}')):
            url = f"https://example.org/{number}"
            source = self.save(Web({url: (200, {"content-type": "application/json"}, body)}), url, f"J{number}")
            self.assertEqual((self.case.folder / source["file"]).read_bytes(), body)


class AgentRules(Setup):
    """What a site's robots.txt bars to the AI agents that run this kit is barred to the kit."""

    AGENTS = (
        "ClaudeBot Claude-User Claude-SearchBot Claude-Web anthropic-ai GPTBot ChatGPT-User OAI-SearchBot "
        "PerplexityBot Perplexity-User"
    ).split()

    def site(self, rules):
        return Web({"https://example.org/robots.txt": robots(rules)})

    def test_a_page_barred_to_any_ai_agent_by_name_is_refused(self):
        for agent in self.AGENTS:
            with self.subTest(agent=agent):
                web = self.site(f"User-agent: {agent}\nDisallow: /\n\nUser-agent: *\nAllow: /")
                self.refused(web, says="does not allow this page. Open it in your own browser")
                self.assertEqual(web.asked, ["https://example.org/robots.txt"])

    def test_one_group_for_several_of_them_or_beside_another_name_counts(self):
        for rules in (
            "User-agent: GPTBot\nUser-agent: anthropic-ai\nDisallow: /register",
            "User-agent: CCBot\nUser-agent: claudebot/1.0\nDisallow: /reg*",
            "User-agent: *\nDisallow: /private\n\nUser-agent: ClaudeBot\nDisallow: /private\n\n"
            "User-agent: ClaudeBot\nDisallow: /register",
        ):
            with self.subTest(rules=rules):
                self.refused(self.site(rules), says="robots.txt")

    def test_what_they_may_read_is_fetched(self):
        self.save(self.site("User-agent: ClaudeBot\nDisallow: /private\n\nUser-agent: *\nAllow: /"))

    def test_a_group_that_names_this_program_decides_alone(self):
        self.save(self.site("User-agent: kinsmith\nDisallow:\n\nUser-agent: ClaudeBot\nDisallow: /"))

    def test_their_leave_does_not_lift_what_is_barred_to_everyone(self):
        self.refused(self.site("User-agent: *\nDisallow: /register\n\nUser-agent: ClaudeBot\nAllow: /"), says="robots")

    def test_collectors_of_training_text_do_not_count(self):
        names = ("CCBot", "Google-Extended", "Applebot-Extended", "Bytespider")
        rules = "".join(f"User-agent: {name}\n" for name in names)
        self.save(self.site(rules + "Disallow: /\n\nUser-agent: *\nAllow: /"))


class CrawlDelay(Setup):
    def site(self, rules, **more):
        web = Web({"https://example.org/robots.txt": robots(rules)})
        for key, value in more.items():
            setattr(web, key, value)
        return web

    def test_the_wait_a_site_asks_for_is_kept(self):
        web = self.site("User-agent: *\nCrawl-delay: 20 # please")
        self.save(web)
        self.assertEqual(web.slept, [20.0])

    def test_the_next_command_waits_as_long_before_it_asks_anything(self):
        first = self.site("User-agent: *\nCrawl-delay: 20")
        self.save(first)
        later = self.site("User-agent: *\nCrawl-delay: 20", now=first.now + 1)
        self.save(later, citation="Again")
        self.assertEqual(later.slept, [19.0, 20.0])

    def test_a_wait_the_site_no_longer_asks_for_is_forgotten(self):
        first = self.site("User-agent: *\nCrawl-delay: 20")
        self.save(first)
        later = self.site("User-agent: *\nDisallow:", now=first.now + 30)
        self.save(later, citation="Again")
        self.assertEqual(later.slept, [3.0])
        last = self.site("", now=later.now + 1)
        self.save(last, citation="Once more")
        self.assertEqual(last.slept, [2.0, 3.0])

    def test_the_wait_is_that_of_the_group_that_applies(self):
        for rules, waited in (
            ("User-agent: ClaudeBot\nCrawl-delay: 12\n\nUser-agent: *\nDisallow:", 12.0),
            ("User-agent: kinsmith\nCrawl-delay: 1\n\nUser-agent: *\nCrawl-delay: 40", 3.0),
            ("User-agent: other\nCrawl-delay: 40\nDisallow:\n\nUser-agent: *\nDisallow:", 3.0),
            ("User-agent: *\nCrawl-delay: soon", 3.0),
            ("User-agent: bingbot\nCrawl-delay: 40\n\nUser-agent: *\nDisallow:", 3.0),
        ):
            web = self.site(rules)
            with self.subTest(rules=rules):
                (self.case.folder / "requests.json").unlink(missing_ok=True)
                self.save(web, citation=rules)
                self.assertEqual(web.slept, [waited])

    def test_a_longer_wait_than_a_minute_is_said_and_nothing_is_fetched(self):
        web = self.site("User-agent: *\nCrawl-delay: 120")
        self.refused(web, says="wait 120 seconds between requests, more than the 60")
        self.assertEqual(web.asked, ["https://example.org/robots.txt"])


class Copies(Setup):
    """A copy kept elsewhere is read only where the page itself could be asked for."""

    CLOSED = (
        "https://web.archive.org/web/2020/https://records.example/ark/1",
        "https://web.archive.org/web/20200101000000id_/http://records.example/ark/1",
        "https://web.archive.org/web/2020*/records.example/ark/1",
        "https://web.archive.org/web/https://noagents.example/scan",
        "https://web.archive.org/web/2020/https%3A%2F%2Frecords.example%2Fark%2F1",
        "https://web.archive.org/save/https://records.example/ark/1",
        "https://wayback.archive-it.org/12/2020/https://records.example/ark/1",
        "https://arquivo.pt/wayback/2020/https://records.example/ark/1",
        "https://webarchive.loc.gov/all/2020/https://records.example/ark/1",
        "https://archive.ph/2020/https://records.example/ark/1",
        "https://webcache.googleusercontent.com/search?q=cache:records.example/ark/1",
        "https://r.jina.ai/https://records.example/ark/1",
        "https://ｗeb.archive.org/web/2020/https://records.example/ark/1",
        "https://wayback.archive.org/web/2020/https://records.example/ark/1",
        "https://web.archive.org/web/2020/https://web.archive.org/web/2019/https://records.example/ark/1",
    )
    COPY = "https://web.archive.org/web/2020/https://example.net/b"

    def test_a_copy_of_a_page_on_a_closed_site_is_refused_before_anything_is_sent(self):
        for url in self.CLOSED:
            with self.subTest(url=url):
                web = Web()
                self.refused(web, url, "your own browser")
                self.assertEqual(web.asked, [])

    def test_a_copy_of_a_page_on_a_site_that_refused_in_this_case_is_refused(self):
        self.refused(Web({"https://example.net/a": (403, {}, b"no")}), "https://example.net/a", "answered 403")
        web = Web()
        self.refused(web, self.COPY, "copy of a page on example.net")
        self.assertEqual(web.asked, [])

    def test_a_copy_of_a_page_that_the_sites_robots_bars_is_refused(self):
        for rules in ("User-agent: *\nDisallow: /b", "User-agent: ClaudeBot\nDisallow: /"):
            web = Web({"https://example.net/robots.txt": robots(rules)})
            self.refused(web, self.COPY, "copy of a page on example.net")
            self.assertEqual(web.asked, ["https://example.net/robots.txt"])

    def test_a_copy_where_the_sites_robots_is_refused_too(self):
        web = Web({"https://example.net/robots.txt": (403, {}, b"")})
        self.refused(web, self.COPY, "403")
        self.assertEqual(web.asked, ["https://example.net/robots.txt"])

    def test_a_copy_of_a_page_on_an_open_site_is_saved(self):
        web = Web()
        self.save(web, self.COPY)
        self.assertEqual(web.asked, ["https://example.net/robots.txt", "https://web.archive.org/robots.txt", self.COPY])

    def test_an_old_port_80_in_a_copy_still_reads_the_sites_rules(self):
        web = Web({"https://example.net/robots.txt": robots("User-agent: *\nDisallow: /b")})
        self.refused(web, "https://web.archive.org/web/2020/http://example.net:80/b", "copy of a page on example.net")
        self.assertEqual(web.asked, ["https://example.net/robots.txt"])

    def test_a_copy_of_a_page_on_a_site_that_is_gone_is_saved(self):
        class Gone(Web):
            def resolve(self, host, port):
                if host == "example.net":
                    raise OSError("no such host")
                return super().resolve(host, port)

        self.save(Gone(), self.COPY)

    def test_a_copy_that_does_not_say_what_it_is_of_is_refused(self):
        web = Web()
        self.refused(web, "https://archive.ph/Ab3dE", "does not say which page")
        self.assertEqual(web.asked, [])

    def test_a_copy_that_leads_on_to_a_copy_of_a_closed_site_is_refused(self):
        onward = "https://web.archive.org/web/2021/https://records.example/ark/1"
        web = Web({self.COPY: redirect(onward)})
        self.refused(web, self.COPY, "your own browser")
        self.assertNotIn(onward, web.asked)


class SiteRules(Setup):
    def test_policy_takes_the_longest_matching_host(self):
        def access(url):
            return fetch.policy(url, SITES)["access"]

        self.assertEqual(access("https://www.records.example/x"), "account")
        self.assertEqual(access("https://open.records.example/x"), "open")
        self.assertEqual(access("https://cdn.open.records.example/x"), "open")
        self.assertEqual(access("https://notrecords.example/x"), "unlisted")
        self.assertEqual(access("https://NOAGENTS.example./x"), "no-agents")

    def test_a_capital_letter_in_the_list_does_not_open_a_closed_site(self):
        path = self.case.folder / "sites.json"
        path.write_text(SITES.read_text(encoding="utf-8").replace('"records.example"', '"Records.Example"'))
        self.assertEqual(fetch.policy("https://records.example/x", path)["access"], "account")

    def test_a_broken_address_is_refused_in_plain_words(self):
        with self.assertRaises(Refused):
            fetch.policy("https://[broken", SITES)

    def test_an_account_site_is_refused_before_anything_is_sent(self):
        for url in (
            "https://records.example/ark/1",
            "https://WWW.Records.Example./ark/1",
            "https://ｒecords.example/ark/1",
            "https://noagents.example/scan",
        ):
            web = Web()
            self.refused(web, url, "in your own browser")
            self.assertEqual(web.asked, [], url)

    def test_a_redirect_to_an_account_site_is_refused(self):
        web = Web({"https://example.org/register": redirect("https://records.example/login")})
        self.refused(web, says="Example Records")
        self.assertNotIn("https://records.example/login", web.asked)

    def test_what_robots_txt_disallows_is_refused(self):
        for rules in (
            "User-agent: *\nDisallow: /register",
            "User-agent: kinsmith\nDisallow: /\n\nUser-agent: *\nDisallow:",
            "User-agent: *\nDisallow: /*ster$",
            "User-agent: other\nUser-agent: *\nDisallow: /reg # not this",
        ):
            web = Web({"https://example.org/robots.txt": robots(rules)})
            self.refused(web, says="robots.txt")
            self.assertEqual(web.asked, ["https://example.org/robots.txt"], rules)

    def test_what_robots_txt_allows_is_fetched(self):
        for number, rules in enumerate(
            (
                "User-agent: *\nDisallow: /private",
                "User-agent: *\nDisallow: /\nAllow: /register",
                "User-agent: kinsmith\nDisallow:\n\nUser-agent: *\nDisallow: /",
                "User-agent: *\nDisallow: /register$x",
            )
        ):
            self.save(Web({"https://example.org/robots.txt": robots(rules)}), citation=f"Rules {number}")

    def test_a_byte_order_mark_does_not_hide_the_rules(self):
        web = Web({"https://example.org/robots.txt": robots("\ufeffUser-agent: *\nDisallow: /register\n")})
        self.refused(web, says="robots")

    def test_an_unreadable_robots_txt_stops_the_fetch(self):
        for status in (401, 403, 429, 500, 503):
            web = Web({"https://example.org/robots.txt": (status, {}, b"")})
            self.refused(web, says="robots.txt")


class CharacterSets(Setup):
    def test_a_site_cannot_choose_a_character_set_that_takes_very_long(self):
        page = "<html><body>Nether Sallow baptisms of 1889, Søren Kimber</body></html>".encode()
        for named in ("punycode", "idna", "unicode_escape", "rot13", "nonsense"):
            with self.subTest(named=named):
                self.assertEqual(fetch._decode(page, f"text/html; charset={named}")[0], page.decode())

    def test_the_usual_ones_are_still_read(self):
        self.assertEqual(
            fetch._decode("Łódź parish".encode("cp1250"), "text/html; charset=windows-1250")[0], "Łódź parish"
        )


class SavedWords(Setup):
    """What `save` keeps is read by search as the page or its headers said to read it."""

    def saved(self, body, kind):
        web = Web({"https://example.org/register": (200, {"content-type": kind}, body)})
        return self.save(web)

    def test_plain_text_is_searched_by_the_character_set_of_its_headers(self):
        for codec, name in (("koi8-r", "Мюллер"), ("cp1251", "Мюллер"), ("iso-8859-1", "Müller"), ("utf-16", "Мюллер")):
            with self.subTest(codec=codec):
                body = f"Odile {name}, thatcher".encode(codec)
                source = self.saved(body, f"text/plain; charset={codec}")
                self.assertIn("1 place with all of", index.within(self.case, name, source["id"]))
                kept = (self.case.folder / "documents").iterdir()
                self.assertIn(body, [path.read_bytes() for path in kept])  # and the page stays as it came

    def test_a_guessed_character_set_is_still_a_guess_once_saved(self):
        for body, kind in (
            (b"<html><body>Odile %s</body></html>" % "Мюллер".encode("koi8-r"), "text/html"),
            ("Odile Мюллер".encode("koi8-r"), "text/plain"),
        ):
            with self.subTest(kind=kind):
                source = self.saved(body, kind)
                with self.assertRaisesRegex(Refused, "(?i)cannot be sure.*open it and look"):
                    index.within(self.case, "Мюллер", source["id"])


class LivingPeople(Setup):
    def test_an_address_that_names_a_living_person_is_never_sent(self):
        for url in (
            "https://example.org/search?q=Ilse+Quillfeather",
            "https://example.org/search?q=Ilse%20Quillfeather",
            "https://example.org/search?q=Ilse%2520Quillfeather",
            "https://example.org/search?surname=quillfeather&given=ilse",
            "https://example.org/people/quillfeather/ilse",
            "https://example.org/ilsequillfeather",
            "https://example.org/search?q=Ilse+Marrowby",
            "https://example.org/search?q=Soren+Kimber",
            "https://example.org/search?q=S%C3%B8ren+Kimber",
            "https://example.org/search?q=S%F8ren+Kimber",
            "https://example.org/%49lse/%4bimber/%51uillfeather",
        ):
            web = Web()
            message = self.refused(web, url, "living")
            self.assertEqual(web.asked, [], url)
            self.assertIn("kinsmith set", message)

    def test_a_surname_alone_or_a_dead_persons_name_is_fine(self):
        self.save(Web(), "https://example.org/search?q=Quillfeather+1880")
        self.save(Web(), "https://example.org/search?q=Tobias+Quillfeather", "Tobias")

    def test_a_redirect_that_names_a_living_person_is_not_followed(self):
        web = Web({"https://example.org/register": redirect("/people/ilse-quillfeather")})
        self.refused(web, says="living")
        self.assertEqual(len(web.asked), 2)


class Offline(Web):
    """A computer whose commands cannot reach the web: no name is found."""

    def resolve(self, host, port):
        if host in self.hosts:
            return self.hosts[host]
        raise socket.gaierror(8, "nodename nor servname provided, or not known")


class NoConnection(Setup):
    """Only addresses are kept then, and nobody else will tell the owner that."""

    def unreached(self, web, *hosts):
        for host in hosts:
            with self.assertRaises(Refused):
                self.save(web, f"https://{host}/register")

    def say(self):
        return steps.next_steps(self.case, self.board)["say"]

    def test_the_owner_is_told_once_that_no_copies_are_kept_and_what_to_do(self):
        usual = self.say()
        self.unreached(Offline(), "example.org", "example.net", "example.com")
        said = self.say()
        self.assertTrue(said.startswith("No copies of web pages are being saved"), said)
        self.assertIn("could not reach the internet", said)
        self.assertIn("say yes when it asks", said)
        self.assertTrue(said.endswith(usual), said)
        self.assertNotRegex(said[: -len(usual)], r"kinsmith |\./|\b[PSCT]\d")  # nothing only an agent can use
        self.assertEqual(self.say(), usual)
        self.unreached(Offline(), "example.edu", "one.example.org", "two.example.net")
        self.assertEqual(self.say(), usual, "once in a case")

    def test_one_site_that_cannot_be_reached_is_ordinary(self):
        usual = self.say()
        self.unreached(Offline(), "example.org", "www.example.org", "example.org", "example.net", "example.net")
        self.assertEqual(self.say(), usual)

    def test_a_missing_page_or_a_refusal_is_not_a_lack_of_connection(self):
        usual = self.say()
        hosts = ("example.org", "example.net", "example.com")
        for status in (404, 403, 500):
            self.unreached(Web({f"https://{host}/register": (status, {}, b"no") for host in hosts}), *hosts)
        self.assertEqual(self.say(), usual)

    def test_any_site_that_answers_starts_the_count_again(self):
        usual = self.say()
        there = {"example.info": ["93.184.216.34"]}
        self.unreached(Offline(), "example.org", "example.net")
        self.save(Offline(hosts=there), "https://example.info/register")
        self.unreached(Offline(), "example.com", "example.edu")
        self.assertEqual(self.say(), usual, "a page was saved in between")
        self.unreached(Offline({"https://example.info/register": (404, {}, b"no")}, there), "example.info")
        self.unreached(Offline(), "example.org", "example.net")
        self.assertEqual(self.say(), usual, "a site answered in between")
        self.unreached(Offline(), "example.com")
        self.assertIn("No copies", self.say())

    def test_a_site_that_takes_no_connection_counts_too(self):
        class Dead(Web):
            def get(self, host, port, target, address, headers, limit):
                raise OSError(51, "Network is unreachable")

        self.unreached(Dead(), "example.org", "example.net", "example.com")
        self.assertIn("No copies of web pages are being saved", self.say())


class Network(Setup):
    def test_only_https_is_fetched(self):
        for url in (
            "ftp://example.org/a",
            "file:///etc/hosts",
            "https:///nohost",
            "https://user:word@example.org/a",
            "https://example.org/a b",
            "https://exa%6dple.org/a",
            "https://example.org:99999/a",
        ):
            web = Web()
            self.refused(web, url)
            self.assertEqual(web.asked, [], url)

    def test_an_address_on_this_computer_or_network_is_refused(self):
        for address in (
            "127.0.0.1",
            "10.1.2.3",
            "192.168.0.9",
            "172.16.5.5",
            "169.254.169.254",
            "100.64.0.1",
            "0.0.0.0",
            "224.0.0.1",
            "240.0.0.1",
            "::1",
            "fe80::1",
            "fc00::1",
            "fec0::1",
            "::ffff:127.0.0.1",
            "2002:7f00:1::",
            "64:ff9b::a00:1",
        ):
            web = Web(hosts={"example.org": [address]})
            self.refused(web, says="network")
            self.assertEqual(web.asked, [], address)

    def test_one_private_address_among_public_ones_refuses_the_host(self):
        web = Web(hosts={"example.org": ["93.184.216.34", "127.0.0.1"]})
        self.refused(web, says="network")
        self.assertEqual(web.asked, [])

    def test_a_redirect_to_a_private_address_is_not_followed(self):
        web = Web(
            {"https://example.org/register": redirect("https://inside.example.org/admin")},
            {"inside.example.org": ["192.168.0.1"]},
        )
        self.refused(web, says="network")
        self.assertEqual(web.asked, ["https://example.org/robots.txt", "https://example.org/register"])

    def test_a_redirect_is_followed_when_the_new_address_passes(self):
        web = Web({"https://example.org/register": redirect("https://example.net/page")})
        self.assertEqual(self.save(web)["url"], "https://example.net/page")
        self.assertIn("https://example.net/robots.txt", web.asked)

    def test_a_redirect_to_something_that_is_no_address_is_refused(self):
        junk = redirect("https://[::1")
        self.refused(Web({"https://example.org/register": junk}), says="not a web address")
        self.refused(Web({"https://example.org/robots.txt": junk}), says="not a web address")

    def test_endless_redirects_stop(self):
        web = Web({"https://example.org/register": redirect("https://example.org/register")})
        self.refused(web, says="redirect")

    def test_the_checked_address_is_the_one_connected_to(self):
        web = Web(hosts={"example.org": ["93.184.216.99"]})
        self.save(web)
        self.assertEqual(web.addresses, ["93.184.216.99", "93.184.216.99"])
        stop = mock.patch.object(socket, "create_connection", side_effect=OSError("stop"))
        with stop as connect, self.assertRaises(OSError):
            fetch.Net().get("example.org", 443, "/", "93.184.216.99", {}, 10)
        self.assertEqual(connect.call_args[0][0], ("93.184.216.99", 443))

    def test_a_refusal_by_the_site_saves_nothing(self):
        for status in (403, 404, 429, 500):
            web = Web({"https://example.org/register": (status, {}, PAGE)})
            self.refused(web, says=str(status))

    def test_an_unsupported_kind_of_file_is_refused(self):
        for body in (b"PK\x03\x04 zip", b"GIF89a\x01\x00\x01\x00\x00", b"\x7fELF\x02\x01\x01\x00", b"\x1f\x8b\x08\x00"):
            web = Web({"https://example.org/register": (200, {"content-type": "application/pdf"}, body)})
            self.refused(web, says="kind of file")

    def test_an_empty_answer_or_a_page_without_words_is_refused(self):
        for body in (b"", b"<html><head><script>app()</script></head><body></body></html>"):
            web = Web({"https://example.org/register": (200, {}, body)})
            self.refused(web)

    def received(self, body, headers, limit=10):
        """What the real network class makes of one answer. Only the standard library is replaced."""
        answer = mock.Mock(status=200)
        answer.getheaders.return_value = headers
        answer.read.side_effect = io.BytesIO(body).read
        secure = http.client.HTTPSConnection
        with mock.patch.object(secure, "request"), mock.patch.object(secure, "getresponse", return_value=answer):
            return fetch.Net().get("example.org", 443, "/", "93.184.216.34", {}, limit)

    def test_the_real_network_stops_reading_at_the_limit(self):
        self.assertEqual(self.received(b"0123456789", []), (200, {}, b"0123456789"))
        self.assertIsNone(self.received(b"0123456789x", [])[2])
        self.assertIsNone(self.received(b"", [("Content-Length", "11")])[2])

    def test_an_answer_that_was_cut_short_is_not_kept(self):
        with self.assertRaises(http.client.IncompleteRead):
            self.received(b"0123", [("Content-Length", "9")])

    def test_packed_rules_are_never_read_as_no_rules(self):
        packed = gzip.compress(b"User-agent: *\nDisallow: /\n")
        web = Web({"https://example.org/robots.txt": (200, {"content-encoding": "gzip"}, packed)})
        self.refused(web, says="packed")
        self.assertEqual(web.asked, ["https://example.org/robots.txt"])

    def test_more_than_25_mb_is_refused(self):
        self.assertEqual(fetch.MAX_BYTES, 25 * 1024 * 1024)
        web = Web({"https://example.org/register": (200, {}, b"%PDF-" + b"0" * fetch.MAX_BYTES)})
        self.refused(web, says="25 MB")

    def test_a_site_that_cannot_be_reached_is_said(self):
        class Down(Web):
            def get(self, *request):
                raise OSError("no route")

        self.refused(Down(), says="could not be reached")


if __name__ == "__main__":
    unittest.main()
