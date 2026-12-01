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
                   {"rules": [{"package": BLOAT, "name": "Example Bloat", "tier": 1, "description": "bloat"}]})
        self.rules_dir = rules
        self.backups = self.tmp / "backups"
        self.commands: list[str] = []
        self.pm_lists: dict[str, tuple[str, ...]] = {}  # "pm list packages" flag ("-d", "-e", "-u", "" for none) -> output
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
            flag = next((f for f in ("-d", "-e", "-u") if f in line.split()), "")
            return 0, "".join(f"package:{name}\n" for name in self.pm_lists.get(flag, INSTALLED)), ""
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
        return [c for c in self.commands if "pm list packages" not in c]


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
        self.assertEqual(report["restored"], [BLOAT])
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
        self.assertEqual(report, {"restored": [], "failed": [], "cancelled": False})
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
            "app_name": "Example Bloat", "tier": "1", "tier_label": "Tier 1", "enabled": "true", "critical": "false",
            "reason": "bloat", "source": "universal-safe-to-remove.json"})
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

