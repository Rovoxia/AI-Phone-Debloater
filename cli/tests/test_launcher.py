"""
AI-Phone-Debloater — The launcher cli/bin/debloat.sh, run with stubs in place of Python, sudo and the package managers
"""

import os
import select
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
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
        path.unlink(missing_ok=True)  # not written through a link that link() made: that would overwrite the real tool
        path.write_text("#!/bin/sh\n" + body, encoding="utf-8")
        path.chmod(0o755)
        return path

    def record(self, *fields):
        """Shell code that appends the fields, then the stub's own arguments, to the call log.

        The line is built first and appended with one write: two stubs that write at the same moment, as a
        browser opener in the background and the bridge do, cannot mix their lines.
        """
        log = shlex.quote(str(self.log))
        return f"printf '%s\\n' \"$(printf '%s\\t' {' '.join(fields)} \"$@\")\" >> {log}\n"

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

    def on_terminal(self, command, answer=b"\n", script=None, ahead=b"", later=()):
        """Runs the command in a terminal window of its own: /dev/tty is that terminal, stdin is not.

        stdin is a pipe that holds `script`, as with "curl ... | bash", or else /dev/null. Types `answer`
        when a [Y/n] question shows. `ahead` is typed before that: it waits in the terminal when the command
        starts. `later` holds pairs (seconds, what), in the order of their times. That long after the start,
        whatever shows, `what` is typed if it is keys, and sent to the command and its children if it is a signal.
        Returns the exit code and what the terminal showed.
        """
        import pty  # not at the top: Windows, where these tests are skipped, has no such module
        master, slave = pty.openpty()
        if ahead:
            os.write(master, ahead)
        start, later = time.monotonic(), list(later)
        proc = subprocess.Popen([sys.executable, "-c", TAKE_TERMINAL, *command], env=self.env(), cwd=self.tmp,
                                stdin=subprocess.DEVNULL if script is None else subprocess.PIPE, stdout=slave, stderr=slave, start_new_session=True)
        os.close(slave)
        shown, answered = b"", False
        try:
            if script is not None:
                with proc.stdin:
                    proc.stdin.write(script.encode("utf-8"))
            while True:
                wait = later[0][0] - (time.monotonic() - start) if later else 30
                if wait <= 0:
                    what = later.pop(0)[1]
                    if isinstance(what, bytes):
                        os.write(master, what)
                    elif proc.poll() is None:  # only while the command runs: after that, its number may name another process
                        os.killpg(proc.pid, what)
                elif select.select([master], [], [], wait)[0]:
                    try:
                        chunk = os.read(master, 4096)
                    except OSError:  # Linux reports a terminal that the last process has left as an error, macOS as the end
                        break
                    if not chunk:
                        break
                    shown += chunk
                    if answer and not answered and b"[Y/n]" in shown:
                        os.write(master, answer)
                        answered = True
                elif not later:  # nothing has shown for 30 seconds
                    break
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

    def run_on_terminal(self, *args, answer=b"\n", ahead=b"", later=()):
        """In a terminal window, but stdin is not the terminal: so bridge.sh starts the launcher under "curl ... | bash"."""
        return self.on_terminal([BASH, str(self.launcher), *args], answer, ahead=ahead, later=later)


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

    def test_start_by_a_relative_path_works_with_a_cdpath_of_the_user(self):
        # With a CDPATH that names a folder, "cd repo/cli/bin" prints where it went, and "$(cd ... && pwd)" then holds two
        # lines. "." in the CDPATH is enough, and the documents start the launcher just so: bash cli/bin/debloat.sh
        self.python("python3", "3.12.4")
        result = subprocess.run([BASH, "repo/cli/bin/debloat.sh", "--version"], env=self.env(CDPATH=f".:{self.home}"), cwd=self.tmp,
                                stdin=subprocess.DEVNULL, capture_output=True, text=True, start_new_session=True, timeout=60, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(), [self.engine_call("3.12.4", "--version")])

    def test_without_the_version_file_the_launcher_says_what_to_do_and_starts_nothing(self):
        """A sync of the one-line install command removes VERSION first and copies it last: one that was stopped leaves
        the installed launcher without the file. The error names the two places and says to run that command again."""
        (self.tmp / "repo" / "VERSION").unlink()
        self.python("python3", "3.12.4")
        result = self.run_launcher("--version")
        cli = self.tmp / "repo" / "cli"
        self.assertEqual((result.returncode, result.stdout, self.calls()), (1, "", []))
        self.assertEqual(result.stderr, f"[ERROR] VERSION file not found at {cli}/VERSION or {cli.parent}/VERSION\n"
                                        "[INFO] If this copy came from the one-line install command, an install or update did not finish. "
                                        "Run that command again to complete it.\n")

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
        newest_first = range(20, 10, -1)  # python3.20 down to python3.11
        for minor in newest_first:
            self.python(f"python3.{minor}", f"3.{minor}.4")
        for minor in newest_first:
            result = self.run_launcher("--version")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(f"Using Python: python3.{minor}\n", result.stderr)
            (self.bin / f"python3.{minor}").unlink()
        self.assertEqual(self.calls(), [self.engine_call(f"3.{minor}.4", "--version") for minor in newest_first])

    def test_python_3_15_beside_a_python3_that_is_too_old_is_used(self):
        # A newer Python that was installed beside the python3 of the system is there only under its versioned name.
        self.python("python3", "3.10.12")
        self.python("python3.15", "3.15.1")
        result = self.run_launcher("--version")
        self.assertEqual(result.returncode, 0, result.stderr)
        # The lines of the launcher itself go to the error stream. Its standard output is that of the engine: here a stub that prints nothing.
        self.assertEqual((result.stdout, result.stderr), ("", "Using Python: python3.15\nLaunching AI-Phone-Debloater v1.2.3...\n"))
        self.assertEqual(self.calls(), [self.engine_call("3.15.1", "--version")])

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

    def test_only_a_check_of_python_that_ctrl_backslash_ended_ends_the_launcher(self):
        """Ctrl+\\ ends the check of a Python and not bash, which ignores that key: the loop would go on to the next name
        and start the tool with it. 131 is the exit code of a command that this key ended. A Python that ends with
        another code cannot run: the next name is tried, as before."""
        self.python("python3.12", "3.12.4")
        for code, ends_with, calls in ((131, 131, []), (139, 0, [self.engine_call("3.12.4", "--tier", "1", "--yes")])):
            with self.subTest(code=code):
                self.log.unlink(missing_ok=True)
                self.stub("python3", f"exit {code}\n")
                result = self.run_launcher("--tier", "1", "--yes")
                self.assertEqual((result.returncode, self.calls()), (ends_with, calls), result.stderr)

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
        answers = (b"n\n", b"maybe\n", b"\x04")  # the last is Ctrl+D: the input ends without an answer
        with ThreadPoolExecutor() as pool:  # the three runs at once, each in a terminal of its own: each waits a second before it asks
            runs = list(pool.map(lambda answer: self.run_on_terminal("--version", answer=answer), answers))
        for answer, (code, shown) in zip(answers, runs):
            with self.subTest(answer=answer):
                self.assertEqual(code, 1, shown)
                self.assertIn("[Y/n]", shown)
        self.assertEqual(self.calls(), [])

    def one_second_to_answer(self):
        """The copy under test waits 1 second for the answer, not 60. The limit must be there exactly once: an unpatched copy would wait the full time."""
        text = self.launcher.read_text(encoding="utf-8")
        self.assertEqual(text.count("read -r -t 60 "), 1, "the launcher does not read the answer with a time limit of 60 seconds")
        self.launcher.write_text(text.replace("read -r -t 60 ", "read -r -t 1 "), encoding="utf-8")

    def test_question_that_nobody_answers_ends_after_its_time_limit_and_installs_nothing(self):
        self.one_second_to_answer()
        code, shown = self.run_on_terminal("--version", answer=b"")
        # The question names its limit, and its line is ended before the error.
        self.assertIn("Run it now? No answer within 60 seconds means no. [Y/n] \n"
                      "[ERROR] Python 3.11 or newer is required. No Python was found. Run this command to install Python, "
                      "then start again: sudo apt-get update -qq && sudo apt-get install -y -qq python3\n", shown)
        self.assertEqual(code, 1, shown)
        self.assertEqual(self.calls(), [])

    def test_enter_typed_before_the_question_shows_is_not_its_answer(self):
        # A second Enter after the pasted "curl ... | bash" command waits in the terminal when the question shows.
        code, shown = self.run_on_terminal("--version", ahead=b"\n", answer=b"n\n")
        self.assertEqual(code, 1, shown)
        self.assertIn("[Y/n]", shown)
        self.assertEqual(self.calls(), [])

    def test_ctrl_d_typed_before_the_question_shows_means_no_and_the_enter_behind_it_is_no_answer(self):
        # Ctrl+D ends a read at once, so the Enter behind it is still in the terminal. Nothing is asked: that Enter would answer.
        code, shown = self.run_on_terminal("--version", ahead=b"\x04\n", answer=b"n\n")
        self.assertEqual(self.calls(), [], shown)
        self.assertEqual(code, 1, shown)
        self.assertNotIn("[Y/n]", shown)
        self.assertIn("Run this command to install Python, then start again: sudo apt-get update -qq && sudo apt-get install -y -qq python3\n", shown)

    def test_ctrl_d_typed_while_the_launcher_still_waits_means_no_whatever_the_clock_says(self):
        # The read itself must tell the launcher that the input ended, not the clock: a Ctrl+D may come at any moment of
        # the wait. Here the wait begins in one second of the clock and the Ctrl+D comes in the next one. The Enter that
        # is typed with it is no answer: the question had not shown yet.
        time.sleep((1.7 - time.time() % 1) % 1)  # the start: 0.3 seconds before the second changes; the keys: 0.2 seconds after it
        code, shown = self.run_on_terminal("--version", later=[(0.5, b"\x04\n")], answer=b"")
        self.assertEqual(self.calls(), [], shown)
        self.assertEqual(code, 1, shown)

    def test_line_typed_while_the_launcher_is_held_past_the_end_of_its_wait_is_no_answer(self):
        # The launcher does not run while its second of waiting ends: a machine that stalls. "n" and Enter are typed
        # in that time, before the question shows. bash 5 then ends that read after the "n" and keeps the Enter for
        # its next read: at the question that would be an empty line, a yes. Nothing is typed after the question.
        self.one_second_to_answer()
        code, shown = self.run_on_terminal("--version", later=[(0.5, signal.SIGSTOP), (0.6, b"n\n"), (1.7, signal.SIGCONT)], answer=b"")
        self.assertEqual(self.calls(), [], shown)
        self.assertEqual(code, 1, shown)
        self.assertIn("[Y/n]", shown)

    def test_second_line_typed_while_the_launcher_is_held_past_the_end_of_its_wait_is_no_answer(self):
        # As above, with one more Enter behind the "n" and Enter. The subshell drops only the line that was cut. The
        # second line still waits in the terminal, and at the question it would be an empty line, a yes. The launcher
        # sees it after the time-out and goes on dropping. bash 3.2 gives a time-out no code of its own, so the
        # launcher cannot ask there.
        if int(subprocess.run([BASH, "-c", "echo ${BASH_VERSINFO[0]}"], capture_output=True, text=True, check=True).stdout) < 4:
            self.skipTest("bash older than 4 does not tell the launcher that a read timed out")
        self.one_second_to_answer()
        code, shown = self.run_on_terminal("--version", later=[(0.5, signal.SIGSTOP), (0.6, b"n\n\n"), (1.7, signal.SIGCONT)], answer=b"")
        self.assertEqual(self.calls(), [], shown)
        self.assertEqual(code, 1, shown)
        self.assertIn("[Y/n]", shown)

    def test_enter_typed_before_the_question_shows_does_not_stand_in_for_an_answer_that_never_comes(self):
        self.one_second_to_answer()
        code, shown = self.run_on_terminal("--version", ahead=b"\n", answer=b"")
        self.assertEqual(code, 1, shown)
        self.assertIn("[Y/n]", shown)
        self.assertEqual(self.calls(), [])

    def test_answer_after_the_question_counts_when_a_no_was_typed_before_it(self):
        self.homebrew_that_installs_a_new_python3()
        code, shown = self.run_on_terminal("--version", ahead=b"n\n")
        self.assertEqual(self.calls(), [["brew", "install", "python"], self.engine_call("3.13.1", "--version")])
        self.assertEqual(code, 0, shown)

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

    def test_what_the_install_command_prints_goes_to_the_terminal_not_to_the_standard_output(self):
        """The standard output of the launcher is that of the engine: a script that reads it must not get the lines
        of the package manager in front, and the user must see them."""
        stock = self.tmp / "stock"
        stock.mkdir()
        new = self.python("python3", "3.12.4", folder=stock)
        move = f"{shlex.quote(shutil.which('mv'))} {shlex.quote(str(new))} {shlex.quote(str(self.bin))}"
        self.recorder("apt-get", f'if [ "$1" = "install" ]; then echo "Setting up python3"; {move}; fi\n')
        output = self.tmp / "standard output"
        command = f"exec {shlex.quote(BASH)} {shlex.quote(str(self.launcher))} --version > {shlex.quote(str(output))}"
        code, shown = self.on_terminal([BASH, "-c", command], answer=b"y\n")
        self.assertEqual((code, output.read_text(encoding="utf-8")), (0, ""), shown)
        self.assertIn("Setting up python3\n", shown)

    def test_install_command_that_fails_is_not_offered_again(self):
        self.recorder("apt-get", "exit 1\n")  # as after a wrong sudo password, or without a network
        code, shown = self.run_on_terminal("--version")
        self.assertEqual(code, 1, shown)
        self.assertIn("[WARNING] The install command failed.\n[ERROR] Python 3.11 or newer is required. No Python was found. "
                      "Install it with the package manager of your distribution and start again.\n", shown)
        self.assertEqual(self.calls(), [["sudo", "apt-get", "update", "-qq"], ["apt-get", "update", "-qq"]])

    def test_only_an_install_command_that_ctrl_backslash_ended_ends_the_launcher(self):
        """The package manager has put the new Python in place and still works when Ctrl+\\ ends it. bash ignores that
        key and would take the command for one that failed: look for a Python again, find the new one and start the
        tool. 131 is the exit code of a command that this key ended. After another failure the new Python is used, as before."""
        stock = self.tmp / "stock"
        stock.mkdir()
        new_python = [self.engine_call("3.12.4", "--tier", "1", "--yes")]
        # 100 is the exit code of apt-get for an error. 137 is a code above 128 that is not that of the key: SIGKILL ended the command.
        for code, ends_with, started in ((131, 131, []), (100, 0, new_python), (137, 0, new_python)):
            with self.subTest(code=code):
                self.log.unlink(missing_ok=True)
                (self.bin / "python3").unlink(missing_ok=True)
                new = self.python("python3", "3.12.4", folder=stock)
                move = f"{shlex.quote(shutil.which('mv'))} {shlex.quote(str(new))} {shlex.quote(str(self.bin))}"
                self.recorder("apt-get", f'if [ "$1" = "install" ]; then {move}; exit {code}; fi\n')
                ended_with, shown = self.run_on_terminal("--tier", "1", "--yes", answer=b"y\n")
                self.assertEqual((ended_with, [call for call in self.calls() if call[0] == "python"]), (ends_with, started), shown)


if __name__ == "__main__":
    unittest.main()
