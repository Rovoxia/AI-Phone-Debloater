"""
AI-Phone-Debloater — The documents quote rule counts and one tool version; this keeps them in step with the rule files and with CI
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
# The forms in which a document states the count of each tier: the document, the pattern, and whether the tier is its
# first group. Each form states all four tiers.
TIER_COUNTS = (
    ("README.md", r"^\| \*\*Tier ([1-4])\*\* \|[^|]*\| (\d+) (?:rules|packages):", True),
    ("web/public/llms.txt", r"(\d+) Tier ([1-4]) \(", False),
    ("web/public/llms-full.txt", r"(\d+) Tier ([1-4]) \(", False),
    ("web/public/llms-full.txt", r"^\| ([1-4]) \| \w+ \| (\d+) \|", True),
    ("web/public/pricing.md", r"Tier ([1-4]) \w+ \((\d+)", True),
)
# The lines that state a sum: the document, the pattern, and what its groups count.
SUMS = (
    ("README.md", r"sentinel blacklist of (\d+) Tier 4 critical packages", ("Tier 4",)),
    ("README.md", r"^\*\*Total:\*\* (\d+) unique packages across \d+ rule databases \((\d+) removable bloat \+ (\d+) Tier 4 critical",
     ("all rules", "Tiers 1 to 3", "Tier 4")),
    ("web/public/llms.txt", r"The rule set has (\d+) rules:", ("all rules",)),
    ("web/public/llms-full.txt", r"^- (\d+) curated rules:.* (\d+) rules can be acted on", ("all rules", "Tiers 1 to 3")),
    ("web/public/pricing.md", r"^- (\d+) curated rules in four tiers", ("all rules",)),
)
RUFF = re.compile(r"ruff==(\d+(?:\.\d+)*)")
# A pip command that installs ruff without "ruff==": up to the next "&", "|" or ";".
RUFF_UNPINNED = re.compile(r"pip install(?![^&|;]*ruff==)[^&|;]*\bruff\b")


def read(path):
    return (ROOT / path).read_text(encoding="utf-8")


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
        cls.per_tier = {1: tiers[0], 2: tiers[1], 3: tiers[2], 4: stats["tier4CriticalCount"]}
        cls.sums = {"all rules": stats["totalRules"], "Tiers 1 to 3": sum(tiers), "Tier 4": stats["tier4CriticalCount"]}
        cls.per_file = Counter(rule["sourceFile"] for rule in dataset["rules"])
        cls.split = Counter((rule["sourceFile"], rule["tier"]) for rule in dataset["rules"])

    def test_numbers_on_lines_about_rules_are_current_counts(self):
        stale = []
        for doc in DOCS:
            for number, line in enumerate(read(doc).splitlines(), 1):
                if ABOUT_RULES.search(line):
                    # ponytail: numbers under 50 are not checked; versions, steps and small table cells look the same.
                    # A number passes when it is any current count. The three tests below compare by tier, by sum and by file.
                    stale += [f"{doc}:{number}: {n}" for n in NUMBER.findall(CODE_SPAN.sub("", line))
                              if int(n) >= 50 and int(n) not in self.counts]
        self.assertEqual(stale, [], f"Not a current rule count ({sorted(self.counts)}). Update the number, or reword the line if it is not a count.")

    def test_a_count_beside_its_tier_is_the_count_of_that_tier(self):
        for doc, pattern, tier_first in TIER_COUNTS:
            with self.subTest(doc=doc, pattern=pattern):
                stated = [pair if tier_first else pair[::-1] for pair in re.findall(pattern, read(doc), re.MULTILINE)]
                # Sets of pairs, not a dict: a dict keeps the last statement of a tier, so a stale one before it would pass.
                self.assertEqual({(int(tier), int(count)) for tier, count in stated}, set(self.per_tier.items()),
                                 "Update the count. If the line has a new form, update its pattern in TIER_COUNTS.")

    def test_a_line_that_states_a_sum_states_the_current_one(self):
        for doc, pattern, counted in SUMS:
            with self.subTest(doc=doc, counted=counted):
                # findall gives a text for one group and a tuple for more.
                stated = [(match,) if isinstance(match, str) else match for match in re.findall(pattern, read(doc), re.MULTILINE)]
                self.assertEqual([dict(zip(counted, map(int, numbers))) for numbers in stated], [{name: self.sums[name] for name in counted}],
                                 "Update the number. If the line has a new form, update its pattern in SUMS.")

    def test_a_row_that_names_a_rule_file_states_the_count_of_that_file(self):
        readme, reference = read("README.md"), read("web/public/llms-full.txt")
        # README: the OEM Coverage Matrix. llms-full.txt: the table of section 5, with the split by tier.
        # Sets of every match: a second row or sentence of the same form with a stale number fails too.
        self.assertEqual(set(re.findall(r"\(cli/rules/([\w-]+\.json)\) \| (\d+) \|", readme)),
                         {(name, str(count)) for name, count in self.per_file.items()})
        self.assertEqual({(name, count, split.strip()) for name, count, split
                          in re.findall(r"^\| `([\w-]+\.json)` \|[^|]*\| (\d+) \|([^|]*)\|", reference, re.MULTILINE)},
                         {(name, str(count), "blocked" if self.split[name, 4] else " / ".join(str(self.split[name, tier]) for tier in (1, 2, 3)))
                          for name, count in self.per_file.items()})
        files = {str(len(self.per_file))}
        self.assertEqual(set(re.findall(r"across (\d+) rule databases", readme)), files)
        self.assertEqual(set(re.findall(r"`cli/rules/` has (\d+) files", reference)), files)

    def test_readme_badge_shows_the_rule_total(self):
        badges = BADGE.findall(read("README.md"))
        self.assertEqual(badges, [str(self.stats["totalRules"])])

    def test_reference_file_lists_every_protected_package(self):
        # llms-full.txt names every protected package, in groups, under its heading for the critical list.
        section = read("web/public/llms-full.txt").split("\n## 4. The critical list", 1)[1].split("\n## ", 1)[0]
        listed = [name for line in section.splitlines() if line.startswith("- ") for name in re.findall(r"`([^`]+)`", line)]
        self.assertEqual(sorted(listed), sorted(self.protected))


class TestQuotedVersions(unittest.TestCase):
    def test_the_ruff_that_the_documents_name_is_the_ruff_of_ci(self):
        pinned = set(RUFF.findall(read(".github/workflows/ci.yml")))
        self.assertEqual(len(pinned), 1, pinned)
        (pin,) = pinned
        # A version in running text is found by its three parts, so the pin needs three.
        self.assertRegex(pin, r"\A\d+\.\d+\.\d+\Z", "Pin ruff in ci.yml with a version of three parts (0.18.0, not 0.18).")
        for doc in ("CONTRIBUTING.md", "test_all.bat"):
            lines = [(f"{doc}:{number}", line) for number, line in enumerate(read(doc).splitlines(), 1) if "ruff" in line.lower()]
            self.assertTrue(any(RUFF.search(line) for _place, line in lines), f"{doc} holds no install command of the form ruff=={pin}")
            # The version of each install command, and every version of three parts on a line that names ruff.
            named = {(place, version) for place, line in lines for version in RUFF.findall(line) + re.findall(r"\d+\.\d+\.\d+", line)}
            self.assertEqual({found for found in named if found[1] != pin}, set(),
                             f"CI installs ruff {pin}. Update the version, or move the version of another tool to a line that does not name ruff.")
        # The pin in another place of the file does not make a command without one right.
        for doc in (".github/workflows/ci.yml", "CONTRIBUTING.md", "test_all.bat"):
            unpinned = [f"{doc}:{number}" for number, line in enumerate(read(doc).splitlines(), 1) if RUFF_UNPINNED.search(line)]
            self.assertEqual(unpinned, [], f"An install command of ruff without ruff=={pin}")


if __name__ == "__main__":
    unittest.main()
