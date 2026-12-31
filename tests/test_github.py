"""The files GitHub reads. The workflow runs code, and the forms are what a tester sees first."""

import re
import unittest
from pathlib import Path

GITHUB = Path(__file__).resolve().parents[1] / ".github"
PRIVACY = "Do not paste names, records or screenshots of your family."
WARNING = f"{PRIVACY} Repeat the problem in the demo family if you can."
# Where a security problem goes. A public issue is never the place
ADVISORY = "https://github.com/ESoch/kinsmith/security/advisories/new"
BUG = rf"(?m)^ +A security problem does not belong in a public issue\. Report it at {re.escape(ADVISORY)}$"
CONFIG = rf"(?m)^contact_links:\n  - name: .+\n    url: {re.escape(ADVISORY)}$"


def read(name):
    return (GITHUB / name).read_text(encoding="utf-8")


@unittest.skipUnless(GITHUB.is_dir(), "an unpacked download may have no .github folder")
class Repository(unittest.TestCase):
    def test_every_action_is_pinned_to_a_commit_with_its_version_beside_it(self):
        uses = [line for path in GITHUB.glob("workflows/*.yml") for line in read(path).splitlines() if "uses:" in line]
        self.assertTrue(uses)
        for line in uses:
            self.assertRegex(line, r"uses: [\w./-]+@[0-9a-f]{40} # v\d+\.\d+\.\d+$")

    def test_the_actions_are_kept_up_to_date_monthly(self):
        text = read("dependabot.yml")
        self.assertIn("package-ecosystem: github-actions", text)
        self.assertIn("interval: monthly", text)

    def test_every_form_warns_first(self):
        forms = sorted(p.name for p in GITHUB.glob("ISSUE_TEMPLATE/*.yml") if p.name != "config.yml")
        self.assertEqual(forms, ["bug.yml", "idea.yml", "tried.yml"])
        for name in forms:
            text = read(f"ISSUE_TEMPLATE/{name}")
            first = re.search(r"^body:\n\s*- type: markdown\n\s*attributes:\n\s*value: \|\n\s*(.*)$", text, re.M)
            self.assertEqual(first and first.group(1), WARNING if name == "bug.yml" else PRIVACY, name)

    def test_the_bug_form_asks_for_the_report(self):
        text = read("ISSUE_TEMPLATE/bug.yml")
        for words in ("./kinsmith report", "agent and its version", "model", "expected", "happened"):
            self.assertIn(words, text.lower())
        self.assertRegex(text, BUG)

    def test_the_testers_form_asks_what_we_want_to_know(self):
        text = read("ISSUE_TEMPLATE/tried.yml")
        for words in ("where did you get stuck", "how many people", "new to you", "agent and model"):
            self.assertIn(words, text.lower())

    def test_blank_issues_are_off(self):
        text = read("ISSUE_TEMPLATE/config.yml")
        self.assertIn("blank_issues_enabled: false", text)
        self.assertRegex(text, CONFIG)

    def test_the_security_page_gives_the_same_private_address(self):
        self.assertIn(f"]({ADVISORY})", (GITHUB.parent / "SECURITY.md").read_text(encoding="utf-8"))

    def test_the_pull_request_form_asks_what_a_reader_needs(self):
        text = read("PULL_REQUEST_TEMPLATE.md")
        for words in ("scripts/test.py", "invented", "before and after", "agent and model", "person read"):
            self.assertIn(words, text)


if __name__ == "__main__":
    unittest.main()
