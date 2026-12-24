"""
AI-Phone-Debloater — The cases that the command-line tool and the web app must answer alike

safety_cases.json holds them. This file runs them against cli/src/safety.py, and web/tests/guards.test.ts runs the
same table against the TypeScript copy of these rules (web/src/lib/guards.ts).
"""

import json
import sys
import unittest
from pathlib import Path

TEST_DIR = Path(__file__).resolve().parent
CLI_SRC = TEST_DIR.parent / "src"
if str(CLI_SRC) not in sys.path:
    sys.path.insert(0, str(CLI_SRC))

import safety

CASES = json.loads((TEST_DIR / "safety_cases.json").read_text(encoding="utf-8"))
# Each section of cases: the key that holds the answer of both sides.
ANSWERS = {"pm": "succeeded", "in_use": "apps", "stop": "stop"}


def expected(case, section):
    """The answer of this side: the one for both sides, or "cli" in a case that the two sides answer differently."""
    return case["cli"] if "differs" in case else case[ANSWERS[section]]


class TestSharedCases(unittest.TestCase):
    def test_table_holds_the_sections_that_this_file_runs(self):
        # A new section must be run by both test files: this one fails until it is named here.
        self.assertEqual(set(CASES), {"about", "in_use_script", *ANSWERS})

    def test_case_that_differs_holds_two_answers_that_are_not_the_same(self):
        # Once both sides answer alike, the case states one answer again.
        for section, answer in ANSWERS.items():
            for case in CASES[section]:
                if "differs" in case:
                    self.assertNotIn(answer, case, case["name"])
                    self.assertNotEqual(case["cli"], case["web"], case["name"])

    def test_pm_succeeded(self):
        for case in CASES["pm"]:
            with self.subTest(case["name"]):
                rc = 0 if case["exit"] is None else case["exit"]  # adb reports 0 for a phone that has no exit codes
                for out, err in ((case["output"], ""), ("", case["output"])):  # the same on either stream
                    self.assertIs(safety.pm_succeeded(rc, out, err, case["package"]), expected(case, "pm"))

    def test_in_use_packages(self):
        for case in CASES["in_use"]:
            with self.subTest(case["name"]):
                asked = []
                found = safety.in_use_packages(lambda command, case=case, asked=asked: (asked.append(command), (0, case["output"], ""))[1])
                self.assertEqual(found, expected(case, "in_use"))
                self.assertEqual(asked, [CASES["in_use_script"]])

    def test_stop_reason(self):
        for case in CASES["stop"]:
            with self.subTest(case["name"]):
                self.assertEqual(safety.stop_reason(case["message"], lambda case=case: (case["reachable"], "")), expected(case, "stop"))


if __name__ == "__main__":
    unittest.main()
