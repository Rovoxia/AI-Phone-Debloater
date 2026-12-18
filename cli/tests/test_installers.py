"""
AI-Phone-Debloater — The one-line installers web/public/run.sh and bridge.sh, run against an archive built from this tree
"""

import shlex
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_launcher import BASH, ROOT, UNIX_ONLY, StubBin

sys.path.insert(0, str(ROOT / "cli" / "src"))
import bridge_server

VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()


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


@UNIX_ONLY
class TestInstallers(StubBin, unittest.TestCase):
    """No test here uses the network or port 53123: the archive is a file, each script asks a port of the test
    for /health, and AI_PHONE_DEBLOATER_FETCH_ADB=0 forbids the engine to download adb."""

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

    def script(self, name, **variables):
        """The text of web/public/<name> with the one line that sets each of these variables replaced."""
        lines = (ROOT / "web" / "public" / name).read_text(encoding="utf-8").splitlines(keepends=True)
        for variable, value in variables.items():
            found = [number for number, line in enumerate(lines) if line.startswith(f"{variable}=")]
            self.assertEqual(len(found), 1, f"lines of {name} that set {variable}")
            lines[found[0]] = f"{variable}={shlex.quote(value)}\n"
        return "".join(lines)

    def pipe_to_bash(self, script, **env):
        """Like "curl ... | bash" without a terminal."""
        return subprocess.run([BASH], input=script, env=self.env(**env), cwd=self.cwd, capture_output=True, text=True,
                              start_new_session=True, timeout=120, check=False)

    def assert_installed(self):
        self.assertTrue((self.installed / "bin" / "debloat.sh").is_file())
        self.assertTrue((self.installed / "src" / "debloat_engine.py").is_file())
        self.assertTrue((self.installed / "rules" / "critical-do-not-touch.json").is_file())
        self.assertEqual((self.installed / "VERSION").read_text(encoding="utf-8").strip(), VERSION)
        self.assertEqual(list(self.scratch.iterdir()), [], "the script left temporary files behind")
        self.assertNotIn("ran-as-code", [call[0] for call in self.calls()], "the script ran the name of the temporary folder as code")

    def serve(self, handler):
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server.server_address[1]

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
        self.assert_installed()
        version = subprocess.run([BASH, str(self.installed / "bin" / "debloat.sh"), "--version"], env=self.env(), cwd=self.cwd,
                                 stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(version.returncode, 0, version.stderr)
        self.assertIn(f"Launching AI-Phone-Debloater v{VERSION}...\n", version.stdout)
        self.assertIn(f"debloat_engine.py {VERSION}\n", version.stdout)

    def test_run_sh_that_arrives_cut_off_changes_nothing(self):
        """Under "curl ... | bash" a script is run while it arrives. Cut behind the line that clears the old install, the
        lines that came would leave the install folder without the CLI."""
        old = self.installed / "src" / "module_of_the_old_version.py"
        old.parent.mkdir(parents=True)
        old.write_text("", encoding="utf-8")
        script = self.run_sh()
        for cut in (script.index("\n", script.index("-exec rm -rf")) + 1, script.rindex("main")):
            with self.subTest(cut=cut):
                self.pipe_to_bash(script[:cut])
                self.assertEqual(sorted(path.name for path in self.installed.rglob("*")), ["module_of_the_old_version.py", "src"])
                self.assertEqual((list(self.scratch.iterdir()), self.calls()), ([], []))

    def old_install(self, version, folder):
        """What an earlier start left: files that the new version no longer has, a snapshot that an older version saved,
        and the platform-tools that the engine downloaded."""
        for name, text in (("VERSION", version + "\n"), ("src/module_of_an_old_version.py", ""), ("rules/rule_file_of_an_old_version.json", "{}"),
                           ("backups/snapshot.json", "{}"), ("tools/platform-tools/adb", "")):
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            (folder / name).write_text(text, encoding="utf-8")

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


if __name__ == "__main__":
    unittest.main()
