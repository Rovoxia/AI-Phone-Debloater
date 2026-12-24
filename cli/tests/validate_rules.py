#!/usr/bin/env python3
"""
Validation script for AI-Phone-Debloater JSON rules.
Verifies JSON syntax, structure, and ensures zero collisions with the critical OS blacklist.
A package may appear in one rule file only; a second entry is an error, and the message
says so when the two entries also disagree on the tier.
Every package id must be one the engine accepts. Every entry has a description; it and the name are
printable text on one line. A rule has a tier and one of the CATEGORIES; an entry of the critical blacklist has no tier.
Optional fields are checked when present: `applies_to` and `setup` in a file header, `breaks` on a rule, and on every
entry `recommended_action` (`disable` or `uninstall`; `never` on the critical blacklist) and `safe_to_remove` (true or false).
A Tier 2 or Tier 3 rule must have a `breaks` sentence, and no `breaks` sentence is longer than BREAKS_MAX characters.
Cross-platform: works identically on Windows, Linux, and macOS.
"""

import json
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
RULES_DIR = REPO_ROOT / "cli" / "rules"

sys.dont_write_bytecode = True
sys.path.insert(0, str(REPO_ROOT / "cli" / "src"))

from debloat_engine import HARDCRITICAL_PACKAGES, MANUFACTURER_ALIASES, is_valid_package

CATEGORIES = ("bloatware", "optional_feature", "telemetry", "carrier", "adware", "voice_assistant")


def duplicate_error(pkg, first, second) -> str:
    """Error text for a package listed twice. `first` and `second` are (file name, tier)."""
    (first_file, first_tier), (second_file, second_tier) = first, second
    where = "within" if first_file == second_file else f"also in {first_file} and"
    message = f"DUPLICATE: {pkg} {where} {second_file}"
    if isinstance(first_tier, int) and isinstance(second_tier, int) and first_tier != second_tier:
        # The engine keeps the entry it loads last, so the tier a user gets would depend on file order.
        message += f" (TIER CONFLICT: Tier {first_tier} in {first_file}, Tier {second_tier} in {second_file})"
    return message


def string_list_error(value, words=False) -> str:
    """What is wrong with a header list, "" when nothing is. It must be a non-empty list of
    non-empty strings, each listed once; with `words` (`applies_to`) each one is a single lowercase word,
    and not one the engine replaces by its alias before it looks at the list: that word could never match."""
    if not isinstance(value, list) or not value:
        return "must be a non-empty list of strings"
    for item in value:
        if not isinstance(item, str) or not item.strip():
            return f"holds {item!r}, which is not a non-empty string"
        if words and (item != item.lower() or item.split() != [item]):
            return f"holds {item!r}, which is not one lowercase word"
        if words and item in MANUFACTURER_ALIASES:
            return f"holds {item!r}, which the engine reads as {MANUFACTURER_ALIASES[item]!r}"
        if value.count(item) > 1:
            return f"holds {item!r} more than once"
    return ""


BREAKS_MAX = 140  # one short sentence


def breaks_problem(entry) -> str:
    """What is wrong with a rule's `breaks` sentence, "" when nothing is. Tier 2 and Tier 3 rules must have one.
    The engine prints it as it is, so it is printable text on one line: one sentence that ends with a period."""
    if "breaks" not in entry:
        return "a Tier 2 or Tier 3 rule needs a 'breaks' sentence" if entry.get("tier") in (2, 3) else ""
    value = entry["breaks"]  # a JSON null is a value too: the dataset must hold a string
    if not isinstance(value, str) or not value.strip():
        return "'breaks' must be a non-empty string"
    if not value.isprintable():  # a line break, a tab, an escape sequence, a no-break space
        return "'breaks' holds a character that cannot be printed"
    if value != value.strip():
        return "'breaks' starts or ends with a space"
    if not value.endswith(".") or re.search(r"[.!?] ", value):
        return "'breaks' must be one sentence that ends with a period"
    return f"'breaks' is {len(value)} characters long (at most {BREAKS_MAX})" if len(value) > BREAKS_MAX else ""


def main() -> int:
    rules = list(RULES_DIR.glob("*.json"))
    if not rules:
        print(f"ERROR: No rule files found in {RULES_DIR}")
        return 1

    critical_file = RULES_DIR / "critical-do-not-touch.json"
    if not critical_file.exists():
        print(f"ERROR: Missing critical blacklist file: {critical_file}")
        return 1

    with open(critical_file, "r", encoding="utf-8") as f:
        crit_data = json.load(f)

    crit_pkgs = set()
    entries = crit_data.get("rules", []) or crit_data.get("packages", [])
    for e in entries:
        if isinstance(e, dict) and is_valid_package(e.get("package")):
            crit_pkgs.add(e["package"])

    print(f"Protected Critical Core Packages: {len(crit_pkgs)}")
    if len(crit_pkgs) == 0:
        print("ERROR: Critical blacklist must not be empty!")
        return 1

    errors = []
    seen = {}  # package -> (file name, tier) of its first entry
    for r in rules:
        try:
            with open(r, "r", encoding="utf-8") as f:
                data = json.load(f)
        except ValueError as exc:
            errors.append(f"Invalid JSON in {r.name}: {exc!r}")
            continue

        if not ("name" in data or "description" in data):
            errors.append(f"{r.name}: Missing top-level 'name' or 'description'")
        for field, words in (("applies_to", True), ("setup", False)):
            if field in data and (problem := string_list_error(data[field], words)):
                errors.append(f"{r.name}: '{field}' {problem}")

        rule_entries = data.get("rules", []) or data.get("packages", [])
        if not rule_entries:
            errors.append(f"{r.name}: Must have a non-empty 'rules' list")

        for idx, entry in enumerate(rule_entries):
            if not isinstance(entry, dict):
                errors.append(f"{r.name}[{idx}]: Entry must be an object")
                continue
            if "package" not in entry:
                errors.append(f"{r.name}[{idx}]: Missing 'package' field")
            elif not is_valid_package(entry["package"]):
                # No package on a phone has such a name: the rule would do nothing, the protected entry would protect nothing.
                errors.append(f"{r.name}[{idx}]: {entry['package']!r} is not a valid package name")
                continue

            pkg = entry.get("package")
            tier = entry.get("tier")
            if r != critical_file and (type(tier) is not int or tier not in (1, 2, 3)):
                errors.append(f"{r.name}[{idx}] ({pkg}): invalid tier {tier!r} (must be 1, 2 or 3)")
            if r == critical_file and "tier" in entry:
                # The web dataset copies a tier it finds, and the web app locks a package only when that tier is 4.
                errors.append(f"{r.name}[{idx}] ({pkg}): a protected entry must not have a tier")
            for field in ("name", "description"):
                # The scan, the plan and the site show both as they are. Every entry has a description: it is
                # the reason for the tier or the protection.
                value = entry.get(field)
                if (field in entry or field == "description") and not (isinstance(value, str) and value.strip() and value.isprintable()):
                    errors.append(f"{r.name}[{idx}] ({pkg}): '{field}' must be printable text on one line")
            if r != critical_file and entry.get("category") not in CATEGORIES:
                errors.append(f"{r.name}[{idx}] ({pkg}): invalid category {entry.get('category')!r} (must be one of {', '.join(CATEGORIES)})")
            actions = ("disable", "uninstall") if r != critical_file else ("never",)
            if "recommended_action" in entry and entry["recommended_action"] not in actions:
                errors.append(f"{r.name}[{idx}] ({pkg}): invalid recommended_action {entry['recommended_action']!r} (must be {' or '.join(actions)})")
            if "safe_to_remove" in entry and not isinstance(entry["safe_to_remove"], bool):
                # The web dataset reads any text as true: "no" and "false" too.
                errors.append(f"{r.name}[{idx}] ({pkg}): 'safe_to_remove' must be true or false")
            if pkg is not None:
                if pkg in seen:
                    errors.append(duplicate_error(pkg, seen[pkg], (r.name, tier)))
                else:
                    seen[pkg] = (r.name, tier)
            if r != critical_file and pkg in HARDCRITICAL_PACKAGES:
                errors.append(f"HARDCRITICAL COLLISION: {pkg} in {r.name} is in engine HARDCRITICAL_PACKAGES (silently dropped)!")
            if r != critical_file and pkg in crit_pkgs:
                errors.append(f"SAFETY COLLISION: {pkg} in {r.name} is also in critical-do-not-touch!")
            if problem := breaks_problem(entry):
                errors.append(f"{r.name}[{idx}] ({pkg}): {problem}")

    if errors:
        print("Validation errors encountered:")
        for err in errors:
            print(f"  - {err}")
        return 1

    print(f"Validated {len(rules)} JSON rule files successfully. Zero collisions.")

    # Validate VERSION file
    vfile = REPO_ROOT / "VERSION"
    if not vfile.is_file():
        print("ERROR: Missing root VERSION file!")
        return 1
    version = vfile.read_text(encoding="utf-8").strip()
    if not re.fullmatch(r"\d+\.\d+\.\d+(-[a-zA-Z0-9.]+)?(\+[a-zA-Z0-9.]+)?", version):
        print(f"ERROR: VERSION '{version}' is not valid SemVer (e.g. 1.0.0)!")
        return 1
    print(f"Verified VERSION file: v{version}")

    return 0

if __name__ == "__main__":
    sys.exit(main())
