"""
AI-Phone-Debloater — The one-line installers web/public/run.sh and bridge.sh, run against an archive built from this tree
"""

import shlex
import socket
import subprocess
import sys
import tempfile
import threading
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
        self.cwd, self.scratch = self.tmp / "cwd", self.tmp / "user's tmp"  # a name that must not end up inside code
        self.cwd.mkdir()
        self.scratch.mkdir()
        self.link("curl", "unzip", "find", "head", "tr", "mkdir", "cp", "rm", "mktemp", "od", "dirname")
        (self.bin / "bash").symlink_to(BASH)
        self.recorder("xdg-open")
        self.recorder("open")
        real = shlex.quote(sys.executable)
        # The real interpreter answers the version check of the launcher and unpacks for the installers. It runs
        # the engine too, except as the bridge, which would bind port 53123, and as the menu, which would wait
        # for keys. Any other call is recorded, not run.
        self.stub("python3", 'case "$1" in\n'
                             f'    -c|-I) exec {real} "$@" ;;\n'
                             '    */debloat_engine.py)\n'
                             '        [ -t 0 ] && stdin=terminal || stdin=other\n'
                             '        ' + self.record("engine", '"${AIPD_BRIDGE_TOKEN-}"', '"$stdin"')
                             + '        case "${2-}" in --bridge|--interactive) exit 0 ;; esac\n'
                             f'        exec {real} "$@" ;;\n'
                             'esac\n' + self.record("python3"))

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

    def assert_bridge_started(self, result):
        """The launcher was run once for its version, without the token. Only then the app was opened, once, and the
        bridge was started on the one port the web app reaches, with the token of that page."""
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_installed()
        engine = str(self.installed / "src" / "debloat_engine.py")
        calls = self.calls()
        self.assertEqual([call[0] for call in calls], ["engine", "xdg-open", "engine"], calls)
        (_, no_token, _, *version), (_, url), (_, token, _, *bridge) = calls
        self.assertEqual((no_token, version), ("", [engine, "--version"]))
        self.assertRegex(token, r"\A[0-9a-f]{32}\Z")
        self.assertEqual(url, f"https://debloater.rovoxia.com/app?bridge=1#token={token}")
        self.assertEqual(bridge, [engine, "--bridge", "--port", "53123"])

    def test_bridge_sh_installs_opens_the_app_and_starts_the_bridge_on_port_53123(self):
        self.assert_bridge_started(self.pipe_to_bash(self.bridge_sh(self.closed_port()), BRIDGE_PORT="40123"))

    def test_bridge_sh_goes_on_when_another_program_answers_on_the_port(self):
        self.assert_bridge_started(self.pipe_to_bash(self.bridge_sh(self.serve(OtherProgram))))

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
        self.assertEqual([call[0] for call in self.calls()], ["sudo", "apt-get", "sudo", "apt-get", "engine", "xdg-open", "engine"])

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
