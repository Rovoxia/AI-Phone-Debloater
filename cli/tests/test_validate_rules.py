"""
AI-Phone-Debloater — Tests for the rule validation script and the web dataset generator
"""

import io
import json
import logging
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

TEST_DIR = Path(__file__).resolve().parent
for _dir in (TEST_DIR, TEST_DIR.parent):  # validate_rules.py is here, generate_rules_dataset.py in cli/
    if str(_dir) not in sys.path:
        sys.path.insert(0, str(_dir))

import generate_rules_dataset
import validate_rules


class TestDuplicateError(unittest.TestCase):
    def test_same_tier_in_two_files(self):
        self.assertEqual(validate_rules.duplicate_error("com.a", ("universal.json", 1), ("samsung.json", 1)),
                         "DUPLICATE: com.a also in universal.json and samsung.json")

    def test_different_tiers_are_named(self):
        self.assertEqual(validate_rules.duplicate_error("com.a", ("universal.json", 1), ("samsung.json", 2)),
                         "DUPLICATE: com.a also in universal.json and samsung.json "
                         "(TIER CONFLICT: Tier 1 in universal.json, Tier 2 in samsung.json)")

    def test_twice_in_one_file(self):
        self.assertEqual(validate_rules.duplicate_error("com.a", ("samsung.json", 1), ("samsung.json", 1)),
                         "DUPLICATE: com.a within samsung.json")

    def test_entry_without_a_valid_tier_is_not_a_tier_conflict(self):
        # Critical entries have no tier, and an invalid tier is reported by its own check.
        for tiers in ((None, 2), (1, None), ("1", 2)):
            message = validate_rules.duplicate_error("com.a", ("a.json", tiers[0]), ("b.json", tiers[1]))
            self.assertNotIn("TIER CONFLICT", message)


class TestStringListError(unittest.TestCase):
    def test_list_of_strings_is_accepted(self):
        self.assertEqual(validate_rules.string_list_error(["Turn on USB debugging (Security settings)."]), "")
        self.assertEqual(validate_rules.string_list_error(["oppo", "realme"], words=True), "")

    def test_anything_but_a_filled_list_is_rejected(self):
        for value in ("oppo", [], None, {"oppo": 1}):
            self.assertTrue(validate_rules.string_list_error(value), value)

    def test_empty_and_non_string_items_are_rejected(self):
        for value in ([""], ["  "], [1], ["oppo", None]):
            self.assertTrue(validate_rules.string_list_error(value), value)

    def test_words_must_each_be_one_lowercase_word(self):
        for value in (["OnePlus"], ["tecno mobile"], [" oppo"]):
            self.assertTrue(validate_rules.string_list_error(value, words=True), value)
            self.assertEqual(validate_rules.string_list_error(value), "", value)

    def test_a_word_the_engine_replaces_by_an_alias_is_rejected(self):
        # The engine turns redmi and poco into xiaomi, and iqoo into vivo, before it looks at `applies_to`:
        # a file that lists one of them would never load for that brand.
        for word, alias in (("redmi", "xiaomi"), ("poco", "xiaomi"), ("iqoo", "vivo")):
            self.assertIn(f"the engine reads as '{alias}'", validate_rules.string_list_error(["oppo", word], words=True))
            self.assertEqual(validate_rules.string_list_error([word]), "", word)

    def test_an_entry_listed_twice_is_rejected(self):
        self.assertIn("'oppo' more than once", validate_rules.string_list_error(["oppo", "realme", "oppo"], words=True))
        self.assertIn("more than once", validate_rules.string_list_error(["Turn on USB debugging."] * 2))


class TestBreaksProblem(unittest.TestCase):
    def test_tier_2_and_3_rules_need_the_sentence(self):
        for tier in (2, 3):
            self.assertIn("needs a 'breaks' sentence", validate_rules.breaks_problem({"tier": tier}))

    def test_tier_1_rules_and_critical_entries_do_not(self):
        for entry in ({"tier": 1}, {}):
            self.assertEqual(validate_rules.breaks_problem(entry), "")

    def test_a_sentence_is_accepted_on_every_tier(self):
        for tier in (1, 2, 3):
            self.assertEqual(validate_rules.breaks_problem({"tier": tier, "breaks": "Samsung Wallet stops working."}), "")

    def test_an_empty_or_non_string_value_is_invalid(self):
        # None is a JSON null: without this check it would reach the web dataset in place of a string.
        for value in ("", "  ", 5, None, ["Samsung Wallet stops working."]):
            self.assertIn("non-empty string", validate_rules.breaks_problem({"tier": 1, "breaks": value}), value)

    def test_a_sentence_over_the_length_limit_is_invalid(self):
        limit = validate_rules.BREAKS_MAX
        self.assertEqual(validate_rules.breaks_problem({"tier": 2, "breaks": "x" * (limit - 1) + "."}), "")
        self.assertIn(f"at most {limit}", validate_rules.breaks_problem({"tier": 2, "breaks": "x" * limit + "."}))

    def test_text_that_is_not_one_sentence_with_a_final_period_is_invalid(self):
        for value in ("Samsung Wallet stops working", "Samsung Wallet stops working!", "Samsung Wallet stops. Your cards are gone.",
                      "Samsung Wallet stops! Your cards are gone.", "Does Samsung Wallet stop? Yes."):
            self.assertIn("one sentence that ends with a period", validate_rules.breaks_problem({"tier": 2, "breaks": value}), value)

    def test_unprintable_characters_and_spaces_at_either_end_are_invalid(self):
        # The engine prints the sentence as it is, so a line break or an escape sequence would reach the terminal.
        for value in ("Samsung Wallet stops.\nYour cards are gone.", "Samsung Wallet\tstops.", "Samsung Wallet stops.\r",
                      "Samsung Wallet stops.\x1b[2J", "Samsung\u00a0Wallet stops.", "Samsung Wallet stops.\u202e"):
            self.assertIn("cannot be printed", validate_rules.breaks_problem({"tier": 1, "breaks": value}), repr(value))
        for value in (" Samsung Wallet stops.", "Samsung Wallet stops. "):
            self.assertIn("starts or ends with a space", validate_rules.breaks_problem({"tier": 1, "breaks": value}), repr(value))


class TestRepositoryRules(unittest.TestCase):
    def test_checked_in_rules_are_valid(self):
        with patch("sys.stdout", io.StringIO()) as out:
            self.assertEqual(validate_rules.main(), 0, out.getvalue())

    def test_a_breaks_problem_fails_the_run(self):
        with patch.object(validate_rules, "breaks_problem", return_value="needs a 'breaks' sentence"), \
                patch("sys.stdout", io.StringIO()) as out:
            self.assertEqual(validate_rules.main(), 1)
        self.assertIn("needs a 'breaks' sentence", out.getvalue())

    def test_a_header_list_problem_fails_the_run(self):
        with patch.object(validate_rules, "string_list_error", return_value="must be a non-empty list of strings"), \
                patch("sys.stdout", io.StringIO()) as out:
            self.assertEqual(validate_rules.main(), 1)
        for field in ("applies_to", "setup"):  # the checked-in rule files have both
            self.assertIn(f"'{field}' must be a non-empty list of strings", out.getvalue())


PROTECTED = {"package": "com.example.core", "name": "Core", "category": "framework_core", "description": "Core."}
RULE = {"package": "com.example.bloat", "name": "Bloat", "tier": 1, "category": "bloatware", "description": "Bloat."}


class TestRuleFolder(unittest.TestCase):
    """The validator on a folder written for the test: a protected file and a rule file with one rule."""

    def validate(self, protected=PROTECTED, rule=RULE):
        """(exit code, output) of the validator for this protected entry and this rule."""
        # A second protected entry, so that the file still protects something when the one under test has no usable name.
        files = {"critical-do-not-touch.json": [{"package": "com.example.kernel", "description": "Kernel."}, protected], "universal-safe-to-remove.json": [rule]}
        with tempfile.TemporaryDirectory() as tmp:
            for name, entries in files.items():
                Path(tmp, name).write_text(json.dumps({"description": name, "rules": entries}), encoding="utf-8")
            with patch.object(validate_rules, "RULES_DIR", Path(tmp)), patch("sys.stdout", io.StringIO()) as out:
                return validate_rules.main(), out.getvalue()

    def test_a_folder_without_mistakes_is_valid(self):
        code, out = self.validate()
        self.assertEqual(code, 0, out)

    def test_a_protected_entry_with_a_tier_is_rejected(self):
        # The web dataset copies a tier it finds, and the web app locks a package only when that tier is 4.
        # The entry has a `breaks` sentence, so the check for a Tier 2 or Tier 3 rule without one does not report it.
        for tier in (1, 2, 4, None):
            code, out = self.validate(protected={**PROTECTED, "tier": tier, "breaks": "The phone stops."})
            self.assertEqual(code, 1, tier)
            self.assertIn("(com.example.core): a protected entry must not have a tier", out)

    def test_an_id_that_is_not_a_package_name_is_rejected_in_every_file(self):
        # No package on a phone has such a name, so a protected entry with a space after its name protects nothing.
        for name in ("com.example.other ", "com example", "", 5, ["com.example.other"]):
            for code, out in (self.validate(protected={**PROTECTED, "package": name}), self.validate(rule={**RULE, "package": name})):
                self.assertEqual(code, 1, name)
                self.assertIn(f"{name!r} is not a valid package name", out)

    def test_an_entry_without_a_package_is_rejected_in_every_file(self):
        for code, out in (self.validate(protected={"name": "Core"}), self.validate(rule={"name": "Bloat", "tier": 1, "category": "bloatware"})):
            self.assertEqual(code, 1)
            self.assertIn("Missing 'package' field", out)

    def test_a_rule_needs_a_tier_from_1_to_3(self):
        for tier in (0, 4, "1", 1.0, True, None):
            code, out = self.validate(rule={**RULE, "tier": tier})
            self.assertEqual(code, 1, tier)
            self.assertIn(f"(com.example.bloat): invalid tier {tier!r} (must be 1, 2 or 3)", out)

    def test_a_protected_package_cannot_also_be_a_rule(self):
        code, out = self.validate(rule={**RULE, "package": PROTECTED["package"]})
        self.assertEqual(code, 1)
        self.assertIn("DUPLICATE: com.example.core also in ", out)
        self.assertIn("SAFETY COLLISION: com.example.core in universal-safe-to-remove.json", out)
        # A package on the list the engine loaded from the checked-in file; the folder under test does not protect it.
        package = next(iter(validate_rules.HARDCRITICAL_PACKAGES))
        code, out = self.validate(rule={**RULE, "package": package})
        self.assertEqual(code, 1)
        self.assertIn(f"HARDCRITICAL COLLISION: {package} in universal-safe-to-remove.json", out)

    def test_a_rule_needs_one_of_the_six_categories(self):
        for category in ("bloatware", "optional_feature", "telemetry", "carrier", "adware", "voice_assistant"):
            code, out = self.validate(rule={**RULE, "category": category})
            self.assertEqual(code, 0, out)
        for category in ("telemetery", "Telemetry", "framework_core", "", 7, ["telemetry"], None):
            code, out = self.validate(rule={**RULE, "category": category})
            self.assertEqual(code, 1, category)
            self.assertIn(f"(com.example.bloat): invalid category {category!r}", out)
        code, out = self.validate(rule={key: value for key, value in RULE.items() if key != "category"})
        self.assertEqual(code, 1)
        self.assertIn("(com.example.bloat): invalid category None", out)

    def test_name_and_description_are_printable_text(self):
        # The scan, the plan and the site show both as they are. A description is required, a name is not.
        for field in ("name", "description"):
            for value in ("", "  ", 5, None, ["Bloat"], "Bloat\x1b[2J", "two\nlines"):
                for code, out in (self.validate(protected={**PROTECTED, field: value}), self.validate(rule={**RULE, field: value})):
                    self.assertEqual(code, 1, (field, value))
                    self.assertIn(f"'{field}' must be printable text on one line", out)
        code, out = self.validate(rule={key: value for key, value in RULE.items() if key != "name"})
        self.assertEqual(code, 0, out)
        code, out = self.validate(rule={key: value for key, value in RULE.items() if key != "description"})
        self.assertEqual(code, 1)
        self.assertIn("(com.example.bloat): 'description' must be printable text on one line", out)

    def test_recommended_action_is_one_that_the_file_can_hold(self):
        # A rule recommends a disable or an uninstall, a protected entry neither. The field is optional: RULE and PROTECTED have none.
        for action in ("disable", "uninstall"):
            code, out = self.validate(rule={**RULE, "recommended_action": action})
            self.assertEqual(code, 0, out)
        code, out = self.validate(protected={**PROTECTED, "recommended_action": "never"})
        self.assertEqual(code, 0, out)
        for action in ("delete", "Disable", "never", "", 1, None, ["disable"]):
            code, out = self.validate(rule={**RULE, "recommended_action": action})
            self.assertEqual(code, 1, action)
            self.assertIn(f"(com.example.bloat): invalid recommended_action {action!r} (must be disable or uninstall)", out)
        for action in ("disable", "uninstall", "delete", None):
            code, out = self.validate(protected={**PROTECTED, "recommended_action": action})
            self.assertEqual(code, 1, action)
            self.assertIn(f"(com.example.core): invalid recommended_action {action!r} (must be never)", out)

    def test_safe_to_remove_is_true_or_false(self):
        # The web dataset reads any text as true: "no" and "false" too.
        for value in (True, False):
            for code, out in (self.validate(protected={**PROTECTED, "safe_to_remove": value}), self.validate(rule={**RULE, "safe_to_remove": value})):
                self.assertEqual(code, 0, out)
        for value in ("yes", "no", "false", "", 1, 0, None, [True]):
            for code, out in (self.validate(protected={**PROTECTED, "safe_to_remove": value}), self.validate(rule={**RULE, "safe_to_remove": value})):
                self.assertEqual(code, 1, value)
                self.assertIn("'safe_to_remove' must be true or false", out)


class TestDatasetGenerator(unittest.TestCase):
    def test_breaks_and_setup_reach_the_dataset(self):
        files = {
            "xiaomi.json": {"manufacturer": "Xiaomi", "setup": ["Turn on USB debugging (Security settings)."],
                            "rules": [{"package": "com.a", "tier": 2, "breaks": "Notes stop syncing."},
                                      {"package": "com.b", "tier": 1}]},
            "motorola.json": {"manufacturer": "Motorola", "rules": [{"package": "com.c", "tier": 1}]},
        }
        with tempfile.TemporaryDirectory() as tmp:
            for name, data in files.items():
                Path(tmp, name).write_text(json.dumps(data), encoding="utf-8")
            with patch.object(generate_rules_dataset, "RULES_DIR", tmp):
                rules, setup = generate_rules_dataset.load_rules()
        self.assertEqual(setup, {"xiaomi": ["Turn on USB debugging (Security settings)."]})
        self.assertEqual([rule["breaks"] for rule in rules], ["Notes stop syncing.", "", ""])

    def test_the_documents_are_written_only_with_the_docs_switch(self):
        left = ["README.md: the pattern Rules-(\\d+)%20Packages matches 0 times, not once"]
        with tempfile.TemporaryDirectory() as tmp, patch.object(generate_rules_dataset, "DATASET_PATH", str(Path(tmp, "rules-dataset.json"))), \
                patch.object(generate_rules_dataset, "write_docs", return_value=left) as write_docs, \
                patch.object(logging.getLogger(), "handlers", []) as handlers, \
                patch("sys.stdout", io.StringIO()), patch("sys.stderr", io.StringIO()) as err:
            self.assertEqual(generate_rules_dataset.main([]), 0)
            write_docs.assert_not_called()
            # A place that was left as it is fails the run, so that nobody takes the documents for written.
            self.assertEqual(generate_rules_dataset.main(["--docs"]), 1)
            # main() hands write_docs() every rule, once. The lengths are compared: two lists of rules would bury the failure message.
            self.assertEqual([len(call.args[0]) for call in write_docs.call_args_list], [len(generate_rules_dataset.load_rules()[0])])
            self.assertEqual(err.getvalue().splitlines()[0], left[0])
            write_docs.return_value = []
            self.assertEqual(generate_rules_dataset.main(["--docs"]), 0)
            # A handler that main() puts on the root logger stays there and takes the logged warnings of the later tests off stderr.
            self.assertEqual(handlers, [])


COUNT_DOCS = ("README.md", "web/public/llms.txt", "web/public/llms-full.txt", "web/public/pricing.md")


class TestDocsSwitch(unittest.TestCase):
    """The generator's `--docs` on a copy of the documents that quote rule counts, with the checked-in rules."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for doc in COUNT_DOCS:
            (self.root / doc).parent.mkdir(parents=True, exist_ok=True)
            (self.root / doc).write_bytes((TEST_DIR.parents[1] / doc).read_bytes())
        self.rules, _setup = generate_rules_dataset.load_rules()

    def documents(self):
        return {doc: (self.root / doc).read_bytes() for doc in COUNT_DOCS}

    def changed(self, since):
        """The documents of the copy whose bytes differ from `since`. Their names, not their texts: unittest takes
        minutes to work out how two long texts differ."""
        return [doc for doc, text in self.documents().items() if text != since[doc]]

    def write(self, rules):
        """(the places left as they are, the output) of a write of the counts of `rules` into the copy."""
        with patch("sys.stdout", io.StringIO()) as out:
            return generate_rules_dataset.write_docs(rules, self.root), out.getvalue()

    def test_a_wrong_count_is_rewritten_and_a_right_document_stays_as_it_is(self):
        right = self.documents()
        self.assertEqual(self.write(self.rules), ([], ""), "The documents do not hold the counts as the generator writes them. "
                                                           "Run `python cli/generate_rules_dataset.py --docs`.")
        self.assertEqual(self.changed(right), [])
        # Twice the rules: every place that states a count of rules now has to state twice that count.
        self.assertEqual(self.write(self.rules * 2), ([], "".join(f"Wrote the rule counts to {doc}\n" for doc in COUNT_DOCS)))
        tables, doubled = generate_rules_dataset, self.documents()
        places = [("README.md", tables.BADGE.pattern, None), *((doc, pattern, 0 if tier_first else 1) for doc, pattern, tier_first in tables.TIER_COUNTS),
                  *((doc, pattern, None) for doc, pattern, _counted in tables.SUMS), *((doc, pattern, 0) for doc, pattern in tables.FILE_ROWS)]
        for doc, pattern, name in places:  # name: the group that holds the tier or the rule file, which stays as it is
            stated, written = ([match.groups() for match in re.finditer(pattern, texts[doc].decode("utf-8"), re.MULTILINE)] for texts in (right, doubled))
            twice = [tuple(text if group == name else re.sub(r"\d+", lambda count: str(2 * int(count.group())), text) for group, text in enumerate(found))
                     for found in stated]
            self.assertEqual(written, twice, f"{doc}: the place of the pattern {pattern} does not state twice each count")
        # One rule file less: the rows of the files are left, the number of rule files is written.
        files = sorted({rule["sourceFile"] for rule in self.rules})[1:]
        self.write([rule for rule in self.rules if rule["sourceFile"] in files])
        for doc, pattern in tables.FILE_TOTALS:
            self.assertEqual(re.findall(pattern, (self.root / doc).read_text(encoding="utf-8")), [str(len(files))])
        self.write(self.rules)
        self.assertEqual(self.changed(right), [])

    def test_a_place_that_does_not_state_each_count_once_is_left_as_it_is(self):
        # A number written into a second badge, or into the row of another file, would be a wrong number in the document.
        readme, reference = self.root / "README.md", self.root / "web/public/llms-full.txt"
        row = generate_rules_dataset.FILE_ROWS[1][1]
        files = sorted({rule["sourceFile"] for rule in self.rules})
        with open(readme, "a", encoding="utf-8", newline="\n") as fh:
            fh.write("Rules-1%20Packages\n")
        badges = generate_rules_dataset.BADGE.findall(readme.read_text(encoding="utf-8"))
        rows = [line for line in reference.read_text(encoding="utf-8").splitlines(keepends=True) if "`motorola.json`" not in line]
        reference.write_text("".join(rows), encoding="utf-8", newline="\n")
        left, _out = self.write(self.rules * 2)
        found = ", ".join(name for name in files if name != "motorola.json")
        self.assertEqual(left, [f"README.md: the pattern {generate_rules_dataset.BADGE.pattern} matches 2 times, not once",
                                f"web/public/llms-full.txt: the pattern {row} matches for {found}, not once for each of {', '.join(files)}"])
        written = readme.read_text(encoding="utf-8")
        self.assertEqual(generate_rules_dataset.BADGE.findall(written), badges)
        self.assertIn(f"**Total:** {2 * len(self.rules)} unique packages", written)  # the other places of the document are written
        self.assertEqual([line for line in reference.read_text(encoding="utf-8").splitlines(keepends=True) if re.match(row, line)],
                         [line for line in rows if re.match(row, line)])


if __name__ == "__main__":
    unittest.main()
