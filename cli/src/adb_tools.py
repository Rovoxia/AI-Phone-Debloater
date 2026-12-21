"""
Where adb is, and the download of Google's platform-tools for a computer that has none. The engine, the
bridge and the connection layer all ask here, so that the three run the same program.

Standard library only, and nothing else of the tool is imported: the connection layer asks here too, and
it lies below the engine and the bridge.
"""

from __future__ import annotations

import functools
import io
import os
import platform
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile
from collections.abc import Callable
from pathlib import Path

PATH_ENV = "AI_PHONE_DEBLOATER_ADB_PATH"
# "1" lets get_adb() download the platform-tools. The launchers set it; the scripts started without them download nothing.
FETCH_ENV = "AI_PHONE_DEBLOATER_FETCH_ADB"
# tools/ beside src/: cli/tools in the repo, <install dir>/tools in the installed flat layout.
TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
PLATFORM_TOOLS_URL = "https://dl.google.com/android/repository/platform-tools-latest-{}.zip"  # linux, darwin or windows
WAYS_OUT = "Install Android platform-tools, put adb on PATH, set AI_PHONE_DEBLOATER_ADB_PATH or pass --adb-path."
# On a Mac, the installer of python.org puts this file beside the application, for Python major.minor. Until it was run
# once, that Python verifies no certificate, and the download fails.
MAC_CERTIFICATES = "/Applications/Python {}.{}/Install Certificates.command"
# The usual install folders, tried last. A short list: the search does not scan the disk. An adb found there is run
# without a question, so each system has its own list, of folders that only the user or an administrator can fill.
# Windows: nothing directly under C:\ (every local account may create C:\platform-tools), and none of the other
# system's paths (before Python 3.13 a path such as /usr/bin/adb counts as absolute there and means the drive of the
# working directory). An adb somewhere else is named with the PATH, the variable or --adb-path.
WINDOWS_CANDIDATES = (r"%LOCALAPPDATA%\Android\Sdk\platform-tools\adb.exe", r"%PROGRAMFILES%\Android\platform-tools\adb.exe")
POSIX_CANDIDATES = ("/usr/local/bin/adb", "/usr/bin/adb", "/opt/homebrew/bin/adb", "/opt/android-sdk/platform-tools/adb")
STANDARD_CANDIDATES: tuple[str, ...] = tuple(map(os.path.expandvars, WINDOWS_CANDIDATES)) if os.name == "nt" else POSIX_CANDIDATES


class NoAdbError(RuntimeError):
    """There is no adb to run. The text is one line for the user."""


class AdbChoiceError(NoAdbError):
    """The path that the user chose is not an adb that can be started. `path` is that path: nothing else
    may run in its place."""

    def __init__(self, text: str, path: str):
        super().__init__(text)
        self.path = path


def _program(cand: str, named: bool = False) -> str | None:
    """`cand` as a file that can be started, or None. What comes back names the file with its folder.

    A candidate of the search is that file or nothing. `named` is for a path that the user chose: when it is no
    file, it is looked up as a shell does it (shutil.which), so that "adb" can mean the adb of the PATH.
    """
    try:
        # shutil.which() for no other path: on Windows it also tries the name with each extension of PATHEXT added (from
        # Python 3.12 on for a full path too), so an adb.exe that is not there would come back as adb.exe.bat.
        # It gets the PATH variable itself: for a missing one it would search Python's default folders, see find_adb().
        resolved = shutil.which(cand, path=os.environ.get("PATH", "")) if named and not Path(cand).is_file() else cand
        if resolved and Path(resolved).is_file() and (os.name == "nt" or os.access(resolved, os.X_OK)):
            # Started by a name without a folder, another program of the PATH would run. The working directory goes in
            # front and the rest stays as it is: os.path.abspath() folds "x/../adb", which names another file when x is a
            # symbolic link.
            return resolved if os.path.isabs(resolved) else os.path.join(os.getcwd(), resolved)
    except (OSError, ValueError):
        pass
    return None


@functools.lru_cache(maxsize=8)
def _starts(path: str, *_state: int) -> bool:
    """adb_starts() for a file in one state. The state is only part of the key under which the answer is kept."""
    try:
        return subprocess.run([path, "version"], check=False, timeout=10, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL).returncode == 0
    except (OSError, ValueError, subprocess.SubprocessError):
        return False


def adb_starts(path: str) -> bool:
    """True when "adb version" runs from `path` and exits with 0. It starts no adb server."""
    try:
        state = os.stat(path)
    except (OSError, ValueError):
        return False
    # Asked once for a file as it is now: the bridge searches for every request, and none may wait for a program run.
    return _starts(path, state.st_ino, state.st_size, state.st_mtime_ns)


def _beside_src(path: str) -> bool:
    """True when `path` lies in the platform-tools folder beside src/, however the folder is spelled."""
    try:
        return os.path.samefile(os.path.dirname(path), TOOLS_DIR / "platform-tools")
    except OSError:  # no platform-tools beside src/
        return False


def find_adb(explicit: str | None = None) -> str | None:
    """The adb to run, or None when there is none. Never one that the working directory alone names.

    In this order: `explicit` (the path the caller was given, --adb-path); AI_PHONE_DEBLOATER_ADB_PATH; the
    platform-tools beside src/, when the adb there starts; the folders of the PATH; the usual install folders.
    A path that the user chose is used or AdbChoiceError is raised: the search does not go on to another adb.
    It comes back with its folder, the working directory in front of a relative one: started by a bare name,
    the system would look the program up itself and could run another file than the one that was checked.
    """
    # Only a path the user chose may be relative to the working directory.
    for source, chosen in (("--adb-path", explicit), (PATH_ENV, os.environ.get(PATH_ENV, "").strip())):
        if chosen:
            found = _program(chosen, named=True)
            if not found:
                problem = "is not executable" if os.path.isfile(chosen) else "is not a file"
                raise AdbChoiceError(f"{source} {problem}: {chosen}", chosen)
            return found
    bundled = TOOLS_DIR / "platform-tools"
    candidates = [str(bundled / "adb.exe"), str(bundled / "adb")]
    # PATH, one directory at a time. A bare "adb" is never used: on Windows both shutil.which and
    # CreateProcess look in the current working directory first, so a planted adb.exe there would win.
    # On Windows only adb.exe, and _program() takes it as that file or not at all: an adb.bat or adb.cmd runs through
    # cmd.exe, and the bridge passes values of a request to adb.
    # The variable itself is read: for a missing PATH, os.get_exec_path() answers with os.defpath, which on Windows names
    # C:\bin, a folder that every local account may create. A missing PATH is read as an empty one, which names no folder.
    name = "adb.exe" if os.name == "nt" else "adb"
    candidates += [os.path.join(d, name) for d in os.environ.get("PATH", "").split(os.pathsep)]
    candidates += STANDARD_CANDIDATES
    for cand in candidates:
        found = _program(cand) if os.path.isabs(cand) else None
        # The adb beside src/ was unpacked there, not installed: one for another CPU or a damaged one must not
        # win over an adb that works. The same folder may be on the PATH as well.
        if found and (not _beside_src(found) or adb_starts(found)): return found
    return None


def _move(source: Path, target: Path) -> None:
    """os.replace(), tried again for a few seconds: Windows renames no folder while a virus scanner still reads
    a file that was just written into it."""
    for pause in (0.25, 0.5, 1, 2, None):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if pause is None:
                raise
            time.sleep(pause)


def get_adb(explicit: str | None, say: Callable[[str], object]) -> str:
    """The adb for a command that needs one: find_adb(), and when that finds none and AI_PHONE_DEBLOATER_FETCH_ADB
    is 1, Google's platform-tools, downloaded into tools/ beside src/. `say` gets the line that announces the
    download. Raises NoAdbError.
    """
    found = find_adb(explicit)
    if found:
        return found
    system = platform.system().lower()
    has_download = system in ("darwin", "windows") or (system == "linux" and platform.machine().lower() in ("x86_64", "amd64"))
    if os.environ.get(FETCH_ENV, "").strip() != "1" or system not in ("linux", "darwin", "windows"):
        hint = ""
        if has_download:  # the variable alone keeps this computer from the download
            launcher = TOOLS_DIR.parent / "bin" / ("debloat.bat" if system == "windows" else "debloat.sh")
            if FETCH_ENV in os.environ:  # a launcher keeps the value that the user set, so it would download nothing either
                hint = f" The download of adb is switched off ({FETCH_ENV} is not 1)."
            elif launcher.is_file():  # a copy of src/ alone has none
                hint = f" Or start the tool with its launcher ({launcher}), which downloads adb from dl.google.com."
        raise NoAdbError(f"adb not found. {WAYS_OUT}{hint}")
    if not has_download:
        raise NoAdbError("adb not found. Google ships adb for x86-64 Linux only: install adb with the package manager of your "
                         "distribution (the package is named adb or android-tools), or name one with --adb-path.")
    url = PLATFORM_TOOLS_URL.format(system)
    target = TOOLS_DIR / "platform-tools"
    say(f"adb not found. Downloading Android platform-tools from {url} into {TOOLS_DIR}")
    unpacked = None
    try:
        TOOLS_DIR.mkdir(parents=True, exist_ok=True)
        # A plain mkdir, not tempfile.mkdtemp(): from Python 3.12.4 on, Windows gives a folder of mkdtemp() and all that
        # is unpacked into it to the owner alone, and the files keep that after the move below. This one takes the rights
        # that tools/ gives.
        unpacked = TOOLS_DIR / f"platform-tools-{os.urandom(4).hex()}"
        unpacked.mkdir()
        with urllib.request.urlopen(url, timeout=60) as response:
            data = response.read()
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            archive.extractall(unpacked)
        adb = unpacked / "platform-tools" / ("adb.exe" if system == "windows" else "adb")
        if adb.is_file():
            adb.chmod(0o755)  # zipfile does not restore the execute bit
        if not adb_starts(str(adb)):
            raise OSError("it holds no adb that starts on this computer")
        # The swap comes last: a download that fails leaves the platform-tools that were there as they were.
        was_there = os.path.lexists(target)
        try:
            if was_there:
                _move(target, unpacked / "replaced")
            _move(adb.parent, target)
        except BaseException:
            # Also Ctrl+C while _move() waits. The folder that was there lies in the folder of the download by now, which
            # is removed below: it goes back first. When that fails as well, nothing more can be done, and the error of
            # the swap is the one that the caller gets.
            if was_there and not os.path.lexists(target):
                try:
                    _move(unpacked / "replaced", target)
                except OSError:
                    pass
            raise
    except Exception as exc:
        # Whatever the network or a damaged file makes urllib, zipfile or zlib raise ends as this one line. A server
        # or the file wrote part of the text: printable characters only, on one line, and not a long one.
        reason = "".join(ch if ch.isprintable() else "?" for ch in " ".join(str(exc).split()))[:200] or type(exc).__name__
        hint = ""
        # Not imported at the top: a Python that was built without OpenSSL has no ssl module, and the tool starts on it
        # all the same. An error of that module can only come up where it is loaded.
        ssl = sys.modules.get("ssl")
        if ssl and isinstance(getattr(exc, "reason", None), ssl.SSLCertVerificationError):  # urllib wraps it in a URLError
            hint = "This Python could not verify the certificate of dl.google.com. "
            fix = MAC_CERTIFICATES.format(*sys.version_info[:2])
            if system == "darwin" and os.path.isfile(fix):
                hint += f'Run "{fix}" once, then start again. '
        raise NoAdbError(f"adb not found, and the download of Android platform-tools failed: {reason}. {hint}{WAYS_OUT}") from exc
    finally:
        if unpacked:
            shutil.rmtree(unpacked, ignore_errors=True)
    return str(target / adb.name)
