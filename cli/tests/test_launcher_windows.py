"""
AI-Phone-Debloater — The launcher cli/bin/debloat.bat, started by cmd.exe with and without a console
(a copy of the launcher in the installed layout, in a temporary folder)
"""

import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

CLI = Path(__file__).resolve().parents[1]
VERSION = "9.8.7"
# Seconds for one start of the launcher. A launcher that waits for an answer or for a key never ends by itself.
TIME_LIMIT = 60
# Seconds that the launcher gets after its question shows. One that does not wait for the answer goes on in that time.
GRACE = 2
QUESTION = "Install Python 3.12.7 now? [Y/n]"
NO_CONSOLE = "found no console to ask at"
# Ends with exit code 0 when its standard input is a console. It is the check that DebloatEngine._tty() makes.
IS_CONSOLE = ("import ctypes, msvcrt, sys; sys.exit(not ctypes.windll.kernel32.GetConsoleMode("
              "ctypes.c_void_p(msvcrt.get_osfhandle(0)), ctypes.byref(ctypes.c_uint32())))")


def own_console():
    """Popen arguments that give a process a console of its own. The window is hidden: nobody can type there."""
    return {"creationflags": subprocess.CREATE_NEW_CONSOLE,
            "startupinfo": subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=subprocess.SW_HIDE)}


@unittest.skipUnless(os.name == "nt", "debloat.bat is the launcher for Windows: cmd.exe runs it")
class TestWindowsLauncher(unittest.TestCase):
    """The launcher as run.ps1 and bridge.ps1 install it: bin, src and VERSION in one folder."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        # Not the launcher of the checkout: it takes a tools\python\python.exe beside bin\, and cli\tools may hold one.
        install = self.tmp / "install"
        shutil.copytree(CLI / "src", install / "src", ignore=shutil.ignore_patterns("__pycache__"))
        (install / "bin").mkdir()
        self.launcher = Path(shutil.copy(CLI / "bin" / "debloat.bat", install / "bin"))
        (install / "VERSION").write_bytes(f"{VERSION}\n".encode("ascii"))
        self.output = self.tmp / "output.txt"
        self.system32 = Path(os.environ["SystemRoot"]) / "System32"
        # SAFETY NET. A launcher that takes a start without a console for one at a console goes on to download the
        # Python installer and to run it, on the computer that runs these tests. It saves the installer as
        # %TEMP%\python-installer.exe. In the TEMP of these starts that name is a folder: the download has no file
        # to write to, so there is nothing to run. The launcher installs in no other way.
        # Not a TEMP that does not exist: PowerShell writes a test file there when it starts, to learn the script
        # policy of the computer. Without a TEMP it may make the folder, or start in another language mode: the check
        # of the launcher would then not be the one that the computer of a user runs.
        self.temp = self.tmp / "temp"
        (self.temp / "python-installer.exe").mkdir(parents=True)
        self.assertTrue(b"Join-Path $env:TEMP 'python-installer.exe'" in self.launcher.read_bytes(),
                        "the launcher no longer saves the installer under this name, so the folder of that name stops no download")

    def env(self, *path):
        """The environment of the test process, with this PATH."""
        # The last two are for the engine: should a start ever open its menu, there is no adb to run and none to download.
        return {**os.environ, "PATH": os.pathsep.join(map(str, path)), "TEMP": str(self.temp), "TMP": str(self.temp),
                "AI_PHONE_DEBLOATER_FETCH_ADB": "0", "AI_PHONE_DEBLOATER_ADB_PATH": str(self.tmp / "no-adb.exe")}

    def without_python(self):
        # cmd.exe looks for a program in the current folder and in the folders of the PATH, nowhere else. These two
        # hold PowerShell, which the launcher needs, and no python.exe, python3.exe or py.exe: the py.exe of a Python
        # for all users lies one level up, in %SystemRoot%.
        return self.env(self.system32, self.system32 / "WindowsPowerShell" / "v1.0")

    def with_python(self):
        """The PATH of the test process, with the Python that runs the tests in front."""
        python = Path(sys.executable)
        if python.name.lower() != "python.exe":
            self.skipTest(f"the launcher looks for python, python3 and py, and this Python is {python.name}")
        return self.env(python.parent, os.environ["PATH"])

    def printed(self):
        try:
            return self.output.read_text(encoding="utf-8", errors="replace")
        except OSError:  # cmd.exe has not made the file yet
            return ""

    def run_launcher(self, *args, env, stdin=None, until=None, creationflags=0):
        """Starts the launcher and waits until it ends, until `until` shows in what it printed, or for the time limit.

        Without `stdin` the launcher gets a console of its own, and that console is its standard input.
        `until` gets what the launcher printed so far. After it says yes, the launcher runs on for GRACE seconds
        before the test looks at it.
        Returns the exit code, None when the launcher still ran and was ended here, and all that it printed.
        """
        # "call" and the path in quotes of its own: cmd.exe then keeps the quotes, so the path may hold a space or "&",
        # and its exit code is the one that the launcher set with "exit /b". /d: no AutoRun command of this computer.
        call = " ".join([f'call "{self.launcher}"', *args])
        cmd = f'"{os.environ["COMSPEC"]}" /d'
        if stdin is None:
            # Popen passes no handle at all: with one, the launcher gets the standard input of the test process, which
            # is no console in CI. So cmd.exe itself sends the output to the file.
            proc = subprocess.Popen(f'{cmd} /s /c "{call} > "{self.output}" 2>&1"', cwd=self.tmp, env=env, **own_console())
        else:
            with open(self.output, "wb") as output:
                proc = subprocess.Popen(f"{cmd} /c {call}", cwd=self.tmp, env=env, stdin=stdin, stdout=output, stderr=subprocess.STDOUT,
                                        creationflags=creationflags)
        try:
            deadline = time.monotonic() + TIME_LIMIT
            while proc.poll() is None and time.monotonic() < deadline and not (until and until(self.printed())):
                time.sleep(0.1)
            if until:
                time.sleep(GRACE)
            code = proc.poll()
        finally:
            if proc.poll() is None:
                try:
                    # /T: with all that the launcher started, PowerShell or Python.
                    subprocess.run([str(self.system32 / "taskkill.exe"), "/T", "/F", "/PID", str(proc.pid)],
                                   stdin=subprocess.DEVNULL, capture_output=True, timeout=30, check=False)
                    proc.wait(timeout=10)
                except (OSError, subprocess.TimeoutExpired):  # taskkill did not start or did not end, or the launcher still runs
                    proc.kill()
                    proc.wait()
            if proc.stdin:
                proc.stdin.close()
        return code, self.printed()

    @staticmethod
    def shown(code, output):
        """For the message of an assertion: the log of the test run is all that a reader has."""
        how = "still ran and was ended by the test" if code is None else f"ended with exit code {code}"
        return f"the launcher {how}; it printed:\n{output}"

    def nothing_is_asked_or_installed(self, stdin, **how):
        code, output = self.run_launcher("--version", env=self.without_python(), stdin=stdin, **how)
        shown = self.shown(code, output)
        self.assertEqual(code, 1, shown)
        self.assertIn("[INFO] Python 3.11 or newer was not found.", output, shown)
        self.assertIn(NO_CONSOLE, output, shown)
        self.assertLess(output.find("[INFO] Python 3.11 or newer was not found."), output.find(NO_CONSOLE), shown)
        self.assertIn("https://www.python.org/downloads/", output, shown)
        self.assertNotIn("[Y/n]", output, shown)
        self.assertNotIn("Downloading", output, shown)

    def test_without_python_and_with_input_at_its_end_nothing_is_asked_or_installed(self):
        self.nothing_is_asked_or_installed(subprocess.DEVNULL)

    def test_without_python_and_with_a_silent_open_pipe_the_launcher_does_not_wait(self):
        # The pipe stays open, and nothing is written to it, until the launcher has ended: so the harness of a coding
        # agent starts it. A launcher that asks or pauses there waits until the time limit.
        self.nothing_is_asked_or_installed(subprocess.PIPE)

    def test_without_python_in_a_cmd_that_has_no_console_nothing_is_asked_or_installed(self):
        # A detached start: cmd.exe has no console at all, and its input is at its end. A program that it starts there
        # gets a new console of its own, so PowerShell alone can answer "the console" for one that the launcher does
        # not read from. The question would then get no answer, and that counts as a yes.
        self.nothing_is_asked_or_installed(subprocess.DEVNULL, creationflags=subprocess.DETACHED_PROCESS)

    def test_version_starts_the_engine_without_a_console(self):
        code, output = self.run_launcher("--version", env=self.with_python(), stdin=subprocess.DEVNULL)
        shown = self.shown(code, output)
        self.assertEqual(code, 0, shown)
        self.assertIn(f"debloat_engine.py {VERSION}", output.splitlines(), shown)

    def test_no_arguments_and_no_console_gives_the_usage_error_of_the_engine_and_no_pause(self):
        code, output = self.run_launcher(env=self.with_python(), stdin=subprocess.PIPE)
        shown = self.shown(code, output)
        self.assertEqual(code, 2, shown)
        self.assertIn("no action given and stdin is not a terminal", output, shown)
        self.assertNotIn("Interactive Mode", output, shown)

    def a_new_process_gets_a_console(self):
        probe = subprocess.run([sys.executable, "-c", IS_CONSOLE], timeout=TIME_LIMIT, check=False, **own_console())
        self.assertEqual(probe.returncode, 0, "on this computer a new process with a console of its own does not have that console "
                                              "as its standard input, so the launcher cannot be tested at a console")

    def test_at_a_console_without_python_the_question_is_asked(self):
        self.a_new_process_gets_a_console()
        code, output = self.run_launcher("--version", env=self.without_python(), until=lambda printed: QUESTION in printed)
        shown = self.shown(code, output)
        self.assertNotIn(NO_CONSOLE, output, shown)
        self.assertIn(QUESTION, output, shown)
        # Nobody answers: the launcher waits at its question until the test ends it. One that goes on ends the line first.
        self.assertIsNone(code, shown)
        self.assertEqual(output.partition(QUESTION)[2].strip(" "), "", shown)
        self.assertNotIn("Downloading", output, shown)

    def test_at_a_console_a_start_without_arguments_waits_for_a_key_after_the_engine(self):
        self.a_new_process_gets_a_console()
        # Not the engine itself: at a console it opens the menu and waits for a choice that nobody makes.
        (self.launcher.parent.parent / "src" / "debloat_engine.py").write_text('print("the engine ran")\n', encoding="ascii")

        def after_the_engine(printed):
            return printed.partition("Debloat engine finished.")[2].strip("=\r\n ")

        # "pause" prints its line in the language of the computer, so the test waits for any text after the last
        # lines of the launcher itself.
        code, output = self.run_launcher(env=self.with_python(), until=after_the_engine)
        shown = self.shown(code, output)
        self.assertIn("the engine ran", output, shown)
        self.assertTrue(after_the_engine(output), shown)
        # Nobody presses a key: the launcher waits until the test ends it, so the window of a double click stays open.
        self.assertIsNone(code, shown)


if __name__ == "__main__":
    unittest.main()
