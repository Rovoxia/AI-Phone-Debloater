#!/usr/bin/env python3
"""Generate web/src/data/rules-dataset.json from cli/rules/*.json rule files.

Stdlib-only. Reads every rule database, merges them into a single rules list,
derives per-rule fields (brand, oemId, oemGroup, severity), computes stats, and
writes a JSON dataset matching the schema consumed by web/src/pages/oems.astro.
A file's `setup` steps are copied to the top-level `setup` object under the file's oemId.
With `--docs` it also writes the rule counts into the documents that quote them.
"""

import argparse
import json
import logging
import os
import re
import sys
from collections import Counter
from glob import glob

logger = logging.getLogger("generate_rules_dataset")

RULES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "rules")
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATASET_PATH = os.path.join(REPO_ROOT, "web", "src", "data", "rules-dataset.json")

# Where the documents quote a rule count. `--docs` writes the counts into these places and cli/tests/test_docs.py
# checks them there, so a count line in a new form needs its pattern here and nowhere else.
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
# The rows that name a rule file: the document and the pattern. Its groups are the file, the count of the file and,
# in the second form, the split of the file by tier. README: the OEM Coverage Matrix. llms-full.txt: the table of section 5.
FILE_ROWS = (
    ("README.md", r"\(cli/rules/([\w-]+\.json)\) \| (\d+) \|"),
    ("web/public/llms-full.txt", r"^\| `([\w-]+\.json)` \|[^|]*\| (\d+) \|([^|]*)\|"),
)
# The sentences that state the number of rule files: the document and the pattern.
FILE_TOTALS = (
    ("README.md", r"across (\d+) rule databases"),
    ("web/public/llms-full.txt", r"`cli/rules/` has (\d+) files"),
)

# manufacturer (from rule file header) -> (brand, oemId)
OEM_MAP = {
    "BBK (Oppo, Vivo, Realme)": ("BBK", "bbk"),
    "Android (all OEMs)": ("Core System", "critical"),
    "Google": ("Google", "pixel"),
    "Huawei": ("Huawei", "huawei"),
    "Motorola": ("Motorola", "motorola"),
    "OnePlus": ("OnePlus", "oneplus"),
    "Samsung": ("Samsung", "samsung"),
    "Transsion (Tecno, Infinix, Itel)": ("Transsion", "transsion"),
    "Universal (All OEMs)": ("Universal", "universal"),
    "Xiaomi": ("Xiaomi", "xiaomi"),
}

SEVERITY_BY_TIER = {1: "SAFE", 2: "CAUTION", 3: "CRITICAL", 4: "CRITICAL_BRICK_RISK"}


def load_rules():
    """Return (every rule, {oemId: setup steps} for the files that have steps)."""
    rules = []
    setup = {}
    for path in sorted(glob(os.path.join(RULES_DIR, "*.json"))):
        source_file = os.path.basename(path)
        try:
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except (json.JSONDecodeError, OSError) as exc:
            logger.warning("Skipping malformed rule file %s: %s", source_file, exc)
            continue
        if not isinstance(data, dict) or not isinstance(data.get("rules"), list):
            logger.warning("Skipping %s: missing 'rules' list", source_file)
            continue

        manufacturer = data.get("manufacturer", "") or ""
        brand_default, oemid_default = OEM_MAP.get(
            manufacturer, (manufacturer, manufacturer.lower())
        )
        if data.get("setup"):
            setup[oemid_default] = data["setup"]

        for rule in data["rules"]:
            if not isinstance(rule, dict) or not rule.get("package"):
                continue

            tier = rule.get("tier", 4)
            if not isinstance(tier, int) or tier < 1 or tier > 4:
                tier = 4

            rules.append(
                {
                    "package": rule["package"],
                    "name": rule.get("name"),
                    "oemId": rule.get("oemId") or oemid_default,
                    "brand": rule.get("brand") or brand_default,
                    "oemGroup": rule.get("oemGroup") or manufacturer,
                    "tier": tier,
                    "category": rule.get("category", ""),
                    "description": rule.get("description", ""),
                    "breaks": rule.get("breaks", ""),
                    "safe_to_remove": bool(rule.get("safe_to_remove", False)),
                    "recommended_action": rule.get("recommended_action", ""),
                    "sourceFile": source_file,
                    "severity": rule.get("severity") or SEVERITY_BY_TIER[tier],
                }
            )

    rules.sort(key=lambda r: r["package"])
    return rules, setup


def build_stats(rules):
    tier_counts = Counter(r["tier"] for r in rules)
    oem_breakdown = Counter(r["brand"] for r in rules)
    category_breakdown = Counter(r["category"] for r in rules)
    return {
        "totalCount": len(rules),
        "totalRules": len(rules),
        "tier1Count": tier_counts[1],
        "tier2Count": tier_counts[2],
        "tier3Count": tier_counts[3],
        "tier4CriticalCount": tier_counts[4],
        "oemBreakdown": dict(sorted(oem_breakdown.items())),
        "categoryBreakdown": dict(sorted(category_breakdown.items())),
    }


def quoted_counts(rules):
    """Each place where a document quotes rule counts: the document, the pattern, the group that holds the tier or
    the rule file of a match (None for a place that the pattern matches once), and what to write there:
    {that tier or rule file: {group: its text}}."""
    per_tier = Counter(rule["tier"] for rule in rules)
    per_file = Counter(rule["sourceFile"] for rule in rules)
    split = Counter((rule["sourceFile"], rule["tier"]) for rule in rules)
    sums = {"all rules": len(rules), "Tiers 1 to 3": len(rules) - per_tier[4], "Tier 4": per_tier[4]}
    yield "README.md", BADGE.pattern, None, {None: {1: len(rules)}}
    for doc, pattern, tier_first in TIER_COUNTS:
        tier_group, count_group = (1, 2) if tier_first else (2, 1)
        yield doc, pattern, tier_group, {str(tier): {count_group: per_tier[tier]} for tier in (1, 2, 3, 4)}
    for doc, pattern, counted in SUMS:
        yield doc, pattern, None, {None: {group: sums[name] for group, name in enumerate(counted, 1)}}
    (readme, row), (reference, row_with_split) = FILE_ROWS
    yield readme, row, 1, {name: {2: count} for name, count in per_file.items()}
    yield reference, row_with_split, 1, {
        name: {2: count, 3: " blocked " if split[name, 4] else f" {' / '.join(str(split[name, tier]) for tier in (1, 2, 3))} "}
        for name, count in per_file.items()}
    for doc, pattern in FILE_TOTALS:
        yield doc, pattern, None, {None: {1: len(per_file)}}


def with_counts(match, texts):
    """The text of `match` with each group of `texts` ({group: text}) replaced by its text."""
    found = match.group(0)
    for group in sorted(texts, key=match.start, reverse=True):  # from the right: the places of the groups before stay valid
        start, end = (place - match.start() for place in match.span(group))
        found = f"{found[:start]}{texts[group]}{found[end:]}"
    return found


def with_place(text, pattern, name_group, texts):
    """`text` with one place written, a place as quoted_counts() gives it: (the new text, ""). When the pattern does
    not match once for each count of the place: (`text` as it is, what the pattern matches)."""
    def name(match):
        return match.group(name_group) if name_group else None

    found = sorted((name(match) for match in re.finditer(pattern, text, re.MULTILINE)), key=str)
    if found == sorted(texts, key=str):
        return re.sub(pattern, lambda match: with_counts(match, texts[name(match)]), text, flags=re.MULTILINE), ""
    if name_group is None:
        return text, f"{len(found)} times, not once"
    return text, f"for {', '.join(found) or 'nothing'}, not once for each of {', '.join(sorted(texts))}"


def write_docs(rules, root=REPO_ROOT):
    """Write the counts of `rules` into the documents that quote them. A place is written only when its pattern
    matches once for each count that it states, so that no number lands in another sentence. Returns one line for
    each place that was left as it is."""
    before, after, left = {}, {}, []
    for doc, pattern, name_group, texts in quoted_counts(rules):
        if doc not in before:
            with open(os.path.join(root, doc), encoding="utf-8") as fh:
                before[doc] = after[doc] = fh.read()
        after[doc], matches = with_place(after[doc], pattern, name_group, texts)
        if matches:
            left.append(f"{doc}: the pattern {pattern} matches {matches}")
    for doc, text in after.items():
        if text != before[doc]:
            with open(os.path.join(root, doc), "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text)
            print(f"Wrote the rule counts to {doc}")
    return left


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--docs", action="store_true",
                        help="Also write the rule counts into README.md, web/public/llms.txt, web/public/llms-full.txt and web/public/pricing.md")
    args = parser.parse_args(argv)
    rules, setup = load_rules()
    dataset = {"totalCount": len(rules), "stats": build_stats(rules), "setup": setup, "rules": rules}
    with open(DATASET_PATH, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(dataset, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    print(f"Wrote {len(rules)} rules to {DATASET_PATH}")
    left = write_docs(rules) if args.docs else []
    for line in left:
        print(line, file=sys.stderr)
    if left:
        print("These places were left as they are. Write their counts by hand; if a line has a new form, update its "
              "pattern in cli/generate_rules_dataset.py.", file=sys.stderr)
    return 1 if left else 0


if __name__ == "__main__":
    # The root logger is set up here and not in main(): a handler that main() adds stays on the root logger after a
    # test that calls main(), and the tests after it no longer find a logged warning on stderr.
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")
    sys.exit(main())
