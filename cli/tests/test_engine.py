#!/usr/bin/env python3
"""
AI-Phone-Debloater — Engine tests (no device: adb and the connection layer are mocked)
"""

import csv
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

TEST_DIR = Path(__file__).resolve().parent
CLI_SRC = TEST_DIR.parent / "src"
if str(CLI_SRC) not in sys.path:
    sys.path.insert(0, str(CLI_SRC))

import debloat_engine as eng
import safety

BLOAT = "com.example.bloat"        # tier 1 rule, app name "Example Bloat"
NORULE = "com.example.norule"      # installed, no rule
CRITICAL = "com.example.critical"  # on the critical list
INSTALLED = (BLOAT, NORULE, CRITICAL)


def write_json(path: Path, data) -> None:
    path.write_text(json.dumps(data), encoding="utf-8")


class EngineTestCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.adb_file = self.tmp / "bin" / ("adb.exe" if os.name == "nt" else "adb")
        self.adb_file.parent.mkdir()
        self.adb_file.write_text("", encoding="utf-8")
        self.adb_file.chmod(0o755)
        rules = self.tmp / "rules"
        rules.mkdir()
        write_json(rules / "critical-do-not-touch.json", {"rules": [{"package": CRITICAL, "name": "Core", "description": "core"}]})
        write_json(rules / "universal-safe-to-remove.json",
                   {"rules": [{"package": BLOAT, "name": "Example Bloat", "tier": 1, "category": "adware", "description": "bloat",
                               "breaks": "You lose the example."},
                              {"package": "com.example.absent", "name": "Not On This Phone", "tier": 1, "category": "telemetry"}]})
        self.rules_dir = rules
        self.backups = self.tmp / "backups"
        self.commands: list[str] = []
        self.pm_lists: dict[str, tuple[str, ...]] = {}  # "pm list packages" flag ("-d", "-e", "-u", "-s", "" for none) -> output
        # Part of a command line -> its answer: (rc, stdout, stderr), an exception to raise, or a list of those used in turn.
        self.answers: dict = {}
        # The same output wherever the tests run: typed picker commands and no colour codes, also in a terminal.
        for p in (patch.dict(os.environ, {"AI_PHONE_DEBLOATER_PICKER": "line"}), patch.object(eng, "USE_COLOR", False)):
            p.start()
            self.addCleanup(p.stop)
        for target in ("ConnectionManager", "ConnectionUI"):
            p = patch.object(eng, target, MagicMock())
            p.start()
            self.addCleanup(p.stop)
        p = patch.object(eng, "run_cmd", self.fake_run_cmd)
        p.start()
        self.addCleanup(p.stop)

    def fake_run_cmd(self, cmd, timeout=30.0, **_kwargs):
        line = " ".join(cmd[1:])
        self.commands.append(line)
        if "pm list packages" in line:
            flag = next((f for f in ("-d", "-e", "-u", "-s") if f in line.split()), "")
            return 0, "".join(f"package:{name}\n" for name in self.pm_lists.get(flag, INSTALLED)), ""
        for part, answer in self.answers.items():
            if part in line:
                if isinstance(answer, list): answer = answer.pop(0) if len(answer) > 1 else answer[0]
                if isinstance(answer, BaseException): raise answer
                return answer
        if "resolve-activity" in line:  # the in-use question; this phone has no app in any of the four roles
            return 0, "@0\n@1\n@2\n@3\n", ""
        return 0, "Success", ""

    def make_engine(self, **kwargs):
        kwargs.setdefault("quiet", True)
        engine = eng.DebloatEngine(adb_path=str(self.adb_file), rules_dir=self.rules_dir, backups_dir=self.backups,
                                   assume_yes=True, **kwargs)
        engine.connection_mgr.validate_active_device.return_value = (True, "")
        engine.device.model = "TestPhone"
        engine.device.serial = "SERIAL1"
        engine._connected = True
        return engine

    def mutating(self):
        """The commands that change the phone: everything but the package lists and the in-use query."""
        return [c for c in self.commands if "pm list packages" not in c and "resolve-activity" not in c]


class TestPackageFilter(EngineTestCase):
    def test_named_package_only(self):
        engine = self.make_engine(dry_run=True)
        report = engine.debloat_packages([BLOAT])
        self.assertEqual(report["planned"], [BLOAT])
        self.assertEqual(report["failed"], [])
        self.assertEqual(self.mutating(), [])
        self.assertEqual(engine.rules.label(BLOAT), f"{BLOAT} (Example Bloat)")

    def test_critical_is_refused(self):
        engine = self.make_engine()
        with self.assertRaises(eng.DebloatError) as ctx:
            engine.debloat_packages([BLOAT, CRITICAL], action="uninstall")
        self.assertIn(CRITICAL, str(ctx.exception))
        self.assertEqual(self.mutating(), [])

    def test_hard_critical_is_refused_before_device_access(self):
        engine = self.make_engine()
        with self.assertRaises(eng.DebloatError):
            engine.debloat_packages([next(iter(eng.HARDCRITICAL_PACKAGES))])
        self.assertEqual(self.commands, [])

    def test_invalid_name_is_rejected(self):
        engine = self.make_engine()
        with self.assertRaises(eng.DebloatError):
            engine.debloat_packages(["com.example.bloat; reboot"])
        self.assertEqual(self.commands, [])

    def test_no_rule_package_allowed_with_tier_filter(self):
        engine = self.make_engine(dry_run=True)
        self.assertEqual(engine.debloat_packages([NORULE], action="uninstall")["planned"], [NORULE])
        # --tier keeps only the named packages that are in that tier.
        self.assertEqual(engine.debloat_packages([BLOAT, NORULE], tier=1)["planned"], [BLOAT])

    def test_not_installed_is_reported_as_failed(self):
        engine = self.make_engine(dry_run=True)
        with patch("sys.stderr"):
            report = engine.debloat_packages(["com.example.absent"])
        self.assertEqual([f["package"] for f in report["failed"]], ["com.example.absent"])

    def test_main_returns_non_zero_for_critical(self):
        argv = ["--adb-path", str(self.adb_file), "--package", next(iter(eng.HARDCRITICAL_PACKAGES)), "--dry-run", "--yes"]
        err = io.StringIO()
        with patch("sys.stderr", err), patch.object(eng, "SnapshotManager"):  # main() uses the real backups folder
            self.assertEqual(eng.main(argv), 1)
        self.assertIn("Refusing critical", err.getvalue())
        self.assertEqual(self.commands, [])


class TestUser(EngineTestCase):
    def test_user_reaches_adb_command_and_snapshot(self):
        engine = self.make_engine(user=10)
        report = engine.debloat_packages([BLOAT])
        self.assertEqual(self.mutating(), [f"shell pm disable-user --user 10 {BLOAT}"])
        self.assertTrue(all("--user 10" in c for c in self.commands), self.commands)
        snapshot = json.loads(Path(report["snapshot"]).read_text(encoding="utf-8"))
        self.assertEqual(snapshot["user"], 10)

    def test_default_user_is_zero(self):
        self.make_engine().debloat_packages([BLOAT], action="uninstall")
        self.assertEqual(self.mutating(), [f"shell pm uninstall -k --user 0 {BLOAT}"])

    def test_user_argument_must_be_non_negative_int(self):
        self.assertEqual(eng.build_parser().parse_args(["--user", "10"]).user, 10)
        for bad in ("-1", "abc"):
            with self.assertRaises(SystemExit), patch("sys.stderr"):
                eng.build_parser().parse_args(["--user", bad])


class TestSnapshots(EngineTestCase):
    def write_snapshot(self, name, created_at, **extra):
        self.backups.mkdir(exist_ok=True)
        data = {"created_at": created_at, "device": {"model": "TestPhone", "serial": "SERIAL1"}, "package_count": 1,
                "packages": [{"name": BLOAT, "enabled": True, "installed_user0": True}], **extra}
        write_json(self.backups / name, data)
        return str(self.backups / name)

    def test_restore_without_value_uses_newest_snapshot_and_its_user(self):
        newest = self.write_snapshot("snapshot_TestPhone_20260102_000000.json", "2026-01-02T00:00:00", user=10)
        # Written last (newest mtime) but created earlier: created_at decides.
        self.write_snapshot("snapshot_TestPhone_20260101_000000.json", "2026-01-01T00:00:00")
        report = self.make_engine().restore()
        self.assertEqual(report["snapshot"], newest)
        self.assertEqual(report["restored"], [BLOAT])
        self.assertEqual(self.mutating(), [f"shell pm enable --user 10 {BLOAT}"])

    def test_restore_without_value_skips_other_phones_snapshots(self):
        mine = self.write_snapshot("snapshot_TestPhone_20260101_000000.json", "2026-01-01T00:00:00")
        self.write_snapshot("snapshot_Other_20260102_000000.json", "2026-01-02T00:00:00",
                            device={"model": "OtherPhone", "serial": "SERIAL2"})
        self.assertEqual(self.make_engine().restore()["snapshot"], mine)

    def test_old_snapshot_without_user_restores_user_zero(self):
        path = self.write_snapshot("snapshot_TestPhone_20260101_000000.json", "2026-01-01T00:00:00")
        self.make_engine(user=10).restore(path)
        self.assertEqual(self.mutating(), [f"shell pm enable --user 0 {BLOAT}"])

    def test_restore_without_snapshots_fails(self):
        with self.assertRaises(eng.DebloatError):
            self.make_engine().restore()

    def test_list_snapshots_needs_no_device(self):
        self.write_snapshot("snapshot_TestPhone_20260101_000000.json", "2026-01-01T00:00:00")
        newest = self.write_snapshot("snapshot_TestPhone_20260102_000000.json", "2026-01-02T00:00:00")
        with patch.object(eng, "BACKUPS_DIR", self.backups), patch.object(eng, "LOCAL_BACKUPS_DIR", self.tmp / "none"), \
                patch.object(eng, "DebloatEngine", side_effect=AssertionError("no engine needed")), \
                patch("builtins.print") as printed:
            self.assertEqual(eng.main(["--list-snapshots"]), 0)
        lines = [call.args[0] for call in printed.call_args_list]
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[0].startswith(newest), lines)


class TestAdbDiscovery(EngineTestCase):
    def test_cwd_adb_is_not_picked_up(self):
        planted = self.tmp / "cwd"
        planted.mkdir()
        for name in ("adb", "adb.exe"):
            (planted / name).write_text("", encoding="utf-8")
            (planted / name).chmod(0o755)
        old_cwd = os.getcwd()
        os.chdir(planted)
        self.addCleanup(os.chdir, old_cwd)
        # No bundled adb and no standard install locations: only PATH and the working directory are left.
        with patch.dict(os.environ, {"PATH": "."}), patch.object(eng, "SCRIPT_DIR", self.tmp / "nowhere" / "src"), \
                patch.object(eng.AdbClient, "STANDARD_CANDIDATES", ()):
            os.environ.pop("AI_PHONE_DEBLOATER_ADB_PATH", None)
            os.environ.pop("NoDefaultCurrentDirectoryInExePath", None)  # some shells set it, which hides the problem
            if os.name == "nt":
                self.assertIsNotNone(shutil.which("adb"), "precondition: a bare lookup finds the planted adb.exe")
            self.assertIsNone(eng.discover_adb())
            # A path the user chose still works, and so does a real directory on PATH.
            self.assertEqual(Path(eng.discover_adb(str(planted / "adb"))).resolve(), planted / "adb")
            with patch.dict(os.environ, {"PATH": str(self.adb_file.parent)}):
                self.assertEqual(Path(eng.discover_adb()).resolve(), self.adb_file)

    def test_adb_rejects_a_bare_name(self):
        with self.assertRaises(eng.AdbError):
            eng.Adb("adb")


class TestBridgeFlag(unittest.TestCase):
    def test_allow_origin_is_forwarded(self):
        fake = MagicMock()
        with patch.dict(sys.modules, {"bridge_server": fake}):
            rc = eng.main(["--bridge", "--port", "5", "--allow-origin", "http://localhost:4321", "--allow-origin", "https://x.example"])
        self.assertEqual(rc, 0)
        fake.start_bridge.assert_called_once_with(port=5, allow_origins=["http://localhost:4321", "https://x.example"])

    def test_allow_origin_requires_bridge(self):
        with self.assertRaises(SystemExit), patch("sys.stderr"):
            eng.main(["--allow-origin", "http://localhost:4321", "--scan"])


class TestGuards(EngineTestCase):
    """What a plan refuses to change, and when a batch stops."""

    def setUp(self):
        super().setUp()
        p = patch("sys.stderr", io.StringIO())  # the failures below are reported there
        p.start()
        self.addCleanup(p.stop)

    def test_uninstall_skips_an_app_the_user_installed_but_disable_is_allowed(self):
        self.pm_lists["-s"] = (NORULE, CRITICAL)  # BLOAT is not a system app
        report = self.make_engine().debloat_packages([BLOAT], action="uninstall")
        self.assertEqual(report["skipped_protected"], [{"package": BLOAT, "reason": safety.NOT_SYSTEM_APP}])
        self.assertEqual(self.mutating(), [])
        self.assertEqual(self.make_engine().debloat_packages([BLOAT])["executed"], [{"package": BLOAT, "status": "success"}])

    def test_uninstall_without_scan_data_is_refused(self):
        report = self.make_engine().execute_plan([BLOAT], action="uninstall")  # nothing says the package is a system app
        self.assertEqual(report["skipped_protected"][0]["reason"], safety.NOT_SYSTEM_APP)
        self.assertEqual(self.mutating(), [])

    def test_app_in_use_as_home_screen_is_skipped_also_in_a_dry_run(self):
        self.answers["resolve-activity"] = (0, f"@0\n{BLOAT}/.Home\n@1\nnull\n", "")
        for dry_run in (True, False):
            report = self.make_engine(dry_run=dry_run).debloat_packages([BLOAT, NORULE])
            self.assertEqual(report["skipped_protected"], [{"package": BLOAT, "reason": "In use as the phone's home screen."}])
        self.assertEqual(self.mutating(), [f"shell pm disable-user --user 0 {NORULE}"])

    def test_phone_that_does_not_say_which_apps_are_in_use_is_not_changed(self):
        for answer in ((1, "", "error: closed"), eng.AdbError("command timed out after 30s")):
            self.answers["resolve-activity"] = answer
            for dry_run in (False, True):
                engine = self.make_engine(dry_run=dry_run, quiet=False)
                with patch("sys.stdout", io.StringIO()) as out, self.assertRaises(eng.DebloatError) as ctx:
                    engine.debloat_packages([BLOAT])
                self.assertEqual(str(ctx.exception), "Could not ask the phone which apps are in use (home screen, keyboard, phone app, SMS app). "
                                                     "Nothing was changed.")
                self.assertNotIn("Target Packages", out.getvalue())  # the run ends before the plan is shown
        self.assertEqual(self.mutating(), [])
        self.assertEqual(list(self.backups.iterdir()), [])  # and before a snapshot is written

    def test_refused_uninstall_stops_the_batch(self):
        self.answers["pm uninstall"] = (1, "Failure [only root can delete system app for a particular user]", "")
        engine = self.make_engine()
        report = engine.debloat_packages([BLOAT, NORULE], action="uninstall")
        self.assertEqual((report["stopped"], report["not_attempted"], report["executed"]), (safety.UNINSTALL_REFUSED, [NORULE], []))
        self.assertEqual(len(self.mutating()), 1)
        self.assertEqual(eng.exit_code(engine, report), 1)

    def test_refusal_on_stdout_stops_the_batch_also_when_stderr_holds_a_warning(self):
        refusal, warning = "Failure [only root can delete system app for a particular user]", "WARNING: linker: libfoo.so has text relocations"
        self.answers["pm uninstall"] = (1, refusal + "\n", warning + "\n")
        report = self.make_engine().debloat_packages([BLOAT, NORULE], action="uninstall")
        self.assertEqual((report["stopped"], report["not_attempted"]), (safety.UNINSTALL_REFUSED, [NORULE]))
        self.assertEqual(report["failed"], [{"package": BLOAT, "error": f"{warning}\n{refusal}"}])

    def test_lost_phone_stops_the_batch(self):
        self.answers["pm disable-user"] = (1, "", "adb: device 'SERIAL1' not found")
        engine = self.make_engine()
        engine.connection_mgr.validate_active_device.side_effect = [(True, ""), (False, "offline")]  # before the run, after the failure
        report = engine.debloat_packages([BLOAT, NORULE])
        self.assertEqual(report["stopped"], "The phone is no longer reachable (offline).")
        self.assertEqual(([f["package"] for f in report["failed"]], report["not_attempted"]), ([BLOAT], [NORULE]))

    def test_one_failed_package_does_not_stop_the_others(self):
        self.answers[f"pm disable-user --user 0 {BLOAT}"] = (1, "Failure [x]", "")
        report = self.make_engine().debloat_packages([BLOAT, NORULE])
        self.assertEqual((report["stopped"], report["not_attempted"]), (None, []))
        self.assertEqual(report["executed"], [{"package": NORULE, "status": "success"}])

    def test_ctrl_c_ends_the_batch_with_a_report_and_exit_code_130(self):
        self.answers["pm disable-user"] = KeyboardInterrupt()
        engine = self.make_engine()
        report = engine.debloat_packages([BLOAT, NORULE])
        self.assertEqual((report["stopped"], report["not_attempted"]), ("Interrupted with Ctrl+C.", [NORULE]))
        self.assertEqual(report["failed"], [{"package": BLOAT, "error": "interrupted; check this package on the phone"}])
        engine.connection_mgr.validate_active_device.assert_called_once()  # before the run; Ctrl+C is no reason to ask the phone again
        self.assertIn("snapshot", report)
        self.assertEqual(eng.exit_code(engine, report), 130)

    def test_each_package_is_reported_before_the_next_one_is_sent(self):
        self.answers[f"pm disable-user --user 0 {NORULE}"] = (1, "", "adb: device 'SERIAL1' not found")
        engine = self.make_engine(quiet=False)
        engine.connection_mgr.validate_active_device.side_effect = [(True, ""), (False, "offline")]  # before the run, after the failure
        seen = io.StringIO()  # what goes to the phone and what the user is told, in the order it happens
        answer = eng.run_cmd

        def run_cmd(cmd, **kwargs):
            if "pm disable-user" in cmd[-1]: seen.write(f"sent: {cmd[-1]}\n")
            return answer(cmd, **kwargs)
        with patch.object(eng, "run_cmd", run_cmd), patch("sys.stdout", seen), patch("sys.stderr", seen):
            engine.debloat_packages([BLOAT, NORULE])
        self.assertIn(f"sent: pm disable-user --user 0 {BLOAT}\n  [OK] disable: {BLOAT}\n"
                      f"sent: pm disable-user --user 0 {NORULE}\n  [ERR] disable FAILED: {NORULE}: adb: device 'SERIAL1' not found\n"
                      "  [ERR] Stopped: The phone is no longer reachable (offline). 0 package(s) were not attempted.\n", seen.getvalue())

    def test_exclude_leaves_a_package_alone_in_every_flow(self):
        engine = self.make_engine(dry_run=True, exclude=[BLOAT])
        self.assertEqual(engine.debloat_tier(1)["total"], 0)
        report = engine.debloat_packages([BLOAT, NORULE])
        self.assertEqual((report["planned"], report["skipped_protected"]), ([NORULE], [{"package": BLOAT, "reason": "excluded with --exclude"}]))
        with self.assertRaises(eng.DebloatError):
            self.make_engine(exclude=["bad name"])

    def test_plan_shows_what_the_user_loses(self):
        engine = self.make_engine(dry_run=True, quiet=False)
        with patch("sys.stdout", io.StringIO()) as out:
            engine.debloat_tier(1)
        self.assertIn(f"  - {BLOAT} (Example Bloat)\n      You lose the example.\n", out.getvalue())

    def test_snapshot_records_the_action(self):
        report = self.make_engine().debloat_packages([BLOAT], action="uninstall")
        self.assertEqual(json.loads(Path(report["snapshot"]).read_text(encoding="utf-8"))["action"], "uninstall")


class TestCategory(EngineTestCase):
    def test_category_limits_tier_runs_and_the_scan_listing(self):
        self.assertEqual(self.make_engine(dry_run=True, categories=["adware"]).debloat_tier(1)["planned"], [BLOAT])
        self.assertEqual(self.make_engine(dry_run=True, categories=["telemetry"]).debloat_tier(1)["total"], 0)
        engine = self.make_engine(quiet=False, categories=["telemetry"])
        with patch("sys.stdout", io.StringIO()) as out:
            results = engine.scan()
        self.assertNotIn(f"{BLOAT} ", out.getvalue().split("Debloat Candidates")[1])
        self.assertEqual(next(p for p in results if p["name"] == BLOAT)["category"], "adware")  # the data stays complete

    def test_unknown_category_names_the_known_ones(self):
        with self.assertRaises(eng.DebloatError) as ctx:
            self.make_engine(categories=["adwares"]).scan()
        self.assertEqual(str(ctx.exception), "Unknown --category: adwares. Known: adware, telemetry.")

    def test_category_needs_something_to_filter(self):
        with patch("sys.stderr", io.StringIO()), self.assertRaises(SystemExit):
            eng.main(["--category", "adware", "--package", BLOAT])


class TestRuleFiles(EngineTestCase):
    def loaded(self, manufacturer):
        rules = eng.RuleSet(eng.Logger(quiet=True))
        rules.load(self.rules_dir, manufacturer=manufacturer)
        return sorted(Path(f).name for f in rules.loaded_files if "universal" not in f and "critical" not in f)

    def test_applies_to_decides_which_brands_load_a_file(self):
        rule = {"rules": [{"package": "com.example.oem", "tier": 1, "category": "carrier"}]}
        write_json(self.rules_dir / "oneplus-oxygenos.json", {"manufacturer": "OnePlus", "applies_to": ["oneplus", "oppo", "vivo"], **rule})
        write_json(self.rules_dir / "motorola.json", {"manufacturer": "Motorola", "rules": [{"package": "com.example.moto", "tier": 2}]})
        self.assertEqual(self.loaded("OPPO"), ["oneplus-oxygenos.json"])
        self.assertEqual(self.loaded("iQOO"), ["oneplus-oxygenos.json"])  # alias of vivo
        self.assertEqual(self.loaded("OnePlus"), ["oneplus-oxygenos.json"])
        self.assertEqual(self.loaded("motorola"), ["motorola.json"])  # no applies_to: the file name decides, as before
        self.assertEqual(self.loaded("samsung"), [])
        self.assertEqual(self.loaded(None), ["motorola.json", "oneplus-oxygenos.json"])

    def test_categories_cover_the_files_another_brand_would_load(self):
        write_json(self.rules_dir / "motorola.json", {"manufacturer": "Motorola", "rules": [{"package": "com.example.moto", "tier": 2, "category": "carrier"}]})
        rules = eng.RuleSet(eng.Logger(quiet=True))
        rules.load(self.rules_dir, manufacturer="samsung")
        self.assertEqual(rules.categories, {"adware", "telemetry", "carrier"})
        self.assertEqual(rules.safe[BLOAT]["breaks"], "You lose the example.")


class TestRestoreFlags(EngineTestCase):
    def snapshot(self, packages, **extra):
        path = self.tmp / "snap.json"
        write_json(path, {"created_at": "2026-01-01T00:00:00", "device": {"model": "TestPhone", "serial": "SERIAL1"}, "packages": packages, **extra})
        return str(path)

    def test_packages_come_back_without_a_snapshot(self):
        report = self.make_engine().restore_packages([BLOAT, BLOAT])
        self.assertEqual((report["restored"], report["snapshot"]), ([BLOAT], None))
        self.assertEqual(self.mutating(), [f"shell pm enable --user 0 {BLOAT}"])
        with self.assertRaises(eng.DebloatError):
            self.make_engine().restore_packages(["bad name"])

    def test_failed_restore_says_what_the_phone_printed_on_both_streams(self):
        self.answers["pm enable"] = (1, "Failure [x]\n", "WARNING: linker: libfoo.so has text relocations\n")
        with patch("sys.stderr", io.StringIO()):
            report = self.make_engine().restore_packages([BLOAT])
        self.assertEqual(report["failed"], [{"package": BLOAT, "error": "enable failed: WARNING: linker: libfoo.so has text relocations\nFailure [x]"}])

    def test_named_package_missing_from_the_snapshot_is_reported(self):
        path = self.snapshot([{"name": BLOAT, "enabled": True}, {"name": NORULE, "enabled": True}, {"name": ["not", "a", "name"]}])
        with patch("sys.stderr", io.StringIO()):
            report = self.make_engine().restore(path, selected_pkgs=[BLOAT, "com.not.there"])
        self.assertEqual((report["restored"], report["failed"]), ([BLOAT], [{"package": "com.not.there", "error": "not in this snapshot"}]))

    def test_dry_run_says_would_and_reports_planned(self):
        path = self.snapshot([{"name": BLOAT, "enabled": True}])
        engine = self.make_engine(dry_run=True, quiet=False)
        with patch("sys.stdout", io.StringIO()) as out:
            report = engine.restore(path)
        self.assertEqual((report["planned"], report["restored"]), ([BLOAT], []))
        self.assertIn(f"Would restore {BLOAT}", out.getvalue())
        self.assertNotIn("[OK]", out.getvalue())
        self.assertIn("Restore (dry run, nothing changed): 1 planned, 0 failed, 0 skipped.", out.getvalue())
        self.assertEqual(self.mutating(), [])

    def test_web_app_snapshot_is_restored_and_listed(self):
        path = self.snapshot([BLOAT, NORULE], disabledPackagesBefore=[NORULE], serial="SERIAL1", model="TestPhone", manufacturer="Test",
                             timestamp="2026-01-02T00:00:00.000Z", action="disable", mode="apply", id="x")
        report = self.make_engine().restore(path)
        self.assertEqual(report["restored"], [BLOAT, NORULE])
        self.assertEqual(self.mutating(), [f"shell pm enable --user 0 {BLOAT}"])  # NORULE was off before: it stays off
        manager = eng.SnapshotManager(self.backups, eng.Logger(quiet=True))
        data = manager.load(path)
        self.assertEqual((data["device"]["model"], data["user"], data["package_count"]), ("TestPhone", 0, 2))
        odd = self.snapshot([BLOAT], disabledPackagesBefore=[[BLOAT], 7])  # not names: read as "nothing was off"
        self.assertEqual(manager.load(odd)["packages"], [{"name": BLOAT, "enabled": True, "installed_user0": True}])

    def test_snapshot_without_packages_is_an_error(self):
        with self.assertRaises(eng.DebloatError):
            self.make_engine().restore(self.snapshot([]))

    def test_main_routes_the_restore_flags(self):
        engine = self.make_engine()
        for name in ("restore", "restore_packages", "pick_restore"):
            setattr(engine, name, MagicMock(return_value=eng.DebloatEngine._restore_report()))
        with patch.object(eng, "DebloatEngine", return_value=engine), patch.object(eng.DebloatEngine, "_tty", return_value=True, create=True):
            self.assertEqual(eng.main(["--restore", "--package", BLOAT]), 0)
            engine.restore_packages.assert_called_once_with([BLOAT])
            self.assertEqual(eng.main(["--restore", "snap.json", "--package", BLOAT]), 0)
            engine.restore.assert_called_once_with("snap.json", selected_pkgs=[BLOAT])
            self.assertEqual(eng.main(["--restore"]), 0)
            engine.restore.assert_called_with(None, selected_pkgs=None)
        with patch("sys.stderr", io.StringIO()), self.assertRaises(SystemExit):
            eng.main(["--restore", "--tier", "1"])


class TestRunFiles(EngineTestCase):
    """--report-json, --packages-from, --export-ai."""

    def main(self, *argv, engine=None):
        engine = engine or self.make_engine(dry_run="--dry-run" in argv)
        with patch.object(eng, "DebloatEngine", return_value=engine), patch("sys.stderr", io.StringIO()):
            return eng.main(["--adb-path", str(self.adb_file), *argv])

    def test_report_is_written_for_a_run(self):
        path = self.tmp / "run.json"
        self.assertEqual(self.main("--tier", "1", "--dry-run", "--report-json", str(path)), 0)
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual((data["schema"], data["exit_code"], data["error"], data["user"]), (1, 0, None, 0))
        self.assertEqual((data["device"]["serial"], data["report"]["planned"], data["report"]["dry_run"]), ("SERIAL1", [BLOAT], True))

    def test_report_is_written_for_a_run_that_fails(self):
        path = self.tmp / "run.json"
        self.assertEqual(self.main("--package", CRITICAL, "--report-json", str(path)), 1)
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual((data["exit_code"], data["report"]), (1, None))
        self.assertIn("Refusing critical", data["error"])

    def test_report_that_cannot_be_written_fails_the_run(self):
        self.assertEqual(self.main("--tier", "1", "--dry-run", "--report-json", str(self.tmp / "missing" / "run.json")), 1)

    def test_package_names_from_text_and_json(self):
        text = self.tmp / "names.txt"
        text.write_text(f"# my list\n{BLOAT}  # trailing comment\n\n{NORULE}\n", encoding="utf-8")
        self.assertEqual(eng.read_package_names(text), [BLOAT, NORULE])
        snapshot = self.tmp / "snap.json"
        write_json(snapshot, {"packages": [{"name": BLOAT}, NORULE]})
        self.assertEqual(eng.read_package_names(snapshot), [BLOAT, NORULE])
        write_json(snapshot, {"report": {}})
        for bad in (snapshot, self.tmp / "absent.txt"):
            with self.assertRaises(eng.DebloatError):
                eng.read_package_names(bad)

    def test_packages_from_joins_package_and_is_validated(self):
        names = self.tmp / "names.txt"
        names.write_text(f"{NORULE}\n", encoding="utf-8")
        engine = self.make_engine(dry_run=True)
        engine.debloat_packages = MagicMock(return_value=engine._change_report("disable"))
        self.assertEqual(self.main("--package", BLOAT, "--packages-from", str(names), "--dry-run", engine=engine), 0)
        self.assertEqual(engine.debloat_packages.call_args.args[0], [BLOAT, NORULE])
        write_json(names, {"packages": [{"no": "name"}, 7]})
        self.assertEqual(self.main("--packages-from", str(names), "--dry-run"), 1)  # not package names: refused, nothing run
        self.assertEqual(self.mutating(), [])

    def test_ai_profile_has_no_serial_and_no_user_apps(self):
        self.pm_lists["-s"] = (BLOAT, CRITICAL)  # NORULE was installed by the user
        path = self.make_engine().export_for_ai(self.tmp / "out" / "profile.md")
        text = path.read_text(encoding="utf-8")
        self.assertIn(f"| {BLOAT} | Example Bloat | 1 | enabled | yes | adware | bloat | You lose the example. |", text)
        self.assertIn("Not listed: 1 protected packages", text)
        self.assertIn("## System apps without a rule (0)", text)
        for private in ("SERIAL1", NORULE, CRITICAL):
            self.assertNotIn(private, text)

    def test_ai_profile_lists_system_apps_without_a_rule(self):
        text = self.make_engine().export_for_ai(self.tmp / "profile.md").read_text(encoding="utf-8")
        self.assertIn(f"## System apps without a rule (1)\n\nNo rule means unknown risk. At most disable (freeze) them, one at a time, "
                      f"and only when the user asks.\n\n- {NORULE}\n", text)

    def test_main_writes_the_ai_profile(self):
        path = self.tmp / "profile.md"
        self.assertEqual(self.main("--export-ai", str(path), "--quiet"), 0)
        self.assertTrue(path.read_text(encoding="utf-8").startswith("# Device profile:"))


class TestRebootCheck(EngineTestCase):
    def run_check(self, boot, serial="SERIAL1", **kwargs):
        """Apply one change with the restart check on; `boot` is what sys.boot_completed answers, in turn."""
        self.answers["getprop sys.boot_completed"] = boot
        engine = self.make_engine(reboot_check=kwargs.pop("reboot_check", True), **kwargs)
        engine.device.serial = serial
        with patch.object(eng, "REBOOT_POLL", 0), patch("sys.stderr", io.StringIO()) as err:
            report = engine.debloat_packages([BLOAT])
        return engine, report, err.getvalue()

    def test_waits_until_the_phone_is_down_and_up_again(self):
        engine, report, _err = self.run_check([(0, "1", ""), (1, "", "device offline"), (0, "0", ""), (0, "1", "")])
        self.assertIs(report["restarted"], True)
        self.assertIn("reboot", self.commands)
        self.assertEqual(eng.exit_code(engine, report), 0)

    def test_phone_that_does_not_come_back_fails_the_run_and_names_the_snapshot(self):
        with patch.object(eng, "REBOOT_UP_WAIT", 0):
            engine, report, err = self.run_check([(0, "1", ""), (1, "", "")])
        self.assertIs(report["restarted"], False)
        self.assertIn(f"--restore {report['snapshot']}", err)
        self.assertEqual(eng.exit_code(engine, report), 1)

    def test_phone_that_never_goes_down_is_not_called_restarted(self):
        with patch.object(eng, "REBOOT_DOWN_WAIT", 0):
            _engine, report, _err = self.run_check([(0, "1", "")])
        self.assertIs(report["restarted"], False)

    def test_wifi_connection_and_dry_run_never_restart(self):
        _engine, report, _err = self.run_check([(0, "1", "")], serial="192.168.1.5:5555")
        self.assertNotIn("restarted", report)
        _engine, report, _err = self.run_check([(0, "1", "")], dry_run=True)
        self.assertNotIn("restarted", report)
        self.assertNotIn("reboot", self.commands)

    def test_menu_asks_first(self):
        for answer, restarted in (("n", False), ("y", True)):
            self.commands.clear()
            with patch("builtins.input", return_value=answer), patch("sys.stdout", io.StringIO()):
                self.run_check([(0, "1", ""), (1, "", ""), (0, "1", "")], reboot_check="ask")
            self.assertEqual("reboot" in self.commands, restarted)


class TestPickFlows(EngineTestCase):
    def run_with(self, answers, call):
        """Run call() with these typed answers; returns (result, stdout, stderr)."""
        with patch("builtins.input", side_effect=list(answers)), patch("sys.stdout", io.StringIO()) as out, \
                patch("sys.stderr", io.StringIO()) as err:
            return call(), out.getvalue(), err.getvalue()

    def test_pick_packages_runs_only_the_chosen_package(self):
        engine = self.make_engine(dry_run=True)
        report, out, _err = self.run_with(["1", "", "u"], engine.pick_packages)
        self.assertEqual((report["action"], report["planned"]), ("uninstall", [BLOAT]))
        self.assertNotIn(CRITICAL, out)  # protected packages are never offered
        self.assertNotIn(NORULE, out)  # no rule: search only
        self.assertEqual(self.mutating(), [])

    def test_pick_packages_reaches_a_package_without_rule_by_search(self):
        engine = self.make_engine(dry_run=True, quiet=False)
        report, out, _err = self.run_with(["/norule", "a", ""], lambda: engine.pick_packages(action="disable"))
        self.assertEqual(report["planned"], [NORULE])
        self.assertIn(f"No rule for {NORULE}", out)

    def test_pick_packages_skips_a_disabled_package_for_disable_only(self):
        self.pm_lists["-e"] = (NORULE, CRITICAL)  # BLOAT is installed but disabled
        engine = self.make_engine(dry_run=True)
        report, _out, _err = self.run_with(["1", ""], lambda: engine.pick_packages(action="disable"))
        self.assertNotIn("planned", report)
        report, _out, _err = self.run_with(["1", ""], lambda: engine.pick_packages(action="uninstall"))
        self.assertEqual(report["planned"], [BLOAT])

    def test_pick_packages_cancel_changes_nothing(self):
        engine = self.make_engine()
        for answers in (["q"], [""], ["1", "", "x"]):
            report, _out, _err = self.run_with(answers, engine.pick_packages)
            self.assertTrue(report["cancelled"], answers)
        self.assertEqual(self.mutating(), [])

    def test_pick_flag_needs_a_terminal(self):
        with patch.object(eng.DebloatEngine, "_tty", return_value=False), patch("sys.stderr", io.StringIO()) as err, \
                self.assertRaises(SystemExit):
            eng.main(["--pick"])
        self.assertIn("--pick needs a terminal", err.getvalue())

    def test_restore_from_backup_passes_only_the_chosen_packages(self):
        engine = self.make_engine()
        snap = self.tmp / "snap.json"
        engine.list_backups = MagicMock(return_value=[{"name": "snap.json", "path": str(snap), "device": {}, "package_count": 2, "created_at": ""}])
        engine.snapshot_mgr.load = MagicMock(return_value={"packages": [{"name": BLOAT, "tier": 1}, {"name": NORULE}, {"name": "bad name"}]})
        engine.restore = MagicMock()
        # Rows: 1 BLOAT (Tier 1), 2 NORULE (No rule). Both start selected; the invalid name gets no row.
        for answers, expected in ((["", ""], {}), (["", "2", ""], {"selected_pkgs": [BLOAT]}), (["", "q"], None), (["", "n", ""], None)):
            engine.restore.reset_mock()
            self.run_with(answers, engine._interactive_restore)
            if expected is None: engine.restore.assert_not_called()
            else: engine.restore.assert_called_once_with(str(snap), action="auto", **expected)

    def test_pick_restore_brings_back_only_the_chosen_packages(self):
        gone = "com.example.gone"
        self.pm_lists.update({"-u": (*INSTALLED, gone), "-d": (BLOAT,)})
        engine = self.make_engine()
        self.assertEqual(engine.restorable_packages(), {gone: "uninstalled", BLOAT: "disabled"})
        self.commands.clear()
        # Rows: 1 gone (Uninstalled), 2 BLOAT (Disabled)
        report, out, _err = self.run_with(["1", ""], engine.pick_restore)
        self.assertEqual((report["restored"], report["failed"]), ([gone], []))
        self.assertEqual(self.mutating()[-2:], [f"shell cmd package install-existing --user 0 {gone}", f"shell pm enable --user 0 {gone}"])
        self.assertFalse(any(BLOAT in c for c in self.mutating()))
        self.assertIn("Tier 1 | Example Bloat", out)  # the note of the row that was not chosen

    def test_pick_restore_asks_before_it_changes_the_phone(self):
        gone = "com.example.gone"
        self.pm_lists.update({"-u": (*INSTALLED, gone), "-d": (BLOAT,)})
        engine = self.make_engine()
        engine._confirmed = False  # no --yes
        report, out, _err = self.run_with(["g1", "g2", "", "n"], engine.pick_restore)
        self.assertTrue(report["cancelled"])
        self.assertEqual(self.mutating(), [])
        self.assertIn(f"  - {gone} (uninstalled)", out)  # the exact list is shown before the question
        self.assertIn(f"  - {BLOAT} (Example Bloat) (disabled)", out)
        report, _out, _err = self.run_with(["g1", "", "y"], engine.pick_restore)
        self.assertEqual(report["restored"], [gone])

    def test_pick_restore_dry_run_asks_nothing_and_changes_nothing(self):
        self.pm_lists["-d"] = (BLOAT,)
        engine = self.make_engine(dry_run=True)
        engine._confirmed = False
        report, _out, _err = self.run_with(["1", ""], engine.pick_restore)
        self.assertEqual((report["planned"], report["restored"]), ([BLOAT], []))
        self.assertEqual(self.mutating(), [])

    def test_pick_restore_connects_before_the_spinner_starts(self):
        engine = self.make_engine()
        order = []
        engine.ensure_ready = lambda: order.append("ready")
        with patch.object(eng, "Progress") as progress:
            progress.return_value.__enter__.side_effect = lambda: order.append("spinner")
            self.run_with(["q"], engine.pick_restore)
        self.assertEqual(order[:2], ["ready", "spinner"])

    def test_pick_restore_group_key_and_cancel(self):
        self.pm_lists["-d"] = (BLOAT, NORULE)
        engine = self.make_engine()
        report, _out, _err = self.run_with(["g2", ""], engine.pick_restore)
        self.assertEqual(report["restored"], [BLOAT, NORULE])
        self.commands.clear()
        report, _out, _err = self.run_with(["g2", "q"], engine.pick_restore)
        self.assertTrue(report["cancelled"])
        self.assertEqual(self.mutating(), [])

    def test_pick_restore_reports_when_nothing_is_disabled_or_uninstalled(self):
        self.pm_lists["-d"] = ()
        report, out, _err = self.run_with([], self.make_engine(quiet=False).pick_restore)
        self.assertEqual((report["restored"], report["failed"], report["cancelled"]), ([], [], False))
        self.assertIn("No disabled or uninstalled package found", out)


class TestScanOutput(EngineTestCase):
    def scan(self, **kwargs):
        engine = self.make_engine(quiet=False, **{k: v for k, v in kwargs.items() if k == "verbose"})
        with patch("sys.stdout", io.StringIO()) as out:
            results = engine.scan(**{k: v for k, v in kwargs.items() if k != "verbose"})
        return results, out.getvalue()

    def test_default_lists_the_debloat_candidates_only(self):
        results, out = self.scan()
        self.assertEqual({p["name"] for p in results}, set(INSTALLED))  # the data is complete
        self.assertIn("Debloat Candidates", out)
        self.assertIn(BLOAT, out)
        self.assertNotIn(NORULE, out)
        self.assertNotIn(CRITICAL, out)
        self.assertIn("2 more package(s) not listed: 1 protected, 1 without a rule", out)

    def test_verbose_lists_every_package(self):
        _results, out = self.scan(verbose=True)
        for name in INSTALLED:
            self.assertIn(name, out)
        self.assertNotIn("not listed", out)

    def test_summary_and_none_reports(self):
        _results, out = self.scan(report="summary")
        self.assertIn("Safety Tier Summary", out)
        self.assertNotIn(BLOAT, out)
        self.assertNotIn("Safety Tier Summary", self.scan(report="none")[1])
        with self.assertRaises(eng.DebloatError):
            self.make_engine().scan(report="everything")


class TestExport(EngineTestCase):
    def test_csv_has_one_row_per_package(self):
        engine = self.make_engine()
        path = engine.export_scan(engine.scan(), self.tmp / "out" / "scan.csv", fmt="csv")
        self.assertTrue(path.read_bytes().startswith(b"\xef\xbb\xbfdevice_serial,"))  # byte order mark: Excel reads UTF-8
        self.assertIn(b"\r\n", path.read_bytes())
        with path.open(encoding="utf-8-sig", newline="") as fh:
            rows = list(csv.DictReader(fh))
        self.assertEqual(tuple(rows[0]), eng.CSV_COLUMNS)
        by_name = {r["package"]: r for r in rows}
        self.assertEqual(set(by_name), set(INSTALLED))
        self.assertEqual(by_name[BLOAT], {
            "device_serial": "SERIAL1", "device_model": "TestPhone", "android_release": "", "package": BLOAT,
            "app_name": "Example Bloat", "tier": "1", "tier_label": "Tier 1", "enabled": "true", "system": "true", "critical": "false",
            "category": "adware", "reason": "bloat", "breaks": "You lose the example.", "source": "universal-safe-to-remove.json"})
        self.assertEqual((by_name[CRITICAL]["tier_label"], by_name[CRITICAL]["critical"]), ("CRITICAL", "true"))
        self.assertEqual(by_name[NORULE]["tier_label"], "unknown")

    def test_csv_cells_cannot_start_a_formula(self):
        self.assertEqual([eng.csv_cell(v) for v in ("=1+1", "+1", "-1", "@x", "\tx", "plain", 1, None)],
                         ["'=1+1", "'+1", "'-1", "'@x", "'\tx", "plain", "1", ""])
        engine = self.make_engine()
        results = [{"name": BLOAT, "enabled": True, "tier": 1, "reason": "=HYPERLINK(1)", "source": "x", "critical": False}]
        path = engine.export_scan(results, self.tmp / "scan.csv", fmt="csv")
        with path.open(encoding="utf-8-sig", newline="") as fh:
            self.assertEqual(next(csv.DictReader(fh))["reason"], "'=HYPERLINK(1)")

    def test_default_file_name_follows_the_format(self):
        engine = self.make_engine()
        results = engine.scan()
        self.assertEqual(engine.export_scan(results, fmt="csv").suffix, ".csv")
        self.assertEqual(engine.export_scan(results).suffix, ".json")
        with self.assertRaises(eng.DebloatError):
            engine.export_scan(results, fmt="xml")

    def test_main_writes_both_formats(self):
        json_path, csv_path = self.tmp / "scan.json", self.tmp / "scan.csv"
        argv = ["--adb-path", str(self.adb_file), "--scan", "--quiet", "--export-json", str(json_path), "--export-csv", str(csv_path)]
        engine = self.make_engine()
        with patch.object(eng, "DebloatEngine", return_value=engine):
            self.assertEqual(eng.main(argv), 0)
        self.assertEqual(len(json.loads(json_path.read_text(encoding="utf-8"))["packages"]), len(INSTALLED))
        self.assertEqual(len(csv_path.read_text(encoding="utf-8-sig").splitlines()), len(INSTALLED) + 1)

    def test_export_abbreviation_still_means_json(self):
        # "--export" was an unambiguous prefix of --export-json before --export-csv existed.
        args = eng.build_parser().parse_args(["--scan", "--export", "out.json"])
        self.assertEqual((args.export_json, args.export_csv), ("out.json", None))
        self.assertTrue(eng.build_parser().parse_args(["--export-csv"]).export_csv)

    def test_export_flags_cannot_be_combined_with_restore(self):
        with patch("sys.stderr", io.StringIO()), self.assertRaises(SystemExit):
            eng.main(["--restore", "--export-csv"])


class TestMenu(EngineTestCase):
    def interact(self, engine, *answers):
        with patch("builtins.input", side_effect=list(answers)), patch("sys.stdout", io.StringIO()) as out, \
                patch("sys.stderr", io.StringIO()) as err:
            engine.interactive()
        return out.getvalue(), err.getvalue()

    def test_keys_are_unique_and_stable(self):
        keys = [key for _heading, items in self.make_engine()._menu() for key, _label, _handler in items]
        self.assertEqual(sorted(keys), sorted("123456789pwdsc"))

    def test_menu_is_printed_in_sections(self):
        for columns, lines in ((120, 10), (60, 19)):  # two columns side by side, or one column on a narrow terminal
            with patch.object(eng.shutil, "get_terminal_size", return_value=os.terminal_size((columns, 24))):
                out, _err = self.interact(self.make_engine(), "0")
            menu = [line for line in out.splitlines() if line.startswith("  ") and "---" not in line]
            self.assertEqual(len(menu), lines, out)
            self.assertTrue(all(len(line) <= columns for line in menu), out)
            for text in ("Scan", "Debloat", "Restore", "Connection", "p  Pick packages to debloat", "9  Pick packages to restore", "0  Exit"):
                self.assertIn(text, out)

    def test_tier_option_asks_for_the_action(self):
        out, _err = self.interact(self.make_engine(dry_run=True, quiet=False), "3", "u", "0")
        self.assertIn("Would uninstall 1 package(s)", out)
        out, _err = self.interact(self.make_engine(dry_run=True, quiet=False), "3", "", "0")
        self.assertIn("Would disable 1 package(s)", out)
        self.assertEqual(self.mutating(), [])

    def test_unknown_action_and_unknown_option_change_nothing(self):
        out, _err = self.interact(self.make_engine(quiet=False), "3", "maybe", "z", "", "0")
        self.assertIn("Unknown action; no changes made.", out)
        self.assertIn("Unknown option 'z'", out)
        self.assertEqual(self.mutating(), [])

    def test_option_keys_ignore_case_and_errors_return_to_the_menu(self):
        engine = self.make_engine(quiet=False)
        engine.pick_packages = MagicMock(side_effect=eng.DebloatError("device went away"))
        out, err = self.interact(engine, "P", "0")
        engine.pick_packages.assert_called_once_with(require_confirm=True, auto_snapshot=True)
        self.assertIn("device went away", err)
        self.assertEqual(out.count("Exit"), 2)  # the menu came back after the error

    def test_dry_run_option_restores_the_engine_setting(self):
        engine = self.make_engine(quiet=False)
        out, _err = self.interact(engine, "2", "0")
        self.assertIn("[DRY-RUN] Would disable 1 package(s)", out)
        self.assertFalse(engine.dry_run)
        self.assertEqual(self.mutating(), [])


if __name__ == "__main__":
    unittest.main()

