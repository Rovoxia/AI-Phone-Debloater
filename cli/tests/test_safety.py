"""
AI-Phone-Debloater — Tests for the checks the engine and the bridge share
"""

import sys
import unittest
from pathlib import Path

TEST_DIR = Path(__file__).resolve().parent
CLI_SRC = TEST_DIR.parent / "src"
if str(CLI_SRC) not in sys.path:
    sys.path.insert(0, str(CLI_SRC))

import safety

PHONE = """@0
priority=0 preferredOrder=0 match=0x108000 specificIndex=-1 isDefault=true
com.sec.android.app.launcher/.activities.LauncherActivity
@1
com.samsung.android.honeyboard/.service.HoneyBoardService
@2
com.samsung.android.dialer
@3
com.google.android.apps.messaging
"""


class TestInUsePackages(unittest.TestCase):
    def test_roles_are_read_from_one_shell_call(self):
        calls = []
        found = safety.in_use_packages(lambda cmd: (calls.append(cmd), (0, PHONE, ""))[1], user=10)
        self.assertEqual(found, {"com.sec.android.app.launcher": "home screen", "com.samsung.android.honeyboard": "keyboard",
                                 "com.samsung.android.dialer": "phone app", "com.google.android.apps.messaging": "SMS app"})
        self.assertEqual(len(calls), 1)
        self.assertIn("--user 10 ", calls[0])
        self.assertNotIn("{user}", calls[0])

    def test_first_role_wins_when_one_app_holds_two(self):
        out = "@2\ncom.google.android.dialer\n@3\ncom.google.android.dialer\n"
        self.assertEqual(safety.in_use_packages(lambda _cmd: (0, out, "")), {"com.google.android.dialer": "phone app"})

    def test_failed_queries_protect_nothing_and_never_raise(self):
        errors = "@0\n/system/bin/sh: cmd: not found\n@1\nnull\n@2\n@3\nnull\n@9\ncom.ignored.marker\n"
        self.assertEqual(safety.in_use_packages(lambda _cmd: (1, errors, "")), {})
        self.assertEqual(safety.in_use_packages(lambda _cmd: (0, "", "")), {})

        def broken(_cmd):
            raise RuntimeError("device offline")
        self.assertEqual(safety.in_use_packages(broken), {})

    def test_only_whole_words_that_look_like_a_package_count(self):
        out = "@1\njava.lang.SecurityException: Permission denial for com.example.ime/.Service\n@3\nUnknown command: x.y, z\n"
        self.assertEqual(safety.in_use_packages(lambda _cmd: (0, out, "")), {"com.example.ime": "keyboard"})


class TestProtectedReason(unittest.TestCase):
    IN_USE = {"com.launcher": "home screen"}  # noqa: RUF012 - read only

    def test_in_use_app_is_protected_from_disable_and_uninstall(self):
        for action in ("disable", "uninstall"):
            self.assertEqual(safety.protected_reason("com.launcher", action, self.IN_USE, {"com.launcher"}),
                             "In use as the phone's home screen.")

    def test_only_preinstalled_packages_may_be_uninstalled(self):
        self.assertEqual(safety.protected_reason("com.user.app", "uninstall", {}, {"com.system.app"}), safety.NOT_PREINSTALLED)
        self.assertIsNone(safety.protected_reason("com.system.app", "uninstall", {}, {"com.system.app"}))
        self.assertIsNone(safety.protected_reason("com.user.app", "disable", {}, set()))  # a disable can always be undone


class TestStopReason(unittest.TestCase):
    def test_refused_uninstall_stops_without_asking_the_phone(self):
        def unreachable():
            raise AssertionError("must not be asked")
        message = "Failure [only root can delete system app for a particular user]"
        self.assertEqual(safety.stop_reason(message, unreachable), safety.UNINSTALL_REFUSED)

    def test_other_failures_stop_only_when_the_phone_is_gone(self):
        self.assertIsNone(safety.stop_reason("Failure [not installed for 0]", lambda: (True, "")))
        self.assertEqual(safety.stop_reason("error: closed", lambda: (False, "offline")), "The phone is no longer reachable (offline).")
        self.assertEqual(safety.stop_reason("error: closed", lambda: (False, "")), "The phone is no longer reachable.")


if __name__ == "__main__":
    unittest.main()
