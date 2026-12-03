"""
AI-Phone-Debloater — Tests for what the engine and the bridge share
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
@4
"""


class TestInUsePackages(unittest.TestCase):
    def test_roles_are_read_from_one_shell_call(self):
        calls = []
        found = safety.in_use_packages(lambda cmd: (calls.append(cmd), (0, PHONE, ""))[1], user=10)
        self.assertEqual(found, {"com.sec.android.app.launcher": "home screen", "com.samsung.android.honeyboard": "keyboard",
                                 "com.samsung.android.dialer": "phone app", "com.google.android.apps.messaging": "SMS app"})
        # One call. The four commands, their order and the "@N" lines are a contract: the web app sends the same script.
        # The last line it prints is "@4": an answer without that line was cut off.
        self.assertEqual(calls, [(
            "echo @0; cmd package resolve-activity --brief --user 10 -a android.intent.action.MAIN -c android.intent.category.HOME 2>&1; "
            "echo @1; settings --user 10 get secure default_input_method 2>&1; "
            "echo @2; telecom get-default-dialer 2>&1; "
            "echo @3; settings --user 10 get secure sms_default_application 2>&1; "
            "echo @4")])

    def test_first_role_wins_when_one_app_holds_two(self):
        out = "@2\ncom.google.android.dialer\n@3\ncom.google.android.dialer\n@4\n"
        self.assertEqual(safety.in_use_packages(lambda _cmd: (0, out, "")), {"com.google.android.dialer": "phone app"})

    def test_one_failed_query_protects_nothing_for_its_role(self):
        # A phone without the "cmd" command, and a tablet without a phone or SMS app: the keyboard is still protected.
        # "@4" ends the answer: it is the first number past the last role, so what follows it belongs to no role.
        some = "@0\n/system/bin/sh: cmd: not found\n@1\ncom.example.ime/.Service\n@2\n@3\nnull\n@4\ncom.ignored.marker\n"
        self.assertEqual(safety.in_use_packages(lambda _cmd: (1, some, "")), {"com.example.ime": "keyboard"})

    def test_answer_that_names_no_app_at_all_is_none(self):
        # Every phone in use has a keyboard at least, so four queries without one app are four failed queries.
        for out in ("@0\n@1\n@2\n@3\n@4\n",
                    "@0\n/system/bin/sh: cmd: not found\n@1\nnull\n@2\n@3\nnull\n@4\n",
                    "@0\nerror\n@1\nerror\n@2\nerror\n@3\nerror\n@4\ncom.ignored.marker\n"):
            self.assertIsNone(safety.in_use_packages(lambda _cmd, out=out: (0, out, "")), out)

    def test_marker_number_too_long_for_int_is_past_the_last_role_too(self):
        # int() refuses a string of more than 4300 digits, and nothing a phone prints may make the parser raise.
        out = "@0\ncom.example.launcher/.Home\n@" + "9" * 5000 + "\ncom.ignored.marker\n@4\n"
        self.assertEqual(safety.in_use_packages(lambda _cmd: (0, out, "")), {"com.example.launcher": "home screen"})

    def test_no_answer_at_all_is_none_and_never_raises(self):
        # Without the "@4" line the script did not run to its end: that is no answer, not "nothing is in use".
        # Such a line holds nothing else, so text that only starts like one is no sign of the script either.
        for rc, out, err in ((0, "", ""), (1, "", "error: closed"), (0, "com.sec.android.app.launcher/.Home\n@4: not found\n", "")):
            self.assertIsNone(safety.in_use_packages(lambda _cmd, answer=(rc, out, err): answer), (rc, out, err))

        def broken(_cmd):
            raise RuntimeError("device offline")
        self.assertIsNone(safety.in_use_packages(broken))

    def test_answer_that_was_cut_off_is_none(self):
        # The keyboard, phone app and SMS app of an answer that ends after the home screen are not known.
        lines = PHONE.splitlines(keepends=True)
        for cut in range(len(lines)):
            out = "".join(lines[:cut])
            self.assertIsNone(safety.in_use_packages(lambda _cmd, out=out: (0, out, "")), cut)
        self.assertEqual(len(safety.in_use_packages(lambda _cmd: (0, PHONE, ""))), 4)

    def test_only_whole_words_that_look_like_a_package_count(self):
        out = "@1\njava.lang.SecurityException: Permission denial for com.example.ime/.Service\n@3\nUnknown command: x.y, z\n@4\n"
        self.assertEqual(safety.in_use_packages(lambda _cmd: (0, out, "")), {"com.example.ime": "keyboard"})


class TestWebAppCopy(unittest.TestCase):
    """The web app applies the same guards over WebUSB, in TypeScript, so it has its own copy of the texts and of
    the in-use question. Its source must hold each of them as the command-line tool and the bridge have it."""

    NO_ANSWER = "Could not ask the phone which apps are in use (home screen, keyboard, phone app, SMS app). Nothing was changed."

    def test_web_app_has_the_same_texts_and_asks_the_same_question(self):
        root = TEST_DIR.parents[1]
        page = (root / "web" / "src" / "lib" / "webadb.ts").read_text(encoding="utf-8")
        engine = (CLI_SRC / "debloat_engine.py").read_text(encoding="utf-8")
        bridge = (CLI_SRC / "bridge_server.py").read_text(encoding="utf-8")
        not_attempted = "Not attempted: the run stopped."
        self.assertIn(self.NO_ANSWER, engine)
        self.assertIn(not_attempted, bridge)
        wanted = [safety.NOT_SYSTEM_APP, safety.NO_INSTALL_EXISTING, safety.UNINSTALL_REFUSED, self.NO_ANSWER, not_attempted,
                  f"Number(device?.sdkVersion || NaN) < {safety._INSTALL_EXISTING_SDK};",  # the release that refuses every uninstall
                  # The question: each role with its query for user 0, a marker before each and one after the last.
                  *(f"['{role}', '{query.format(user=0)}']" for role, query in safety._IN_USE_QUERIES),
                  "`echo @${index}; ${query} 2>&1`).join('; ') + `; echo @${IN_USE_QUERIES.length}`",
                  # The rule for its answer: which words are packages; without the last marker, or without one app, it is no answer.
                  "/^" + safety._PACKAGE_RE.pattern.replace("(?:", "(") + "$/",
                  "complete ||= index === IN_USE_QUERIES.length;", "return complete && found.size > 0 ? found : null;",
                  # The answer that ends a run, and the two sentences safety.py builds: for an app in use and for a phone that is gone.
                  f"/{safety._UNINSTALL_REFUSED_RE.pattern}/i",
                  "`" + safety.protected_reason("p", "disable", {"p": "${role}"}, (), "") + "`",
                  "'" + safety.stop_reason("", lambda: (False, "")) + "'"]
        for text in wanted:
            self.assertIn(text, page)

    def test_web_app_applies_the_guards(self):
        """No test runs the TypeScript. These lines of its source are the guards, in the order safety.py has them:
        a change to one of them must be a decision, so it has to be made here too."""
        web = TEST_DIR.parents[1] / "web" / "src"
        source = " ".join((web / "lib" / "webadb.ts").read_text(encoding="utf-8").split()
                          + (web / "pages" / "app.astro").read_text(encoding="utf-8").split())
        for line in (
            # WebUSB client: the questions before a change and the end of a run without an answer, the reasons and
            # their order, the skip, the critical packages, the early stop.
            "if (action !== 'enable') { inUse = await this.run(IN_USE_SCRIPT).then((res) => parseInUse(res.output), () => null);",
            f"if (!inUse) {{ throw new Error('{self.NO_ANSWER}'); }}",
            "system = new Set(await this.listSystemPackages());",
            "const tooOld = action === 'uninstall' && noInstallExisting(this.currentDevice);",
            "const reason = role ? `In use as the phone's ${role}.` : system && !system.has(pkg) ? NOT_SYSTEM_APP : tooOld ? NO_INSTALL_EXISTING : '';",
            "this.pmList('pm list packages -s -u --user 0')",
            "if (system.size === 0) throw new Error('Nothing was changed: the phone did not say which apps are system apps.');",
            "if (reason) { results.push({ package: pkg, status: 'skipped_protected', output: reason });",
            "} else if (stopped || signal?.aborted) {",
            "if ((action === 'disable' || action === 'uninstall') && CRITICAL_PACKAGES.has(pkg)) {",
            "if (result.status === 'failed' && /only root can delete system app/i.test(result.output)) stopped = UNINSTALL_REFUSED;",
            # Its commands. A release without install-existing gets `pm enable` alone.
            "action === 'disable' ? `pm disable-user --user 0 ${pkg}` : `pm uninstall -k --user 0 ${pkg}`",
            "if (!noInstallExisting(this.currentDevice)) steps.push(await this.run(`cmd package install-existing --user 0 ${pkg}`));",
            "if (enable) steps.push(await this.run(`pm enable --user 0 ${pkg}`));",
            # The page: no change through a bridge that applies no guards, no Uninstall on such a release or of a
            # package that is no system app, no /restore call on such a release, and no result for a package that
            # gets no command.
            "return transport === 'bridge' && !session.has('execute.guards')",
            "if (noInstallExisting(device)) return NO_INSTALL_EXISTING;",
            "return uninstallOff() || (systemApps?.has(pkg) ? '' : NOT_SYSTEM_APP);",
            "if (action !== 'enable' || noInstallExisting(device)) {",
            "const packages = noInstallExisting(device) ? named.filter((pkg) => !before.has(pkg)) : named;",
            # The page: an answer to the confirmation is for the packages that the dialog showed. A request for a
            # run is dropped while a confirmation waits for its answer, or for the `close` event that acts on it.
            "if (busy || pending || phoneTrouble() || !device || chosen.length === 0) return;",
            # The page: a click that a pointer made in the first half second after the confirmation opened is not
            # an answer to it. That is the second click of a fast double-click on a row button. The focus goes
            # back to Cancel, so that Enter does not confirm either.
            "if (event.detail > 0 && event.timeStamp - confirmOpened < 500) { event.preventDefault(); confirmDialog.querySelector<HTMLElement>('[autofocus]')?.focus(); }",
        ):
            self.assertIn(line, source)


class TestProtectedReason(unittest.TestCase):
    IN_USE = {"com.launcher": "home screen"}  # noqa: RUF012 - read only

    def test_in_use_app_is_protected_from_disable_and_uninstall(self):
        for action in ("disable", "uninstall"):
            self.assertEqual(safety.protected_reason("com.launcher", action, self.IN_USE, {"com.launcher"}, "34"),
                             "In use as the phone's home screen.")
        # Also when it is no system app: the other reason would advise a freeze, which is refused as well.
        self.assertEqual(safety.protected_reason("com.launcher", "uninstall", self.IN_USE, set(), "34"), "In use as the phone's home screen.")

    def test_only_system_apps_may_be_uninstalled(self):
        self.assertEqual(safety.protected_reason("com.user.app", "uninstall", {}, {"com.system.app"}, "34"), safety.NOT_SYSTEM_APP)
        self.assertIsNone(safety.protected_reason("com.system.app", "uninstall", {}, {"com.system.app"}, "34"))
        self.assertIsNone(safety.protected_reason("com.user.app", "disable", {}, set(), "34"))  # a disable can always be undone

    def test_no_uninstall_on_a_release_that_cannot_put_the_app_back(self):
        """install-existing came with Android 8.0 (SDK 26): before it, an uninstall for the user cannot be undone with adb."""
        system = {"com.system.app"}
        for sdk in ("21", "25", "25\n"):
            self.assertEqual(safety.protected_reason("com.system.app", "uninstall", {}, system, sdk), safety.NO_INSTALL_EXISTING)
            self.assertIsNone(safety.protected_reason("com.system.app", "disable", {}, system, sdk))  # a disable is undone by `pm enable`
        # The reasons that are about the package itself come first, on an old phone too.
        self.assertEqual(safety.protected_reason("com.launcher", "uninstall", self.IN_USE, {"com.launcher"}, "25"), "In use as the phone's home screen.")
        self.assertEqual(safety.protected_reason("com.user.app", "uninstall", {}, system, "25"), safety.NOT_SYSTEM_APP)
        # A phone that names no release is not known to be an old one.
        for sdk in ("26", "34", "", "unknown", "Success", "9" * 5000):
            self.assertIsNone(safety.protected_reason("com.system.app", "uninstall", {}, system, sdk), sdk[:10])


class TestStopReason(unittest.TestCase):
    def test_refused_uninstall_stops_without_asking_the_phone(self):
        def unreachable():
            raise AssertionError("must not be asked")
        for message in ("Failure [only root can delete system app for a particular user]", "FAILURE [ONLY ROOT CAN DELETE SYSTEM APP]"):
            self.assertEqual(safety.stop_reason(message, unreachable), safety.UNINSTALL_REFUSED)

    def test_other_failures_stop_only_when_the_phone_is_gone(self):
        self.assertIsNone(safety.stop_reason("Failure [not installed for 0]", lambda: (True, "")))
        self.assertEqual(safety.stop_reason("error: closed", lambda: (False, "offline")), "The phone is no longer reachable (offline).")
        self.assertEqual(safety.stop_reason("error: closed", lambda: (False, "")), "The phone is no longer reachable.")


class TestCommandResult(unittest.TestCase):
    def test_success_needs_exit_code_0_and_no_failure_word(self):
        self.assertTrue(safety.pm_succeeded(0, "Success\n", ""))
        self.assertFalse(safety.pm_succeeded(1, "Success\n", ""))
        self.assertFalse(safety.pm_succeeded(0, "Failure [DELETE_FAILED_INTERNAL_ERROR]\n", ""))  # pm can exit 0 and still fail
        # Each word that marks a failure on its own, in any case, on either stream.
        for said in ("Failure", "error: closed", "java.lang.IllegalStateException", "Unknown package: com.example.gone", "not installed for 0"):
            self.assertFalse(safety.pm_succeeded(0, said.upper(), ""), said)
            self.assertFalse(safety.pm_succeeded(0, "", said), said)
        # A failure word inside the package's own name is not a failure.
        said = "Package com.example.exception new state: disabled-user\n"
        self.assertTrue(safety.pm_succeeded(0, said, "", "com.example.exception"))
        self.assertFalse(safety.pm_succeeded(0, said, ""))

    def test_failure_text_holds_both_streams_stderr_first(self):
        self.assertEqual(safety.failure_text(1, "Failure [x]\n", "WARNING: linker: libfoo.so has text relocations\n"),
                         "WARNING: linker: libfoo.so has text relocations\nFailure [x]")
        self.assertEqual(safety.failure_text(1, "Failure [x]\n", " \n"), "Failure [x]")
        self.assertEqual(safety.failure_text(1, "", "error: closed\n"), "error: closed")
        self.assertEqual(safety.failure_text(255, "\n", ""), "exit 255")


class TestRunEach(unittest.TestCase):
    """The batch loop of the engine and the bridge. A step answers (ok, message, its own reason to stop or None)."""

    @staticmethod
    def never_asked():
        raise AssertionError("the phone must not be asked")

    def test_every_package_is_tried_in_order_and_one_failure_does_not_end_the_batch(self):
        answers = {"com.a": (True, "done", None), "com.b": (False, "Failure [x]", None), "com.c": (True, "done", None)}
        asked = []
        result = safety.run_each(list(answers), answers.get, lambda: (asked.append("phone"), (True, ""))[1])
        self.assertEqual(result, ([("com.a", True, "done"), ("com.b", False, "Failure [x]"), ("com.c", True, "done")], [], None))
        self.assertEqual(asked, ["phone"])  # only after the failure
        self.assertEqual(safety.run_each([], answers.get, self.never_asked), ([], [], None))

    def test_refused_uninstall_ends_the_batch_and_the_rest_is_not_tried(self):
        refusal = "Failure [only root can delete system app for a particular user]"
        tried = []
        result = safety.run_each(["com.a", "com.b", "com.c"], lambda pkg: (tried.append(pkg), (False, refusal, None))[1], self.never_asked)
        self.assertEqual(result, ([("com.a", False, refusal)], ["com.b", "com.c"], safety.UNINSTALL_REFUSED))
        self.assertEqual(tried, ["com.a"])

    def test_lost_phone_ends_the_batch(self):
        answers = {"com.a": (True, "done", None), "com.b": (False, "error: closed", None)}
        result = safety.run_each(["com.a", "com.b", "com.c"], answers.get, lambda: (False, "offline"))
        self.assertEqual(result, ([("com.a", True, "done"), ("com.b", False, "error: closed")], ["com.c"],
                                  "The phone is no longer reachable (offline)."))

    def test_a_step_can_end_the_batch_with_its_own_reason(self):
        # The engine's Ctrl+C: the step knows why, so the phone is not asked.
        interrupted = safety.run_each(["com.a", "com.b"], lambda _pkg: (False, "interrupted", "Interrupted with Ctrl+C."), self.never_asked)
        self.assertEqual(interrupted, ([("com.a", False, "interrupted")], ["com.b"], "Interrupted with Ctrl+C."))
        after_success = safety.run_each(["com.a", "com.b"], lambda _pkg: (True, "done", "Stopped by the user."), self.never_asked)
        self.assertEqual(after_success, ([("com.a", True, "done")], ["com.b"], "Stopped by the user."))


if __name__ == "__main__":
    unittest.main()
