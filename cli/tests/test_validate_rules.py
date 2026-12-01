"""
AI-Phone-Debloater — Tests for the rule validation script
"""

import io
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

TEST_DIR = Path(__file__).resolve().parent
if str(TEST_DIR) not in sys.path:
    sys.path.insert(0, str(TEST_DIR))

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


class TestRepositoryRules(unittest.TestCase):
    def test_checked_in_rules_are_valid(self):
        with patch("sys.stdout", io.StringIO()) as out:
            self.assertEqual(validate_rules.main(), 0, out.getvalue())


if __name__ == "__main__":
    unittest.main()
