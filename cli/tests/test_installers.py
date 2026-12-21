"""
AI-Phone-Debloater — The one-line installers web/public/run.sh, bridge.sh and run.ps1, run against an archive built from this tree
"""

import hashlib
import os
import re
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from functools import partial
from http.server import (
    BaseHTTPRequestHandler,
    SimpleHTTPRequestHandler,
    ThreadingHTTPServer,
)
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_launcher import BASH, ROOT, UNIX_ONLY, StubBin
from test_launcher_windows import TIME_LIMIT, InstalledCopy
from test_launcher_windows import VERSION as OLD_VERSION

sys.path.insert(0, str(ROOT / "cli" / "src"))
import bridge_server

VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
# What run.sh and run.ps1 print before they start the launcher. Behind it comes the command, which each system has its own.
INSTALLED_IN = "[INFO] Installed in ~/.ai-phone-debloater. Start it again, also with options: "
START_AGAIN = "bash ~/.ai-phone-debloater/bin/debloat.sh --help"
START_AGAIN_ON_WINDOWS = '& "$HOME\\.ai-phone-debloater\\bin\\debloat.bat" --help'
# The name of the temporary folder of run.ps1.
GUID = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")


class OtherProgram(BaseHTTPRequestHandler):
    """Something that is not the bridge and answers every GET with 200."""

    def do_GET(self):
        body = b'{"status": "ok"}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class Files(SimpleHTTPRequestHandler):
    """Answers with the files of one folder, and with a page of HTML for the folder itself."""

    def log_message(self, *args):
        pass


class Download:
    """For a TestCase: the archive that the scripts download, built from this tree, and the text of a script that
    takes its download and its folders from the test."""

    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.archive = Path(folder.name).resolve() / "main.zip"
        with zipfile.ZipFile(cls.archive, "w") as archive:  # what GitHub serves: the tracked files under one top folder
            for path in (ROOT / "VERSION", *sorted((ROOT / "cli").rglob("*"))):
                inside = path.relative_to(ROOT)
                if "__pycache__" not in inside.parts and inside.parts[:2] not in (("cli", "tools"), ("cli", "backups")):
                    archive.write(path, Path("AI-Phone-Debloater-main") / inside)

    def script(self, name, **variables):
        """The text of web/public/<name> with the one line that sets each of these variables replaced."""
        lines = (ROOT / "web" / "public" / name).read_text(encoding="utf-8").splitlines(keepends=True)
        powershell = name.endswith(".ps1")
        for variable, value in variables.items():
            sets = re.compile(rf"\${variable}\s*=" if powershell else f"{variable}=")
            found = [number for number, line in enumerate(lines) if sets.match(line)]
            self.assertEqual(len(found), 1, f"lines of {name} that set {variable}")
            # PowerShell takes a text in single quotes as it stands. Two of them stand for one inside the text.
            lines[found[0]] = "${} = '{}'\n".format(variable, value.replace("'", "''")) if powershell else f"{variable}={shlex.quote(value)}\n"
        return "".join(lines)

    def serve(self, handler):
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server.server_address[1]

    def old_install(self, version, folder):
        """What an earlier start left: files that the new version no longer has, a snapshot that an older version saved,
        and the platform-tools that the engine downloaded."""
        for name, text in (("VERSION", version + "\n"), ("src/module_of_an_old_version.py", ""), ("rules/rule_file_of_an_old_version.json", "{}"),
                           ("backups/snapshot.json", "{}"), ("tools/platform-tools/adb", "")):
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            (folder / name).write_text(text, encoding="utf-8")

    @staticmethod
    def files(folder):
        """Every file of an install folder with a checksum of what it holds, but for what Python writes there when it runs the engine."""
        return {path.relative_to(folder).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest() for path in folder.rglob("*")
                if path.is_file() and "__pycache__" not in path.parts}


@UNIX_ONLY
class TestInstallers(Download, StubBin, unittest.TestCase):
    """No test here uses the network or port 53123: the archive is a file, each script asks a port of the test
    for /health, and AI_PHONE_DEBLOATER_FETCH_ADB=0 forbids the engine to download adb."""

    def setUp(self):
        self.make_bin()
        self.installed = self.home / ".ai-phone-debloater"
        # A name that must not end up inside code: a script that pastes it into shell code calls the recorder "ran-as-code".
        self.cwd, self.scratch = self.tmp / "cwd", self.tmp / "user's \"tmp\" $(ran-as-code 1) `ran-as-code 2`"
        self.cwd.mkdir()
        self.scratch.mkdir()
        self.recorder("ran-as-code")
        self.link("curl", "unzip", "find", "head", "tr", "mkdir", "cp", "rm", "od", "dirname")
        self.link("grep", "sleep")  # for the stubs that wait, not for the scripts
        # Called without a template, the mktemp of macOS asks the system for the folder, not TMPDIR. This one refuses any
        # call but one with a full template inside TMPDIR: a script whose temporary files would land elsewhere on macOS,
        # where no check here sees them, fails on every system.
        real_mktemp = shutil.which("mktemp") or self.skipTest("mktemp is not installed")
        self.stub("mktemp", f'case "$2" in "$TMPDIR"/*) exec {shlex.quote(real_mktemp)} "$@" ;; esac\n'
                            'echo "mktemp: called without a full template inside TMPDIR" >&2\nexit 1\n')
        (self.bin / "bash").symlink_to(BASH)
        self.recorder("xdg-open")
        self.recorder("open")
        real = shlex.quote(sys.executable)
        # The real interpreter answers the version check of the launcher and unpacks for the installers. It runs
        # the engine too, except as the menu, which would wait for keys, and as the bridge, which would bind port
        # 53123. Any other call is recorded, not run. The stand-in for the bridge stays, as the real one does, until
        # the page with its token was opened: bridge.sh does not wait for the opener, and in the terminal of a test
        # the end of the script is a hang-up for an opener that has not written its line yet.
        self.stub("python3", 'case "$1" in\n'
                             f'    -c|-I) exec {real} "$@" ;;\n'
                             '    */debloat_engine.py)\n'
                             '        [ -t 0 ] && stdin=terminal || stdin=other\n'
                             '        ' + self.record("engine", '"${AIPD_BRIDGE_TOKEN-}"', '"$stdin"')
                             + '        case "${2-}" in\n'
                             '            --interactive) exit 0 ;;\n'
                             '            --bridge) ' + self.until_logged('"#token=$AIPD_BRIDGE_TOKEN"') + '                exit 0 ;;\n'
                             '        esac\n'
                             f'        exec {real} "$@" ;;\n'
                             'esac\n' + self.record("python3"))

    def until_logged(self, text):
        """Shell code for a stub: waits until the call log holds this text, at most 10 seconds."""
        return f"n=0; until grep -q -- {text} {shlex.quote(str(self.log))} || [ $n -ge 100 ]; do sleep 0.1; n=$((n + 1)); done\n"

    def env(self, **extra):
        """Temporary files of a script stay inside the folder of the test, and the engine may not download adb."""
        return super().env(TMPDIR=str(self.scratch), AI_PHONE_DEBLOATER_FETCH_ADB="0", **extra)

    def pipe_to_bash(self, script, *args, **env):
        """Like "curl ... | bash" without a terminal, or with arguments like "curl ... | bash -s -- --version"."""
        return subprocess.run([BASH, *(["-s", "--", *args] if args else [])], input=script, env=self.env(**env), cwd=self.cwd,
                              capture_output=True, text=True, start_new_session=True, timeout=120, check=False)

    def assert_installed(self):
        self.assertTrue((self.installed / "bin" / "debloat.sh").is_file())
        self.assertTrue((self.installed / "src" / "debloat_engine.py").is_file())
        self.assertTrue((self.installed / "rules" / "critical-do-not-touch.json").is_file())
        self.assertEqual((self.installed / "VERSION").read_text(encoding="utf-8").strip(), VERSION)
        self.assertEqual(list(self.scratch.iterdir()), [], "the script left temporary files behind")
        self.assertNotIn("ran-as-code", [call[0] for call in self.calls()], "the script ran the name of the temporary folder as code")

    def closed_port(self):
        """A port that refuses connections: bound, so that nothing else takes it, and not listening."""
        sock = socket.socket()
        self.addCleanup(sock.close)
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]

    def run_sh(self):
        return self.script("run.sh", ARCHIVE_URL=self.archive.as_uri())

    def bridge_sh(self, health_port):
        return self.script("bridge.sh", ARCHIVE_URL=self.archive.as_uri(), HEALTH_URL=f"http://127.0.0.1:{health_port}/health")

    def plant_zipfile_module(self):
        """A zipfile.py in the folder where the user's terminal stands; it leaves a marker when Python loads it."""
        marker = self.tmp / "planted-module-was-loaded"
        (self.cwd / "zipfile.py").write_text(f"open({str(marker)!r}, 'w').close()\n", encoding="utf-8")
        return marker

    def test_run_sh_installs_the_cli_and_starts_the_launcher(self):
        result = self.pipe_to_bash(self.run_sh())
        # Without a terminal the launcher starts the engine with no arguments, and the engine says how it is used.
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("no action given and stdin is not a terminal", result.stderr)
        self.assertNotIn("/dev/tty", result.stderr)
        # The last two lines of the script itself. The launcher writes its own lines to the error stream, and this engine wrote there too.
        self.assertTrue(result.stdout.endswith(f"{INSTALLED_IN}{START_AGAIN}\n[INFO] Launching the debloater...\n"), result.stdout)
        self.assert_installed()
        version = subprocess.run([BASH, str(self.installed / "bin" / "debloat.sh"), "--version"], env=self.env(), cwd=self.cwd,
                                 stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(version.returncode, 0, version.stderr)
        self.assertIn(f"Launching AI-Phone-Debloater v{VERSION}...\n", version.stderr)
        self.assertEqual(version.stdout, f"debloat_engine.py {VERSION}\n")

    def test_run_sh_gives_its_arguments_to_the_launcher(self):
        """As in "curl ... | bash -s -- --version": what stands behind "--" are the arguments of the script."""
        engine = str(self.installed / "src" / "debloat_engine.py")
        result = self.pipe_to_bash(self.run_sh(), "--version", "one argument")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.endswith(f"debloat_engine.py {VERSION}\n"), result.stdout)
        self.assertEqual(self.calls(), [["engine", "", "other", engine, "--version", "one argument"]])
        self.log.unlink()
        # In a terminal window another line of the script starts the launcher.
        code, shown = self.on_terminal([BASH, "-s", "--", "--version", "one argument"], script=self.run_sh())
        self.assertEqual(code, 0, shown)
        self.assertTrue(shown.endswith(f"debloat_engine.py {VERSION}\n"), shown)
        self.assertEqual(self.calls(), [["engine", "", "terminal", engine, "--version", "one argument"]])

    def test_the_command_that_run_sh_prints_starts_the_tool_also_from_a_home_folder_with_a_blank(self):
        self.home = self.tmp / "home of the user"
        self.home.mkdir()
        self.installed = self.home / ".ai-phone-debloater"
        self.assertIn(f"{INSTALLED_IN}{START_AGAIN}\n", self.pipe_to_bash(self.run_sh()).stdout)
        self.assert_installed()
        again = subprocess.run([BASH, "-c", START_AGAIN], env=self.env(), cwd=self.cwd, stdin=subprocess.DEVNULL,
                               capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertIn("usage: debloat_engine.py", again.stdout)
        self.assertEqual(self.calls()[-1], ["engine", "", "other", str(self.installed / "src" / "debloat_engine.py"), "--help"])

    def test_run_sh_that_arrives_cut_off_changes_nothing(self):
        """Under "curl ... | bash" a script is run while it arrives. Cut behind the line that clears the old install, the
        lines that came would leave the install folder without the CLI. Cut inside its last line, behind "main", the
        script would install and start the tool without the arguments of the user."""
        old = self.installed / "src" / "module_of_the_old_version.py"
        old.parent.mkdir(parents=True)
        old.write_text("", encoding="utf-8")
        script = self.run_sh()
        last = script.rindex("\n", 0, -1) + 1
        self.assertEqual(script[last:], '{ main "$@"; exit; }\n')
        # Behind the line that clears the old install, and at every place of the last line in front of its closing brace.
        for cut in (script.index("\n", script.index("-exec rm -rf")) + 1, *range(last, len(script) - 1)):
            with self.subTest(cut=cut):
                self.pipe_to_bash(script[:cut], "--version")
                self.assertEqual(sorted(path.name for path in self.installed.rglob("*")), ["module_of_the_old_version.py", "src"])
                self.assertEqual((list(self.scratch.iterdir()), self.calls()), ([], []))

    def copy_of_another_version(self):
        """A complete copy that an earlier start installed, of a version that the archive does not hold. Returns its files."""
        self.pipe_to_bash(self.run_sh())
        self.assert_installed()
        (self.installed / "VERSION").write_text("0.0.1\n", encoding="utf-8")
        self.log.unlink()
        return self.files(self.installed)

    def test_run_sh_starts_the_installed_copy_when_the_download_fails_or_cannot_be_unpacked(self):
        """A restore must not need the network. Up to the end of the unpacking the script has changed nothing in the
        install folder, so the copy of an earlier start is still complete."""
        before = self.copy_of_another_version()
        page = self.tmp / "page-of-a-network-that-wants-a-sign-in.zip"
        page.write_text("<html></html>", encoding="utf-8")
        missing, page = (self.tmp / "no-such-file.zip").as_uri(), page.as_uri()
        # The last case has no unzip: there python3 unpacks.
        for url, unzip, problem in ((missing, True, "The download failed."), (page, True, "The download could not be unpacked."),
                                    (page, False, "The download could not be unpacked.")):
            with self.subTest(problem=problem, unzip=unzip):
                if not unzip:
                    self.unlink("unzip")
                self.log.unlink(missing_ok=True)
                result = self.pipe_to_bash(self.script("run.sh", ARCHIVE_URL=url), "--version")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(f"[WARN] {problem} Starting the installed version 0.0.1 as it is, without an update.\n", result.stderr)
                self.assertTrue(result.stdout.endswith(f"{INSTALLED_IN}{START_AGAIN}\n[INFO] Launching the debloater...\n"
                                                       "debloat_engine.py 0.0.1\n"), result.stdout)
                self.assertEqual(self.calls(), [["engine", "", "other", str(self.installed / "src" / "debloat_engine.py"), "--version"]])
                self.assertEqual((self.files(self.installed), list(self.scratch.iterdir())), (before, []))

    def test_run_sh_without_a_complete_copy_ends_with_the_error_of_the_download(self):
        script = self.script("run.sh", ARCHIVE_URL=(self.tmp / "no-such-file.zip").as_uri())
        for lacks in (None, "VERSION", "the content of VERSION", "bin/debloat.sh"):  # None: nothing is installed
            with self.subTest(lacks=lacks):
                self.fresh(self.installed)
                if lacks:
                    self.copy_of_another_version()
                    if lacks == "the content of VERSION":  # a sync that ended while it copied the file can leave it so
                        (self.installed / "VERSION").write_bytes(b"")
                    else:
                        (self.installed / lacks).unlink()
                before = self.files(self.installed)
                result = self.pipe_to_bash(script, "--version")
                # 37 is the exit code of curl for a file that it cannot read.
                self.assertEqual((result.returncode, self.calls(), self.installed.exists(), self.files(self.installed), list(self.scratch.iterdir())),
                                 (37, [], bool(lacks), before, []), result.stderr)
                self.assertNotIn("[WARN]", result.stderr)

    def test_run_sh_does_not_start_the_installed_copy_when_the_user_stopped_the_script(self):
        """Ctrl+\\ ends curl or unzip and not bash, which ignores that key: the script sees a command that a signal ended.
        Ctrl+C ends the unzip of Info-ZIP with its exit code 80, not by the signal, so bash goes on with the script.
        Neither is a failed download: who stops the script does not want the tool to start."""
        before = self.copy_of_another_version()
        for tool, ends, code in (("curl", "kill -TERM $$\n", 128 + signal.SIGTERM), ("unzip", "exit 80\n", 80)):
            with self.subTest(stopped=tool):
                self.log.unlink(missing_ok=True)
                self.stub(tool, ends)
                result = self.pipe_to_bash(self.run_sh(), "--version")
                # The real tool comes back in front of the assertion: should it fail, the next case must not get this stand-in.
                self.unlink(tool)
                self.link(tool)
                self.assertEqual((result.returncode, self.calls(), self.files(self.installed), list(self.scratch.iterdir())),
                                 (code, [], before, []), result.stderr)

    def scripts(self):
        return (("run.sh", self.run_sh()), ("bridge.sh", self.bridge_sh(self.closed_port())))

    def fresh(self, folder):
        """A subtest starts as a test does: without this folder, with an empty scratch folder and an empty call log.
        What one script left can then neither pass nor fail the subtest of the other."""
        for used in (folder, self.scratch):
            shutil.rmtree(used, ignore_errors=True)
        self.scratch.mkdir()
        self.log.unlink(missing_ok=True)

    def test_an_update_removes_the_files_of_the_old_version_and_keeps_the_snapshots(self):
        """The engine reads every rule file that lies in rules/: one that the new version no longer has must not stay.
        The platform-tools stay only when the version is the same."""
        for name, script in self.scripts():
            for version, tools_kept in ((VERSION, True), ("0.0.1", False)):
                with self.subTest(script=name, installed=version):
                    self.fresh(self.installed)
                    self.old_install(version, self.installed)
                    self.pipe_to_bash(script)
                    self.assert_installed()
                    left = {str(path.relative_to(self.installed)) for path in self.installed.rglob("*_old_version.*")}
                    self.assertEqual((left, (self.installed / "backups" / "snapshot.json").read_text(encoding="utf-8"),
                                      (self.installed / "tools" / "platform-tools" / "adb").is_file()), (set(), "{}", tools_kept))

    def test_an_install_folder_that_is_a_link_keeps_what_else_lies_behind_the_link(self):
        """The folder behind a link that the user made can hold more than the tool: the clean-up line deletes nothing
        through the link, at the same version and at an update. (At an update tools/ goes there too, as in a folder.)"""
        real = self.tmp / "other disk"
        # With and without a space in the name: a clean-up that splits names at spaces spares only the first three.
        mine = ("file of the user.txt", "docs of the user/notes.txt", ".hidden of the user", "notes.txt", "photos/1.jpg", ".profile")
        for name, script in self.scripts():
            for version in (VERSION, "0.0.1", None):  # None: the first install, into a folder that holds no VERSION file yet
                with self.subTest(script=name, installed=version):
                    self.fresh(real)
                    shutil.rmtree(self.installed, ignore_errors=True)  # a folder that a broken script put in the place of the link
                    self.installed.unlink(missing_ok=True)
                    self.installed.symlink_to(real, target_is_directory=True)
                    self.old_install(version or VERSION, real)
                    if version is None:
                        (real / "VERSION").unlink()
                    for file in mine:
                        (real / file).parent.mkdir(exist_ok=True)
                        (real / file).write_text("mine", encoding="utf-8")
                    self.pipe_to_bash(script)
                    self.assert_installed()
                    self.assertEqual((self.installed.is_symlink(), [(real / file).is_file() and (real / file).read_text(encoding="utf-8") for file in mine],
                                      (real / "backups" / "snapshot.json").read_text(encoding="utf-8"),
                                      (real / "tools" / "platform-tools" / "adb").is_file()), (True, ["mine"] * len(mine), "{}", version == VERSION))

    def test_a_sync_that_is_stopped_leaves_no_folder_that_run_sh_starts_without_a_network(self):
        """A sync that is stopped inside its clean-up line can leave bin/ while src/ is gone. VERSION, the mark of a
        complete copy, goes first: the next start without a network does not take that folder for a complete copy.
        bridge.sh writes the same folder, so its sync must do the same."""
        find = shlex.quote(shutil.which("find"))
        offline = self.script("run.sh", ARCHIVE_URL=(self.tmp / "no-such-file.zip").as_uri())
        for name, script in self.scripts():
            with self.subTest(script=name):
                self.fresh(self.installed)
                self.copy_of_another_version()
                # The clean-up line is the one find with -exec. This find removes src alone, then ends the script that called it.
                self.stub("find", f'case " $* " in *" -exec "*) rm -rf "$1/src"; kill -9 "$PPID"; exit 1 ;; esac\nexec {find} "$@"\n')
                stopped = self.pipe_to_bash(script)
                self.stub("find", f'exec {find} "$@"\n')
                self.assertEqual((stopped.returncode, (self.installed / "src").exists(), (self.installed / "bin" / "debloat.sh").is_file()),
                                 (-signal.SIGKILL, False, True), stopped.stderr)
                self.log.unlink(missing_ok=True)
                result = self.pipe_to_bash(offline, "--version")
                self.assertEqual((result.returncode, self.calls()), (37, []), result.stderr)

    def test_a_copy_that_fails_in_a_linked_folder_leaves_no_folder_that_run_sh_starts_without_a_network(self):
        """In an install folder that is a link the clean-up line removes nothing: there only the line that removes
        VERSION first takes the mark of a complete copy away. Here cp empties the engine and fails, as on a full disk."""
        real = self.tmp / "other disk"
        offline = self.script("run.sh", ARCHIVE_URL=(self.tmp / "no-such-file.zip").as_uri())
        for name, script in self.scripts():
            with self.subTest(script=name):
                self.fresh(real)
                real.mkdir()
                self.installed.unlink(missing_ok=True)
                self.installed.symlink_to(real, target_is_directory=True)
                self.copy_of_another_version()
                self.stub("cp", 'for last; do :; done\n: > "$last/src/debloat_engine.py"\nexit 1\n')
                failed = self.pipe_to_bash(script)
                self.unlink("cp")
                self.link("cp")
                self.assertEqual((failed.returncode, (real / "src" / "debloat_engine.py").read_bytes()), (1, b""), failed.stderr)
                self.log.unlink(missing_ok=True)
                result = self.pipe_to_bash(offline, "--version")
                self.assertEqual((result.returncode, self.calls()), (37, []), result.stderr)

    def removal_that(self, ends):
        """Stand-ins for rm and find: in the two lines that remove the old files they end as `ends` says, elsewhere
        each is the real tool."""
        find = shlex.quote(shutil.which("find"))
        # The rm that the scripts find, started with the folders behind that of the stand-ins as its PATH: where a guard
        # stands in front of rm, it looks there for the rm behind it. By the name that the search gives, not by the file
        # behind a link: a multi-call program, as BusyBox, reads from the name it was started by which tool it is.
        rm = f"PATH={shlex.quote(os.pathsep.join(map(str, self.path[1:])))} exec {shlex.quote(shutil.which('rm'))}"
        return (("rm", f'case "$*" in "-rf "*/tools) {ends} ;; esac\n{rm} "$@"\n'),
                ("find", f'case " $* " in *" -exec "*) {ends} ;; esac\nexec {find} "$@"\n'))

    def test_a_signal_that_ends_the_removal_of_the_old_files_ends_the_script(self):
        """The two lines that remove the old files may fail without harm. A command that a signal ended has not failed:
        Ctrl+\\ ends rm or find and not bash, which ignores that key. Who stops the script does not want the new files
        copied over what is left and the tool, or the bridge, started."""
        stand_ins = self.removal_that("kill -TERM $$")
        for name, script in self.scripts():
            for tool, body in stand_ins:
                with self.subTest(script=name, stopped=tool):
                    self.fresh(self.installed)
                    self.copy_of_another_version()
                    self.stub(tool, body)
                    result = self.pipe_to_bash(script)
                    # The real tool comes back in front of the assertion: should it fail, the next case must not get this stand-in.
                    self.unlink(tool)
                    self.link(tool)
                    # No VERSION file: the folder does not count as a complete copy for the next start without a network.
                    self.assertEqual((result.returncode, self.calls(), (self.installed / "VERSION").exists(), list(self.scratch.iterdir())),
                                     (128 + signal.SIGTERM, [], False, []), result.stderr)

    def test_a_removal_of_the_old_files_that_fails_does_not_end_the_script(self):
        """Only a signal is a stop. 128 is the highest exit code that names none: a removal that ends with it has
        failed, and the sync goes on to its end, as it did with "|| true". Here both lines fail in the same start."""
        stand_ins = self.removal_that("exit 128")
        for name, script in self.scripts():
            with self.subTest(script=name):
                self.fresh(self.installed)
                self.copy_of_another_version()
                for tool, body in stand_ins:
                    self.stub(tool, body)
                # --version: with it run.sh ends with 0 when the tool has started, as bridge.sh does.
                result = self.pipe_to_bash(script, "--version")
                for tool, _ in stand_ins:
                    self.unlink(tool)
                    self.link(tool)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assert_installed()
                self.assertIn("engine", [call[0] for call in self.calls()])

    def test_run_sh_in_a_terminal_window_opens_the_menu_on_the_terminal(self):
        code, shown = self.on_terminal([BASH], script=self.run_sh())
        self.assertEqual(code, 0, shown)
        self.assert_installed()
        self.assertEqual(self.calls(), [["engine", "", "terminal", str(self.installed / "src" / "debloat_engine.py"), "--interactive"]])

    def test_run_sh_without_unzip_does_not_load_a_zipfile_py_of_the_current_folder(self):
        self.unlink("unzip")
        marker = self.plant_zipfile_module()
        self.pipe_to_bash(self.run_sh())
        self.assertFalse(marker.exists())
        self.assert_installed()

    def test_bridge_sh_without_unzip_does_not_load_a_zipfile_py_of_the_current_folder(self):
        self.unlink("unzip")
        marker = self.plant_zipfile_module()
        self.pipe_to_bash(self.bridge_sh(self.closed_port()))
        self.assertFalse(marker.exists())
        self.assert_installed()

    def test_run_sh_without_unzip_and_python3_says_what_is_missing(self):
        self.unlink("unzip")
        self.unlink("python3")
        result = self.pipe_to_bash(self.run_sh())
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("neither 'unzip' nor 'python3' is installed", result.stderr)
        self.assertNotIn("command not found", result.stderr)
        self.assertFalse(self.installed.exists())
        self.assertEqual(list(self.scratch.iterdir()), [], "the script left temporary files behind")

    def assert_bridge_started(self, result):
        """The launcher was run once for its version, without the token. Only then the app was opened, once, and the
        bridge was started on the one port the web app reaches, with the token of that page. bridge.sh does not
        wait for the opener: the line of the opener may come before or after the line of the bridge."""
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_installed()
        engine = str(self.installed / "src" / "debloat_engine.py")
        calls = self.calls()
        names = [call[0] for call in calls]
        self.assertEqual((names[:1], sorted(names[1:])), (["engine"], ["engine", "xdg-open"]), calls)
        (_, no_token, _, *version), (_, token, _, *bridge), (_, url) = calls[0], *sorted(calls[1:])
        self.assertEqual((no_token, version), ("", [engine, "--version"]))
        self.assertRegex(token, r"\A[0-9a-f]{32}\Z")
        self.assertEqual(url, f"https://debloater.rovoxia.com/app?bridge=1#token={token}")
        self.assertEqual(bridge, [engine, "--bridge", "--port", "53123"])

    def test_bridge_sh_installs_opens_the_app_and_starts_the_bridge_on_port_53123(self):
        self.assert_bridge_started(self.pipe_to_bash(self.bridge_sh(self.closed_port()), BRIDGE_PORT="40123"))

    def test_bridge_sh_goes_on_when_another_program_answers_on_the_port(self):
        self.assert_bridge_started(self.pipe_to_bash(self.bridge_sh(self.serve(OtherProgram))))

    def test_bridge_sh_starts_the_bridge_while_the_opener_still_runs_and_gives_the_opener_no_input(self):
        # An opener may return only when the browser closes: xdg-open does on a desktop that it does not know. And
        # under "curl ... | bash" the stdin of the script is the rest of the script: an opener that reads it takes it.
        taken = self.tmp / "input of the opener"
        self.link("cat")
        openers = ("xdg-open", "open", "start")  # the three lines of open_browser, in the order in which bridge.sh asks
        for opener in openers:
            with self.subTest(opener=opener):
                for name in openers:  # only this opener is there: bridge.sh then takes its line
                    (self.bin / name).unlink(missing_ok=True)
                self.log.unlink(missing_ok=True)
                taken.unlink(missing_ok=True)
                # This opener reads its input to the end. It returns when the bridge has started, or after 10 seconds.
                self.recorder(opener, f"echo OPENER-NOISE; echo OPENER-NOISE >&2\ncat > {shlex.quote(str(taken))}\n"
                                      + self.until_logged("--bridge") + self.record("opener-returns"))
                result = self.pipe_to_bash(self.bridge_sh(self.closed_port()))
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertNotIn("OPENER-NOISE", result.stdout + result.stderr, "the opener wrote into the output of the script")
                end = time.monotonic() + 10  # the opener may write its last line after the script has ended
                while len(self.calls()) < 4 and time.monotonic() < end:
                    time.sleep(0.01)
                self.assertEqual(taken.read_bytes(), b"", "the opener got the rest of the script as its input")
                names = [call[0] for call in self.calls()]
                self.assertEqual((names[:1], sorted(names[1:3]), names[3:]), (["engine"], ["engine", opener], ["opener-returns"]),
                                 "the bridge was not started while the opener was still running")

    def without_python(self):
        """A Linux where the user is not root and has sudo and apt-get, but no Python. Returns the command that the launcher offers."""
        self.unlink("python3")
        self.system("Linux", uid=1000)
        self.recorder("sudo", 'exec "$@"\n')
        self.recorder("apt-get")
        return "sudo apt-get update -qq && sudo apt-get install -y -qq python3"

    def test_bridge_sh_without_python_and_without_terminal_opens_no_page_and_names_the_install_command(self):
        command = self.without_python()
        result = self.pipe_to_bash(self.bridge_sh(self.closed_port()))
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("[ERROR] Python 3.11 or newer is required. No Python was found. "
                      f"Run this command to install Python, then start again: {command}\n", result.stderr)
        self.assertEqual(self.calls(), [])
        self.assertNotIn("Starting bridge server", result.stdout)
        self.assert_installed()  # the CLI is in place for the next start, and no temporary file stays behind on this path either

    def test_bridge_sh_opens_no_page_when_the_answer_to_the_python_question_is_no(self):
        command = self.without_python()
        code, shown = self.on_terminal([BASH], answer=b"n\n", script=self.bridge_sh(self.closed_port()))
        self.assertEqual(code, 1, shown)
        self.assertIn("[Y/n]", shown)
        self.assertIn(f"Run this command to install Python, then start again: {command}\n", shown)
        self.assertEqual(self.calls(), [])

    def test_bridge_sh_after_a_yes_shows_the_output_of_the_install_and_then_opens_the_page(self):
        stock = self.tmp / "stock"
        stock.mkdir()
        (self.bin / "python3").rename(stock / "python3")
        self.without_python()
        # A package manager writes its progress to stdout, and its own questions too. "cp" is one of the linked tools.
        self.recorder("apt-get", 'if [ "$1" = "install" ]; then echo "Setting up python3"; '
                                 f'cp {shlex.quote(str(stock / "python3"))} {shlex.quote(str(self.bin))}; fi\n')
        code, shown = self.on_terminal([BASH], script=self.bridge_sh(self.closed_port()))
        self.assertEqual(code, 0, shown)
        self.assertIn("Setting up python3\n", shown)
        names = [call[0] for call in self.calls()]
        # The page and the bridge come last, in either order: bridge.sh does not wait for the opener.
        self.assertEqual((names[:5], sorted(names[5:])), (["sudo", "apt-get", "sudo", "apt-get", "engine"], ["engine", "xdg-open"]), names)

    def test_bridge_sh_stops_when_a_bridge_is_already_running(self):
        # The real handler answers /health; adb is not started for it. A proxy in the environment must not get the question.
        with mock.patch.object(bridge_server, "run_adb", return_value=(1, "", "")):
            result = self.pipe_to_bash(self.bridge_sh(self.serve(bridge_server.BridgeHandler)),
                                       http_proxy=f"http://127.0.0.1:{self.closed_port()}")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("already running", result.stderr)
        self.assertFalse(self.installed.exists())
        self.assertEqual(self.calls(), [])


@unittest.skipUnless(os.name == "nt", "run.ps1 is the one-line command for Windows: Windows PowerShell runs it")
class TestRunPs1(Download, InstalledCopy, unittest.TestCase):
    """run.ps1 as "irm ... | iex" runs it: Windows PowerShell gets the text of the script. It installs into the copy of
    InstalledCopy, a complete install of an older version. The line that names the install folder is replaced in the
    text: were the folder steered through the environment, a start on the computer of a developer could clear a real
    install. No test here uses the network: the download comes from a port of the test."""

    def setUp(self):
        super().setUp()
        # The folder of the archive holds nothing else. For the folder itself the answer is a page of HTML, as a
        # network that wants a sign-in first answers every address.
        self.site = f"http://127.0.0.1:{self.serve(partial(Files, directory=str(self.archive.parent)))}/"

    def run_ps1(self, address):
        """Runs run.ps1 with this address of the test as its download. Returns what the script and the launcher
        printed, and that text as the message of an assertion."""
        text = self.script("run.ps1", RepoUrl=self.site + address, InstallDir=str(self.install))
        env = self.with_python()
        # Started from PowerShell 7, the variable names the modules of PowerShell 7, and Windows PowerShell then cannot
        # load the module that holds Expand-Archive. Without the variable it uses its own folders. On Windows,
        # os.environ holds every name in capitals.
        env.pop("PSMODULEPATH", None)
        with open(self.output, "wb") as output:
            # The text is an argument and the input is empty: piped in, the text would be the input of the launcher too.
            proc = subprocess.Popen([str(self.system32 / "WindowsPowerShell" / "v1.0" / "powershell.exe"), "-NoProfile", "-NonInteractive",
                                     "-Command", text], cwd=self.tmp, env=env, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT)
        code, output = self.wait(proc, limit=2 * TIME_LIMIT)
        shown = self.shown(code, output, "run.ps1")
        # Only that the script ended by itself: PowerShell does not pass on the exit code of the launcher.
        self.assertIsNotNone(code, shown)
        # The script makes its temporary folder in TEMP, under a GUID. The folder of the safety net lies there too.
        self.assertEqual([path.name for path in self.temp.iterdir() if GUID.fullmatch(path.name)], [], shown)
        return output, shown

    def assert_printed(self, output, shown, *texts):
        """Each text stands in what was printed, behind the text in front of it."""
        end = 0
        for text in texts:
            start = output.find(text, end)
            self.assertGreaterEqual(start, 0, f"{text!r} is missing behind the texts in front of it; {shown}")
            end = start + len(text)

    def test_run_ps1_replaces_an_older_version_and_starts_the_launcher(self):
        self.old_install(OLD_VERSION, self.install)
        output, shown = self.run_ps1("main.zip")
        expected = ("VERSION", "bin/debloat.bat", "src/debloat_engine.py", "rules/critical-do-not-touch.json", "backups/snapshot.json")
        self.assertEqual([name for name in expected if not (self.install / name).is_file()], [], shown)
        # The files that the new version no longer has are gone. So are the platform-tools, because the version changed.
        self.assertEqual(((self.install / "VERSION").read_text(encoding="utf-8").strip(), list(self.install.rglob("*_old_version.*")),
                          (self.install / "tools").exists()), (VERSION, [], False), shown)
        # Without a console the launcher starts the engine with no arguments, and the engine says how it is used.
        self.assert_printed(output, shown, f"{INSTALLED_IN}{START_AGAIN_ON_WINDOWS}\n", "no action given and stdin is not a terminal")

    def test_run_ps1_starts_the_installed_copy_when_the_download_fails_or_cannot_be_unpacked(self):
        before = self.files(self.install)
        # An address that the server does not have, and the folder of the server: its page of HTML is no ZIP file.
        for address, problem in (("no-such-file.zip", "The download failed."), ("", "The download could not be unpacked.")):
            with self.subTest(problem=problem):
                output, shown = self.run_ps1(address)
                self.assert_printed(output, shown, f"[WARN] {problem} Starting the installed version {OLD_VERSION} as it is, without an update.\n",
                                    f"{INSTALLED_IN}{START_AGAIN_ON_WINDOWS}\n", f"AI-Phone-Debloater v{OLD_VERSION} ",
                                    "no action given and stdin is not a terminal")
                self.assertEqual(self.files(self.install), before, shown)

    def the_error_of_the_download_ends_the_script(self):
        """For a copy that is not complete: the script comes as far as the download, and ends with its error."""
        before = self.files(self.install)
        output, shown = self.run_ps1("no-such-file.zip")
        self.assert_printed(output, shown, "[INFO] Fetching latest repository files...", "[ERROR] ")
        for text in ("[WARN]", "Launching"):
            self.assertNotIn(text, output, shown)
        self.assertEqual(self.files(self.install), before, shown)

    def test_run_ps1_does_not_start_a_copy_without_its_version_file(self):
        (self.install / "VERSION").unlink()
        self.the_error_of_the_download_ends_the_script()

    def test_run_ps1_does_not_start_a_copy_with_an_empty_version_file(self):
        # A sync that ended while it copied the file can leave it so.
        (self.install / "VERSION").write_bytes(b"")
        self.the_error_of_the_download_ends_the_script()

    def test_run_ps1_does_not_start_a_copy_without_its_launcher(self):
        (self.install / "bin" / "debloat.bat").unlink()
        self.the_error_of_the_download_ends_the_script()


if __name__ == "__main__":
    unittest.main()
