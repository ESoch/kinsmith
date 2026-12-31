import http.client
import json
import shlex
import socket
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from kinsmith import archives, fetch
from kinsmith.archives import guide, parse, search_url, send, sites
from kinsmith.case import Case, Refused
from tests.test_cli import run

SITES = Path(__file__).parent / "sites.json"
NEWSPAPERS = {
    "results": [
        {
            "id": "http://www.loc.gov/resource/sn0/1874-12-18/ed-1/?sp=5",
            "title": "Image 5 of The Sallow journal, December 18, 1874",
            "date": "1874-12-18",
            "word_coordinates_url": "https://tile.loc.gov/text-services/word-coordinates-service"
            "?format=alto_xml&segment=%2Fservice%2Fndnp%2F0619.xml&q=court&relevant_snippet=1",
            "image_url": [
                "https://tile.loc.gov/image-services/iiif/service:ndnp:0619/full/pct:6.25/0/default.jpg#h=366&w=246",
                "https://tile.loc.gov/text-services/word-coordinates-service?segment=/service/ndnp/0619.xml",
            ],
        },
        {"id": "http://www.loc.gov/item/1/", "title": "Court book", "date": "1850"},
    ],
    "pagination": {"of": 7},
}
SHELF = {"response": {"numFound": 1, "docs": [{"identifier": "court book", "title": "Court book"}]}}


class Sites(unittest.TestCase):
    def test_the_guide_is_built_from_the_list_of_sites(self):
        rows = guide(path=SITES)
        self.assertEqual(
            rows[0],
            {
                "region": "anywhere",
                "name": "Internet Archive",
                "url": "https://archive.org/",
                "start_with": "Search by place and year",
                "holds": "Printed registers, directories and local histories",
                "access": "open",
            },
        )
        self.assertTrue(all(row["url"].startswith("https://") for row in rows))

    def test_a_country_shows_its_sites_and_those_for_anywhere(self):
        self.assertEqual(
            [r["name"] for r in guide("england", SITES)],
            ["Internet Archive", "Example Records", "Example Open Shelf"],
        )
        self.assertEqual([r["name"] for r in guide("US", SITES)], ["Internet Archive", "Example Records"])

    def test_every_name_for_a_country_that_the_record_list_knows_works(self):
        wanted = guide("England and Wales")
        self.assertGreater(len(wanted), len(guide("anywhere")))
        for name in ("England", "england", "UK", "Wales"):
            self.assertEqual(guide(name), wanted, name)
        self.assertEqual(guide("USA"), guide("United States"))

    def test_a_name_that_is_not_known_is_said_not_to_be(self):
        with self.assertRaisesRegex(Refused, "Narnia was not recognised"):
            guide("Narnia")
        code, out, err = run("archives", "Narnia")
        self.assertEqual((code, out), (1, ""))
        self.assertIn("not recognised", err)
        self.assertEqual(run("archives", "England"), run("archives", "England and Wales"))

    def test_a_missing_or_broken_list_is_never_an_empty_one(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sites.json"
            with self.assertRaises(Refused):
                sites(path)
            for text in ("{", "{}", '{"sites": []}', '{"sites": [{"host": "a.example"}]}'):
                path.write_text(text, encoding="utf-8")
                with self.assertRaises(Refused, msg=text):
                    sites(path)
            row = json.loads(SITES.read_text(encoding="utf-8"))["sites"][0]
            for wrong in ({"access": "maybe"}, {"host": ""}, {"countries": "England"}, {"tip": None}):
                path.write_text(json.dumps({"sites": [dict(row, **wrong)]}), encoding="utf-8")
                with self.assertRaises(Refused, msg=wrong):
                    sites(path)
            path.write_text(json.dumps({"sites": [dict(row, holds="", tip="")]}), encoding="utf-8")
            self.assertEqual(len(sites(path)), 1, "nothing safety depends on an empty description")

    @unittest.skipUnless(archives.SITES.is_file(), "the shipped list is not in this checkout")
    def test_the_shipped_list_can_be_read(self):
        rows = guide()
        self.assertTrue(all(row["url"].startswith("https://") for row in rows))


class Searching(unittest.TestCase):
    def test_a_search_is_only_planned_until_it_is_sent(self):
        with mock.patch.object(http.client, "HTTPSConnection") as connection:
            self.assertEqual(
                search_url("loc", "county court", 5),
                "https://www.loc.gov/collections/chronicling-america/?q=county+court&fo=json&c=5&sp=1"
                "&at=results%2Cpagination",
            )
            start = "https://archive.org/advancedsearch.php?q="
            self.assertTrue(search_url("internet-archive", "county court", 5).startswith(start))
            connection.assert_not_called()

    def test_a_newspaper_search_takes_years_and_a_state(self):
        def asked(**how):
            return parse_qs(urlsplit(search_url("loc", "county court", 5, **how)).query)

        found = asked(first=1874, last=1879, state="Missouri")
        self.assertEqual((found["dates"], found["fa"]), (["1874/1879"], ["location_state:missouri"]))
        self.assertEqual(asked(first=1874)["dates"], ["1874/2000"])
        self.assertEqual(asked(last=1879)["dates"], ["1690/1879"])
        self.assertEqual(asked(state="new york")["fa"], ["location_state:new york"])
        self.assertNotIn("dates", asked())

    def test_a_filter_that_would_find_nothing_by_mistake_is_refused(self):
        for said, how in (
            ("state", {"state": "Misouri"}),
            ("state", {"state": "USA"}),
            ("state", {"state": "England"}),
            ("state", {"state": "MO"}),
            ("year", {"first": 1880, "last": 1870}),
            ("year", {"first": 74}),
        ):
            with self.subTest(how=how), self.assertRaisesRegex(Refused, said):
                search_url("loc", "county court", 5, **how)
        with self.assertRaisesRegex(Refused, "only go with loc"):
            search_url("internet-archive", "county court", 5, first=1874)

    def test_an_archive_that_bars_agents_says_so_and_offers_no_address(self):
        with mock.patch.object(http.client, "HTTPSConnection") as connection:
            for ask in (search_url, send):
                with self.assertRaisesRegex(Refused, "AI agents.*nothing is sent.*own browser"):
                    ask("open-archives", "Quillfeather 1880")
            code, out, err = run("archive-search", "open-archives", "Quillfeather 1880")
            self.assertEqual((code, out), (1, ""))
            self.assertIn("own browser", err)
            connection.assert_not_called()

    def test_every_address_a_search_returns_is_one_that_save_accepts(self):
        answers = {"loc": NEWSPAPERS, "internet-archive": SHELF}
        self.assertEqual(set(answers), set(archives.ENDPOINTS))
        for provider, body in answers.items():
            records = parse(provider, json.dumps(body), 5)["records"]
            for url in filter(None, (r.get(field) for r in records for field in ("url", "image"))):
                with self.subTest(url=url):
                    self.assertEqual(urlsplit(url).scheme, "https")
                    self.assertIn(fetch.policy(url)["access"], ("open", "unlisted"))
                    # its page views answered 403 to `save` (2026-12-30), so only its text service is offered
                    self.assertNotEqual(urlsplit(url).hostname, "www.loc.gov")

    def test_bad_requests_are_refused(self):
        for provider, query, limit in (("elsewhere", "x", 5), ("loc", " ", 5), ("loc", "x" * 301, 5), ("loc", "x", 99)):
            with self.assertRaises(Refused):
                search_url(provider, query, limit)

    def test_results_from_every_archive_read_the_same(self):
        self.assertEqual(
            parse("loc", json.dumps(NEWSPAPERS), 5),
            {
                "total": 7,
                "records": [
                    {
                        "title": "Image 5 of The Sallow journal, December 18, 1874",
                        "date": "1874-12-18",
                        "url": "https://tile.loc.gov/text-services/word-coordinates-service"
                        "?segment=%2Fservice%2Fndnp%2F0619.xml&format=alto_xml&full_text=1",
                        "image": "https://tile.loc.gov/image-services/iiif/service:ndnp:0619/full/pct:100/0/default.jpg",
                    },
                    {"title": "Court book", "date": "1850"},
                ],
            },
        )
        self.assertEqual(
            parse("internet-archive", json.dumps(SHELF), 5)["records"][0]["url"],
            "https://archive.org/details/court%20book",
        )

    def test_a_broken_answer_is_never_reported_as_nothing_found(self):
        for provider, body in (
            ("loc", ""),
            ("loc", "<html>"),
            ("loc", "[]"),
            ("loc", "{}"),
            ("loc", '{"results": []}'),
            ("loc", '{"results": [], "pagination": {"of": 12}}'),
            ("loc", '{"error": "busy", "results": [], "pagination": {"of": 0}}'),
            ("internet-archive", '{"error": "busy"}'),
            ("internet-archive", '{"response": {"numFound": 2, "docs": []}}'),
        ):
            with self.assertRaises(Refused, msg=body):
                parse(provider, body, 5)

    def test_one_request_names_the_tool_and_waits_as_long_as_the_library_needs(self):
        with mock.patch.object(http.client, "HTTPSConnection") as connection:
            answer = connection.return_value.getresponse.return_value
            answer.status, answer.read.return_value = 200, b'{"results": [], "pagination": {"of": 0}}'
            self.assertEqual(send("loc", "county plat book 1880")["records"], [])
            connection.assert_called_once_with("www.loc.gov", timeout=60)
            headers = connection.return_value.request.call_args[1]["headers"]
            self.assertRegex(headers["User-Agent"], r"^kinsmith/\S+ \(personal family history tool\)$")

    def test_an_empty_newspaper_answer_is_not_yet_a_record_that_is_not_there(self):
        with mock.patch.object(http.client, "HTTPSConnection") as connection:
            self.answering(connection, {"results": [], "pagination": {"of": 0}})
            self.assertIn("once more", send("loc", "county court")["note"])
            self.assertEqual(len(self.asked(connection)), 1)

    def test_too_many_requests_is_said_and_not_retried(self):
        with mock.patch.object(http.client, "HTTPSConnection") as connection:
            connection.return_value.getresponse.return_value.status = 429
            with self.assertRaises(Refused) as raised:
                send("loc", "county plat book 1880")
            self.assertIn("an hour", str(raised.exception))
            self.assertEqual(connection.return_value.request.call_count, 1)

    def answering(self, connection, *bodies):
        answers = []
        for body in bodies:
            answer = mock.Mock(status=body if isinstance(body, int) else 200)
            answer.read.return_value = b"" if isinstance(body, int) else json.dumps(body).encode()
            answers.append(answer)
        connection.return_value.getresponse.side_effect = answers

    def asked(self, connection):
        return [call[0][1] for call in connection.return_value.request.call_args_list]

    def test_each_newspaper_result_comes_with_the_words_around_the_match(self):
        said = "Before " * 60 + "[[tag]]Jesse[[/tag]] [[tag]]James[[/tag]] was in\ntown " + "after " * 60
        snippet = {"/service/ndnp/0619.xml": {"relevant_snippet": said}}
        waited = []
        with mock.patch.object(http.client, "HTTPSConnection") as connection:
            self.answering(connection, NEWSPAPERS, snippet)
            found = send("loc", '"Jesse James"', wait=waited.append)
        first, second = found["records"]
        self.assertIn("Before Jesse James was in town after", first["snippet"])
        self.assertLessEqual(len(first["snippet"]), 300)
        self.assertNotIn("snippet", second)
        self.assertEqual(waited, ["www.loc.gov", "tile.loc.gov"])
        asked = fields("https://tile.loc.gov" + self.asked(connection)[1])
        self.assertEqual(
            (asked["segment"], asked["q"], asked["relevant_snippet"]), ("/service/ndnp/0619.xml", '"Jesse James"', "1")
        )
        self.assertNotIn("full_text", asked)

    def test_a_refused_snippet_stops_the_snippets_and_keeps_the_results(self):
        pages = [dict(NEWSPAPERS["results"][0]) for _ in range(3)]
        with mock.patch.object(http.client, "HTTPSConnection") as connection:
            self.answering(connection, {"results": pages, "pagination": {"of": 3}}, 429)
            found = send("loc", "county court")
        self.assertEqual(len(found["records"]), 3)
        self.assertIn("too many requests", found["note"])
        self.assertEqual(len(self.asked(connection)), 2)

    def test_only_the_first_results_are_given_their_words(self):
        pages = [dict(NEWSPAPERS["results"][0]) for _ in range(8)]
        snippet = {"/service/ndnp/0619.xml": {"relevant_snippet": "the county court sat"}}
        with mock.patch.object(http.client, "HTTPSConnection") as connection:
            self.answering(connection, {"results": pages, "pagination": {"of": 8}}, *[snippet] * 5)
            found = send("loc", "county court", 8)
        self.assertEqual(sum("snippet" in record for record in found["records"]), 5)


def fields(url):
    return {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}


class Family(unittest.TestCase):
    """An invented family. Ada, the root, may be living. Bram and everyone before him are long dead."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name).resolve() / "family"
        self.assertEqual(run("new", str(self.folder), "--person", "Ada Quillfeather")[0], 0)
        self.person("Bram Quillfeather", "12 March 1862, Nether Sallow, England", "1901, Marlow Fen, England")  # P2
        self.person("Silas Quillfeather", "about 1830")  # P3
        self.person("Hester Stone", "between 1830 and 1840")  # P4
        self.person("Wren Marlowe", "1864")  # P5
        for child, parent, role in (("P1", "P2", "father"), ("P2", "P3", "father"), ("P2", "P4", "mother")):
            self.at("add", "claim", "parent", child, parent, "--role", role, "--summary", "a parent")
        self.marriage("P2", "P5", "--date", "4 May 1885", "--place", "Nether Sallow, England")

    def person(self, name, born="", died="", life="deceased"):
        given = ["--born", born] if born else []
        given += ["--died", died] if died else []
        self.at("add", "person", name, "--life", life, *given)

    def marriage(self, one, two, *more):
        self.at("add", "claim", "marriage", one, two, "--summary", "a marriage", *more)

    def at(self, *args):
        code, out, err = run("--case", str(self.folder), *args)
        self.assertEqual((code, err), (0, ""), args)
        return out

    def refused(self, *args):
        code, out, err = run("--case", str(self.folder), "lookup", *args)
        self.assertEqual((code, out), (1, ""), args)
        return err

    def tree(self):
        return Case(self.folder).valid_tree()

    def urls(self, key, **how):
        return {row["site"]: row["url"] for row in archives.lookup(self.tree(), key, **how)["rows"]}


class Addresses(Family):
    def test_each_site_gets_one_address_with_name_years_and_place(self):
        urls = self.urls("P2")
        self.assertEqual(list(urls), ["familysearch", "ancestry", "findmypast", "myheritage"])
        self.assertTrue(urls["familysearch"].startswith("https://www.familysearch.org/search/record/results?"))
        self.assertEqual(
            fields(urls["familysearch"]),
            {
                "q.givenName": "Bram",
                "q.surname": "Quillfeather",
                "q.birthLikeDate.from": "1860",
                "q.birthLikeDate.to": "1864",
                "q.birthLikePlace": "Nether Sallow, England",
                "q.deathLikeDate.from": "1899",
                "q.deathLikeDate.to": "1903",
                "q.deathLikePlace": "Marlow Fen, England",
            },
        )
        self.assertTrue(urls["ancestry"].startswith("https://www.ancestry.com/search/?"))
        self.assertEqual(
            fields(urls["ancestry"]),
            {
                "name": "Bram_Quillfeather",
                "birth": "1862_Nether Sallow-England",
                "birth_x": "2-0-0",
                "death": "1901_Marlow Fen-England",
                "death_x": "2-0-0",
            },
        )
        self.assertTrue(urls["findmypast"].startswith("https://www.findmypast.co.uk/search/results?"))
        self.assertEqual(
            fields(urls["findmypast"]),
            {
                "firstname": "Bram",
                "firstname_variants": "true",
                "lastname": "Quillfeather",
                "yearofbirth": "1862",
                "yearofbirth_offset": "2",
                "yearofdeath": "1901",
                "yearofdeath_offset": "2",
                "keywordsplace": "Nether Sallow, England",
                "keywordsplace_proximity": "5",
            },
        )
        self.assertEqual(
            urls["myheritage"],
            "https://www.myheritage.com/research?formId=master&formMode=1&action=query"
            "&qname=Name+fn.Bram+ln.Quillfeather"
            "&qevents-event1=Event+et.birth+ey.1862+me.true+mer.2+ep.Nether%2F3Sallow%2C%2F3England+epmo.similar"
            "&qevents-any%2F1event_1=Event+et.death+ey.1901+me.true+mer.2+ep.Marlow%2F3Fen%2C%2F3England+epmo.similar"
            "&qevents=List",
        )

    def test_a_birth_search_adds_the_parents_and_leaves_death_out(self):
        urls = self.urls("P2", event="birth")
        self.assertEqual(
            {k: v for k, v in fields(urls["familysearch"]).items() if "father" in k or "mother" in k or "death" in k},
            {
                "q.fatherGivenName": "Silas",
                "q.fatherSurname": "Quillfeather",
                "q.motherGivenName": "Hester",
                "q.motherSurname": "Stone",
            },
        )
        ancestry = fields(urls["ancestry"])
        self.assertEqual((ancestry["father"], ancestry["mother"]), ("Silas_Quillfeather", "Hester_Stone"))
        self.assertNotIn("death", ancestry)
        found = fields(urls["findmypast"])
        self.assertEqual(
            [found[k] for k in ("fatherfirstname", "fatherlastname", "motherfirstname", "mothersmaidenname")],
            ["Silas", "Quillfeather", "Hester", "Stone"],
        )
        self.assertTrue(
            urls["myheritage"].endswith(
                "&qevents=List"
                "&qrelative_relativeName=Name+fn.Silas+ln.Quillfeather+lnmsrs.false"
                "&qrelatives-relative=Relative+rt.father+rn.*qrelative_relativeName"
                "&qaddRelative_1_addRelativeName=Name+fn.Hester+ln.Stone+lnmsrs.false"
                "&qrelatives-addRelative_1=Relative+rt.mother+rn.*qaddRelative_1_addRelativeName"
                "&qrelatives=List"
            ),
            urls["myheritage"],
        )

    def test_a_marriage_search_adds_the_spouse_and_the_marriage_year(self):
        urls = self.urls("P2", event="marriage")
        self.assertEqual(
            fields(urls["familysearch"]),
            {
                "q.givenName": "Bram",
                "q.surname": "Quillfeather",
                "q.marriageLikeDate.from": "1883",
                "q.marriageLikeDate.to": "1887",
                "q.marriageLikePlace": "Nether Sallow, England",
                "q.spouseGivenName": "Wren",
                "q.spouseSurname": "Marlowe",
            },
        )
        ancestry = fields(urls["ancestry"])
        self.assertEqual(
            [ancestry[k] for k in ("marriage", "marriage_x", "spouse")],
            ["1885_Nether Sallow-England", "2-0-0", "Wren_Marlowe"],
        )
        found = fields(urls["findmypast"])
        self.assertEqual(
            [found[k] for k in ("eventyear", "eventyear_offset", "spousefirstname", "spouselastname")],
            ["1885", "2", "Wren", "Marlowe"],
        )
        self.assertIn("qevents-event1=Event+et.marriage+ey.1885+me.true+mer.2+ep.", urls["myheritage"])
        self.assertIn("qaddRelative_2_addRelativeName=Name+fn.Wren+ln.Marlowe+lnmsrs.false", urls["myheritage"])

    def test_a_death_search_has_the_death_and_the_spouse(self):
        found = fields(self.urls("P2", event="death")["familysearch"])
        self.assertEqual((found["q.deathLikeDate.from"], found["q.spouseSurname"]), ("1899", "Marlowe"))
        self.assertNotIn("q.birthLikeDate.from", found)

    def test_years_are_a_range_taken_from_the_date_as_recorded(self):
        for key, first, last, year, spread, wider in (
            ("P3", "1825", "1835", "1830", "5", "mer.10"),  # about 1830
            ("P4", "1825", "1845", "1835", "10", "mer.10"),  # between 1830 and 1840
            ("P5", "1862", "1866", "1864", "2", "mer.2"),  # 1864
        ):
            urls = self.urls(key)
            found = fields(urls["familysearch"])
            self.assertEqual((found["q.birthLikeDate.from"], found["q.birthLikeDate.to"]), (first, last), key)
            found = fields(urls["findmypast"])
            self.assertEqual((found["yearofbirth"], found["yearofbirth_offset"]), (year, spread), key)
            self.assertEqual(fields(urls["ancestry"])["birth_x"], f"{spread}-0-0", key)
            self.assertIn(f"+ey.{year}+me.true+{wider}", urls["myheritage"], key)

    def test_the_date_is_taken_out_of_the_place(self):
        for born, place in (
            ("about 1862 in Nether Sallow", "Nether Sallow"),
            ("Spring Valley, 4 May 1862", "Spring Valley"),
            ("Nether Sallow 1862", "Nether Sallow"),
            ("1862, probably in England", "England"),
            ("1862-03-12", None),
        ):
            self.at("set", "P2", "--born", born)
            self.assertEqual(fields(self.urls("P2")["familysearch"]).get("q.birthLikePlace"), place, born)

    def test_another_spelling_is_split_as_a_form_wants_it(self):
        for spelling, given, surname in (
            ("Anna van der Quill", "Anna", "van der Quill"),
            ('Bram "Bud" Quillfeather Jr.', "Bram", "Quillfeather"),
            ("Bram Abel Quillfether (of Sallow)", "Bram Abel", "Quillfether"),
            ("Bram", "Bram", None),
        ):
            found = fields(self.urls("P2", spelling=spelling)["familysearch"])
            self.assertEqual((found.get("q.givenName"), found.get("q.surname")), (given, surname), spelling)
        self.assertIn("name=Bram+Abel_Quillfether&", self.urls("P2", spelling="Bram Abel Quillfether")["ancestry"])
        self.assertIn(
            "qname=Name+fn.Bram%2F3Abel+ln.Quillfether&",
            self.urls("P2", spelling="Bram Abel Quillfether")["myheritage"],
        )

    def test_the_best_rated_parent_is_used_and_a_rejected_one_never(self):
        self.person("Jory Quillfeather", "1829")  # P6
        self.at("add", "claim", "parent", "P2", "P6", "--role", "father", "--summary", "another father")
        for first, second, expected in (("uncertain", "probable", "Jory"), ("uncertain", "rejected", "Silas")):
            tree = self.tree()
            ratings = {"P3": first, "P6": second}
            for claim in tree["claims"]:
                claim["rating"] = ratings.get(claim.get("other"), claim["rating"])
            found = archives.lookup(tree, "P2", event="birth")["rows"][0]["url"]
            self.assertEqual(fields(found)["q.fatherGivenName"], expected)
        for claim in tree["claims"]:
            claim["rating"] = "rejected" if claim.get("other") in ("P3", "P6") else claim["rating"]
        found = archives.lookup(tree, "P2", event="birth")["rows"][0]["url"]
        self.assertNotIn("q.fatherGivenName", fields(found))

    def test_one_marriage_never_borrows_the_date_of_another(self):
        self.person("Dorcas Fenn")  # P6
        self.person("Amity Rowe")  # P7
        self.marriage("P3", "P6")
        self.marriage("P3", "P7", "--date", "1859", "--place", "Marlow Fen, England")
        found = fields(self.urls("P3", event="marriage")["familysearch"])
        self.assertEqual(
            found,
            {
                "q.givenName": "Silas",
                "q.surname": "Quillfeather",
                "q.spouseGivenName": "Dorcas",
                "q.spouseSurname": "Fenn",
            },
        )

    def test_nothing_is_sent(self):
        with (
            mock.patch.object(socket, "socket", side_effect=AssertionError("sent")),
            mock.patch.object(http.client, "HTTPSConnection", side_effect=AssertionError("sent")),
        ):
            self.assertIn("familysearch.org", self.at("lookup", "P2"))


class Addressed(Family):
    def test_a_date_with_no_year_is_left_out_of_the_place(self):
        for born in ("3rd of March", "on 3 March in", "born March 3,", "3 Mar (Julian),"):
            with self.subTest(born=born):
                tree = self.tree()
                tree["people"][1]["born"] = f"{born} Nether Sallow, England"
                found = archives.lookup(tree, "P2")
                self.assertEqual(fields(found["rows"][0]["url"])["q.birthLikePlace"], "Nether Sallow, England")
                self.assertNotRegex(found["about"], r"\bMar(ch)?\b|Julian|born born| on ")

    def test_another_address_of_a_site_can_be_asked_for(self):
        for asked, start in (
            ("ancestry.co.uk", "https://www.ancestry.co.uk/search/?"),
            ("https://www.ancestry.com.au/", "https://www.ancestry.com.au/search/?"),
            ("findmypast.ie", "https://www.findmypast.ie/search/results?"),
            ("findmypast.com", "https://www.findmypast.com/search/results?"),
            ("findmypast", "https://www.findmypast.co.uk/search/results?"),
            ("familysearch.org", "https://www.familysearch.org/search/record/results?"),
        ):
            with self.subTest(asked=asked):
                rows = archives.lookup(self.tree(), "P2", site=asked)["rows"]
                self.assertTrue(rows[0]["url"].startswith(start), rows[0]["url"])
        self.assertIn("familysearch, ancestry, findmypast, myheritage", self.refused("P2", "--site", "records.example"))


class Kept(Family):
    """Nobody who may be living goes into an address."""

    def setUp(self):
        super().setUp()
        self.person("Tobin Quillfeather", "1962", "1970")  # P6, a child of Ada, who may be living
        self.person("Lark Penrose", life="living")  # P7
        self.at("add", "claim", "parent", "P6", "P1", "--role", "mother", "--summary", "Ada is his mother")
        self.marriage("P6", "P7")

    def test_a_person_who_may_be_living_is_refused(self):
        self.assertIn("Ada Quillfeather, who may be living", self.refused("P1"))
        self.assertIn("Lark Penrose, who may be living", self.refused("P7"))

    def test_a_parent_or_spouse_who_may_be_living_is_refused(self):
        self.assertIn("Ada Quillfeather, who may be living", self.refused("P6", "--for", "birth"))
        self.assertIn("Lark Penrose, who may be living", self.refused("P6", "--for", "marriage"))
        self.assertIn("familysearch.org", self.at("lookup", "P6"))  # neither goes into this one

    def test_a_spelling_that_names_a_living_person_is_refused(self):
        for spelling in ("Ada Quillfeather", "Lark Penrose"):
            self.assertIn("may be living", self.refused("P2", "--spelling", spelling))
            # a name in brackets never reaches the address, but it would be printed above it
            self.assertIn("may be living", self.refused("P2", "--spelling", f"Bram ({spelling}) Quillfeather"))

    def test_a_name_too_short_to_match_is_still_refused_by_the_person(self):
        self.person("Q", life="living")  # P8
        self.marriage("P2", "P8")
        self.assertIn("P8 may be living", self.refused("P8"))
        self.person("Cass Quillfeather", "1801")  # P9
        self.marriage("P9", "P8")
        self.assertIn("P8 may be living", self.refused("P9", "--for", "marriage"))

    def test_an_unknown_person_is_said_to_be_unknown(self):
        self.assertIn("No person P99", self.refused("P99"))


class Namesakes(Family):
    """Somebody dead bore the name of Ada, who may be living. The address has to be about the dead one alone."""

    def setUp(self):
        super().setUp()
        self.person("Ada Quillfeather", "about 1870, Nether Sallow, England", "1931, Marlow Fen, England")  # P6

    def test_a_search_with_the_years_of_the_dead_one_is_written(self):
        out = self.at("lookup", "P6")
        self.assertEqual(out.count("Look for "), 4)
        self.assertIn("P6 shares this name with somebody who may be living", out)
        self.assertNotIn("--life deceased", out)
        url = self.urls("P6")["familysearch"]
        self.assertEqual((fields(url)["q.givenName"], fields(url)["q.surname"]), ("Ada", "Quillfeather"))
        self.assertIn("q.deathLikeDate.from", fields(url))
        self.urls("P6", spelling="Ada Quilfeather")

    def test_the_search_goes_on_the_list_without_its_address(self):
        words = shlex.split(self.at("lookup", "P6", "--site", "ancestry").strip().splitlines()[-1].strip())
        self.assertNotIn("--url", words)
        what = words[words.index("--what") + 1]
        self.assertIn("./kinsmith lookup P6 --site ancestry", what)
        words[words.index("--question") + 1] = "P2-father"
        self.assertEqual(json.loads(self.at(*words[1:]))["status"], "open")
        what = shlex.split(self.at("lookup", "P6", "--for", "death").strip().splitlines()[-1].strip())
        self.assertIn("lookup P6 --site familysearch --for death", what[what.index("--what") + 1])

    def test_without_a_year_that_tells_them_apart_it_is_refused_and_says_what_to_give(self):
        self.person("Ada Quillfeather")  # P7, nothing else known
        for args in (("P7",), ("P6", "--for", "birth")):  # nobody knows when the living Ada was born
            with self.subTest(args=args):
                said = self.refused(*args)
                self.assertIn(f"set {args[0]} --died YEAR", said)
                self.assertIn("own browser", said)
                self.assertNotIn("--life deceased", said)

    def test_a_birth_year_is_enough_when_it_cannot_be_the_living_one(self):
        self.at("set", "P1", "--born", "1985", "--life", "living")
        self.at("lookup", "P6", "--for", "birth")
        self.person("Ada Quillfeather", "1984")  # P7, died young, but nobody has said when
        self.assertIn("set P7 --died YEAR", self.refused("P7"))
        self.at("set", "P7", "--died", "1990")
        self.at("lookup", "P7")
        self.assertIn("set P7 --died YEAR", self.refused("P7", "--for", "birth"))

    def test_a_birth_year_does_not_tell_them_apart_when_the_living_one_may_have_it_too(self):
        self.person("Ada Quillfeather", "1920")  # P7 has died, but nobody has said when
        for born in ("mid 1900s", "the 1900s, Leeds", "after 1900", "sometime after 1900", "before 1960", "1900+"):
            with self.subTest(born=born):
                self.at("set", "P1", f"--born={born}", "--life", "living")
                self.assertIn("set P7 --died YEAR", self.refused("P7", "--for", "birth"))
        self.at("set", "P1", "--born", "between 1950 and 1960", "--life", "living")
        self.at("lookup", "P7", "--for", "birth")

    def test_nobody_else_who_may_be_living_slips_through_with_a_namesake(self):
        self.person("Lark Penrose", life="living")  # P7
        self.assertIn("Lark Penrose, who may be living", self.refused("P6", "--spelling", "Lark Penrose"))
        self.assertIn("Lark Penrose, who may be living", self.refused("P6", "--spelling", "Ada (Lark Penrose) Quill"))
        self.assertIn("Ada Quillfeather, who may be living", self.refused("P2", "--spelling", "Ada Quillfeather"))
        self.marriage("P6", "P7")
        self.assertIn("Lark Penrose, who may be living", self.refused("P6", "--for", "marriage"))
        self.assertIn("Ada Quillfeather, who may be living", self.refused("P1"))

    def test_a_relative_with_the_name_of_the_living_is_left_out(self):
        self.person("Odo Quillfeather", "1899", "1950")  # P7, a child of the dead Ada
        self.at("add", "claim", "parent", "P7", "P6", "--role", "mother", "--summary", "Ada is his mother")
        self.at("add", "claim", "parent", "P7", "P2", "--role", "father", "--summary", "Bram is his father")
        out = self.at("lookup", "P7", "--for", "birth")
        self.assertNotIn("Ada", out)
        self.assertIn("naming Bram Quillfeather", out)
        self.assertIn("The mother is left out: somebody who may be living has that name", out)
        self.assertIn("--url", out.strip().splitlines()[-1])  # nobody living is named, so this can go on the list
        self.at(*shlex.split(out.strip().splitlines()[-1].strip())[1:])


class Printed(Family):
    def test_one_address_and_one_thing_to_look_for_a_site(self):
        out = self.at("lookup", "P2")
        self.assertEqual(sum(line.strip().startswith("https://") for line in out.splitlines()), 4)
        self.assertEqual(out.count("Look for "), 4)
        self.assertIn("Nothing was sent", out)

    def test_it_ends_with_a_command_that_puts_the_search_on_the_owners_list(self):
        last = self.at("lookup", "P2", "--for", "birth").strip().splitlines()[-1].strip()
        words = shlex.split(last)
        self.assertEqual(words[:3], ["./kinsmith", "need", "add"])
        self.assertEqual(words[words.index("--question") + 1], "P2-father")
        self.assertEqual(words[words.index("--save-as") + 1], "documents/P2-birth-familysearch.jpg")
        self.assertEqual(words[words.index("--url") + 1], self.urls("P2", event="birth")["familysearch"])
        added = json.loads(self.at(*words[1:]))
        self.assertEqual((added["question"], added["kind"], added["status"]), ("P2-father", "open", "open"))

    def test_one_site_alone_is_the_one_that_goes_on_the_list(self):
        out = self.at("lookup", "P2", "--site", "ancestry")
        self.assertEqual(out.count("Look for "), 1)
        self.assertNotIn("familysearch.org", out)
        words = shlex.split(out.strip().splitlines()[-1].strip())
        self.assertIn("ancestry.com", words[words.index("--url") + 1])
        self.assertEqual(words[words.index("--save-as") + 1], "documents/P2-ancestry.jpg")

    def test_the_question_is_one_that_rests_on_a_claim_about_them(self):
        words = shlex.split(self.at("lookup", "P5").strip().splitlines()[-1].strip())
        self.assertEqual(words[words.index("--question") + 1], "C4")  # the marriage still to be judged
        self.at(*words[1:])

    def test_with_no_open_question_the_command_says_where_to_find_one(self):
        self.person("Nell Quillfeather", "1850")  # P6, tied to nobody
        out = self.at("lookup", "P6")
        self.assertIn("./kinsmith questions", out)
        self.assertIn("--question QUESTION ", out.strip().splitlines()[-1])

    def test_a_name_with_an_apostrophe_still_makes_a_command_that_runs(self):
        self.person("Con O'Quill", "1850")  # P6
        words = shlex.split(self.at("lookup", "P6").strip().splitlines()[-1].strip())
        self.assertIn("O'Quill", words[words.index("--what") + 1])
        self.assertIn("O%27Quill", words[words.index("--url") + 1])


class Guidance(unittest.TestCase):
    def test_the_agent_is_told_the_rule_and_about_every_site_it_gets_an_address_for(self):
        skill = archives.SITES.parent.parent / "start" / "skills" / "family-research"
        self.assertIn("(references/signed-in-sites.md)", (skill / "SKILL.md").read_text(encoding="utf-8"))
        text = (skill / "references" / "signed-in-sites.md").read_text(encoding="utf-8")
        self.assertLessEqual(len(text.splitlines()), 70)
        self.assertLess(text.index("Never sign in"), text.index("\n## "), "the rule comes first")
        names = [name for name, *_ in archives.LOOKUPS.values()]
        for name in names:
            self.assertIn(name, text)
        for row in archives.sites():
            if row["name"].split()[0] in names:
                self.assertIn(row["checked"], text, row["name"])


if __name__ == "__main__":
    unittest.main()
