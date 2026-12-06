"""
AI-Phone-Debloater — The launcher cli/bin/debloat.sh, run with stubs in place of Python, sudo and the package managers
"""

import os
import select
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# /bin/bash where there is one: on macOS that is the 3.2 the scripts must keep working with, whatever newer bash is on the PATH.
BASH = "/bin/bash" if os.path.exists("/bin/bash") else shutil.which("bash")
UNIX_ONLY = unittest.skipIf(os.name == "nt", "the shell scripts are for Linux and macOS")

# Run by a child that is a session leader: makes the terminal on its stdout the controlling one, then becomes the command.
TAKE_TERMINAL = "import fcntl, os, sys, termios; fcntl.ioctl(1, termios.TIOCSCTTY, 0); os.execv(sys.argv[1], sys.argv[1:])"


class StubBin:
    """For a TestCase: a temporary folder whose bin/ is the whole PATH of the script under test.

    bin/ holds links to the real tools the script needs and stubs for everything else. A stub
    made by recorder() appends one line to the call log: its name and its arguments.
    """

    def make_bin(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name).resolve()  # resolved: the scripts print paths, and on macOS /var is a link
        self.bin, self.home, self.log = self.tmp / "bin", self.tmp / "home", self.tmp / "calls.log"
        self.bin.mkdir()
        self.home.mkdir()
        self.path = [self.bin]

    def link(self, *tools):
        """Links to the real tools, in the order of the real PATH.

        A second program of the same name goes into a second folder, and so on: where a stand-in
        is first on the PATH, checks the arguments and runs "the next one on the PATH", it finds that one.
        """
        for tool in tools:
            found = [os.path.join(folder, tool) for folder in os.get_exec_path()]
            found = list(dict.fromkeys(os.path.realpath(path) for path in found if os.path.isfile(path) and os.access(path, os.X_OK)))
            if not found:
                self.skipTest(f"{tool} is not installed")
            for depth, real in enumerate(found):
                if depth == len(self.path):
                    self.path.append(self.tmp / f"bin{depth + 1}")
                    self.path[depth].mkdir()
                (self.path[depth] / tool).symlink_to(real)

    def unlink(self, tool):
        for folder in self.path:
            (folder / tool).unlink(missing_ok=True)

    def stub(self, name, body, folder=None):
        path = (folder or self.bin) / name
        path.write_text("#!/bin/sh\n" + body, encoding="utf-8")
        path.chmod(0o755)
        return path

    def record(self, *fields):
        """Shell code that appends the fields, then the stub's own arguments, to the call log."""
        log = shlex.quote(str(self.log))
        return f"printf '%s\\t' {' '.join(fields)} \"$@\" >> {log}; echo >> {log}\n"

    def recorder(self, name, then=""):
        return self.stub(name, self.record(name) + then)

    def system(self, name, uid):
        self.stub("uname", f"echo {name}\n")
        self.stub("id", f"echo {uid}\n")

    def calls(self):
        if not self.log.exists():
            return []
        return [line.split("\t")[:-1] for line in self.log.read_text(encoding="utf-8").splitlines()]

    def env(self, **extra):
        env = {"PATH": os.pathsep.join(map(str, self.path)), "HOME": str(self.home), **extra}
        if "LD_LIBRARY_PATH" in os.environ:  # the Python of a CI runner finds its own library through this
            env["LD_LIBRARY_PATH"] = os.environ["LD_LIBRARY_PATH"]
        return env

    def on_terminal(self, command, answer=b"\n", script=None):
        """Runs the command in a terminal window of its own: /dev/tty is that terminal, stdin is not.

        stdin is a pipe that holds `script`, as with "curl ... | bash", or else /dev/null. Types `answer`
        when a [Y/n] question shows. Returns the exit code and what the terminal showed.
        """
        import pty  # not at the top: Windows, where these tests are skipped, has no such module
        master, slave = pty.openpty()
        proc = subprocess.Popen([sys.executable, "-c", TAKE_TERMINAL, *command], env=self.env(), cwd=self.tmp,
                                stdin=subprocess.DEVNULL if script is None else subprocess.PIPE, stdout=slave, stderr=slave, start_new_session=True)
        os.close(slave)
        shown, answered = b"", False
        try:
            if script is not None:
                with proc.stdin:
                    proc.stdin.write(script.encode("utf-8"))
            while select.select([master], [], [], 30)[0]:
                try:
                    chunk = os.read(master, 4096)
                except OSError:  # Linux reports a terminal that the last process has left as an error, macOS as the end
                    break
                if not chunk:
                    break
                shown += chunk
                if not answered and b"[Y/n]" in shown:
                    os.write(master, answer)
                    answered = True
            code = proc.wait(timeout=30)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            os.close(master)
        return code, shown.decode("utf-8", "replace").replace("\r\n", "\n")


@UNIX_ONLY
class LauncherCase(StubBin, unittest.TestCase):
    """A copy of the launcher in a repository layout of its own, on a Linux where the user is not root."""

    def setUp(self):
        self.make_bin()
        self.launcher = self.tmp / "repo" / "cli" / "bin" / "debloat.sh"
        self.launcher.parent.mkdir(parents=True)
        shutil.copy(ROOT / "cli" / "bin" / "debloat.sh", self.launcher)
        (self.tmp / "repo" / "VERSION").write_text("1.2.3\n", encoding="utf-8")
        self.engine = str(self.tmp / "repo" / "cli" / "src" / "debloat_engine.py")
        self.link("dirname", "tr")
        self.system("Linux", uid=1000)
        self.recorder("sudo", 'exec "$@"\n')

    def python(self, name, version, folder=None, runs_engine=False):
        """A stub Python of this version.

        The launcher's version check runs in the real interpreter, which is told that it is this
        version. Every other call is recorded as python, the version, AI_PHONE_DEBLOATER_FETCH_ADB,
        what its stdin is, then its arguments. With runs_engine the real interpreter then runs the engine.
        """
        real = shlex.quote(sys.executable)
        check = shlex.quote(f"import sys; sys.version_info = {(*map(int, version.split('.')), 'final', 0)}; exec(sys.argv[1])")
        body = (f'if [ "$1" = "-c" ]; then exec {real} -c {check} "$2"; fi\n'
                '[ -t 0 ] && stdin=terminal || stdin=other\n'
                + self.record("python", version, '"${AI_PHONE_DEBLOATER_FETCH_ADB-unset}"', '"$stdin"'))
        if runs_engine:
            body += f'case "$1" in */debloat_engine.py) exec {real} "$@" ;; esac\n'
        return self.stub(name, body, folder)

    def engine_call(self, version, *args, fetch_adb="1", stdin="other"):
        return ["python", version, fetch_adb, stdin, self.engine, *args]

    def run_launcher(self, *args, **env):
        """Without a terminal: a session of its own, as under cron, in CI or in the shell of a coding agent."""
        return subprocess.run([BASH, str(self.launcher), *args], env=self.env(**env), cwd=self.tmp,
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, start_new_session=True, timeout=60, check=False)

    def run_on_terminal(self, *args, answer=b"\n"):
        """In a terminal window, but stdin is not the terminal: so bridge.sh starts the launcher under "curl ... | bash"."""
        return self.on_terminal([BASH, str(self.launcher), *args], answer)


class TestLauncherStart(LauncherCase):
    def test_no_arguments_and_no_terminal_gives_the_usage_error_of_the_engine(self):
        shutil.copytree(ROOT / "cli" / "src", Path(self.engine).parent, ignore=shutil.ignore_patterns("__pycache__"))
        self.python("python3", "3.12.4", runs_engine=True)
        result = self.run_launcher(AI_PHONE_DEBLOATER_FETCH_ADB="0")
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("no action given and stdin is not a terminal", result.stderr)
        self.assertNotIn("/dev/tty", result.stderr)
        self.assertEqual(self.calls(), [self.engine_call("3.12.4", fetch_adb="0")])

    def test_piped_start_in_a_terminal_window_opens_the_menu_on_the_terminal(self):
        self.python("python3", "3.12.4")
        code, shown = self.run_on_terminal()
        self.assertEqual(code, 0, shown)
        self.assertEqual(self.calls(), [self.engine_call("3.12.4", "--interactive", stdin="terminal")])

    def test_version_starts_only_the_engine_when_adb_is_missing(self):
        self.python("python3", "3.12.4")
        result = self.run_launcher("--version")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(), [self.engine_call("3.12.4", "--version")])
        self.assertNotIn("ADB", result.stdout + result.stderr)
        self.assertEqual(sorted(p.name for p in (self.tmp / "repo" / "cli").iterdir()), ["bin"])

    def test_engine_may_fetch_adb_unless_the_user_has_set_the_variable(self):
        self.python("python3", "3.12.4")
        arguments = ("--scan", "--report-json", "my report.json")
        self.run_launcher(*arguments)
        self.run_launcher(*arguments, AI_PHONE_DEBLOATER_FETCH_ADB="0")
        self.run_launcher(*arguments, AI_PHONE_DEBLOATER_FETCH_ADB="")
        self.assertEqual(self.calls(), [self.engine_call("3.12.4", *arguments, fetch_adb=value) for value in ("1", "0", "")])


class TestLauncherPython(LauncherCase):
    def setUp(self):
        super().setUp()
        self.recorder("apt-get")

    def test_versioned_names_are_tried_newest_first_when_python3_is_too_old(self):
        self.python("python3", "3.8.10")
        newest_first = (14, 13, 12, 11)
        for minor in newest_first:
            self.python(f"python3.{minor}", f"3.{minor}.4")
        for minor in newest_first:
            result = self.run_launcher("--version")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(f"Using Python: python3.{minor}\n", result.stdout)
            (self.bin / f"python3.{minor}").unlink()
        self.assertEqual(self.calls(), [self.engine_call(f"3.{minor}.4", "--version") for minor in newest_first])

    def test_python3_and_python_come_before_the_versioned_names(self):
        self.python("python3.14", "3.14.0")
        self.python("python", "3.11.0")
        self.python("python3", "3.10.14")
        self.run_launcher("--version")
        self.python("python3", "3.11.0")
        self.python("python", "3.13.1")
        self.run_launcher("--version")
        self.assertEqual(self.calls(), [self.engine_call("3.11.0", "--version")] * 2)

    def test_without_python_and_without_terminal_the_install_command_is_printed_not_run(self):
        for uid, command in ((1000, "sudo apt-get update -qq && sudo apt-get install -y -qq python3"),
                             (0, "apt-get update -qq && apt-get install -y -qq python3")):
            with self.subTest(uid=uid):
                self.system("Linux", uid)
                result = self.run_launcher("--version")
                self.assertEqual(result.returncode, 1)
                self.assertIn("No Python was found", result.stderr)
                self.assertIn(f": {command}\n", result.stderr)
                self.assertNotIn("python.org", result.stderr)
                self.assertEqual(self.calls(), [])

    def test_user_without_sudo_is_not_asked_and_gets_the_command_to_run_as_root(self):
        self.unlink("sudo")  # a container, a minimal Debian
        code, shown = self.run_on_terminal("--version")
        self.assertEqual(shown, "[ERROR] Python 3.11 or newer is required. No Python was found. Run this command as root "
                                "to install Python, then start again: apt-get update -qq && apt-get install -y -qq python3\n")
        self.assertEqual(code, 1)
        self.assertEqual(self.calls(), [])

    def test_root_is_asked_also_where_no_sudo_is_installed(self):
        self.unlink("sudo")
        self.system("Linux", uid=0)
        code, shown = self.run_on_terminal("--version")
        self.assertIn("    apt-get update -qq && apt-get install -y -qq python3\nRun it now?", shown)
        self.assertEqual(self.calls(), [["apt-get", "update", "-qq"], ["apt-get", "install", "-y", "-qq", "python3"]])
        self.assertEqual(code, 1, shown)  # the stub installs nothing

    def test_old_python3_on_linux_gets_no_package_manager_offer(self):
        old = self.python("python3", "3.8.10")
        result = self.run_launcher("--version")
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"Python 3.8.10 at {old}", result.stderr)
        self.assertIn("python3.12 or python3.11", result.stderr)
        self.assertNotIn("apt-get", result.stdout + result.stderr)
        self.assertNotIn("python.org", result.stderr)
        self.assertEqual(self.calls(), [])

    def test_python3_that_cannot_run_counts_as_no_python(self):
        # /usr/bin/python3 of a Mac without the developer tools
        self.system("Darwin", uid=501)
        self.stub("python3", 'echo "xcode-select: note: No developer tools were found, requesting install." >&2\n'
                             '[ "$1" = "-c" ] && exit 1\n' + self.record("python", "broken") + "exit 1\n")
        self.recorder("brew")
        result = self.run_launcher("--version")
        self.assertEqual(result.returncode, 1)
        self.assertIn("No Python was found", result.stderr)
        self.assertIn(": brew install python\n", result.stderr)
        self.assertEqual(self.calls(), [])

    def test_macos_without_homebrew_is_sent_to_python_org(self):
        self.system("Darwin", uid=501)
        old = self.python("python3", "3.9.6")
        result = self.run_launcher("--version")
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"Found Python 3.9.6 at {old}, which is too old. Install Python from https://www.python.org/downloads/ and start again.\n",
                      result.stderr)
        self.assertEqual(self.calls(), [])

    def homebrew_that_installs_a_new_python3(self):
        """An old python3 stays later on the PATH; "brew install" puts a new one into a folder earlier on it."""
        self.system("Darwin", uid=501)
        first, stock = self.tmp / "first", self.tmp / "stock"
        first.mkdir()
        stock.mkdir()
        self.path.insert(0, first)
        self.python("python3", "3.9.6")
        new = self.python("python3", "3.13.1", folder=stock)
        # A package manager may ask on its stdin: that has to be the terminal, not the script that "curl ... | bash" pipes in.
        self.recorder("brew", f"[ -t 0 ] && {shlex.quote(shutil.which('mv'))} {shlex.quote(str(new))} {shlex.quote(str(first))}\n")

    def test_enter_installs_and_the_new_python_is_used_in_the_same_run(self):
        self.homebrew_that_installs_a_new_python3()
        code, shown = self.run_on_terminal("--version")
        self.assertRegex(shown, r"(?s)brew install python\n.*\[Y/n\]")
        self.assertEqual(self.calls(), [["brew", "install", "python"], self.engine_call("3.13.1", "--version")])
        self.assertEqual(code, 0, shown)

    def test_any_answer_but_yes_installs_nothing(self):
        self.homebrew_that_installs_a_new_python3()
        for answer in (b"n\n", b"maybe\n", b"\x04"):  # the last is Ctrl+D: the input ends without an answer
            with self.subTest(answer=answer):
                code, shown = self.run_on_terminal("--version", answer=answer)
                self.assertEqual(code, 1, shown)
                self.assertIn("[Y/n]", shown)
                self.assertEqual(self.calls(), [])

    def test_question_that_nobody_answers_ends_after_its_time_limit_and_installs_nothing(self):
        # The copy under test waits 1 second, not 60. The limit must be there exactly once: an unpatched copy would wait the full time.
        text = self.launcher.read_text(encoding="utf-8")
        self.assertEqual(text.count("read -r -t 60 "), 1, "the launcher does not read the answer with a time limit of 60 seconds")
        self.launcher.write_text(text.replace("read -r -t 60 ", "read -r -t 1 "), encoding="utf-8")
        code, shown = self.run_on_terminal("--version", answer=b"")
        # The question names its limit, and its line is ended before the error.
        self.assertIn("Run it now? No answer within 60 seconds means no. [Y/n] \n"
                      "[ERROR] Python 3.11 or newer is required. No Python was found. Run this command to install Python, "
                      "then start again: sudo apt-get update -qq && sudo apt-get install -y -qq python3\n", shown)
        self.assertEqual(code, 1, shown)
        self.assertEqual(self.calls(), [])

    def test_answer_y_on_linux_runs_the_command_that_was_shown(self):
        stock = self.tmp / "stock"
        stock.mkdir()
        new = self.python("python3", "3.12.4", folder=stock)
        move = f"{shlex.quote(shutil.which('mv'))} {shlex.quote(str(new))} {shlex.quote(str(self.bin))}"
        self.recorder("apt-get", f'if [ "$1" = "install" ]; then {move}; fi\n')
        code, shown = self.run_on_terminal("--version", answer=b"y\n")
        self.assertIn("    sudo apt-get update -qq && sudo apt-get install -y -qq python3\n", shown)
        update, install = ["apt-get", "update", "-qq"], ["apt-get", "install", "-y", "-qq", "python3"]
        self.assertEqual(self.calls(), [["sudo", *update], update, ["sudo", *install], install, self.engine_call("3.12.4", "--version")])
        self.assertEqual(code, 0, shown)

    def test_install_command_that_fails_is_not_offered_again(self):
        self.recorder("apt-get", "exit 1\n")  # as after a wrong sudo password, or without a network
        code, shown = self.run_on_terminal("--version")
        self.assertEqual(code, 1, shown)
        self.assertIn("[WARNING] The install command failed.\n[ERROR] Python 3.11 or newer is required. No Python was found. "
                      "Install it with the package manager of your distribution and start again.\n", shown)
        self.assertEqual(self.calls(), [["sudo", "apt-get", "update", "-qq"], ["apt-get", "update", "-qq"]])


if __name__ == "__main__":
    unittest.main()
