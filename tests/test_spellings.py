import unittest

from kinsmith.alphabets import same
from kinsmith.case import Refused, fold
from kinsmith.spellings import likely, mentions


def spellings(name, limit=200):
    return [row["spelling"] for row in likely(name, limit)]


class Likely(unittest.TestCase):
    def test_letters_confused_in_handwriting_are_offered(self):
        for name, misread in (
            ("Marrowby", "Marrowbg"),
            ("Quenby", "Quemby"),
            ("Sandle", "Landle"),
            ("Kimber", "Rimber"),
            ("Burnell", "Bumell"),
            ("Weston", "Westou"),
            ("Ross", "Rofs"),
            ("Dorran", "Darran"),
        ):
            self.assertIn(misread, spellings(name), name)

    def test_letters_are_doubled_and_dropped(self):
        self.assertIn("Marowby", spellings("Marrowby"))
        self.assertIn("Quillfeather", spellings("Quilfeather"))

    def test_sound_alikes_are_offered(self):
        self.assertIn("Filpott", spellings("Philpott"))
        self.assertIn("Vickett", spellings("Wickett"))

    def test_endings_change_with_language_and_gender(self):
        for name, other in (
            ("Zelinski", "Zelinska"),
            ("Zelinska", "Zelinski"),
            ("Torvaldson", "Torvaldsen"),
            ("Torvaldsen", "Torvaldsdotter"),
            ("Torvaldsdatter", "Torvaldsen"),
            ("Van der Quill", "Quill"),
            ("Van der Quill", "Vanderquill"),
            ("O'Quill", "Quill"),
            ("McQuill", "MacQuill"),
        ):
            self.assertIn(other, spellings(name), name)

    def test_lost_accents_are_offered_first(self):
        self.assertEqual(likely("Søren Ångbäck")[0]["spelling"], "Soren Angback")

    def test_names_are_split_and_joined(self):
        self.assertIn("Maryann", spellings("Mary Ann"))
        self.assertIn("Marrowby Quill", spellings("Marrowby-Quill"))
        self.assertIn("Vander Berg", spellings("Vanderberg"))

    def test_the_surname_is_varied_before_the_given_name(self):
        first = [row["spelling"] for row in likely("Ada Quillfeather", 6)]
        self.assertTrue(all(s.startswith("Ada ") for s in first), first)

    def test_every_spelling_has_a_reason_and_none_repeats_or_is_the_name_itself(self):
        for name in ("Quillfeather", "Ada Quillfeather", "Ll", "O'Quill", "Søren"):
            rows = likely(name, 500)
            folded = [row["spelling"].casefold() for row in rows]
            self.assertEqual(len(folded), len(set(folded)), name)
            self.assertNotIn(name.casefold(), folded)
            self.assertTrue(all(row["why"] and row["spelling"].strip() for row in rows), name)

    def test_the_answer_is_the_same_every_time_and_honours_the_limit(self):
        self.assertEqual(likely("Quillfeather"), likely("Quillfeather"))
        self.assertEqual(len(likely("Quillfeather")), 12)
        self.assertEqual(likely("Quillfeather", 3), likely("Quillfeather")[:3])

    def test_the_first_few_show_different_kinds_of_mistake(self):
        self.assertGreater(len({row["why"].split(":")[0] for row in likely("Quillfeather", 6)}), 2)

    def test_nonsense_requests_are_refused(self):
        for name, limit in (("", 5), ("  ", 5), ("x" * 200, 5), ("Quill", 0)):
            with self.assertRaises(Refused):
                likely(name, limit)


class Mentions(unittest.TestCase):
    PEOPLE = [
        {"name": "Ilse Quillfeather", "aliases": ["Ilse Marrowby"]},
        {"name": "Søren van der Quill", "aliases": []},
    ]

    def found(self, text):
        return mentions(text, self.PEOPLE) is not None

    def test_a_name_is_found_in_any_order_joined_or_without_accents(self):
        for text in (
            "Ilse Quillfeather",
            "quillfeather, ilse",
            "surname=Marrowby&given=Ilse",
            "ilsequillfeather",
            "Ilse Jane Quillfeather",
            "Soren Quill",
            "QUILL/SOREN",
        ):
            self.assertTrue(self.found(text), text)

    def test_one_word_of_a_name_is_not_a_person(self):
        for text in ("Quillfeather 1880", "Ilse", "Marrowby Quillfeather", "van der Berg", "Soren Kimber"):
            self.assertFalse(self.found(text), text)

    def test_a_person_with_one_name_is_found_by_it(self):
        self.assertTrue(mentions("notes on Wenna", [{"name": "Wenna", "aliases": []}]))


class OtherAlphabets(unittest.TestCase):
    """Names of people long dead whose history is public, and invented ones."""

    def test_a_cyrillic_name_is_written_as_each_habit_has_it(self):
        for name, expected in (
            ("Григорій Сковорода", ("Hryhorii Skovoroda", "Grigoriy Skovoroda", "Hryhorij Skoworoda")),
            ("Хома Щербак", ("Khoma Shcherbak", "Choma Szczerbak", "Homa Shcherbak", "Choma Schtscherbak")),
            ("Ярослава Коваль", ("Yaroslava Koval", "Jaroslawa Kowal")),
            ("Семён Жук", ("Semyon Zhuk", "Семен Жук", "Semjon Zuk", "Semjon Schuk")),
        ):
            found = spellings(name)
            for spelling in expected:
                self.assertIn(spelling, found, (name, found))

    def test_a_surname_ending_is_given_every_usual_way(self):
        for name in ("Ковальський", "Ковальский"):
            found = spellings(name, 12)
            for spelling in ("Kovalsky", "Kowalski"):
                self.assertIn(spelling, found, (name, found))
            for spelling in ("Kovalski", "Kovalskyj", "Kovalskiy"):
                self.assertIn(spelling, spellings(name), name)
        self.assertIn("Kowalska", spellings("Ковальська"))
        self.assertIn("Kovalskaya", spellings("Ковальская"))

    def test_a_greek_name_is_written_in_latin_letters(self):
        found = spellings("Δημήτριος Υψηλάντης")
        for spelling in ("Δημητριος Υψηλαντης", "Dimitrios Ypsilantis", "Demetrios Ypselantes"):
            self.assertIn(spelling, found, found)

    def test_modern_greek_is_written_as_passports_have_it(self):
        self.assertIn("Evangelos Papadopoulos", spellings("Ευάγγελος Παπαδόπουλος"))

    def test_no_rule_for_latin_handwriting_touches_another_alphabet(self):
        for name in ("Григорій Сковорода", "Δημήτριος Υψηλάντης", "Семён Жук"):
            for spelling in spellings(name):
                self.assertNotRegex(spelling, r"(?i)[a-z].*[Ͱ-ӿ]|[Ͱ-ӿ].*[a-z]", name)
        for name in ("כהן", "Հակոբյան", "محمد"):
            self.assertEqual(spellings(name), [], name)

    def test_the_living_check_knows_every_spelling_offered(self):
        for name in (
            "Щербак Жанна Юхимівна",
            "Григорій Василий Ковальський",
            "Сергей Подъячев",
            "Ярослава Цюцюра",
            "Єфросинія Їжакевич",
            "Фёдор Чайковский",
            "Эммануил Крыжановская",
            "Анна Ковальська",
            "Ксенія Джугашвілі Ґудзь",
            "Андрій Юрій Білий",
            "Γεώργιος Χατζηδάκης",
            "Ευάγγελος Μπότσαρης",
            "Ευάγγελος Παπαδόπουλος",
            "Αύγουστος Ντόντος",
            "Δημήτριος Υψηλάντης",
        ):
            for spelling in spellings(name):
                pairs = zip(fold(name).split(), fold(spelling).split())
                unknown = [(a, b) for a, b in pairs if not same(a, b)]
                self.assertEqual(unknown, [], spelling)

    def test_no_two_letters_give_a_spelling_the_living_check_does_not_know(self):
        unknown = []
        for letters in ("абвгґдежзийклмнопрстуфхцчшщъыьэюяєіїё", "αβγδεζηθικλμνξοπρστυφχψω"):
            for word in (
                ends[0] + one + two + ends[1] for ends in (("", "а"), ("а", "")) for one in letters for two in letters
            ):
                for spelling in spellings(word) if word[-1] not in "ъь" else []:
                    if not same(fold(word), fold(spelling)):
                        unknown.append((word, spelling))
        self.assertEqual((len(unknown), unknown[:10]), (0, []))


if __name__ == "__main__":
    unittest.main()
