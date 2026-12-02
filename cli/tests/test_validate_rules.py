"""
AI-Phone-Debloater — Tests for the rule validation script and the web dataset generator
"""

import io
import json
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
        self.assertEqual(validate_rules.breaks_problem({"tier": 2, "breaks": "x" * limit}), "")
        self.assertIn(f"at most {limit}", validate_rules.breaks_problem({"tier": 2, "breaks": "x" * (limit + 1)}))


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


if __name__ == "__main__":
    unittest.main()
