"""
AI-Phone-Debloater — The launcher cli/bin/debloat.bat, started by cmd.exe with and without a console
(a copy of the launcher in the installed layout, in a temporary folder)
"""

import os
import re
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
QUESTION = "Install Python 3.12.7 now? Enter alone means no. [y/N]"
NO_CONSOLE = "found no console to ask at"
UNPACK_FIRST = "[INFO] If you started this launcher from inside a ZIP file, unpack the whole ZIP file first."
ENTER = "\r"
# Ends with exit code 0 when its standard input is a console. It is the check that DebloatEngine._tty() makes.
IS_CONSOLE = ("import ctypes, msvcrt, sys; sys.exit(not ctypes.windll.kernel32.GetConsoleMode("
              "ctypes.c_void_p(msvcrt.get_osfhandle(0)), ctypes.byref(ctypes.c_uint32())))")
# Writes key presses into the input of the console of another process: there the keyboard of a person writes them.
# A process is attached to one console at most, so the typing is done by a new process that has none, not by the test.
# The two structures are KEY_EVENT_RECORD and, for a key, INPUT_RECORD.
TYPE_KEYS = """
import ctypes
import sys
from ctypes import wintypes


class Key(ctypes.Structure):
    _fields_ = [("down", wintypes.BOOL), ("repeat", wintypes.WORD), ("key", wintypes.WORD), ("scan", wintypes.WORD),
                ("char", wintypes.WCHAR), ("state", wintypes.DWORD)]


class Record(ctypes.Structure):
    _fields_ = [("kind", wintypes.WORD), ("key", Key)]


def done(ok, what):
    if not ok:
        sys.exit(f"{what}: {ctypes.WinError(ctypes.get_last_error())}")


kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.CreateFileW.restype = wintypes.HANDLE
kernel32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
                                 wintypes.DWORD, wintypes.HANDLE]
kernel32.WriteConsoleInputW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Record), wintypes.DWORD, wintypes.LPDWORD]
done(kernel32.AttachConsole(int(sys.argv[1])), "AttachConsole")
# Opened for reading and writing, shared, and only when it exists.
console = kernel32.CreateFileW("CONIN$", 0xC0000000, 3, None, 3, 0, None)
done(console not in (None, wintypes.HANDLE(-1).value), "CreateFileW for CONIN$")
# Each key goes down and up. Enter and the space bar have their character as key code, a letter its capital.
keys = [Record(1, Key(down, 1, ord(char.upper()), 0, char, 0)) for char in map(chr, map(int, sys.argv[2:])) for down in (1, 0)]
written = wintypes.DWORD()
done(kernel32.WriteConsoleInputW(console, (Record * len(keys))(*keys), len(keys), ctypes.byref(written)), "WriteConsoleInputW")
done(written.value == len(keys), f"WriteConsoleInputW took {written.value} of {len(keys)} records")
"""


def own_console():
    """Popen arguments that give a process a console of its own. The window is hidden: no person can type there, and
    the tests type through the console API (type_keys)."""
    return {"creationflags": subprocess.CREATE_NEW_CONSOLE,
            "startupinfo": subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=subprocess.SW_HIDE)}


# What the reader below looks for in a line of the launcher: "exit" as a command, the label that a goto or a "call :"
# names, and a line that is text only: one echo or rem, with no & | ( ) that could end its text (the & of >&2 ends none).
EXIT = re.compile(r"(?<![\w.-])exit(?![\w.-])", re.IGNORECASE)
JUMP = re.compile(r"(?<![\w.-])(?:goto(?:\s+|(?=:))|call\s*(?=:))(:?[^\s&|()]+)", re.IGNORECASE)
TEXT_ONLY = re.compile(r"@?(?:echo|rem)\b(?:[<>]&\d|[^&|()])*", re.IGNORECASE)


def launcher_problems(text):
    """What is wrong in the text of the launcher: (open blocks at its end, or a number below 0 for a ")" that ends no
    block; lines with an exit that can lose its exit code; jumps to a label that the file does not have). A reader of
    lines, not cmd.exe: it knows the spellings that its test lists, and not what a %VARIABLE% holds.

    From inside a ( ) block that holds further commands, "exit /b 1" sets the error level, but cmd.exe can end with
    exit code 0 when the launcher was started without "call": so PowerShell, Python and a CI step start it. The error
    ends of the blocks jump to a label for that reason, and its "exit /b 1" stands outside every block. An exit also
    counts as inside when its own line holds a parenthesis, or a command behind it.

    The reader does not work out where the text of an echo ends. It leaves out a line that is one echo or rem without
    & | ( ), and takes the words exit and goto for commands everywhere else. So a text that holds one of these words
    stands on an echo line of its own, with a caret in front of each & | ( ) of the text; the & of a redirection such
    as >&2 behind the text needs none. Inside a block, a line that starts with a colon is read as code (a note there
    is a rem line), and a "(" in the text of an echo is reported: cmd.exe opens no block there, and ends the block
    around the line at the ")" behind it.
    """
    depth, lowest, exits, labels, jumps, joined = 0, 0, [], set(), [], ""
    lines = text.splitlines()
    for number, line in enumerate(lines, 1):
        line = joined + line
        if line.endswith("^") and not line.endswith("^^") and number < len(lines):
            joined = line  # cmd.exe joins the next line to a line that ends with a caret
            continue
        joined, line = "", line.strip()
        if line.startswith(":") and not line.startswith("::"):
            labels.add((line[1:].split() or [""])[0].lower())
        if line.startswith(":") and not depth:
            continue  # inside a block cmd.exe can run what stands behind an "&" of such a line: there it is read as code
        # Without what stands in quotes, and without a caret and the sign behind it: there "exit" is no command and ")"
        # ends no block. A letter behind a caret stays: e^xit is exit.
        code = re.sub(r'"[^"]*"|\^(?:(\w)|.)', r"\1", line)
        if TEXT_ONLY.fullmatch(code):
            continue
        found = EXIT.search(code)
        if found and (depth or "(" in code or ")" in code or re.search(r"(?<![<>])[&|]", code[found.end():])):
            exits.append(f"line {number}: {line}")
        if depth and re.search(r"(?<![\w.-])echo\b[^&|()]*\(", code, re.IGNORECASE):
            lowest = -1  # a "(" in the text of an echo opens no block for cmd.exe, and the ")" behind it ends the block around the line
        jumps += [(number, name.lower()) for name in JUMP.findall(code)]
        depth += code.count("(") - code.count(")")  # every parenthesis: a block can open and close in the middle of a line
        lowest = min(lowest, depth)  # below 0, the count says nothing about the lines that follow
    # ":eof" with its colon is the end of the file. Without the colon cmd.exe looks for a label of that name.
    return depth or lowest, exits, [f"line {number}: {name}" for number, name in jumps if name != ":eof" and name.removeprefix(":") not in labels]


class TestWindowsLauncherText(unittest.TestCase):
    """What every system can read in the launcher."""

    def setUp(self):
        self.lines = (CLI / "bin" / "debloat.bat").read_text(encoding="ascii").splitlines()

    def test_every_exit_stands_outside_the_blocks_and_every_jump_has_its_label(self):
        self.assertEqual(launcher_problems("\n".join(self.lines)), (0, [], []),
                         "An error end inside a block jumps to a label outside (goto :end_1). A text that holds the word exit or goto "
                         "stands on an echo line of its own, with ^ in front of each & | ( ) of the text (not in front of the & of >&2). "
                         "Inside a block, an echo text holds no parenthesis without ^, and a note is a rem line.")

    def test_the_reader_reports_each_wrong_line_of_its_lists_and_no_right_one(self):
        jump = self.lines.index("        goto :end_1")  # the first error end inside two blocks
        reported = ("exit /b 1", "EXIT /B 1", "exit/b 1", "(exit /b 1)", "@exit /b 1", "e^xit /b 1", "exit /b%RC%", "if errorlevel 1 exit /b 1", "echo.&exit /b 1",
                    "echo use rem for a note & exit /b 1", "echo a ^& b & exit /b 1", "ver>nul||exit /b 1", "echo %PY% | findstr /i python >nul || exit /b 1",
                    'if not exist "%PY%" exit /b 1 >"%TEMP%\\debloat.log"', 'if "%X%"=="^" exit /b 1 & echo "never"',
                    "if defined X (exit /b 1) else (echo y)", "if defined CONSOLE (echo [INFO] Nothing was installed.) else (exit /b 1)",
                    "if defined CONSOLE (echo [INFO] Nothing was installed.) else exit /b 1",
                    # A jump to a label that the launcher does not have. "eof" without its colon is such a label.
                    "goto :end1", "goto:end1", "goto end1", "GOTO :END1", "goto eof", "call :find_consol", "call:find_consol", "CALL :FIND_CONSOL",
                    # Inside a block cmd.exe can run what stands behind the "&" of the second of two colon lines.
                    ":: a note\n:: a second note & exit /b 1",
                    # Inside a block cmd.exe opens no block at the "(" of a text, and ends the block at its ")".
                    "echo [INFO] Python (3.11 or newer) was not found.", "if defined CONSOLE echo [INFO] Python (3.11 or newer) was not found.",
                    # Text behind another command: the reader cannot tell it from a command, so it reports it.
                    "if defined CONSOLE echo [INFO] Press Ctrl+C to exit, or answer the question.")
        right = ("echo [INFO] Press Ctrl+C to exit ^& close :^) the window.", "echo [ERROR] PowerShell ended with exit code %ERRORLEVEL%.",
                 "ECHO [ERROR] PowerShell ended with exit code %ERRORLEVEL%.", "echo [ERROR] PowerShell ended with exit code %ERRORLEVEL%. >&2",
                 "echo [INFO] Then goto https://www.python.org/downloads/ in a browser.", "rem no exit here: the jump ends the launcher", "REM no exit here",
                 'powershell -NoProfile -Command "exit 1"', "set EXIT_CODE=%ERRORLEVEL%", "call :find_console", "CALL :Find_Console",
                 "goto :eof", "goto:eof", "goto :END_1", "if errorlevel 1 (goto :end_1)")
        for line in reported + right:
            with self.subTest(line=line):
                # The changed line stands in front of the jump, so the block still ends as it did.
                text = "\n".join(self.lines[:jump] + ["        " + line] + self.lines[jump:])
                self.assertEqual(launcher_problems(text) == (0, [], []), line in right, launcher_problems(text))
        end = self.lines.index("exit /b 1")  # the end that the label end_1 leads to, outside every block
        for line in ("exit /b 1 & echo never", "exit /b 1 || echo never", "(exit /b 1)", "if defined X (exit /b 1)",
                     "if not defined PY (echo [ERROR] no Python & exit /b 1)", "if defined X (echo y) else (exit /b 1)", "if errorlevel 1 (echo a) else (goto :nolabel)",
                     "if defined X ( echo a\nexit /b 1\necho b )",  # a block that opens and closes in the middle of its lines
                     # A ")" that ends no block, and a "(" behind the block that brings the count back to 0.
                     "echo 1) one\nif defined X (\nexit /b 1\n)\necho (2 two",
                     # A caret at the end of a line joins the next line to it.
                     "exit /b 1 ^\n    & echo never", "if defined X (\n    echo a\n) else ^\n    exit /b 1"):
            with self.subTest(line=line):
                self.assertNotEqual(launcher_problems("\n".join(self.lines[:end] + [line] + self.lines[end + 1:])), (0, [], []))
        # A text with a lone ")" is read as cmd.exe reads it: inside a block it ends the block, so the exit on the next line
        # stands outside. A line that holds a colon alone is a label without a name.
        closed = ["if defined X (", "echo one line )", ":", "exit /b 1"]
        self.assertEqual(launcher_problems("\n".join(self.lines[:end] + closed + self.lines[end + 1:])), (0, [], []))


class InstalledCopy:
    """For a TestCase on Windows: the tool as run.ps1 and bridge.ps1 install it (bin, src and VERSION in one folder),
    and starts that the test ends when they do not end by themselves."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        # Not the launcher of the checkout: it takes a tools\python\python.exe beside bin\, and cli\tools may hold one.
        self.install = self.tmp / "install"
        shutil.copytree(CLI / "src", self.install / "src", ignore=shutil.ignore_patterns("__pycache__"))
        (self.install / "bin").mkdir()
        self.launcher = Path(shutil.copy(CLI / "bin" / "debloat.bat", self.install / "bin"))
        (self.install / "VERSION").write_bytes(f"{VERSION}\n".encode("ascii"))
        self.output = self.tmp / "output.txt"
        self.system32 = Path(os.environ["SystemRoot"]) / "System32"
        # SAFETY NET. The test "the answer y starts the install" reaches the download of the Python installer on
        # purpose, in every run, on the computer that runs these tests. A launcher with a broken console check and a
        # default of yes would reach it too. The launcher saves the installer as %TEMP%\python-installer.exe. In the
        # TEMP of these starts that name is a folder: the download has no file to write to, so there is nothing to
        # run. The launcher installs in no other way.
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

    def type_keys(self, pid, text):
        """Types `text` at the console of the process `pid`, as a person at its keyboard does."""
        script = self.tmp / "type_keys.py"
        script.write_text(TYPE_KEYS, encoding="ascii")
        # In a virtual environment sys.executable is a small program that starts the real interpreter as its child, without
        # DETACHED_PROCESS: the child would get a console of its own, and AttachConsole refuses a process that has one.
        python = getattr(sys, "_base_executable", None) or sys.executable
        typed = subprocess.run([python, str(script), str(pid), *(str(ord(char)) for char in text)], stdin=subprocess.DEVNULL,
                               capture_output=True, text=True, timeout=TIME_LIMIT, check=False, creationflags=subprocess.DETACHED_PROCESS)
        self.assertEqual(typed.returncode, 0, f"the keys could not be typed at the console of the launcher: {typed.stderr}")

    def run_launcher(self, *args, env, stdin=None, until=None, creationflags=0, call=True, typed=(), errors=subprocess.STDOUT):
        """Starts the launcher and waits for it as wait() does, which says what `until` and `typed` are and what comes back.

        Without `stdin` the launcher gets a console of its own, and that console is its standard input.
        With `stdin`, `errors` is where its error stream goes: into what it printed, unless the test says otherwise.
        Without `call` the launcher is started as PowerShell, Python and a CI step start it.
        """
        # The path in quotes of its own: it may hold a space or "&". With "call" the exit code of cmd.exe is the one that
        # the launcher set with "exit /b"; without it, it is what the last statement of the launcher returned.
        # /s: cmd.exe takes off the outer quotes and nothing else. /d: no AutoRun command of this computer.
        command = " ".join(["call"] * call + [f'"{self.launcher}"', *args])
        cmd = f'"{os.environ["COMSPEC"]}" /d /s /c'
        if stdin is None:
            # Popen passes no handle at all: with one, the launcher gets the standard input of the test process, which
            # is no console in CI. So cmd.exe itself sends the output to the file.
            proc = subprocess.Popen(f'{cmd} "{command} > "{self.output}" 2>&1"', cwd=self.tmp, env=env, **own_console())
        else:
            with open(self.output, "wb") as output:
                proc = subprocess.Popen(f'{cmd} "{command}"', cwd=self.tmp, env=env, stdin=stdin, stdout=output, stderr=errors,
                                        creationflags=creationflags)
        return self.wait(proc, until, typed)

    def wait(self, proc, until=None, typed=(), limit=TIME_LIMIT):
        """Waits until the process ends, until `until` shows in what it printed, or for `limit` seconds.

        `until` gets what the process printed so far. After it says yes, the process runs on for GRACE seconds
        before the test looks at it.
        `typed` holds pairs of a test like `until` and a text. When the test of the first pair says yes, its text is
        typed at the console of the process, and the next pair has its turn.
        Returns the exit code, None when the process still ran and was ended here, and all that it printed.
        """
        typed = list(typed)
        try:
            deadline = time.monotonic() + limit
            while proc.poll() is None and time.monotonic() < deadline and not (until and until(self.printed())):
                if typed and typed[0][0](self.printed()):
                    self.type_keys(proc.pid, typed.pop(0)[1])
                time.sleep(0.1)
            if until:
                time.sleep(GRACE)
            code = proc.poll()
        finally:
            if proc.poll() is None:
                try:
                    # /T: with all that the process started: the launcher, PowerShell or Python.
                    subprocess.run([str(self.system32 / "taskkill.exe"), "/T", "/F", "/PID", str(proc.pid)],
                                   stdin=subprocess.DEVNULL, capture_output=True, timeout=30, check=False)
                    proc.wait(timeout=10)
                except (OSError, subprocess.TimeoutExpired):  # taskkill did not start or did not end, or the process still runs
                    proc.kill()
                    proc.wait()
            if proc.stdin:
                proc.stdin.close()
        return code, self.printed()

    @staticmethod
    def shown(code, output, what="the launcher"):
        """For the message of an assertion: the log of the test run is all that a reader has."""
        how = "still ran and was ended by the test" if code is None else f"ended with exit code {code}"
        return f"{what} {how}; it printed:\n{output}"


@unittest.skipUnless(os.name == "nt", "debloat.bat is the launcher for Windows: cmd.exe runs it")
class TestWindowsLauncher(InstalledCopy, unittest.TestCase):
    """The launcher as run.ps1 and bridge.ps1 install it: bin, src and VERSION in one folder."""

    def nothing_is_asked_or_installed(self, stdin, **how):
        code, output = self.run_launcher("--version", env=self.without_python(), stdin=stdin, **how)
        shown = self.shown(code, output)
        self.assertEqual(code, 1, shown)
        self.assertIn("[INFO] Python 3.11 or newer was not found.", output, shown)
        self.assertIn(NO_CONSOLE, output, shown)
        self.assertLess(output.find("[INFO] Python 3.11 or newer was not found."), output.find(NO_CONSOLE), shown)
        self.assertIn("https://www.python.org/downloads/", output, shown)
        self.assertNotIn("Install Python 3.12.7 now?", output, shown)
        self.assertNotIn("Downloading", output, shown)

    def test_without_python_and_with_input_at_its_end_nothing_is_asked_or_installed(self):
        self.nothing_is_asked_or_installed(subprocess.DEVNULL)

    def test_started_without_call_the_launcher_still_reports_that_it_installed_nothing(self):
        # cmd.exe /c <file>, as PowerShell, Python and a CI step start a batch file. A harness there reads the exit code.
        self.nothing_is_asked_or_installed(subprocess.DEVNULL, call=False)

    def test_without_python_and_with_a_silent_open_pipe_the_launcher_does_not_wait(self):
        # The pipe stays open, and nothing is written to it, until the launcher has ended: so the harness of a coding
        # agent starts it. A launcher that asks or pauses there waits until the time limit.
        self.nothing_is_asked_or_installed(subprocess.PIPE)

    def test_without_python_in_a_cmd_that_has_no_console_nothing_is_asked_or_installed(self):
        # A detached start: cmd.exe has no console at all, and its input is at its end. A program that it starts there
        # gets a new console of its own, so PowerShell alone can answer "the console" for one that the launcher does
        # not read from. The launcher would then ask where nobody can answer.
        self.nothing_is_asked_or_installed(subprocess.DEVNULL, creationflags=subprocess.DETACHED_PROCESS)

    def test_version_starts_the_engine_without_a_console(self):
        code, output = self.run_launcher("--version", env=self.with_python(), stdin=subprocess.DEVNULL)
        shown = self.shown(code, output)
        self.assertEqual(code, 0, shown)
        self.assertIn(f"debloat_engine.py {VERSION}", output.splitlines(), shown)

    def test_the_standard_output_of_the_launcher_is_that_of_the_engine(self):
        # The lines of the launcher itself go to the error stream, which this start drops: a script that reads the
        # output of the launcher gets what the engine printed and nothing else.
        code, output = self.run_launcher("--version", env=self.with_python(), stdin=subprocess.DEVNULL, errors=subprocess.DEVNULL)
        self.assertEqual((code, output), (0, f"debloat_engine.py {VERSION}\n"))

    def test_without_the_version_file_the_launcher_says_to_unpack_the_zip_file_and_waits_for_no_key(self):
        # So it is started from inside a ZIP file: without the folders around it. Without a console nobody reads a
        # window, and a "pause" would wait without end.
        (self.install / "VERSION").unlink()
        for call in (True, False):
            with self.subTest(call=call):
                code, output = self.run_launcher(env=self.without_python(), stdin=subprocess.DEVNULL, call=call)
                shown = self.shown(code, output)
                self.assertEqual(code, 1, shown)
                self.assertIn("[ERROR] VERSION file not found", output, shown)
                self.assertIn(UNPACK_FIRST, output, shown)

    def test_no_arguments_and_no_console_gives_the_usage_error_of_the_engine_and_no_pause(self):
        code, output = self.run_launcher(env=self.with_python(), stdin=subprocess.PIPE)
        shown = self.shown(code, output)
        self.assertEqual(code, 2, shown)
        self.assertIn("no action given and stdin is not a terminal", output, shown)
        self.assertNotIn("Interactive Mode", output, shown)

    def test_started_without_call_the_exit_code_of_the_engine_arrives(self):
        # The two ends of the main part: "if defined ENGINE_ARGS exit /b %RC%" with an argument, the last "exit /b %RC%" without one.
        for args in (("--no-such-flag",), ()):
            with self.subTest(args=args):
                code, output = self.run_launcher(*args, env=self.with_python(), stdin=subprocess.PIPE, call=False)
                self.assertEqual(code, 2, self.shown(code, output))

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

    def test_at_a_console_enter_alone_installs_nothing(self):
        self.a_new_process_gets_a_console()

        def waits_for_a_key(printed):  # "pause" prints its line in the language of the computer
            return printed.partition("start the tool again in a new terminal window.")[2].strip()

        code, output = self.run_launcher("--version", env=self.without_python(), call=False,
                                         typed=[(lambda printed: QUESTION in printed, ENTER), (waits_for_a_key, ENTER)])
        shown = self.shown(code, output)
        self.assertIn("[INFO] Python was not installed.", output, shown)
        self.assertNotIn("Downloading", output, shown)
        self.assertEqual(code, 1, shown)

    def test_at_a_console_the_answer_y_starts_the_install(self):
        self.a_new_process_gets_a_console()
        # The install ends at the safety net of setUp: the installer has no file to be saved to. The launcher then looks
        # for the Python that the installer would have put into the user profile, so this start gets an empty profile.
        profile = self.tmp / "profile"
        profile.mkdir()

        def waits_for_a_key(printed):
            return printed.partition("manually from https://www.python.org/downloads/")[2].strip()

        code, output = self.run_launcher("--version", env={**self.without_python(), "LOCALAPPDATA": str(profile)}, call=False,
                                         typed=[(lambda printed: QUESTION in printed, "y" + ENTER), (waits_for_a_key, ENTER)])
        shown = self.shown(code, output)
        self.assertIn("[INFO] Downloading official Python 3.12 installer...", output, shown)
        self.assertNotIn("Installing Python silently", output, shown)
        self.assertIn("[ERROR] Python 3.11 or newer could not be found or installed.", output, shown)
        self.assertEqual(code, 1, shown)

    def test_at_a_console_without_the_version_file_the_launcher_waits_for_a_key_and_starts_no_program_of_the_current_folder(self):
        self.a_new_process_gets_a_console()
        (self.install / "VERSION").unlink()
        # On this path the current folder of the launcher is still that of the user, here the folder of the test, and
        # the launcher starts PowerShell by its bare name. cmd.exe looks for a program in the current folder first.
        started = self.tmp / "a program of the current folder was started"
        (self.tmp / "powershell.bat").write_bytes(f'@type nul > "{started}"\r\n'.encode("ascii"))

        def waits_for_a_key(printed):  # "pause" prints its line in the language of the computer
            return printed.partition("in the unpacked folder.")[2].strip()

        code, output = self.run_launcher(env=self.without_python(), until=waits_for_a_key)
        shown = self.shown(code, output)
        self.assertIn(UNPACK_FIRST, output, shown)
        self.assertTrue(waits_for_a_key(output), shown)
        # Nobody presses a key: the launcher waits until the test ends it, so the window of a double click stays open.
        self.assertIsNone(code, shown)
        self.assertFalse(started.exists(), shown)

    def test_at_a_console_a_start_without_arguments_waits_for_a_key_after_the_engine(self):
        self.a_new_process_gets_a_console()
        # Not the engine itself: at a console it opens the menu and waits for a choice that nobody makes.
        (self.install / "src" / "debloat_engine.py").write_text('print("the engine ran")\n', encoding="ascii")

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
