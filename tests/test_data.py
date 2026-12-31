import json
import unittest
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

from kinsmith import coverage as C
from kinsmith.case import fold
from tests.test_coverage import family

DATA = Path(__file__).resolve().parent.parent / "kinsmith" / "data"
COUNTRIES = {
    "England and Wales",
    "Scotland",
    "Ireland",
    "United States",
    "Canada",
    "Australia",
    "Poland",
    "Germany",
    "Italy",
    "Norway",
    "Sweden",
    "Netherlands",
    "France",
    "Mexico",
    "Ukraine",
    "Belarus",
    "Lithuania",
    "Russia",
}
KINDS = {
    "civil-birth",
    "civil-marriage",
    "civil-death",
    "baptism",
    "church-marriage",
    "burial",
    "census-childhood",
    "census-adult",
    "will-probate",
    "land",
    "obituary",
    "gravestone",
    "military",
    "passenger-list",
    "naturalization",
    "social-security",
    "school",
    "guardianship",
    "notarial",
    "family-papers",
    "revision-list",
    "confession-list",
    "register-1939",
    "tax-list",
}
CARRIED_OVER = [
    "familysearch.org",
    "archive.org",
    "hathitrust.org",
    "trove.nla.gov.au",
    "library-archives.canada.ca",
    "data.matricula-online.eu",
    "francearchives.gouv.fr",
    "irishgenealogy.ie",
    "antenati.cultura.gov.it",
    "openarchieven.nl",
    "digitalarkivet.no",
    "szukajwarchiwach.gov.pl",
    "pares.cultura.gob.es",
    "sok.riksarkivet.se",
    "discovery.nationalarchives.gov.uk",
    "scotlandspeople.gov.uk",
    "loc.gov",
    "archives.gov",
]
ACCESS = {"open", "account", "no-agents"}


def load(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


class CountryNames(unittest.TestCase):
    def test_no_name_stands_for_two_countries(self):
        names = [C._plain(n) for name, others in load("countries.json").items() for n in (name, *others)]
        self.assertEqual(sorted({n for n in names if names.count(n) > 1}), [])


def offered(data, born, died="", role="father"):
    """The kinds of record the program would offer for one parent of someone born so."""
    return {row["key"]: row for row in C.checklist(family(born, died), [], [], "P1", role, data)}


class Records(unittest.TestCase):
    def setUp(self):
        self.data = load("records.json")

    def test_the_countries_covered(self):
        self.assertEqual(set(self.data["countries"]), COUNTRIES | {C.ELSEWHERE})

    def test_the_page_about_the_data_names_every_country_with_a_list(self):
        page = (DATA.parent.parent / "docs" / "data.md").read_text(encoding="utf-8")
        listed = ", ".join(c for c in self.data["countries"] if c != C.ELSEWHERE)
        self.assertIn(f"\n{listed}.\n", page)

    def test_no_alias_names_two_countries(self):
        owners = {}
        for country, aliases in self.data["countries"].items():
            if country == C.ELSEWHERE:
                self.assertEqual(aliases, [])
                continue
            self.assertIn(country.casefold(), aliases, country)
            for alias in aliases:
                self.assertEqual(alias, alias.lower().strip(), alias)
                plain = fold(alias.replace(".", ""))
                self.assertEqual(owners.setdefault(plain, country), country, alias)

    def test_every_kind_is_listed_once(self):
        keys = [record["key"] for record in self.data["records"]]
        self.assertEqual(sorted(keys), sorted(KINDS))

    def test_every_row_has_the_agreed_fields_and_values(self):
        fields = {"key", "name", "parent", "event", "years", "where", "holds", "lacks", "tip"}
        for record in self.data["records"]:
            key = record["key"]
            self.assertEqual(set(record), fields, key)
            self.assertIn(record["parent"], {"strong", "fair", "weak"}, key)
            self.assertIn(record["event"], {"birth", "marriage", "death", "life"}, key)
            first, last = record["years"]
            self.assertLessEqual(first, last, key)
            for field in ("name", "holds", "lacks", "tip"):
                self.assertTrue(record[field].strip(), f"{key} {field}")

    def test_every_kind_is_reachable_and_every_date_has_a_secure_source(self):
        for record in self.data["records"]:
            self.assertTrue(record["where"], record["key"])
            for country, span in record["where"].items():
                label = f"{record['key']} {country}"
                self.assertIn(country, self.data["countries"], label)
                if country == C.ELSEWHERE:  # the earliest it makes sense anywhere: a source, or a rule of ours
                    self.assertLessEqual(set(span), {"from", "to", "note", "source"}, label)
                    self.assertIs(type(span["from"]), int, label)
                    self.assertIsNone(span["to"], label)
                    continue
                self.assertLessEqual({"from", "to", "note", "source"}, set(span), label)
                self.assertLessEqual(set(span), {"from", "to", "note", "source", "tip", "names"}, label)
                self.assertIn(span.get("names", "father"), {"father"}, label)
                self.assertIs(type(span["from"]), int, label)
                if span["to"] is not None:
                    self.assertLessEqual(span["from"], span["to"], label)
                self.assertEqual(urlsplit(span["source"]).scheme, "https", label)

    def test_every_country_has_three_strong_or_fair_kinds(self):
        for country in COUNTRIES | {C.ELSEWHERE}:
            good = [r["key"] for r in self.data["records"] if country in r["where"] and r["parent"] != "weak"]
            self.assertGreaterEqual(len(good), 3, f"{country}: {good}")

    def test_a_child_born_in_england_in_1862_gets_civil_birth_and_baptism(self):
        self.assertLessEqual({"civil-birth", "baptism"}, set(offered(self.data, "1862, Skipton, Yorkshire, England")))

    def test_one_born_in_1790_gets_baptism_and_not_civil_birth(self):
        kinds = offered(self.data, "1790, Skipton, Yorkshire, England")
        self.assertIn("baptism", kinds)
        self.assertNotIn("civil-birth", kinds)

    def test_a_country_not_on_the_list_still_gets_things_to_try(self):
        self.assertLessEqual(
            {"civil-birth", "baptism", "civil-marriage", "census-childhood", "school", "family-papers"},
            set(offered(self.data, "1900, Sucre, Bolivia")),
        )

    def test_a_birth_in_the_russian_empire_gets_its_own_kinds_of_record(self):
        kinds = offered(self.data, "1840, Berdichev, Kiev Governorate, Russia")
        self.assertLessEqual({"baptism", "revision-list", "confession-list"}, set(kinds))
        self.assertNotIn("civil-birth", kinds)

    def test_the_country_written_last_and_longest_wins(self):
        for place, country in (
            ("Sydney, New South Wales", "Australia"),
            ("Santa Fe, New Mexico", "United States"),
            ("Manchester, New Hampshire", "United States"),
            ("Glasgow, Scotland, UK", "Scotland"),
            ("Belfast, Northern Ireland, United Kingdom", "Ireland"),
            ("London, Ontario", "Canada"),
            ("Paris, Texas", "United States"),
            ("Gnesen, Posen, Prussia", "Germany"),
            ("Skvira, Kiev, Russia", "Ukraine"),
            ("Pinsk, Minsk Governorate, Russian Empire", "Belarus"),
            ("Ponevezh, Kovno, Russia", "Lithuania"),
            ("Tula, Russia", "Russia"),
            ("Warsaw, Poland, Russian Empire", "Poland"),
            ("Quillfeather Magna", None),
        ):
            self.assertEqual(C.country(place, self.data), country, place)


class Limits(unittest.TestCase):
    """Where a row would mislead the person using the kit."""

    def setUp(self):
        self.data = load("records.json")

    def test_a_marriage_that_names_fathers_only_is_not_offered_for_a_mother(self):
        for born, keys in (
            ("1880, Skipton, England", ["civil-marriage", "church-marriage"]),
            ("1880, Cork, Ireland", ["civil-marriage"]),
        ):
            for key in keys:
                self.assertIn(key, offered(self.data, born, role="father"), born)
                self.assertNotIn(key, offered(self.data, born, role="mother"), born)
        self.assertIn("civil-marriage", offered(self.data, "1880, Leith, Scotland", role="mother"))

    def test_no_kind_is_offered_in_any_country_for_years_before_it_began_or_after_it_ended(self):
        kept = {(r["key"], c): (w["from"], w["to"]) for r in self.data["records"] for c, w in r["where"].items()}
        for country in self.data["countries"]:
            for year in range(1500, 1960, 7):
                place = "Sucre, Bolivia" if country == C.ELSEWHERE else country
                for key, row in offered(self.data, f"about {year}, {place}").items():
                    (first, last), (start, end) = row["years"], kept[key, country]
                    self.assertTrue(start <= first <= last <= (end or 9999), (key, country, year, row["years"]))

    def test_no_birth_is_looked_for_in_a_register_of_births_that_began_after_it(self):
        births = next(r for r in self.data["records"] if r["key"] == "civil-birth")["where"]
        for country, row in births.items():
            place = "Sucre, Bolivia" if country == C.ELSEWHERE else country
            self.assertNotIn("civil-birth", offered(self.data, f"{row['from'] - 1}, {place}"), country)
            self.assertIn("civil-birth", offered(self.data, f"{row['from']}, {place}"), country)

    def test_early_american_births_and_deaths_are_looked_for(self):
        self.assertIn("civil-birth", offered(self.data, "1700, Salem, Massachusetts"))
        self.assertIn("civil-death", offered(self.data, "1810, Boston, Massachusetts", "1885, Boston, Massachusetts"))

    def test_an_irish_birth_of_1700_is_looked_for_in_the_registers(self):
        self.assertIn("baptism", offered(self.data, "1700, Dublin, Ireland"))

    def test_a_dutch_death_record_is_looked_for(self):
        self.assertIn("civil-death", offered(self.data, "1830, Delft, Netherlands"))

    def test_someone_born_in_1924_in_england_has_a_household_record(self):
        self.assertIn("register-1939", offered(self.data, "1924, Leeds, England"))
        self.assertNotIn("register-1939", offered(self.data, "1924, Leith, Scotland"))
        self.assertNotIn("register-1939", offered(self.data, "1950, Leeds, England"))

    def test_a_region_first_and_an_unlisted_country_last_is_not_the_region(self):
        for place in ("Vic, Spain", "Baden, Austria", "Durango, Spain", "Victoria, Hong Kong"):
            self.assertIsNone(C.country(place, self.data), place)
        for place, country in (
            ("Scotland, probably near Perth", "Scotland"),
            ("USA, Boston area", "United States"),
            ("Leeds, Yorkshire, now a car park", "England and Wales"),
            ("Vic", "Australia"),
        ):
            self.assertEqual(C.country(place, self.data), country, place)

    def test_an_unlisted_country_offers_only_what_could_have_existed(self):
        kinds = set(offered(self.data, "1724, Sucre, Bolivia", role="mother"))
        self.assertEqual(
            kinds,
            {"baptism", "church-marriage", "burial", "will-probate", "land", "tax-list", "gravestone", "military",
             "family-papers"},
        )  # fmt: skip

    def test_nobody_born_in_1724_is_sought_in_naturalization_or_passenger_lists(self):
        for place in ("1724, Boston, Massachusetts", "1724, Sucre, Bolivia"):
            self.assertFalse({"naturalization", "passenger-list"} & set(offered(self.data, place)), place)

    def test_the_person_using_the_kit_is_warned(self):
        for born, key, words in (
            ("1840, Richmond, Virginia", "census-childhood", "Enslaved people are not named"),
            ("1830, Skipton, England", "census-childhood", "rounded down"),
            ("1850, Skipton, England", "civil-birth", "never registered"),
            ("1850, Albany, New York, United States", "civil-birth", "Dates differ by state"),
        ):
            self.assertIn(words, offered(self.data, born)[key]["tip"], born)


class Sites(unittest.TestCase):
    def setUp(self):
        self.sites = load("sites.json")["sites"]

    def test_at_least_sixty_sites_each_once(self):
        hosts = [site["host"] for site in self.sites]
        self.assertGreaterEqual(len(hosts), 60)
        self.assertEqual(sorted(hosts), sorted(set(hosts)))

    def test_every_site_has_the_agreed_fields_and_values(self):
        for site in self.sites:
            host = site["host"]
            self.assertEqual(
                set(site) - {"gap"}, {"host", "name", "access", "countries", "holds", "tip", "checked", "source"}, host
            )
            self.assertRegex(host, r"^[a-z0-9-]+(\.[a-z0-9-]+)+$")
            self.assertIn(site["access"], ACCESS, host)
            self.assertTrue(site["countries"], host)
            self.assertLessEqual(set(site["countries"]), COUNTRIES | {"anywhere", "Spain"}, host)
            for field in ("name", "holds", "tip"):
                self.assertTrue(site[field].strip(), f"{host} {field}")
            self.assertLessEqual(date.fromisoformat(site["checked"]), date.today(), host)
            self.assertEqual(urlsplit(site["source"]).scheme, "https", host)

    def test_every_site_in_the_old_guide_is_still_listed(self):
        self.assertLessEqual(set(CARRIED_OVER), {site["host"] for site in self.sites})

    def test_every_country_has_three_open_sites(self):
        for country in COUNTRIES:
            found = [s["host"] for s in self.sites if country in s["countries"] and s["access"] == "open"]
            self.assertGreaterEqual(len(found), 3, f"{country}: {found}")


if __name__ == "__main__":
    unittest.main()
