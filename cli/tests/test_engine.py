#!/usr/bin/env python3
"""
AI-Phone-Debloater — Engine tests (no device: adb and the connection layer are mocked)
"""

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
            return 0, "".join(f"package:{name}\n" for name in INSTALLED), ""
        return 0, "Success", ""

    def make_engine(self, **kwargs):
        engine = eng.DebloatEngine(adb_path=str(self.adb_file), rules_dir=self.rules_dir, backups_dir=self.backups,
                                   quiet=True, assume_yes=True, **kwargs)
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


if __name__ == "__main__":
    unittest.main()


class TestPicker(EngineTestCase):
    ROWS = ({"name": "com.b.two", "tier": 2, "note": "Wallet"}, {"name": "com.a.one", "tier": 1, "note": "Store"},
            {"name": "com.c.three", "tier": 1, "note": ""}, {"name": "com.z.norule", "tier": 0, "note": "", "listed": False})

    def pick(self, *answers, rows=None, **kwargs):
        with patch("builtins.input", side_effect=list(answers)), patch("sys.stdout", io.StringIO()) as out:
            chosen = eng.Picker(rows or self.ROWS, "Pick", **kwargs).run()
        return chosen, out.getvalue()

    def test_parse_selection(self):
        self.assertEqual(eng.parse_selection("1, 3 5-7", 9), [0, 2, 4, 5, 6])
        self.assertEqual(eng.parse_selection("2,2", 9), [1])
        for bad in ("0", "10", "4-2", "x", "1-"):
            with self.assertRaises(ValueError):
                eng.parse_selection(bad, 9)

    def test_rows_are_numbered_by_tier_then_name(self):
        # 1 com.a.one, 2 com.c.three (Tier 1), 3 com.b.two (Tier 2), 4 com.z.norule (search only)
        self.assertEqual(self.pick("1,3", "")[0], ["com.a.one", "com.b.two"])

    def test_number_toggles_and_tier_toggles(self):
        self.assertEqual(self.pick("1-3", "2", "")[0], ["com.a.one", "com.b.two"])
        self.assertEqual(self.pick("t1", "")[0], ["com.a.one", "com.c.three"])
        self.assertEqual(self.pick("1", "t1", "t1", "")[0], [])  # partly selected tier: select all, then clear

    def test_all_and_none_apply_to_the_rows_shown(self):
        self.assertEqual(self.pick("a", "")[0], ["com.a.one", "com.c.three", "com.b.two"])
        self.assertEqual(self.pick("a", "/wallet", "n", "")[0], ["com.a.one", "com.c.three"])

    def test_package_without_rule_is_found_by_search_only(self):
        chosen, out = self.pick("/norule", "a", "")
        self.assertEqual(chosen, ["com.z.norule"])
        self.assertEqual(out.count("com.z.norule"), 1)  # absent from the first listing

    def test_cancel_bad_input_and_preselection(self):
        self.assertIsNone(self.pick("1", "q")[0])
        chosen, out = self.pick("9", "bogus", "")
        self.assertEqual(chosen, [])
        self.assertIn("outside 1-4", out)
        self.assertEqual(self.pick("", selected=["com.b.two"])[0], ["com.b.two"])

    def test_pick_packages_runs_only_the_chosen_package(self):
        engine = self.make_engine(dry_run=True)
        with patch("builtins.input", side_effect=["1", "", "u"]), patch("sys.stdout", io.StringIO()) as out:
            report = engine.pick_packages()
        self.assertEqual((report["action"], report["planned"]), ("uninstall", [BLOAT]))
        self.assertNotIn(CRITICAL, out.getvalue())
        self.assertEqual(self.mutating(), [])

    def test_pick_packages_cancel_changes_nothing(self):
        engine = self.make_engine()
        for answers in (["q"], [""], ["1", "", "x"]):
            with patch("builtins.input", side_effect=answers), patch("sys.stdout", io.StringIO()), patch("sys.stderr", io.StringIO()):
                self.assertTrue(engine.pick_packages()["cancelled"])
        self.assertEqual(self.mutating(), [])

    def test_pick_flag_needs_a_terminal(self):
        with patch.object(eng.DebloatEngine, "_tty", return_value=False), patch("sys.stderr", io.StringIO()) as err, \
                self.assertRaises(SystemExit):
            eng.main(["--pick"])
        self.assertIn("--pick needs a terminal", err.getvalue())

    def test_interactive_restore_passes_only_the_chosen_packages(self):
        engine = self.make_engine()
        snap = self.tmp / "snap.json"
        engine.list_backups = MagicMock(return_value=[{"name": "snap.json", "path": str(snap), "device": {}, "package_count": 2, "created_at": ""}])
        engine.snapshot_mgr.load = MagicMock(return_value={"packages": [{"name": BLOAT, "tier": 1}, {"name": NORULE}]})
        engine.restore = MagicMock()
        for answers, expected in ((["", ""], {}), (["", "2", ""], {"selected_pkgs": [BLOAT]}), (["", "q"], None)):
            engine.restore.reset_mock()
            with patch("builtins.input", side_effect=answers), patch("sys.stdout", io.StringIO()), patch("sys.stderr", io.StringIO()):
                engine._interactive_restore()
            if expected is None: engine.restore.assert_not_called()
            else: engine.restore.assert_called_once_with(str(snap), action="auto", **expected)
