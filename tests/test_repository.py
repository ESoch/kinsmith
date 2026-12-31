"""Things a reader of the project trips on."""

import re
import unittest
from pathlib import Path

from kinsmith import case, site

ROOT = Path(__file__).resolve().parents[1]
PERMISSION = "ADDITIONAL-PERMISSION.md"
HOME = "https://github.com/ESoch/kinsmith"


class Names(unittest.TestCase):
    def test_no_script_has_the_name_of_a_part_of_the_program(self):
        scripts = {path.stem for path in (ROOT / "scripts").glob("*.py")}
        self.assertEqual(scripts & {path.stem for path in (ROOT / "kinsmith").glob("*.py")}, set())


class Licence(unittest.TestCase):
    def test_every_place_names_the_licence_that_is_there(self):
        text = (ROOT / "LICENSE").read_text(encoding="utf-8")
        self.assertIn("GNU AFFERO GENERAL PUBLIC LICENSE", text[:200])
        self.assertIn('license = "AGPL-3.0-only"', (ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        for name in ("README.md", "CONTRIBUTING.md"):
            with self.subTest(name):
                page = (ROOT / name).read_text(encoding="utf-8")
                self.assertIn("[AGPL-3.0](LICENSE)", page)
                self.assertNotIn("Apache", page)

    def test_the_additional_permission_is_one_file_in_the_readme_s_own_words(self):
        def words(name):
            page = (ROOT / name).read_text(encoding="utf-8")
            return re.sub(r"\[([^]]*)\]\([^)]*\)", r"\1", page).split("\n")

        said = [line for line in words("README.md") if "additional permission under section 7" in line]
        self.assertEqual(len(said), 1)
        self.assertIn(said[0], words(PERMISSION))
        # "these conditions" needs what they are, in the same file.
        for line in words("README.md"):
            if line.startswith("Kinsmith is open source under"):
                self.assertIn(line, words(PERMISSION))
        # GitHub knows the licence by its own text, so nothing of ours goes into it.
        self.assertNotIn("Kinsmith", (ROOT / "LICENSE").read_text(encoding="utf-8"))

    def test_every_place_that_names_the_licence_leads_to_the_permission(self):
        for name in ("README.md", "CONTRIBUTING.md", "CHANGELOG.md"):
            with self.subTest(name):
                self.assertIn(f"]({PERMISSION})", (ROOT / name).read_text(encoding="utf-8"))
        project = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        files = re.search(r"^license-files = \[(.*)\]$", project, re.M)[1]
        self.assertIn(f'"{PERMISSION}"', files)

    def test_the_files_that_go_to_a_family_name_the_licence_and_the_permission(self):
        """A cousin who is sent the pages holds them without the rest of the project."""
        files = {name: (site.ASSETS / name).read_text(encoding="utf-8") for name in site.PAGES}
        files["kinsmith, in a family's folder"] = case.command_script()
        for name, text in files.items():
            with self.subTest(name):
                top = "\n".join(text.split("\n")[:2])
                for word in ("AGPL-3.0-only", "additional permission", "LICENSE", PERMISSION, HOME):
                    self.assertIn(word, top)


if __name__ == "__main__":
    unittest.main()
