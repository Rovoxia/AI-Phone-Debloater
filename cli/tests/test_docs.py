"""
AI-Phone-Debloater — The documents quote rule counts; this keeps those numbers in step with the rule files
"""

import json
import re
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOCS = ("README.md", "QUICKSTART.md", "SECURITY.md", "SAFETY_GUIDELINES.md", "CONTRIBUTING.md", "AGENTS.md",
        "prompt/master-prompt.md", "web/public/llms.txt", "web/public/llms-full.txt", "web/public/pricing.md")
ABOUT_RULES = re.compile(r"rule|package|tier|critical|protected|\.json", re.IGNORECASE)
CODE_SPAN = re.compile(r"`[^`]*`")
# A bare number of two to four digits: not part of a version, a date, a port, a path, an id or a percentage.
NUMBER = re.compile(r"(?<![\w.:/#-])\d{2,4}(?![\w%.:/-])")
BADGE = re.compile(r"Rules-(\d+)%20Packages")


class TestQuotedCounts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # CI checks that the dataset is in step with cli/rules, so its numbers are the rule files' counts.
        dataset = json.loads((ROOT / "web/src/data/rules-dataset.json").read_text(encoding="utf-8"))
        cls.stats = stats = dataset["stats"]
        tiers = [stats[f"tier{n}Count"] for n in (1, 2, 3)]
        per_file = Counter((rule["oemId"], rule["tier"]) for rule in dataset["rules"])
        cls.counts = {stats["totalRules"], stats["tier4CriticalCount"], sum(tiers), *tiers,
                      *stats["oemBreakdown"].values(), *per_file.values()}
        cls.protected = [rule["package"] for rule in dataset["rules"] if rule["tier"] == 4]

    def test_numbers_on_lines_about_rules_are_current_counts(self):
        stale = []
        for doc in DOCS:
            for number, line in enumerate((ROOT / doc).read_text(encoding="utf-8").splitlines(), 1):
                if ABOUT_RULES.search(line):
                    # ponytail: numbers under 50 are not checked; versions, steps and small table cells look the same.
                    stale += [f"{doc}:{number}: {n}" for n in NUMBER.findall(CODE_SPAN.sub("", line))
                              if int(n) >= 50 and int(n) not in self.counts]
        self.assertEqual(stale, [], f"Not a current rule count ({sorted(self.counts)}). Update the number, or reword the line if it is not a count.")

    def test_readme_badge_shows_the_rule_total(self):
        badges = BADGE.findall((ROOT / "README.md").read_text(encoding="utf-8"))
        self.assertEqual(badges, [str(self.stats["totalRules"])])

    def test_reference_file_lists_every_protected_package(self):
        # llms-full.txt names every protected package, in groups, under its heading for the critical list.
        section = (ROOT / "web/public/llms-full.txt").read_text(encoding="utf-8").split("\n## 4. The critical list", 1)[1].split("\n## ", 1)[0]
        listed = [name for line in section.splitlines() if line.startswith("- ") for name in re.findall(r"`([^`]+)`", line)]
        self.assertEqual(sorted(listed), sorted(self.protected))


if __name__ == "__main__":
    unittest.main()
