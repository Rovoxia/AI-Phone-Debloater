"""
AI-Phone-Debloater — Which adb the engine, the bridge and the connection layer run, and the download of the
platform-tools (no real adb and no network: small stand-in programs, and zip files that the tests build)
"""

import io
import json
import os
import platform
import re
import shutil
import ssl
import stat
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from unittest.mock import MagicMock, patch

TEST_DIR = Path(__file__).resolve().parent
CLI_SRC = TEST_DIR.parent / "src"
if str(CLI_SRC) not in sys.path:
    sys.path.insert(0, str(CLI_SRC))

import adb_tools
import bridge_server
import debloat_engine as eng
from connection.adb_client import AdbClient
from connection.exceptions import AdbNotFoundError

ADB = "adb.exe" if os.name == "nt" else "adb"
PATH_ENV = "AI_PHONE_DEBLOATER_ADB_PATH"
FETCH_ENV = "AI_PHONE_DEBLOATER_FETCH_ADB"
WORKS = b"#!/bin/sh\nexit 0\n"  # "adb version" exits with 0
EXITS_WITH_1 = b"#!/bin/sh\nexit 1\n"
NO_PROGRAM = b"\x7fELF"  # the system cannot start it
WAYS_OUT = "Install Android platform-tools, put adb on PATH, set AI_PHONE_DEBLOATER_ADB_PATH or pass --adb-path."
NOT_FOUND = f"[ERR] adb not found. {WAYS_OUT}"
SWITCHED_OFF = f" The download of adb is switched off ({FETCH_ENV} is not 1)."  # follows NOT_FOUND when the variable is set to another value


def stand_in(path: Path, content: bytes = WORKS) -> str:
    """A program file in place of adb."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    path.chmod(0o755)
    return str(path)


def works_by_content(path: str) -> bool:
    """In place of the "adb version" step on Windows, which starts no stand-in that a test can write without a
    compiler: the content of the file says whether it works."""
    return os.path.isfile(path) and Path(path).read_bytes() == WORKS


class SearchCase(unittest.TestCase):
    """A computer without adb: an empty PATH, no variable, nothing beside src/ and none of the usual install folders."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.tools = self.tmp / "install" / "tools"  # the folder beside src/
        self.bundled = self.tools / "platform-tools" / ADB
        environment = {key: value for key, value in os.environ.items() if key not in (PATH_ENV, FETCH_ENV, "ANDROID_SERIAL")}
        environment["PATH"] = str(self.tmp / "empty")
        patches = [patch.dict(os.environ, environment, clear=True),
                   patch.object(adb_tools, "TOOLS_DIR", self.tools), patch.object(bridge_server, "TOOLS_DIR", self.tools),
                   patch.object(adb_tools, "STANDARD_CANDIDATES", ()),
                   # No test asks Google: the download address is a folder of the test, empty until serve() fills it.
                   patch.object(adb_tools, "PLATFORM_TOOLS_URL", (self.tmp / "served").as_uri() + "/{}.zip"),
                   # The tests pass on every computer: a system that takes the stand-in, on the CPU that has a download.
                   patch("platform.system", return_value="Windows" if os.name == "nt" else "Linux"),
                   patch("platform.machine", return_value="x86_64")]
        if os.name == "nt":  # test_adb_version_decides is the test of the real step
            patches.append(patch.object(adb_tools, "adb_starts", works_by_content))
        for p in (*patches,
                  patch.object(eng, "USE_COLOR", False), patch.object(eng, "ConnectionManager", MagicMock()),
                  patch.object(eng, "ConnectionUI", MagicMock()), patch.object(eng, "SnapshotManager", MagicMock()),
                  patch.object(eng, "run_cmd", side_effect=AssertionError("a test ran adb")),
                  patch.object(bridge_server, "run_adb", return_value=(0, "", ""))):
            p.start()
            self.addCleanup(p.stop)

    def path(self, *folders):
        os.environ["PATH"] = os.pathsep.join(str(folder) for folder in folders)

    def engine(self, *argv):
        """A run of the engine that needs adb: the adb it hands to the connection layer, or the line it ends with."""
        with patch("sys.stdout", io.StringIO()) as out, patch("sys.stderr", io.StringIO()) as err:
            self.code = eng.main([*argv, "--diagnostics"])
        self.out, self.err = out.getvalue(), err.getvalue()
        if self.code:
            return self.err.strip()
        return eng.ConnectionManager.call_args.kwargs["adb_path"]

    def bridge(self):
        """The adb that the bridge names in GET /health."""
        server = bridge_server.ThreadingHTTPServer(("127.0.0.1", 0), bridge_server.BridgeHandler)
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{server.server_address[1]}/health") as resp:
                return json.loads(resp.read())["adb_path"]
        finally:
            server.shutdown()
            server.server_close()

    def client(self, adb_path=None):
        """The adb of the connection layer's client, or "not found"."""
        try:
            return AdbClient(adb_path=adb_path).adb_path
        except AdbNotFoundError:
            return "not found"

    def start_bridge(self, **kwargs):
        """start_bridge() with a server that binds no port and serves nothing: what happened, in order.
        The lines that the bridge prints are among it."""
        events = []

        class FakeServer:
            def __init__(self, address, handler):
                events.append("bind")

            def serve_forever(self):
                events.append("serve")

            def shutdown(self):
                pass

            def server_close(self):
                pass

        self.addCleanup(setattr, bridge_server, "BRIDGE_TOKEN", bridge_server.BRIDGE_TOKEN)
        self.addCleanup(setattr, bridge_server, "ADB_PATH", None)
        self.addCleanup(bridge_server._STOP.clear)
        self.addCleanup(bridge_server._ADB_READY.set)
        with patch.object(bridge_server, "ReusableThreadingHTTPServer", FakeServer), \
                patch.object(bridge_server, "warm_adb_server", bridge_server._ADB_READY.set), \
                patch.object(bridge_server.signal, "signal"), patch.object(bridge_server, "_log", events.append), \
                patch.dict(os.environ, {bridge_server.TOKEN_ENV: "t" * 16}):
            bridge_server.start_bridge(port=5, **kwargs)
        return events

    def serve(self, files=None):
        """Put a file where the download address of the system points. `files`: the files of the zip file
        (default: an adb that works), the bytes of the whole file, or False for no file at all."""
        system = platform.system()
        if files is None:
            files = {f"platform-tools/{'adb.exe' if system == 'Windows' else 'adb'}": WORKS, "platform-tools/NOTICE.txt": b"A notice"}
        served = self.tmp / "served" / f"{system.lower()}.zip"
        served.parent.mkdir(exist_ok=True)
        served.unlink(missing_ok=True)
        if isinstance(files, dict):
            with zipfile.ZipFile(served, "w") as archive:
                for name, content in files.items():
                    archive.writestr(name, content)
        elif files:
            served.write_bytes(files)
        return served


class TestSearchOrder(SearchCase):
    """The engine, the bridge and the connection layer look for adb in the same places, in the same order."""

    def test_nothing_found(self):
        self.assertEqual(self.engine(), NOT_FOUND)
        # The bridge runs without adb: it names a path that does not start, and run_adb reports that path.
        self.assertEqual(self.bridge(), str(self.tools / "platform-tools" / "adb"))
        self.assertEqual(self.client(), "not found")

    @unittest.skipUnless(os.name == "nt", "the file names that Windows starts")
    def test_windows_takes_only_adb_exe_from_the_path(self):
        stand_in(self.tmp / "one" / "adb")  # a name without .exe could resolve to adb.bat or adb.cmd, which cmd.exe runs
        self.path(self.tmp / "one")
        self.assertEqual(self.engine(), NOT_FOUND)

    def test_search_takes_each_of_its_candidates_as_that_file_or_not_at_all(self):
        # shutil.which() is not asked for them. On Windows it also tries a path with each extension of PATHEXT added (Python
        # 3.12 and later): for an adb.exe that is not there it would answer with adb.exe.bat, which cmd.exe runs.
        with patch("shutil.which", side_effect=AssertionError("the search asked shutil.which()")):
            self.assertEqual((self.engine(), self.bridge(), self.client()), (NOT_FOUND, str(self.tools / "platform-tools" / "adb"), "not found"))
            on_path = stand_in(self.tmp / "one" / ADB)
            self.path(self.tmp / "none", self.tmp / "one")
            self.assertEqual((self.engine(), self.bridge(), self.client()), (on_path, on_path, on_path))

    def test_usual_install_folder_is_the_last_place(self):
        usual = stand_in(self.tmp / "usual" / ADB)
        with patch.object(adb_tools, "STANDARD_CANDIDATES", (usual,)):
            self.assertEqual((self.engine(), self.bridge(), self.client()), (usual, usual, usual))
            on_path = stand_in(self.tmp / "one" / ADB)
            self.path(self.tmp / "one")
            self.assertEqual((self.engine(), self.bridge(), self.client()), (on_path, on_path, on_path))

    def test_path_folders_in_their_order(self):
        first, second = stand_in(self.tmp / "one" / ADB), stand_in(self.tmp / "two" / ADB)
        self.path(self.tmp / "one", self.tmp / "two")
        self.assertEqual((self.engine(), self.bridge(), self.client()), (first, first, first))
        self.path(self.tmp / "none", self.tmp / "two", self.tmp / "one")
        self.assertEqual((self.engine(), self.bridge(), self.client()), (second, second, second))

    @unittest.skipIf(os.name == "nt", "Windows has no execute bit")
    def test_file_without_the_execute_bit_is_passed_over(self):
        first, second = stand_in(self.tmp / "one" / ADB), stand_in(self.tmp / "two" / ADB)
        os.chmod(first, 0o644)
        self.path(self.tmp / "one", self.tmp / "two")
        self.assertEqual((self.engine(), self.bridge(), self.client()), (second, second, second))

    def test_platform_tools_beside_src_come_before_the_path(self):
        stand_in(self.tmp / "one" / ADB)
        self.path(self.tmp / "one")
        bundled = stand_in(self.bundled)
        self.assertEqual((self.engine(), self.bridge(), self.client()), (bundled, bundled, bundled))

    def test_variable_comes_before_the_platform_tools_beside_src(self):
        stand_in(self.bundled)
        chosen = stand_in(self.tmp / "chosen" / "my-adb")
        os.environ[PATH_ENV] = f" {chosen} "  # spaces around the value do not count
        self.assertEqual((self.engine(), self.bridge(), self.client()), (chosen, chosen, chosen))

    def test_path_of_the_caller_comes_first(self):
        stand_in(self.bundled)
        os.environ[PATH_ENV] = stand_in(self.tmp / "variable" / ADB)
        chosen = stand_in(self.tmp / "chosen" / "my-adb")
        self.assertEqual((self.engine("--adb-path", chosen), self.client(chosen)), (chosen, chosen))

    def test_adb_in_the_working_directory_is_never_taken(self):
        planted = self.tmp / "cwd"
        for name in ("adb", "adb.exe"):
            stand_in(planted / name)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(planted)
        os.environ.pop("NoDefaultCurrentDirectoryInExePath", None)  # some shells set it, which hides the problem
        for folders in ((".",), ("", self.tmp / "none")):  # an empty entry also means the working directory
            self.path(*folders)
            self.assertEqual(self.engine(), NOT_FOUND, folders)
            self.assertEqual(self.bridge(), str(self.tools / "platform-tools" / "adb"), folders)
            self.assertEqual(self.client(), "not found", folders)

    def test_missing_or_empty_path_variable_names_no_folder(self):
        # For a missing PATH, Python's own list of folders is os.defpath. On Windows that is ".;C:\bin", and every local
        # account may create C:\bin.
        stand_in(self.tmp / "default" / ADB)
        nothing = (NOT_FOUND, str(self.tools / "platform-tools" / "adb"), "not found")
        with patch.object(os, "defpath", str(self.tmp / "default")):
            self.path()  # an empty PATH
            self.assertEqual((self.engine(), self.bridge(), self.client()), nothing)
            del os.environ["PATH"]  # the patch.dict of setUp puts it back
            self.assertEqual((self.engine(), self.bridge(), self.client()), nothing)


class TestUsualInstallFolders(unittest.TestCase):
    """The folders that are tried last. An adb found there is run without a question, so the list holds no folder
    that somebody else can fill."""

    def test_windows_folders_are_ones_that_only_the_user_or_an_administrator_can_fill(self):
        # Every local account may create a folder directly under C:\, so C:\platform-tools\adb.exe can be anybody's file.
        self.assertTrue(adb_tools.WINDOWS_CANDIDATES)
        for path in adb_tools.WINDOWS_CANDIDATES:
            self.assertRegex(path, r"^%(LOCALAPPDATA|PROGRAMFILES)%\\")

    def test_each_system_tries_only_its_own_folders(self):
        # Before Python 3.13, Windows takes /usr/bin/adb for an absolute path: it means the drive of the working directory.
        rooted = {path.startswith("/") for path in adb_tools.STANDARD_CANDIDATES}
        self.assertEqual(rooted, {os.name != "nt"})


class TestChosenPath(SearchCase):
    """A path that the user chose is used, or the run ends: no other adb is taken in its place."""

    def setUp(self):
        super().setUp()
        self.on_path = stand_in(self.tmp / "one" / ADB)  # the adb that a run would fall back to
        self.path(self.tmp / "one")
        self.wrong = str(self.tmp / "wrong" / "adb")

    def test_engine_ends_with_one_line_that_names_the_flag(self):
        self.assertEqual(self.engine("--adb-path", self.wrong), f"[ERR] --adb-path is not a file: {self.wrong}")
        self.assertEqual((self.code, self.out), (1, ""))
        eng.ConnectionManager.assert_not_called()

    def test_engine_ends_with_one_line_that_names_the_variable(self):
        os.environ[PATH_ENV] = self.wrong
        self.assertEqual(self.engine(), f"[ERR] {PATH_ENV} is not a file: {self.wrong}")
        eng.ConnectionManager.assert_not_called()

    def test_variable_does_not_stand_in_for_a_wrong_flag(self):
        os.environ[PATH_ENV] = self.on_path
        self.assertEqual(self.engine("--adb-path", self.wrong), f"[ERR] --adb-path is not a file: {self.wrong}")
        self.assertEqual(self.client(self.wrong), "not found")

    def test_folder_is_not_a_file(self):
        folder = str(self.tmp / "one")
        self.assertEqual(self.engine("--adb-path", folder), f"[ERR] --adb-path is not a file: {folder}")

    def used(self, chosen):
        """The adb that the engine, the connection layer and the bridge run for a chosen path. The bridge gets it by the variable."""
        os.environ[PATH_ENV] = chosen
        return self.engine("--adb-path", chosen), self.client(chosen), self.bridge()

    def work_in(self, folder):
        folder.mkdir(exist_ok=True)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(folder)

    def test_name_of_a_file_in_the_working_directory_comes_back_with_its_folder(self):
        # It came back as it was typed. Linux and macOS look a program without a folder up in the PATH, so the adb of the
        # PATH was started in the place of the file that was checked, or none.
        here = stand_in(self.tmp / "cwd" / ADB)
        self.work_in(self.tmp / "cwd")
        for found in self.used(ADB):
            self.assertTrue(os.path.isabs(found), found)  # a later change of the working directory does not change the file
            self.assertTrue(os.path.samefile(found, here), found)

    def test_name_that_is_no_file_there_is_the_adb_of_the_path_and_comes_back_with_its_folder(self):
        self.work_in(self.tmp)
        for folder in (self.tmp / "one", "one"):  # a folder of the PATH can be relative to the working directory as well
            self.path(folder)
            for found in self.used(ADB):
                self.assertTrue(os.path.isabs(found), (folder, found))
                self.assertTrue(os.path.samefile(found, self.on_path), (folder, found))

    def test_name_is_not_looked_up_in_the_default_folders_of_python_when_there_is_no_path(self):
        # For a missing PATH, shutil.which() takes os.confstr("CS_PATH") and, where that does not exist (Windows), os.defpath:
        # ".;C:\bin", and every local account may create C:\bin.
        stand_in(self.tmp / "default" / ADB)
        self.work_in(self.tmp)
        del os.environ["PATH"]  # the patch.dict of setUp puts it back
        with patch.object(os, "confstr", side_effect=ValueError, create=True), patch.object(os, "defpath", str(self.tmp / "default")):
            self.assertEqual(self.engine("--adb-path", ADB), f"[ERR] --adb-path is not a file: {ADB}")
            self.assertEqual(self.client(ADB), "not found")

    @unittest.skipIf(os.name == "nt", "a test may not make a symbolic link on every Windows")
    def test_relative_path_through_a_symbolic_link_still_names_the_file_that_the_system_finds(self):
        # "link/../adb" is the adb beside the folder that the link points to. Folded as text it is "adb" in the working
        # directory: another file.
        real = stand_in(self.tmp / "real" / ADB)
        (self.tmp / "real" / "deep").mkdir()
        stand_in(self.tmp / "cwd" / ADB)
        self.work_in(self.tmp / "cwd")
        os.symlink(self.tmp / "real" / "deep", "link")
        chosen = os.path.join("link", os.pardir, ADB)
        for found in self.used(chosen):
            self.assertTrue(os.path.samefile(found, real), found)
            # Only the working directory is added. A link in the path is not replaced by its target: the path stays the one the user knows.
            self.assertEqual(found, os.path.join(os.getcwd(), chosen))

    @unittest.skipIf(os.name == "nt", "Windows has no execute bit")
    def test_file_that_cannot_be_run(self):
        os.chmod(stand_in(Path(self.wrong)), 0o644)
        self.assertEqual(self.engine("--adb-path", self.wrong), f"[ERR] --adb-path is not executable: {self.wrong}")
        os.environ[PATH_ENV] = self.wrong
        self.assertEqual(self.engine(), f"[ERR] {PATH_ENV} is not executable: {self.wrong}")

    def test_connection_layer_takes_no_other_adb(self):
        self.assertEqual(self.client(self.wrong), "not found")
        os.environ[PATH_ENV] = self.wrong
        self.assertEqual(self.client(), "not found")
        with self.assertRaises(AdbNotFoundError) as ctx:
            AdbClient()
        self.assertEqual(str(ctx.exception), f"{PATH_ENV} is not a file: {self.wrong}")

    def test_bridge_does_not_start(self):
        os.environ[PATH_ENV] = self.wrong
        with self.assertRaises(SystemExit) as ctx:
            self.start_bridge()
        self.assertEqual(ctx.exception.code, f"[bridge] refusing to start: {PATH_ENV} is not a file: {self.wrong}")
        del os.environ[PATH_ENV]
        with self.assertRaises(SystemExit) as ctx:
            self.start_bridge(adb_path=self.wrong)
        self.assertEqual(ctx.exception.code, f"[bridge] refusing to start: --adb-path is not a file: {self.wrong}")

    def test_bridge_runs_the_adb_that_the_user_chose(self):
        chosen = stand_in(self.tmp / "chosen" / "my-adb")
        events = self.start_bridge(adb_path=chosen)
        self.assertEqual([event for event in events if event in ("bind", "serve")], ["bind", "serve"])
        self.assertEqual(self.bridge(), chosen)
        # The file is gone while the bridge runs: its requests name that path, and run_adb reports it. No other adb.
        os.remove(chosen)
        self.assertEqual(self.bridge(), chosen)

    def test_bridge_request_names_a_wrong_variable(self):
        # Set after the start, as when the file is removed while the bridge runs.
        os.environ[PATH_ENV] = self.wrong
        self.assertEqual(self.bridge(), self.wrong)

    def test_engine_hands_its_flag_to_the_bridge(self):
        with patch.object(bridge_server, "start_bridge") as start:
            self.assertEqual(eng.main(["--bridge", "--adb-path", self.wrong]), 0)
        start.assert_called_once_with(port=53123, allow_origins=[], adb_path=self.wrong)

    def test_bridge_takes_the_flag_itself(self):
        with patch.object(bridge_server, "start_bridge") as start, \
                patch.object(sys, "argv", ["bridge_server.py", "--adb-path", self.wrong]):
            self.assertEqual(bridge_server.main(), 0)
        start.assert_called_once_with(port=53123, allow_origins=[], adb_path=self.wrong)
        # An empty value (an unset shell variable) must not count as "flag not given": another adb would run.
        with patch.object(bridge_server, "start_bridge") as start, patch.object(sys, "argv", ["bridge_server.py", "--adb-path", ""]), \
                patch("sys.stderr", io.StringIO()) as err, self.assertRaises(SystemExit) as ctx:
            bridge_server.main()
        self.assertEqual(ctx.exception.code, 2)
        self.assertIn("--adb-path needs a value", err.getvalue())
        start.assert_not_called()


class TestBundledAdb(SearchCase):
    """The adb beside src/ was unpacked there, not installed: it is taken only when "adb version" exits with 0."""

    def setUp(self):
        super().setUp()
        self.on_path = stand_in(self.tmp / "one" / ADB)
        self.path(self.tmp / "one")

    def used(self):
        return self.engine(), self.bridge(), self.client()

    def test_one_that_cannot_start_does_not_win_over_the_path(self):
        stand_in(self.bundled, NO_PROGRAM)
        for fetch in ("0", "1"):
            os.environ[FETCH_ENV] = fetch
            self.assertEqual(self.used(), (self.on_path,) * 3, fetch)
        self.assertEqual(self.bundled.read_bytes(), NO_PROGRAM)  # an adb was found: nothing was downloaded over this one

    @unittest.skipIf(os.name == "nt", "a stand-in for adb.exe that Windows can start cannot be written by a test; "
                                      "there setUp replaces the step by a look at the content of the file")
    def test_adb_version_decides(self):
        stand_in(self.bundled, EXITS_WITH_1)
        self.assertEqual(self.used(), (self.on_path,) * 3)
        # Another size: the step is run once for a file as it is, and a file that is written again within one tick
        # of the clock, with the same size, is the same file to it.
        stand_in(self.bundled, WORKS + b"# another file")
        self.assertEqual(self.used(), (str(self.bundled),) * 3)

    def test_same_folder_on_the_path_is_checked_as_well(self):
        stand_in(self.bundled, NO_PROGRAM)
        for folder in (self.bundled.parent, self.tools / "platform-tools" / ".." / "platform-tools"):
            self.path(folder, self.tmp / "one")
            self.assertEqual(self.used(), (self.on_path,) * 3, folder)

    def test_chosen_path_is_not_checked(self):
        # The user named it: it is used, and the first adb command reports what is wrong with it.
        chosen = stand_in(self.bundled, NO_PROGRAM)
        self.assertEqual(self.engine("--adb-path", chosen), chosen)
        os.environ[PATH_ENV] = chosen
        self.assertEqual(self.used(), (chosen,) * 3)


class TestDownload(SearchCase):
    """AI_PHONE_DEBLOATER_FETCH_ADB=1: a command that needs adb downloads the platform-tools when the search finds none."""

    FAILED = r"adb not found, and the download of Android platform-tools failed: (.+)\. " + re.escape(WAYS_OUT)

    def setUp(self):
        super().setUp()
        os.environ[FETCH_ENV] = "1"
        self.served = self.serve()

    def announced(self):
        return f"adb not found. Downloading Android platform-tools from {self.served.as_uri()} into {self.tools}"

    def engine_announced(self):
        return f"  [WARN] {self.announced()}\n"  # a warning: --quiet keeps it

    def engine_served(self, files):
        self.serve(files)
        return self.engine()

    def test_no_download_unless_the_variable_is_1(self):
        for value in (None, "0", "", "2", "true", "yes", "11"):
            with self.subTest(value=value):
                os.environ.pop(FETCH_ENV, None)
                line = NOT_FOUND
                if value is not None:
                    os.environ[FETCH_ENV] = value
                    line += SWITCHED_OFF
                self.assertEqual(self.engine(), line)
                self.assertEqual(self.out, "")
                events = self.start_bridge()  # without adb the bridge starts all the same
                self.assertEqual(events[0], line.removeprefix("[ERR] "))
                self.assertEqual([event for event in events if event in ("bind", "serve")], ["bind", "serve"])
                self.assertEqual(self.bridge(), str(self.tools / "platform-tools" / "adb"))
                self.assertFalse(self.tools.exists())

    def launchers(self):
        """The folder of the launchers beside src/, as a clone and an installed copy have it."""
        folder = self.tmp / "install" / "bin"
        folder.mkdir(parents=True)
        for name in ("debloat.sh", "debloat.bat"):
            (folder / name).write_bytes(b"")
        return folder

    def test_line_names_the_launcher_which_downloads(self):
        del os.environ[FETCH_ENV]  # the tool was started without its launcher, which sets the variable
        self.assertEqual(self.engine(), NOT_FOUND)  # a copy of src/ alone has no launcher
        folder = self.launchers()
        for system, name in (("Linux", "debloat.sh"), ("Darwin", "debloat.sh"), ("Windows", "debloat.bat")):
            with self.subTest(system=system):
                platform.system.return_value = system
                line = f"{NOT_FOUND} Or start the tool with its launcher ({folder / name}), which downloads adb from dl.google.com."
                self.assertEqual(self.engine(), line)
                self.assertEqual(self.start_bridge()[0], line.removeprefix("[ERR] "))
        self.assertFalse(self.tools.exists())

    def test_line_names_no_launcher_that_would_download_nothing_either(self):
        self.launchers()
        os.environ[FETCH_ENV] = "0"  # a launcher keeps a value that the user set
        self.assertEqual(self.engine(), NOT_FOUND + SWITCHED_OFF)
        # No download exists for these: no launcher helps, and no variable switches anything off.
        for system, machine in (("FreeBSD", "x86_64"), ("Linux", "aarch64")):
            platform.system.return_value, platform.machine.return_value = system, machine
            for value in (None, "0"):
                with self.subTest(system=system, value=value):
                    os.environ.pop(FETCH_ENV, None)
                    if value is not None:
                        os.environ[FETCH_ENV] = value
                    self.assertEqual(self.engine(), NOT_FOUND)

    def test_download_is_checked_and_used(self):
        self.assertEqual(self.engine(), str(self.bundled))
        self.assertEqual(self.out, self.engine_announced())  # what, from where, into which folder
        self.assertEqual(os.listdir(self.tools), ["platform-tools"])
        self.assertEqual(sorted(os.listdir(self.bundled.parent)), sorted([ADB, "NOTICE.txt"]))
        self.assertTrue(os.access(self.bundled, os.X_OK))
        # The next run finds it beside src/: nothing is asked of the download address again.
        self.serve(False)
        self.assertEqual(self.engine(), str(self.bundled))
        self.assertEqual(self.out, "")
        self.assertEqual((self.bridge(), self.client()), (str(self.bundled),) * 2)

    def test_quiet_run_still_says_that_it_downloads(self):
        self.assertEqual(self.engine("--quiet"), str(self.bundled))
        self.assertEqual((self.out, self.err), ("", self.engine_announced()))

    def test_value_with_spaces_around_it(self):
        os.environ[FETCH_ENV] = " 1 "  # "set NAME=1 & command" in a batch file leaves the space in the value
        self.assertEqual(self.engine(), str(self.bundled))

    def test_each_system_has_its_own_download(self):
        for system, machine, name in (("Linux", "amd64", "adb"), ("Darwin", "arm64", "adb"), ("Windows", "ARM64", "adb.exe")):
            with self.subTest(system=system):
                platform.system.return_value, platform.machine.return_value = system, machine
                self.served = self.serve()
                self.assertEqual(self.served.name, f"{system.lower()}.zip")
                self.assertEqual(self.engine(), str(self.tools / "platform-tools" / name))
                self.assertEqual(self.out, self.engine_announced())
                shutil.rmtree(self.tools)

    def test_linux_on_another_cpu_downloads_nothing(self):
        platform.system.return_value = "Linux"
        self.serve()  # a download would work
        for machine in ("aarch64", "armv7l", "riscv64", "i686", ""):
            with self.subTest(machine=machine):
                platform.machine.return_value = machine
                self.assertEqual(self.engine(), "[ERR] adb not found. Google ships adb for x86-64 Linux only: install adb with the "
                                                "package manager of your distribution (the package is named adb or android-tools), "
                                                "or name one with --adb-path.")
                self.assertEqual(self.out, "")
                self.assertFalse(self.tools.exists())

    def test_system_without_a_download(self):
        platform.system.return_value = "FreeBSD"
        self.serve()
        self.assertEqual(self.engine(), NOT_FOUND)
        self.assertFalse(self.tools.exists())

    def test_failed_download_is_one_line_and_leaves_nothing(self):
        good = self.served.read_bytes()
        cases = {
            "a web page in place of the zip file": b"<!DOCTYPE html><html><body>Sign in to the network</body></html>",
            "a zip file that was cut off": good[:len(good) // 2],
            "a zip file with a damaged member": good.replace(b"exit 0", b"exit 9", 1),
            "a zip file without adb": {"platform-tools/NOTICE.txt": b"A notice"},
            "an adb that cannot start": {f"platform-tools/{ADB}": NO_PROGRAM},
            "nothing at the address": False,
        }
        for title, files in cases.items():
            with self.subTest(title):
                # "." matches no line break: it is one line
                self.assertRegex(self.engine_served(files), r"\A\[ERR\] " + self.FAILED + r"\Z")
                self.assertEqual(self.out, self.engine_announced())
                self.assertEqual(os.listdir(self.tools), [])

    @unittest.skipIf(os.name == "nt", "Windows has no mode bits: there the rights are those of the folder's access list")
    def test_download_is_unpacked_with_the_rights_that_the_tools_folder_gives(self):
        # tempfile.mkdtemp() makes a folder for its owner alone. From Python 3.12.4 on, Windows gives all that is unpacked
        # into such a folder to the owner alone, and the files keep that after the move to platform-tools: another
        # account, or the same user without administrator rights after a first run with them, could not read the adb.
        modes = {}

        def starts(path):
            work = Path(path).parent.parent  # <work folder>/platform-tools/adb
            modes[work.name] = stat.S_IMODE(work.stat().st_mode)
            return True

        self.addCleanup(os.umask, os.umask(0o022))
        with patch.object(adb_tools, "adb_starts", starts):
            self.assertEqual(self.engine(), str(self.bundled))
        self.assertEqual([mode for name, mode in modes.items() if name != "tools"], [0o755], modes)

    def test_adb_of_the_download_must_start(self):
        for files in ({f"platform-tools/{ADB}": NO_PROGRAM}, {"platform-tools/NOTICE.txt": b"A notice"}):
            self.assertEqual(self.engine_served(files), "[ERR] adb not found, and the download of Android platform-tools failed: "
                                                        f"it holds no adb that starts on this computer. {WAYS_OUT}")

    def test_folder_that_cannot_be_written(self):
        (self.tmp / "install").write_bytes(b"")  # a file where the folder of tools/ would be: nothing can be made below it
        self.assertRegex(self.engine(), r"\A\[ERR\] " + self.FAILED + r"\Z")

    def test_failed_download_leaves_the_platform_tools_that_were_there(self):
        stand_in(self.bundled, NO_PROGRAM)
        self.assertRegex(self.engine_served(b"no zip file"), self.FAILED)
        self.assertEqual(os.listdir(self.tools), ["platform-tools"])
        self.assertEqual(self.bundled.read_bytes(), NO_PROGRAM)

    def test_download_replaces_an_adb_beside_src_that_cannot_start(self):
        stand_in(self.bundled, NO_PROGRAM)
        (self.bundled.parent / "old file").write_bytes(b"")
        self.assertEqual(self.engine(), str(self.bundled))
        self.assertEqual(self.bundled.read_bytes(), WORKS)
        self.assertEqual(os.listdir(self.tools), ["platform-tools"])
        # Replaced, not mixed with the old files.
        self.assertEqual(sorted(os.listdir(self.bundled.parent)), sorted([ADB, "NOTICE.txt"]))

    def test_folder_that_windows_does_not_let_go_yet_is_moved_a_moment_later(self):
        # Windows renames no folder while a virus scanner still reads a file that was just written into it.
        refused = [PermissionError(13, "Access is denied")] * 3
        real = os.replace

        def replace(source, target):
            if refused:
                raise refused.pop()
            real(source, target)

        with patch("os.replace", replace), patch.object(adb_tools, "time") as clock:
            self.assertEqual(self.engine(), str(self.bundled))
        self.assertEqual(clock.sleep.call_count, 3)
        shutil.rmtree(self.tools)
        with patch("os.replace", side_effect=PermissionError(13, "Access is denied")), patch.object(adb_tools, "time"):
            self.assertRegex(self.engine(), r"\A\[ERR\] " + self.FAILED + r"\Z")  # it does not wait for ever
        self.assertEqual(os.listdir(self.tools), [])

    def swap(self, error, back=None):
        """The line that a run ends with when the folder of the download cannot be moved into place: every try of that
        move raises `error`. `back` is what the move raises that puts the folder back which was there; that folder holds
        a file of its own beside its adb."""
        stand_in(self.bundled, NO_PROGRAM)  # an adb that does not start, or nothing would be downloaded
        (self.bundled.parent / "kept").write_bytes(b"")
        real = os.replace

        def replace(source, target):
            if Path(target) == self.bundled.parent:  # a folder goes into place: the new one, or the one that was there
                if works_by_content(os.path.join(source, ADB)):
                    raise error
                if back:
                    raise back
            real(source, target)

        with patch("os.replace", replace), patch.object(adb_tools, "time"):
            return self.engine()

    def test_swap_that_fails_puts_back_the_platform_tools_that_were_there(self):
        # By then they lay in the folder that the download was unpacked into, and they were removed with it.
        line = self.swap(PermissionError(13, "Access is denied"))
        self.assertRegex(line, r"\A\[ERR\] " + self.FAILED + r"\Z")
        self.assertIn("Access is denied", line)
        self.assertEqual(os.listdir(self.tools), ["platform-tools"])
        self.assertEqual(sorted(os.listdir(self.bundled.parent)), sorted([ADB, "kept"]))
        self.assertEqual(self.bundled.read_bytes(), NO_PROGRAM)

    def test_ctrl_c_during_the_swap_puts_them_back_as_well(self):
        # _move() waits between its tries, and Ctrl+C can come while it does. It ends the run: it is no failed download.
        self.assertEqual((self.swap(KeyboardInterrupt()), self.code), ("", 130))
        self.assertEqual(os.listdir(self.tools), ["platform-tools"])
        self.assertEqual(sorted(os.listdir(self.bundled.parent)), sorted([ADB, "kept"]))

    def test_swap_that_cannot_be_undone_ends_with_the_error_of_the_swap(self):
        line = self.swap(PermissionError(13, "Access is denied"), back=OSError(5, "Input/output error"))
        self.assertRegex(line, r"\A\[ERR\] " + self.FAILED + r"\Z")
        self.assertIn("Access is denied", line)
        self.assertNotIn("Input/output error", line)
        self.assertEqual(os.listdir(self.tools), [])  # nothing more can be done: the folder of the download is still removed

    def test_wrong_chosen_path_downloads_nothing(self):
        wrong = str(self.tmp / "wrong" / "adb")
        self.assertEqual(self.engine("--adb-path", wrong), f"[ERR] --adb-path is not a file: {wrong}")
        os.environ[PATH_ENV] = wrong
        self.assertEqual(self.engine(), f"[ERR] {PATH_ENV} is not a file: {wrong}")
        self.assertFalse(self.tools.exists())

    def test_what_a_server_says_cannot_drive_the_terminal(self):
        refusal = urllib.error.HTTPError(self.served.as_uri(), 403, "Forbidden\x1b[2J\r\nTraceback " + "x" * 5000, None, None)
        with patch("urllib.request.urlopen", side_effect=refusal):
            line = self.engine()
        self.assertRegex(line, r"\A\[ERR\] " + self.FAILED + r"\Z")
        self.assertIn("HTTP Error 403: Forbidden?[2J Traceback xxx", line)
        self.assertTrue(line.isprintable())
        self.assertLess(len(line), 500)
        self.assertEqual(os.listdir(self.tools), [])

    def test_certificate_that_this_python_cannot_verify(self):
        # What urllib raises on a Mac whose Python of python.org has no certificates yet, and on every system behind a
        # proxy that reads TLS. Only the first has the file that repairs it.
        self.assertEqual(adb_tools.MAC_CERTIFICATES.format(3, 13), "/Applications/Python 3.13/Install Certificates.command")
        place = str(self.tmp / "Python {}.{}" / "Install Certificates.command")
        fix = Path(place.format(*sys.version_info[:2]))
        refusal = urllib.error.URLError(ssl.SSLCertVerificationError(
            1, "[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: unable to get local issuer certificate (_ssl.c:1020)"))
        failed = f"[ERR] adb not found, and the download of Android platform-tools failed: {refusal}. "
        said = "This Python could not verify the certificate of dl.google.com. "
        with patch("urllib.request.urlopen", side_effect=refusal), patch.object(adb_tools, "MAC_CERTIFICATES", place):
            for there in (False, True):
                if there:
                    fix.parent.mkdir()
                    fix.write_bytes(b"")
                for system in ("Darwin", "Linux", "Windows"):
                    with self.subTest(system=system, there=there):
                        platform.system.return_value = system
                        how = f'Run "{fix}" once, then start again. ' if there and system == "Darwin" else ""
                        self.assertEqual(self.engine(), failed + said + how + WAYS_OUT)
                        self.assertRegex(self.err.strip(), r"\A\[ERR\] " + self.FAILED + r"\Z")
                        self.assertEqual(self.start_bridge()[1], (failed + said + how + WAYS_OUT).removeprefix("[ERR] "))
            # Another failure of TLS is not a certificate that could not be verified.
            other = urllib.error.URLError(ssl.SSLError(1, "[SSL: WRONG_VERSION_NUMBER] wrong version number (_ssl.c:1020)"))
            urllib.request.urlopen.side_effect = other
            platform.system.return_value = "Darwin"
            self.assertEqual(self.engine(), f"[ERR] adb not found, and the download of Android platform-tools failed: {other}. {WAYS_OUT}")

    def test_failed_download_on_a_python_without_the_ssl_module(self):
        with patch.dict(sys.modules, {"ssl": None}):  # as on a Python that was built without OpenSSL
            self.assertRegex(self.engine_served(b"no zip file"), r"\A\[ERR\] " + self.FAILED + r"\Z")

    def test_command_that_needs_no_adb_downloads_nothing(self):
        eng.SnapshotManager.return_value.list_backups.return_value = []
        with patch("sys.stdout", io.StringIO()) as out:
            self.assertEqual(eng.main(["--list-snapshots"]), 0)
            for flag in ("--version", "--help"):
                with self.assertRaises(SystemExit) as ctx:
                    eng.main([flag])
                self.assertEqual(ctx.exception.code, 0)
                with patch.object(sys, "argv", ["bridge_server.py", flag]), self.assertRaises(SystemExit) as ctx:
                    bridge_server.main()
                self.assertEqual(ctx.exception.code, 0)
        self.assertIn("No backup snapshots found.", out.getvalue())
        self.assertEqual(self.client(), "not found")  # the connection layer alone downloads nothing either
        self.assertFalse(self.tools.exists())

    def test_bridge_downloads_before_it_serves(self):
        events = self.start_bridge()
        self.assertEqual(events[0], self.announced())
        self.assertEqual([event for event in events if event in ("bind", "serve")], ["bind", "serve"])
        self.assertEqual(self.bridge(), str(self.bundled))

    def test_request_to_the_bridge_downloads_nothing(self):
        # Only the start downloads: a request must not wait that long, and a web page must not start a download.
        self.assertEqual(self.bridge(), str(self.tools / "platform-tools" / "adb"))
        self.assertFalse(self.tools.exists())

    def test_ctrl_c_ends_a_bridge_that_downloads(self):
        # KeyboardInterrupt is caught here too: a bridge that lets it through fails this test and does not end the test run.
        with patch("urllib.request.urlopen", side_effect=KeyboardInterrupt), self.assertRaises((SystemExit, KeyboardInterrupt)) as ctx:
            self.start_bridge()
        self.assertEqual(getattr(ctx.exception, "code", None), 130, repr(ctx.exception))
        self.assertEqual(os.listdir(self.tools), [])

    def test_bridge_starts_without_adb_when_the_download_fails(self):
        self.serve(b"no zip file")
        events = self.start_bridge()
        self.assertEqual(events[0], self.announced())
        self.assertRegex(events[1], r"\A" + self.FAILED + r"\Z")
        self.assertEqual([event for event in events if event in ("bind", "serve")], ["bind", "serve"])
        self.assertEqual(self.bridge(), str(self.tools / "platform-tools" / "adb"))
        self.assertEqual(os.listdir(self.tools), [])


if __name__ == "__main__":
    unittest.main()
