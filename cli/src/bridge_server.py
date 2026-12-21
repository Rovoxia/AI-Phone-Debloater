#!/usr/bin/env python3
"""
AI-Phone-Debloater — Local ADB Bridge Server
=============================================

Pure-Python (standard library only) HTTP bridge that exposes the engine's
ADB-based debloat operations over localhost so a web front-end can drive the
tool without any third-party dependencies.

Endpoints (API level 2; every route also answers under /api/...):
    GET  /health                                  also reports "api" and "capabilities"
    GET  /devices[?since=N&boot=ID&wait=S]        device list, "revision", "boot_id"; held (long
                                                  poll) while since/boot still match and wait > 0
    GET  /packages?serial=X[&view=disabled|installed|system]
                                                  package names of user 0; "view" in the answer names
                                                  the list ("all" without a view or for an unknown one)
    GET  /device?serial=X                         maker, model, Android release, SDK level and, when the
                                                  phone names its serial number, "hardwareSerial"
    GET  /mdns                                    is adb's mDNS discovery up, and what it sees
    POST /execute       {serial, mode, action, packages}
    POST /restore       {serial, packages}
    POST /reconnect     {}                        adb reconnect offline
    POST /pair/code     {host, port, code}        Wi-Fi pairing by six-digit code, then connect
    POST /connect       {host, port}              adb connect, confirmed through the device list
    POST /pair/qr       {}                        start Wi-Fi QR pairing, returns the QR matrix; refused
                                                  (pair_failed) when adb's mDNS discovery does not run
    GET  /pair/status
    POST /pair/cancel   {}

Every request must be addressed to 127.0.0.1/localhost (Host header) and, when
it carries an Origin, come from an allowed web origin (see ALLOWED_ORIGINS).
Every route except /health also needs the per-session token in X-Bridge-Token.
A request with another method than GET, POST or OPTIONS passes the same three checks
and is then answered 501 not_implemented; the answer to a HEAD request has no body.

Changing packages. /execute takes mode "dry-run" or "apply" and action "disable", "uninstall" or
"enable"; /restore installs packages again for user 0 (`cmd package install-existing`, which Android
has from release 8.0). Both answer with "results": one {"package", "status", "output"} for each package
(a dry run adds "planned", its command lines). /restore answers in request order; /execute puts the
packages it kept out of the run (an invalid name, a protected package) first, so match its results by
"package".
The statuses:
    success            done, or planned by a dry run
    failed             "output" is what the phone or adb said, or "invalid package name"
    skipped_protected  left alone, and "output" says why: a critical package (never for an enable),
                       or one of the guards below
    not_attempted      the run stopped before this package
"stopped" is in the answer only when a run ended early. It is one sentence for the user: the phone is
no longer reachable, it refuses to uninstall system apps, or the bridge was stopped. Once the bridge
has seen a stop (Ctrl+C, SIGTERM), a run starts no further package, and the bridge waits at most 35
seconds for the run to send its answer. A package whose command was in hand at the stop and reported
no success is "failed", and its "output" says that the bridge was stopped during it and that it may or
may not have been changed. Ctrl+C in the bridge's terminal ends the adb command in hand too: after a
command that a signal ended, the bridge waits up to one second until it has seen the stop. A stop that
ends no adb command (a SIGTERM for the bridge alone, a Ctrl+C between two adb commands) can be seen up
to half a second late, and a package that a run starts in that time is carried out and gets a result
of its own.
Before a disable or an uninstall, mode "apply" asks the phone:
    disable, uninstall   which apps are its home screen, keyboard, phone app and SMS app now: they
                         are skipped
    uninstall            which packages are system apps: any other package is skipped, because
                         restore could not bring it back. A package the phone does not have gets the
                         same answer: the bridge does not check that a package exists.
    uninstall            its SDK level: below 26 (before Android 8.0) every package is skipped, because
                         no command there puts an uninstalled app back
Without an answer to one of the first two nothing is changed, and the error starts with "cannot tell
which packages are system apps, nothing changed: " (502, or 504 for a timeout) or "cannot tell which
apps are in use, nothing changed: " (502 adb_failed). No answer about the SDK level skips nothing. A
dry run stays offline: it asks no question, so apply may still skip a package that a dry run planned.
Apply then writes a snapshot of the packages' state (see BACKUPS_DIR). When that fails, or a package
list comes back cut short, nothing is changed and the answer is 500 with one of the adb codes
("snapshot failed, nothing changed: ..."). An enable writes none, and the snapshot of a run that changed
nothing is removed again: the phone refused the uninstall at its first package, or the bridge was stopped
before the first package.

Every error answer is {"success": false, "error": <text>, "code": <code>} with one of:
    forbidden_host 403, origin_not_allowed 403, unsupported_media_type 415, token_required 401,
    bad_request 400, not_found 404, busy 409, adb_not_found 502, adb_timeout 504, adb_failed 502,
    pair_failed 502, connect_failed 502, not_implemented 501.
"mdns_unavailable" is not an error: GET /mdns answers 200 with it when adb's mDNS is off.
"""

from __future__ import annotations

import sys

# Before every other import, as in debloat_engine.py. An older Python would start the bridge and fail inside a request.
if sys.version_info < (3, 11):  # noqa: UP036 - runtime guard for users on older Python, not dead code
    sys.exit(f"[bridge] AI-Phone-Debloater needs Python 3.11 or newer (found {sys.version.split()[0]}).")

import hmac
import ipaddress
import json
import math
import os
import re
import secrets
import select
import signal
import socket
import socketserver
import subprocess
import threading
import time
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit

try:
    from adb_tools import TOOLS_DIR, AdbChoiceError, NoAdbError, find_adb, get_adb
    from safety import (
        UNINSTALL_REFUSED,
        failure_text,
        in_use_packages,
        listed_packages,
        pm_succeeded,
        protected_reason,
        run_each,
        write_snapshot,
    )
except ImportError:
    from .adb_tools import TOOLS_DIR, AdbChoiceError, NoAdbError, find_adb, get_adb
    from .safety import (
        UNINSTALL_REFUSED,
        failure_text,
        in_use_packages,
        listed_packages,
        pm_succeeded,
        protected_reason,
        run_each,
        write_snapshot,
    )

# What adb prints is read by the same code as in the CLI.
try:
    from connection.adb_client import mdns_daemon_runs, parse_device_line
except ImportError:
    from .connection.adb_client import mdns_daemon_runs, parse_device_line

# A device model or home directory in a log line must not abort a request.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

# ---------------------------------------------------------------------------
# Path resolution (script lives at cli/src/bridge_server.py, or src/ when installed flat)
# ---------------------------------------------------------------------------

SCRIPT_DIR = Path(__file__).resolve().parent          # cli/src
PROJECT_ROOT = SCRIPT_DIR.parent.parent                # repo root
RULES_DIR = SCRIPT_DIR.parent / "rules"
CRITICAL_FILE = RULES_DIR / "critical-do-not-touch.json"

DEFAULT_PORT = 53123

def load_version() -> str:
    # Installed flat layout (VERSION beside src/) first, then the repo root.
    for cand in (SCRIPT_DIR.parent / "VERSION", PROJECT_ROOT / "VERSION"):
        if cand.is_file():
            try:
                val = cand.read_text(encoding="utf-8").strip()
                if val:
                    return val
            except (OSError, ValueError):
                pass
    return "1.0.0"

VERSION = load_version()

BACKUPS_DIR = Path.home() / "AiPhoneDebloater" / "backups"

# Package name validation (exact regex required by the bridge spec); used with fullmatch.
PACKAGE_RE = re.compile(r"^[a-zA-Z0-9._]+$")

ALLOWED_ACTIONS = ("disable", "uninstall", "enable")
ALLOWED_MODES = ("dry-run", "apply")

# Request gate. The Host check stops DNS rebinding; the Origin check stops other
# websites driving the bridge. Extra origins come from --allow-origin.
_LOOPBACK = r"(?:127\.0\.0\.1|localhost)(?::[0-9]{1,5})?"
HOST_RE = re.compile(_LOOPBACK, re.IGNORECASE)
ALLOWED_ORIGINS: set[str] = {"https://debloater.rovoxia.com"}

# Per-session token, on top of the Origin check: a page that is not the web app this
# bridge was started for, and a local process that does not hold the token, cannot
# drive the phone. start_bridge
# replaces this import-time value, so a handler is never left without a token.
TOKEN_ENV = "AIPD_BRIDGE_TOKEN"
TOKEN_HEADER = "X-Bridge-Token"
TOKEN_RE = re.compile(r"[A-Za-z0-9._~-]{16,}")  # survives a header and a URL fragment unescaped
BRIDGE_TOKEN = secrets.token_urlsafe(16)

MAX_BODY_BYTES = 1024 * 1024

# Serialises device mutations (snapshot + pm calls) across request threads.
_APPLY_LOCK = threading.Lock()
# How long a stop of the bridge waits for the run that holds the lock. The run ends after the package it is at, and
# run_adb gives that package's command 30 seconds: the wait is longer, so that the run can still send its answer.
APPLY_STOP_WAIT = 35.0

# The one Wi-Fi QR pairing session. "manager" is set only while its thread waits for the phone.
PAIR_TIMEOUT = 120.0  # seconds to scan the code, as in the CLI's --qr-pair
_PAIR_LOCK = threading.Lock()
_PAIR_IDLE: dict[str, Any] = {"state": "idle", "id": None, "serial": None, "error": None,
                              "connected": False, "needs_connect_port": False, "host": None,
                              "manager": None}
_PAIR: dict[str, Any] = dict(_PAIR_IDLE)

# What /health reports, so the web app can tell this bridge from an older one without
# the device long poll and the pairing and connect routes.
API_LEVEL = 2
CAPABILITIES = ("devices.wait", "pair.code", "connect", "reconnect", "mdns", "pair.qr", "packages.system", "execute.guards")

# Device list. One `adb devices -l` serves every request that arrives within
# DEVICES_FRESH_FOR seconds; a held /devices request reads it again every
# DEVICES_POLL_INTERVAL seconds, for at most DEVICES_MAX_WAIT seconds.
DEVICES_FRESH_FOR = 0.8
DEVICES_POLL_INTERVAL = 1.0
DEVICES_MAX_WAIT = 25.0

# Wi-Fi pairing by code and adb connect. Only one of these requests runs at a time.
_WIRELESS_LOCK = threading.Lock()
PAIR_CODE_RE = re.compile(r"[0-9]{6}")  # not \d, which also matches non-ASCII digits
PAIR_CODE_TIMEOUT = 30.0        # adb limits only its TCP connect (10 s), not the exchange after it
PAIR_CONNECT_WAIT = 8.0         # after pairing: how long to look for a connection
PAIR_AUTOCONNECT_GRACE = 2.0    # ... of which adb's own auto-connect gets this head start
PAIR_CONNECT_INTERVAL = 1.0
PAIR_CONNECT_TIMEOUT = 12.0     # ... and one adb connect to a port the phone has just announced
CONNECT_TIMEOUT = 35.0          # adb waits out the OS connect timeout, then 10 s for the handshake
CONNECT_CONFIRM_WAIT = 6.0      # after adb connect: how long the serial may take to reach "device"
CONNECT_CONFIRM_INTERVAL = 0.5

# Set at shutdown, so a held request answers and ends instead of sleeping on, and a run starts no further package.
_STOP = threading.Event()
# Clear only while start_bridge's background `adb start-server` runs. Two adb commands that
# both find no server each try to start one, and the one that loses fails; requests that
# need adb therefore wait for this first.
ADB_WARMUP_TIMEOUT = 30.0
_ADB_READY = threading.Event()
_ADB_READY.set()

# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def _log(msg: str) -> None:
    # Many lines hold what a phone or adb said. A character that is not printable becomes "?", so that such text
    # cannot drive the terminal that the bridge runs in. The line break stays.
    try:
        print("[bridge] " + "".join(ch if ch.isprintable() or ch == "\n" else "?" for ch in str(msg)), flush=True)
    except (OSError, ValueError):
        # The output is gone: the bridge was started with "&" and its terminal was closed, the program that read its pipe
        # has ended, or the stream is closed (ValueError). The line is dropped. Raised from here, the error would end a
        # request between a change on the phone and its answer.
        pass


def load_critical_packages() -> set[str]:
    """Load the critical (Tier 4) packages that must never be disabled or uninstalled."""
    critical: set[str] = set()
    try:
        with CRITICAL_FILE.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        rules = data.get("rules") or data.get("packages") or []
        for entry in rules:
            if isinstance(entry, dict) and isinstance(entry.get("package"), str):
                critical.add(entry["package"])
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    return critical


CRITICAL_PACKAGES: set[str] = load_critical_packages()


def is_valid_package(pkg: Any) -> bool:
    return isinstance(pkg, str) and bool(PACKAGE_RE.fullmatch(pkg))


def origin_allowed(origin: str) -> bool:
    # No blanket localhost trust: any local web server could otherwise drive the phone.
    return origin in ALLOWED_ORIGINS


def is_critical(pkg: str) -> bool:
    return pkg in CRITICAL_PACKAGES


def session_token() -> str:
    """Token from AIPD_BRIDGE_TOKEN (set by a launcher that also hands it to the browser), else random."""
    token = os.environ.get(TOKEN_ENV, "").strip()
    if not token:
        return secrets.token_urlsafe(16)
    if not TOKEN_RE.fullmatch(token):
        sys.exit(f"[bridge] refusing to start: {TOKEN_ENV} must be at least 16 characters from A-Z a-z 0-9 . _ ~ -")
    return token


# ---------------------------------------------------------------------------
# ADB resolution & execution
# ---------------------------------------------------------------------------

ADB_PATH: str | None = None  # --adb-path of this bridge; start_bridge() sets it


def discover_adb() -> str:
    """The adb that a request runs: the search that the engine uses (adb_tools.find_adb).

    Never None: without an adb the bridge still runs, and this names a path that does not start, which
    run_adb reports in a clear error. A path that the user chose is that path also when it has stopped
    being a file: no other adb runs in its place.
    """
    try:
        return find_adb(ADB_PATH) or str(TOOLS_DIR / "platform-tools" / "adb")
    except AdbChoiceError as exc:
        return exc.path


class AdbError(RuntimeError):
    """adb could not do what was asked. `status` and `code` go into the error response.

    A RuntimeError, so callers that only catch RuntimeError keep working.
    """

    status = 502
    code = "adb_failed"


class AdbNotFoundError(AdbError):
    """The adb executable is missing or cannot be started."""

    code = "adb_not_found"


class AdbTimeoutError(AdbError):
    """An adb command did not finish in time."""

    status = 504
    code = "adb_timeout"


class PairFailedError(AdbError):
    """`adb pair` did not report success."""

    code = "pair_failed"


class ConnectFailedError(AdbError):
    """`adb connect` did not end with the phone in state "device"."""

    code = "connect_failed"


def failure_code(exc: BaseException) -> tuple[int, str]:
    """(HTTP status, error code) for a failed adb call; adb_failed for an error that names none."""
    if isinstance(exc, AdbError):
        return exc.status, exc.code
    return 502, "adb_failed"


COMMAND_TEXT_MAX = 160  # characters of a command line that an error message quotes


def _command_text(cmd: list[str], args: list[str]) -> str:
    """The command line for an error message, with the code of `adb pair HOST:PORT CODE` masked.

    Cut to COMMAND_TEXT_MAX characters: the user reads this text, and the in-use question alone is a
    script of four commands.
    """
    if args[:1] == ["pair"] and len(args) > 2:
        cmd = [*cmd[:len(cmd) - len(args) + 2], "******"]
    text = " ".join(cmd)
    return text if len(text) <= COMMAND_TEXT_MAX else f"{text[:COMMAND_TEXT_MAX - 3]}..."


def run_adb(args: list[str], adb_path: str, serial: str | None = None,
            timeout: float = 30.0) -> tuple[int, str, str]:
    """Run `adb [-s serial] <args...>` safely (shell=False, stdin=DEVNULL).

    Raises AdbNotFoundError, AdbTimeoutError or AdbError (all RuntimeError) if adb cannot be
    run to the end; a non-zero exit status is returned, not raised.
    """
    cmd = [adb_path]
    if serial:
        cmd.extend(["-s", serial])
    cmd.extend(args)
    try:
        proc = subprocess.run(
            cmd,
            check=False,
            capture_output=True,
            stdin=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except FileNotFoundError as exc:
        raise AdbNotFoundError(f"adb executable not found: {cmd[0]}") from exc
    except subprocess.TimeoutExpired:
        # "from None": the original error text holds the full command, pairing code included.
        raise AdbTimeoutError(f"command timed out after {timeout:g}s: {_command_text(cmd, args)}") from None
    except OSError as exc:
        raise AdbNotFoundError(f"command failed: {_command_text(cmd, args)}: {exc}") from exc
    except ValueError as exc:  # a NUL byte in an argument, for one
        raise AdbError(f"command could not be run: {exc}") from None
    if proc.returncode < 0 or proc.returncode in (0xC000013A, 130, 143):
        # A signal ended the command (on Windows, where this was not run: the exit code after Ctrl+C). Ctrl+C in the
        # bridge's terminal ends the adb command in hand at once, and the stop flag can follow up to half a second
        # later: only the main thread sets it, and it can sleep to the end of its poll in serve_forever first. With this
        # wait no caller goes on before it can see the flag. Without a stop, such a command costs the whole second.
        # 130 and 143: a program around adb (a script with a trap, a sandbox) that reports the end by SIGINT or SIGTERM
        # as an exit code, 128 plus the number of the signal, as a shell does.
        _STOP.wait(1.0)
    return proc.returncode, proc.stdout or "", proc.stderr or ""


def adb_available(adb_path: str) -> bool:
    try:
        rc, _, _ = run_adb(["version"], adb_path, timeout=10.0)
        return rc == 0
    except RuntimeError:
        return False


def warm_adb_server(adb_path: str | None = None) -> None:
    """Start the adb server (thread body), so that no request has to pay for a cold start.

    A cold server answers only after its first USB scan, which takes seconds. Never raises:
    without adb the bridge still runs and /health reports adb_available false.
    """
    try:
        rc, out, err = run_adb(["start-server"], adb_path or discover_adb(), timeout=ADB_WARMUP_TIMEOUT)
        if rc != 0:
            _log(f"adb server did not start: {err.strip() or out.strip() or f'exit {rc}'}")
    except RuntimeError as exc:
        _log(f"adb server did not start: {exc}")
    finally:
        _ADB_READY.set()


def wait_for_adb() -> None:
    """Wait until the background `adb start-server` has ended. Call right before running adb.

    Only for requests that are about to run an adb command which needs the server; a request
    that is refused, or needs no adb, answers without waiting. The wait latches: if the
    start-up never reports back, one caller sits through the time limit and the flag is set,
    so that later requests go ahead and get adb's own answer instead of waiting again.
    """
    if not _ADB_READY.wait(ADB_WARMUP_TIMEOUT + 5):
        _ADB_READY.set()


# ---------------------------------------------------------------------------
# Device list
# ---------------------------------------------------------------------------

def device_transport(serial: str) -> str:
    """usb, wifi or emulator, read off the serial (adb prints no better field).

    wifi is an adb mDNS name or IPv4:port. A colon alone does not make a serial a network
    one: some USB serials hold colons ("00:11:22:33:44:55").
    """
    if serial.startswith("emulator-"):
        return "emulator"
    if "_adb-tls-connect._tcp" in serial or "_adb._tcp" in serial:
        return "wifi"
    host, _, port = serial.rpartition(":")
    if valid_host(host) and port_number(port):
        return "wifi"
    return "usb"


def parse_devices(output: str) -> list[dict[str, str]]:
    """The device entries in the standard output of `adb devices [-l]`, each with its "transport".

    Everything up to the "List of devices attached" header is noise. Output without the
    header is not a device list at all, and is reported instead of being read as devices.
    """
    lines = output.splitlines()
    header = next((i for i, line in enumerate(lines) if line.startswith("List of devices")), None)
    if header is None:
        shown = " ".join(output.split())[:200] or "no output"
        raise AdbError(f"adb devices -l printed no device list: {shown}")
    return [{**entry, "transport": device_transport(entry["serial"])}
            for line in lines[header + 1:] if (entry := parse_device_line(line))]


def adb_devices(adb_path: str) -> list[dict[str, str]]:
    rc, out, err = run_adb(["devices", "-l"], adb_path, timeout=15.0)
    if rc != 0:
        raise AdbError(f"adb devices -l failed: {err.strip() or out.strip() or f'exit {rc}'}")
    return parse_devices(out)


class DeviceMonitor:
    """The one reader of `adb devices -l`, shared by all request threads.

    Without it every request, and every held long poll once a second, would start its own
    adb process. Here one thread at a time reads the list and the others reuse that reading
    while it is fresh. `revision` goes up whenever the list changes; `boot_id` is new for
    each bridge process, so a revision from an earlier run never matches.
    """

    def __init__(self) -> None:
        self.boot_id = secrets.token_hex(8)
        self._lock = threading.Lock()  # held for one adb call, never while a long poll sleeps
        self._revision = 0
        self._devices: list[dict[str, str]] = []
        self._seen: tuple[Any, ...] | None = None  # the list as one comparable value; None until read
        self._error: RuntimeError | None = None    # set when the last reading failed
        self._read_at: float | None = None         # time.monotonic() of the last reading
        self._stale = False                        # set by invalidate(), cleared when a reading starts

    def invalidate(self) -> None:
        """Make the next snapshot read the list again (after a command that changes it).

        Only sets a flag, without the lock, so it never waits behind a reading in progress.
        """
        self._stale = True

    def snapshot(self, adb_path: str, max_age: float | None = None) -> tuple[list[dict[str, str]], int]:
        """Return (devices, revision); reads the list unless a reading younger than max_age exists.

        A failed reading is shared for as long, so that requests queued behind it do not each
        sit through their own adb timeout.
        """
        if max_age is None:
            max_age = DEVICES_FRESH_FOR
        with self._lock:
            if self._stale or self._read_at is None or time.monotonic() - self._read_at >= max_age:
                self._stale = False
                self._read(adb_path)
            if self._error is not None:
                kind = type(self._error) if isinstance(self._error, AdbError) else AdbError
                raise kind(str(self._error))
            return [dict(device) for device in self._devices], self._revision

    def _read(self, adb_path: str) -> None:
        try:
            devices = adb_devices(adb_path)
        except RuntimeError as exc:
            self._error = exc
        else:
            self._error = None
            seen = tuple(sorted(tuple(sorted(device.items())) for device in devices))
            if seen != self._seen:
                self._seen, self._devices = seen, devices
                self._revision += 1
        self._read_at = time.monotonic()

    def wait_for_change(self, adb_path: str, since: int, wait: float,
                        gone: Callable[[], bool] = lambda: False) -> tuple[list[dict[str, str]], int]:
        """Long poll: return once the revision differs from `since`, or after `wait` seconds.

        Runs in the request thread and sleeps outside the lock. It also ends when `gone`
        reports that the client hung up, and at shutdown.
        """
        deadline = time.monotonic() + wait
        while True:
            devices, revision = self.snapshot(adb_path)
            remaining = deadline - time.monotonic()
            if revision != since or remaining <= 0 or gone():
                return devices, revision
            if _STOP.wait(min(DEVICES_POLL_INTERVAL, remaining)):
                return devices, revision


_MONITOR = DeviceMonitor()


def await_device(adb_path: str, serial: str, seconds: float) -> str:
    """Read the device list until `serial` is in state "device"; return its last state ("" if absent)."""
    deadline = time.monotonic() + seconds
    while True:
        devices, _ = _MONITOR.snapshot(adb_path, max_age=0.0)
        state = next((d["state"] for d in devices if d["serial"] == serial), "")
        if state == "device" or time.monotonic() >= deadline or _STOP.wait(CONNECT_CONFIRM_INTERVAL):
            return state


# /packages?view=... -> the flags of `pm list packages`. "system" is every system app, the only kind an uninstall can be undone for.
PACKAGE_VIEWS = {"all": ("-u",), "installed": (), "disabled": ("-d",), "system": ("-s", "-u")}


def pm_list(adb_path: str, serial: str, *flags: str, name: str = "", needed: bool = False) -> list[str]:
    """`pm list packages` with these flags, for user 0. With `name`, only the packages whose name holds it.
    With `needed`, a list without a package is a failed read too (safety.listed_packages)."""
    names, failed = listed_packages(*run_adb(["shell", "pm", "list", "packages", *flags, "--user", "0", *([name] if name else [])],
                                             adb_path, serial=serial, timeout=30.0), is_valid_package, needed)
    if failed:
        raise AdbError(failed)
    return names


def getprop(adb_path: str, serial: str, key: str) -> str:
    """One property of the phone, "" when adb gives no answer. `key` is never a client's text."""
    try:
        return run_adb(["shell", "getprop", key], adb_path, serial=serial, timeout=10.0)[1].strip()
    except RuntimeError:
        return ""


def adb_device_props(adb_path: str, serial: str) -> dict[str, str]:
    """Read a fixed allow-list of getprop keys. Never accepts a client command."""
    keys = {
        "manufacturer": "ro.product.manufacturer",
        "model": "ro.product.model",
        "androidVersion": "ro.build.version.release",
        "sdkVersion": "ro.build.version.sdk",
    }
    return {field: getprop(adb_path, serial, key) for field, key in keys.items()}


def hardware_serial(adb_path: str, serial: str) -> str:
    """The phone's own serial number, "" when it names none.

    By it a phone is known on a cable and over Wi-Fi alike, where `serial` is an address. The CLI reads these
    properties in this order (connection/device_identity.py): the first that names a serial is the one that
    the snapshots of both hold and that GET /device answers.
    """
    for key in ("ro.serialno", "ro.boot.serialno", "persist.adb.wifi.guid"):
        hardware = getprop(adb_path, serial, key)
        if hardware and hardware.lower() != "unknown":
            return hardware
    return ""


def device_reachable(adb_path: str, serial: str) -> tuple[bool, str]:
    """(True, "device") while the device is attached and authorized; else (False, why).

    `why` ends up in the sentence the user reads. An adb error is therefore logged and not quoted: its
    text can hold the whole command line.
    """
    try:
        state = await_device(adb_path, serial, 0)
    except RuntimeError as exc:
        _log(f"adb could not list the devices: {exc}")
        return False, "adb could not list the devices"
    return state == "device", state or "not attached"


BRIDGE_STOPPED = "The bridge was stopped."


def run_batch(packages: list[str], command: str, adb_path: str, serial: str,
              label: str) -> tuple[list[dict[str, str]], str | None]:
    """Run `<command> --user 0 <pkg>` on the phone for each package. Returns the results and, when the batch ended early, why.

    A failure ends the batch when going on cannot work: the phone is gone, or it refuses to uninstall
    system apps. A stop of the bridge ends it as well: once the stop flag is set, no package is started.
    The packages after that point are reported as "not_attempted". Their output says so
    too: a page from before that status prints the output of such a result, or "ok" when it is empty.
    """
    results: list[dict[str, str]] = []

    def logged(pkg: str) -> tuple[bool, str, str | None]:
        """One package, filed and logged as soon as it is done. An adb error is the failure of this package, not of the request."""
        if _STOP.is_set():  # not started, so not filed: it is one of the packages that were not attempted
            return False, "", BRIDGE_STOPPED
        try:
            rc, out, err = run_adb(["shell", f"{command} --user 0 {pkg}"], adb_path, serial=serial)
            ok = pm_succeeded(rc, out, err, pkg)
            output = (out or err or "").strip() if ok else failure_text(rc, out, err)
        except RuntimeError as exc:
            ok, output = False, str(exc)
        stop = None
        if not ok and _STOP.is_set():
            # Ctrl+C in a terminal ends the adb command in hand together with the bridge. What that command reports
            # is then no answer of the phone, which may have carried the command out all the same.
            output, stop = f"The bridge was stopped during this package ({output}). It may or may not have been changed.", BRIDGE_STOPPED
        results.append({"package": pkg, "status": "success" if ok else "failed", "output": output})
        _log(f"{label} {'ok' if ok else 'failed'}: {pkg}{'' if ok else ': ' + output}")
        return ok, output, stop

    def reachable() -> tuple[bool, str]:
        answer = device_reachable(adb_path, serial)
        # Ctrl+C ends this question too, and its answer then reads as a lost phone. The stop wins: the next step names it.
        return (True, "") if _STOP.is_set() else answer

    _outcomes, _rest, stopped = run_each(packages, logged, reachable)
    results += [{"package": pkg, "status": "not_attempted", "output": "Not attempted: the run stopped."} for pkg in packages[len(results):]]
    if stopped:
        _log(f"{label} stopped: {stopped}")
    return results, stopped


# ---------------------------------------------------------------------------
# Snapshots
# ---------------------------------------------------------------------------

def take_snapshot(model: str, adb_path: str, serial: str, targeted_pkgs: list[str], action: str) -> Path:
    # A snapshot that could not read the device state is worthless for restore:
    # raise (the caller aborts) instead of recording every package as absent.
    user0_set, enabled_set = (set(pm_list(adb_path, serial, *flags, needed=True)) for flags in ((), ("-e",)))
    # A restore skips a package recorded as absent and does not enable one recorded as disabled. A list that came
    # back cut short records both. The CLI sees that from its plan; the bridge has none, so a package that a list
    # lacks is asked for by name: when the phone lists it then, the list was not whole. One question for a package:
    # what is not installed is not enabled either.
    for name in targeted_pkgs:
        if name in enabled_set and name in user0_set:
            continue
        if name in pm_list(adb_path, serial, *(("-e",) if name in user0_set else ()), name=name):
            raise AdbError(f"pm list packages failed: the phone's list came back without {name}")
    device = {"serial": serial, "model": model}
    # By the phone's own serial number, when it names one, the CLI's --restore knows whose snapshot this is.
    hardware = hardware_serial(adb_path, serial)
    if hardware:
        device["hardware_serial"] = hardware
    # Without rule data and without a user: the bridge has no rules, and it changes user 0 only.
    return write_snapshot(BACKUPS_DIR, device, action, targeted_pkgs, user0_set, enabled_set)


# ---------------------------------------------------------------------------
# Wi-Fi: mDNS, pairing by code, connect (plain adb calls)
# ---------------------------------------------------------------------------

_MDNS_KINDS = (("_adb-tls-connect", "connect"), ("_adb-tls-pairing", "pairing"), ("_adb._tcp", "legacy"))
_BROADCAST = ipaddress.IPv4Address("255.255.255.255")


def valid_host(value: Any) -> str | None:
    """`value` as an IPv4 address in canonical form if a phone can have it, else None.

    Only the canonical form reaches a command line: it cannot start with "-" or hold a space.
    """
    if not isinstance(value, str):  # IPv4Address also takes an int
        return None
    try:
        address = ipaddress.IPv4Address(value)
    except ValueError:
        return None
    if address.is_unspecified or address.is_multicast or address == _BROADCAST:
        return None
    return str(address)


def valid_port(value: Any) -> int | None:
    """`value` if it is an integer from 1 to 65535 (JSON true is not), else None."""
    if isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= 65535:
        return value
    return None


def port_number(text: str) -> int | None:
    """The port that `text` (from adb output) spells, or None. Never raises.

    str.isdigit() alone is not enough before int(): it is true for characters such as "²"
    that int() rejects. The length limit keeps int() away from absurdly long digit strings.
    """
    if text.isascii() and text.isdigit() and len(text) <= 5:
        return valid_port(int(text))
    return None


def phone_host(*texts: Any) -> str | None:
    """The IPv4 address of the first "ip:port" among texts, else None."""
    for text in texts:
        host = valid_host(text.rpartition(":")[0]) if isinstance(text, str) else None
        if host:
            return host
    return None


def adb_mdns_available(adb_path: str) -> bool:
    """True if adb's mDNS discovery runs. `adb mdns check` exits 0 either way: its text decides."""
    _, out, err = run_adb(["mdns", "check"], adb_path, timeout=10.0)
    return mdns_daemon_runs(f"{out}\n{err}")


def parse_mdns_services(output: str) -> list[dict[str, Any]]:
    """The adb services in `adb mdns services` output that have an IPv4 address.

    Lines are instance<TAB>service<TAB>ipv4:port. Split on tabs: an instance name can hold spaces.
    """
    services: list[dict[str, Any]] = []
    for line in output.splitlines():
        if not line.strip() or line.lstrip().startswith(("List of discovered", "*", "adb server")):
            continue
        parts = line.split("\t")
        if len(parts) < 3:
            parts = line.rsplit(None, 2)  # tolerate an adb that pads with spaces
        if len(parts) < 3:
            continue
        name, service_type = "\t".join(parts[:-2]).strip(), parts[-2].strip().rstrip(".")
        host, _, port_text = parts[-1].strip().rpartition(":")
        kind = next((kind for prefix, kind in _MDNS_KINDS if service_type.startswith(prefix)), None)
        host = valid_host(host)
        port = port_number(port_text)
        if name and kind and host and port:
            services.append({"name": name, "type": service_type, "kind": kind, "host": host, "port": port})
    return services


def adb_mdns_services(adb_path: str) -> list[dict[str, Any]]:
    rc, out, err = run_adb(["mdns", "services"], adb_path, timeout=15.0)
    if rc != 0:
        raise AdbError(f"adb mdns services failed: {err.strip() or out.strip() or f'exit {rc}'}")
    return parse_mdns_services(out)


def adb_mdns(adb_path: str) -> dict[str, Any]:
    """The /mdns answer: whether adb's mDNS discovery is up and the adb services it sees."""
    if not adb_mdns_available(adb_path):
        return {"available": False, "services": [], "code": "mdns_unavailable"}
    return {"available": True, "services": adb_mdns_services(adb_path)}


def adb_pair(adb_path: str, host: str, port: int, code: str) -> str | None:
    """Run `adb pair host:port code`; return the phone's guid, or None if adb printed none.

    Success is exit status 0 and "Successfully paired to": before platform-tools 34.0.5 a
    failed pairing also exits 0, and since then every failure prints the same "protocol
    fault" line, so the message raised here is written for the user and leaves adb's out.

    The code is passed as an argument, the documented form. Without it adb asks for the code
    on standard input, which is not connected here. As an argument it is visible in this
    computer's process list while the command runs; it can be used once and only while the
    phone shows the pairing dialog. It is never put into a message or a log line.
    """
    endpoint = f"{host}:{port}"
    rc, out, err = run_adb(["pair", endpoint, code], adb_path, timeout=PAIR_CODE_TIMEOUT)
    text = f"{out}\n{err}"
    if rc != 0 or "Successfully paired to" not in text:
        raise PairFailedError(
            f"Pairing with {endpoint} did not succeed. Check that the phone still shows the "
            "\"Pair device with pairing code\" dialog, that the IP address and port are the ones in "
            "that dialog (the pairing port differs from the port on the Wireless debugging screen), "
            "that the six-digit code is the current one, and that phone and computer are on the "
            "same Wi-Fi network."
        )
    guid = re.search(r"\[guid=([^\]\s]+)\]", text)
    return guid.group(1) if guid else None


def adb_connect(adb_path: str, host: str, port: int, timeout: float | None = None) -> bool:
    """Run `adb connect host:port`; return True if adb says it was already connected.

    adb connect exits 0 whatever happens, so its output decides. Raises ConnectFailedError
    with advice on what to check, since adb's own line rarely says why. No answer in time is
    such a failure too, not an adb fault: an address that drops packets makes adb wait out
    the system's connect timeout, which is the usual way a wrong address fails.
    """
    endpoint = f"{host}:{port}"
    limit = timeout or CONNECT_TIMEOUT
    try:
        rc, out, err = run_adb(["connect", endpoint], adb_path, timeout=limit)
    except AdbTimeoutError:
        raise ConnectFailedError(
            f"No answer from {endpoint} within {limit:g} seconds. Check the IP address and the "
            "port, that phone and computer are on the same network, and that Wireless debugging "
            "is on."
        ) from None
    if rc != 0:  # only when the adb server cannot be reached
        raise AdbError(f"adb connect {endpoint} failed: {err.strip() or out.strip() or f'exit {rc}'}")
    lines = [line.strip() for line in out.splitlines() if line.strip()]
    for line in lines:
        if line.startswith("already connected to "):
            return True
        if line.startswith("connected to "):
            return False
    said = " ".join(lines) or err.strip() or "nothing"
    if "failed to authenticate" in said:
        raise ConnectFailedError(
            f"The phone at {endpoint} did not accept this computer. Pair the phone with this "
            f"computer first, then connect again. (adb: {said})"
        )
    raise ConnectFailedError(
        f"Could not connect to {endpoint}. Check that Wireless debugging is on, that the phone is "
        "paired with this computer, that the port is the one shown under \"IP address & Port\" on "
        "the Wireless debugging screen (not the port from the pairing dialog), and that phone and "
        f"computer are on the same network. (adb: {said})"
    )


def connect_endpoint(adb_path: str, host: str, port: int, timeout: float | None = None) -> dict[str, Any]:
    """`adb connect host:port`, confirmed: the device list must show that serial in state "device"."""
    serial = f"{host}:{port}"
    already = adb_connect(adb_path, host, port, timeout)
    state = await_device(adb_path, serial, CONNECT_CONFIRM_WAIT)
    if state == "unauthorized":
        raise ConnectFailedError(
            f"adb reached {serial}, but the phone has not authorized this computer. Unlock the "
            "phone and accept the debugging prompt, or pair the phone again."
        )
    if state != "device":
        found = f"adb lists the phone as {state}" if state else "the phone is not in adb's device list"
        raise ConnectFailedError(
            f"adb reported a connection to {serial}, but {found}. Turn Wireless debugging off and "
            "on again on the phone, then connect with the port it shows afterwards."
        )
    _log(f"connected to {serial}")
    return {"connected": True, "serial": serial, "already": already}


def connect_after_pairing(adb_path: str, host: str, pair_port: int, guid: str | None) -> str | None:
    """Return the adb serial of the phone just paired once it is in state "device", else None.

    adb connects a phone it has just paired by itself when its mDNS sees the phone's connect
    service, and then lists it under the mDNS name. That gets a head start; after it, a
    connect service announced for this phone is used directly. Once adb lists the phone under
    its mDNS name in any state, its own connection is under way: an `adb connect` to ip:port
    on top of it would list the same phone a second time, so none is run and the wait goes
    on until that entry is ready or the time is up. Without mDNS and without such an entry
    nothing can happen, and None is returned at once.
    """
    mdns_up = adb_mdns_available(adb_path)
    started = time.monotonic()
    while True:
        services: list[dict[str, Any]] = []
        if mdns_up:  # this phone's connect services; the pairing port is never one of them
            services = [s for s in adb_mdns_services(adb_path)
                        if s["kind"] == "connect" and s["host"] == host and s["port"] != pair_port]
        names = {f"{s['name']}.{s['type']}" for s in services}  # how adb lists an auto-connected phone
        devices, _ = _MONITOR.snapshot(adb_path, max_age=0.0)
        auto_connecting = False  # listed under the mDNS name, but not ready yet
        for device in devices:
            serial = device["serial"]
            by_name = bool(guid and serial.startswith(guid)) or serial in names
            ip, _, port = serial.rpartition(":")
            by_address = ip == host and port_number(port) not in (None, pair_port)
            if device["state"] == "device" and (by_name or by_address):
                return serial
            auto_connecting = auto_connecting or by_name
        if not mdns_up and not auto_connecting:
            return None
        if not auto_connecting and time.monotonic() - started >= PAIR_AUTOCONNECT_GRACE:
            for service in services:
                try:
                    return connect_endpoint(adb_path, host, service["port"], PAIR_CONNECT_TIMEOUT)["serial"]
                except ConnectFailedError:
                    # Refused, or no answer in time. The port can change right after pairing, so
                    # look again, but not past the overall wait: one attempt can take a while.
                    if time.monotonic() - started >= PAIR_CONNECT_WAIT:
                        return None
        if time.monotonic() - started >= PAIR_CONNECT_WAIT or _STOP.wait(PAIR_CONNECT_INTERVAL):
            return None


def pair_by_code(adb_path: str, host: str, port: int, code: str) -> dict[str, Any]:
    """The /pair/code answer: pair, then try to connect. A failed connect is not a failed pairing."""
    guid = adb_pair(adb_path, host, port, code)
    _log(f"paired with {host}:{port}{f' ({guid})' if guid else ''}")
    serial = None
    try:
        serial = connect_after_pairing(adb_path, host, port, guid)
    except RuntimeError as exc:  # the pairing stands: the page asks for the connect port
        _log(f"paired, but the connection could not be completed: {exc}")
    return {"paired": True, "guid": guid, "connected": serial is not None, "serial": serial,
            "needs_connect_port": serial is None, "host": host}


# ---------------------------------------------------------------------------
# Wi-Fi QR pairing (Android 11+), driven by the CLI's connection package
# ---------------------------------------------------------------------------

def new_pairing_manager(adb_path: str) -> Any:
    """Return the CLI's QrPairingManager, bound to the adb this bridge resolved."""
    from connection.adb_client import AdbClient
    from connection.exceptions import AdbNotFoundError as ClientNotFoundError
    from connection.qr_pairing import QrPairingManager

    try:
        client = AdbClient(adb_path=adb_path)
    except ClientNotFoundError:
        client = None
    # AdbClient resolves the path once more, and a name without a folder or without its Windows
    # extension resolves to another file. Never run that one.
    if client is None or client.adb_path != adb_path:
        raise AdbNotFoundError(f"adb executable not found: {adb_path}")
    return QrPairingManager(client)


def pair_status() -> dict[str, Any]:
    with _PAIR_LOCK:
        return {key: value for key, value in _PAIR.items() if key != "manager"}


def cancel_pairing() -> None:
    """Stop the waiting session, if any. Its thread ends within a poll or one adb call."""
    with _PAIR_LOCK:
        if _PAIR["manager"] is not None:
            _PAIR["manager"].cancel()
            _PAIR.update(_PAIR_IDLE)


def _pair_worker(manager: Any, session: Any) -> None:
    """Thread body: wait for the scan, pair, connect, then record the outcome."""
    from connection.exceptions import ConnectionError as AdbConnectionError
    from connection.exceptions import OperationCancelledError, PairingTimeoutError

    unconnected: list[str] = []  # the phone's address, once it is paired but could not be connected

    def note_missing_port(address: str) -> None:
        # The flow calls this when the phone is paired and no connect port led to a connection.
        # The CLI asks the user for the port here; the web app asks on its own page and then
        # calls /connect, so this only records that the point was reached.
        unconnected.append(address)

    outcome: dict[str, Any] = {"state": "failed", "error": "pairing stopped unexpectedly"}
    try:
        info = manager.execute_qr_pairing_flow(session=session, timeout=PAIR_TIMEOUT,
                                               port_prompt_cb=note_missing_port)
        outcome = {"state": "paired", "serial": info.serial, "connected": True,
                   "host": phone_host(getattr(info, "endpoint", ""), info.serial)}
    except PairingTimeoutError as exc:
        outcome = {"state": "expired", "error": str(exc)}
    except OperationCancelledError:
        outcome = {"state": "idle", "id": None}
    except (AdbConnectionError, OSError, RuntimeError, ValueError) as exc:
        if unconnected:
            outcome = {"state": "paired", "needs_connect_port": True, "host": valid_host(unconnected[0])}
        else:
            outcome = {"state": "failed", "error": str(exc)}
    finally:  # whatever happened, the session must leave "waiting"
        with _PAIR_LOCK:
            current = _PAIR["manager"] is manager  # else cancelled meanwhile: that state stands
            if current:
                # First, so that a page which sees the outcome and asks for the device list
                # at once gets a fresh reading, not one from before the phone connected.
                _MONITOR.invalidate()
                _PAIR.update({**_PAIR_IDLE, "id": _PAIR["id"], **outcome})
        if current:
            # The outcome holds no secret: adb never echoes the pairing password.
            detail = outcome.get("serial") or outcome.get("error") or ""
            if outcome.get("needs_connect_port"):
                detail = f"connect port needed for {outcome.get('host') or 'the phone'}"
            _log(f"QR pairing {outcome['state']}: {detail}")


# ---------------------------------------------------------------------------
# HTTP handler
# ---------------------------------------------------------------------------

class BridgeHandler(BaseHTTPRequestHandler):
    server_version = "AI-Phone-DebloaterBridge/1.0"
    # Seconds for one read or write of a connection. http.server drops a client that connects and then sends nothing,
    # or announces a body and never sends it: without a limit each such connection holds a thread for good. It is no
    # limit for a request: a held /devices request and a long run neither read nor write while they work.
    timeout = 30

    _origin: str | None = None  # validated Origin of the current request, set by _gate

    def log_request(self, code: Any = "-", size: Any = "-") -> None:
        # Keep the bridge quiet; only log error responses to stderr.
        if isinstance(code, int) and code >= 400:
            super().log_request(code, size)

    def log_message(self, format: str, *args: Any) -> None:
        # Every line of http.server goes through here to sys.stderr. One that cannot be written is dropped, as in _log():
        # the output is gone, or the bridge was started without the stream (sys.stderr is None). The answer is still sent.
        try:
            super().log_message(format, *args)
        except (AttributeError, OSError, ValueError):
            pass

    # -- request plumbing ---------------------------------------------------

    def _gate(self) -> bool:
        """Reject (and answer) requests that fail the Host/Origin/Content-Type checks."""
        self._origin = None
        origin = self.headers.get("Origin")
        if not HOST_RE.fullmatch(self.headers.get("Host") or ""):
            self._send_error(403, "forbidden_host", "forbidden Host header")
            return False
        if origin is not None and not origin_allowed(origin):
            self._send_error(403, "origin_not_allowed", "origin not allowed (see --allow-origin)")
            return False
        self._origin = origin
        if self.command == "POST" and self.headers.get_content_type() != "application/json":
            self._send_error(415, "unsupported_media_type", "Content-Type must be application/json")
            return False
        return True

    def _token_ok(self) -> bool:
        """Reject (and answer) a request that does not carry the session token. Call after _gate."""
        supplied = self.headers.get(TOKEN_HEADER) or ""
        # Bytes: compare_digest raises on a non-ASCII str, and a header may hold one.
        if hmac.compare_digest(supplied.encode("utf-8"), BRIDGE_TOKEN.encode("utf-8")):
            return True
        self._send_error(401, "token_required",
                         f"missing or wrong {TOKEN_HEADER} header (open the URL the bridge printed)")
        return False

    def _send_cors(self) -> None:
        if self._origin:
            self.send_header("Access-Control-Allow-Origin", self._origin)
        self.send_header("Vary", "Origin")

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload).encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self._send_cors()
            self.end_headers()
            if self.command != "HEAD":  # the answer to a HEAD request ends with its headers
                self.wfile.write(body)
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            # The client left (closed tab, aborted fetch, often during a held /devices
            # request). There is nobody to answer, and it is not worth a traceback.
            self.close_connection = True

    def _send_error(self, status: int, code: str, message: str) -> None:
        """Answer with an error: the text for people, the code for the web app to branch on."""
        self._send_json(status, {"success": False, "error": message, "code": code})

    def _send_failure(self, exc: BaseException, prefix: str = "") -> None:
        """Answer with the status and code that a failed adb call carries."""
        status, code = failure_code(exc)
        self._send_error(status, code, f"{prefix}{exc}")

    def _client_gone(self) -> bool:
        """True once the client has closed the connection of a request that is being held."""
        try:
            readable, _, _ = select.select([self.connection], [], [], 0)
            return bool(readable) and self.connection.recv(1, socket.MSG_PEEK) == b""
        except (OSError, ValueError):
            return True

    def _read_body(self) -> bytes | None:
        """Read the request body, or None if it is missing or oversized.

        Called before any rejection: closing a socket that still holds unread data
        can reset the connection, and the client would then never see the status.
        """
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return None
        return self.rfile.read(length) if 0 < length <= MAX_BODY_BYTES else None

    @staticmethod
    def _parse_body(raw: bytes | None) -> dict[str, Any] | None:
        """Return the JSON object in raw, or None if it is missing or not an object."""
        try:
            body = json.loads(raw) if raw else None
        except (ValueError, RecursionError):
            return None
        return body if isinstance(body, dict) else None

    # -- routing -----------------------------------------------------------

    def __getattr__(self, name: str) -> Any:
        # http.server looks for do_<METHOD> and, when there is none, answers with a page of its own before any check
        # has run. Every method that has no do_ below (HEAD, PUT, a word that is no method) gets this one.
        if name.startswith("do_"):
            return self._refuse_method
        raise AttributeError(name)

    def _refuse_method(self) -> None:
        self._read_body()  # before the answer, as in do_POST
        if self._gate() and self._token_ok():
            self._send_error(501, "not_implemented", "method not supported: the bridge serves GET, POST and OPTIONS")

    def do_OPTIONS(self) -> None:
        if not self._gate():
            return
        self.send_response(204)
        self._send_cors()
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", f"Content-Type, Authorization, X-Requested-With, {TOKEN_HEADER}")
        self.send_header("Access-Control-Allow-Private-Network", "true")
        self.send_header("Access-Control-Max-Age", "86400")
        self.end_headers()

    def do_GET(self) -> None:
        if not self._gate():
            return
        try:
            url = urlsplit(self.path)
        except ValueError:
            self._send_error(400, "bad_request", "invalid request path")
            return
        path = url.path.rstrip("/")
        params = dict(parse_qsl(url.query))
        is_health = path in ("/health", "/api/health")
        # /health stays open so the web app can tell "not running" from "token needed".
        if not is_health and not self._token_ok():
            return

        adb_path = discover_adb()

        if is_health:  # answers during the adb warm-up too: `adb version` needs no server
            self._send_json(200, {
                "status": "ok",
                "version": VERSION,
                "adb_available": adb_available(adb_path),
                "adb_path": adb_path,
                "token_required": True,
                "api": API_LEVEL,
                "capabilities": list(CAPABILITIES),
            })
        elif path in ("/devices", "/api/devices"):
            self._handle_devices(adb_path, params)
        elif path in ("/packages", "/api/packages"):
            serial = params.get("serial", "")
            if not serial:
                self._send_error(400, "bad_request", "serial query parameter is required")
                return
            view = params.get("view") if params.get("view") in PACKAGE_VIEWS else "all"
            wait_for_adb()
            try:
                self._send_json(200, {"view": view, "packages": pm_list(adb_path, serial, *PACKAGE_VIEWS[view])})
            except RuntimeError as exc:
                self._send_failure(exc)
        elif path in ("/pair/status", "/api/pair/status"):
            self._send_json(200, pair_status())
        elif path in ("/device", "/api/device"):
            serial = params.get("serial", "")
            if not serial:
                self._send_error(400, "bad_request", "serial query parameter is required")
                return
            wait_for_adb()
            try:
                props = adb_device_props(adb_path, serial)
                hardware = hardware_serial(adb_path, serial)
                self._send_json(200, {"serial": serial, **props, **({"hardwareSerial": hardware} if hardware else {})})
            except RuntimeError as exc:
                self._send_failure(exc)
        elif path in ("/mdns", "/api/mdns"):
            wait_for_adb()
            try:
                self._send_json(200, adb_mdns(adb_path))
            except RuntimeError as exc:
                self._send_failure(exc)
        else:
            self._send_error(404, "not_found", "not found")

    def do_POST(self) -> None:
        raw = self._read_body()  # before _gate and _token_ok can answer; parsed only after both pass
        if not self._gate():
            return
        path = self.path.split("?", 1)[0].rstrip("/")
        if not self._token_ok():
            return
        body = self._parse_body(raw)
        if body is None:
            self._send_error(400, "bad_request", "body must be a JSON object")
            return

        if path in ("/execute", "/api/execute"):
            if body.get("mode") == "apply":
                with _APPLY_LOCK:
                    self._handle_execute(body)
            else:
                self._handle_execute(body)
        elif path in ("/restore", "/api/restore"):
            with _APPLY_LOCK:
                self._handle_restore(body)
        elif path in ("/reconnect", "/api/reconnect"):
            self._handle_reconnect()
        elif path in ("/pair/code", "/api/pair/code"):
            self._handle_pair_code(body)
        elif path in ("/connect", "/api/connect"):
            self._handle_connect(body)
        elif path in ("/pair/qr", "/api/pair/qr"):
            self._handle_pair_start()
        elif path in ("/pair/cancel", "/api/pair/cancel"):
            cancel_pairing()
            self._send_json(200, {"success": True, **pair_status()})
        else:
            self._send_error(404, "not_found", "not found")

    # -- action handlers ---------------------------------------------------

    def _handle_devices(self, adb_path: str, params: dict[str, str]) -> None:
        """Answer with the device list; hold the request while the client's revision is current.

        A client that sends the revision and boot_id it last saw, and wait > 0, gets its answer
        when the list changes or the wait runs out. Anything else is answered at once.
        """
        try:
            since: int | None = int(params.get("since", ""))
        except ValueError:
            since = None
        try:
            wait = float(params.get("wait", "") or 0)
        except ValueError:
            wait = 0.0
        wait = 0.0 if math.isnan(wait) else min(max(wait, 0.0), DEVICES_MAX_WAIT)
        monitor = _MONITOR
        wait_for_adb()
        try:
            if since is not None and wait > 0 and params.get("boot") == monitor.boot_id:
                devices, revision = monitor.wait_for_change(adb_path, since, wait, self._client_gone)
            else:
                devices, revision = monitor.snapshot(adb_path)
        except RuntimeError as exc:
            self._send_failure(exc)
            return
        self._send_json(200, {"devices": devices, "revision": revision, "boot_id": monitor.boot_id})

    def _handle_reconnect(self) -> None:
        """`adb reconnect offline`: resets offline and unauthorized transports, not the adb server."""
        wait_for_adb()
        try:
            rc, out, err = run_adb(["reconnect", "offline"], discover_adb(), timeout=15.0)
            if rc != 0:
                raise AdbError(f"adb reconnect offline failed: {err.strip() or out.strip() or f'exit {rc}'}")
        except RuntimeError as exc:
            self._send_failure(exc)
            return
        _MONITOR.invalidate()
        self._send_json(200, {"success": True})

    def _endpoint(self, body: dict[str, Any]) -> tuple[str, int] | None:
        """Return the validated (host, port) of a pairing or connect request, or answer 400."""
        host, port = valid_host(body.get("host")), valid_port(body.get("port"))
        if host is None:
            self._send_error(400, "bad_request", "host must be the phone's IPv4 address, for example 192.168.1.20")
        elif port is None:
            self._send_error(400, "bad_request", "port must be an integer from 1 to 65535")
        else:
            return host, port
        return None

    def _wireless(self, action: Callable[[], dict[str, Any]]) -> None:
        """Run one pairing or connect action at a time and answer with its result or its error."""
        if not _WIRELESS_LOCK.acquire(blocking=False):
            self._send_error(409, "busy", "another pairing or connect request is still running; wait for it to finish")
            return
        failure: RuntimeError | None = None
        result: dict[str, Any] = {}
        try:
            wait_for_adb()
            result = action()
        except RuntimeError as exc:
            failure = exc
        finally:
            _WIRELESS_LOCK.release()
        _MONITOR.invalidate()
        if failure is not None:
            # The first sentence is enough for the console; neither it nor the rest holds the code.
            _log(f"{self.path.split('?', 1)[0]} failed ({failure_code(failure)[1]}): {str(failure).split('. ')[0]}")
            self._send_failure(failure)
        else:
            self._send_json(200, {"success": True, **result})

    def _handle_pair_code(self, body: dict[str, Any]) -> None:
        """Pair over Wi-Fi with the six-digit code from the phone, then try to connect.

        The code goes to adb and nowhere else: not into a log line, not into an answer.
        """
        endpoint = self._endpoint(body)
        if endpoint is None:
            return
        code = body.get("code")
        if not isinstance(code, str) or not PAIR_CODE_RE.fullmatch(code):
            self._send_error(400, "bad_request", "code must be a string of exactly 6 digits")
            return
        self._wireless(lambda: pair_by_code(discover_adb(), *endpoint, code))

    def _handle_connect(self, body: dict[str, Any]) -> None:
        """`adb connect` to the address and connect port shown on the Wireless debugging screen."""
        endpoint = self._endpoint(body)
        if endpoint is not None:
            self._wireless(lambda: connect_endpoint(discover_adb(), *endpoint))

    def _handle_execute(self, body: dict[str, Any]) -> None:
        serial = body.get("serial", "")
        mode = body.get("mode", "")
        action = body.get("action", "")
        packages = body.get("packages", [])

        if not serial or not isinstance(serial, str):
            self._send_error(400, "bad_request", "serial is required (string)")
            return
        if mode not in ALLOWED_MODES:
            self._send_error(400, "bad_request", f"mode must be one of {ALLOWED_MODES}")
            return
        if action not in ALLOWED_ACTIONS:
            self._send_error(400, "bad_request", f"action must be one of {ALLOWED_ACTIONS}")
            return
        if not isinstance(packages, list) or not all(isinstance(p, str) for p in packages):
            self._send_error(400, "bad_request", "packages must be a list of strings")
            return

        adb_path = discover_adb()
        results: list[dict[str, str]] = []
        planned: list[str] = []

        # Partition packages: critical (protected) vs actionable.
        # Enabling a critical package is recovery, so only disable/uninstall are blocked.
        actionable: list[str] = []
        seen: set[str] = set()
        for pkg in packages:
            if pkg in seen:
                continue
            seen.add(pkg)
            if not is_valid_package(pkg):
                results.append({"package": str(pkg), "status": "failed", "output": "invalid package name"})
                continue
            if action != "enable" and is_critical(pkg):
                results.append({"package": pkg, "status": "skipped_protected", "output": "critical package, protected"})
                _log(f"skipped protected package: {pkg}")
                continue
            actionable.append(pkg)

        command = {"disable": "pm disable-user", "uninstall": "pm uninstall -k", "enable": "pm enable"}[action]
        if mode == "dry-run":
            # Offline: the guards below need the phone, so a package planned here can still be skipped by apply.
            for pkg in actionable:
                planned.append(f"adb -s {serial} shell {command} --user 0 {pkg}")
                results.append({"package": pkg, "status": "success",
                                "output": "dry-run (planned; apply asks the phone and may still skip it)"})
            self._send_json(200, {
                "success": True,
                "mode": "dry-run",
                "action": action,
                "planned": planned,
                "results": results,
            })
            return

        # ---- apply mode --------------------------------------------------
        if actionable:
            wait_for_adb()  # a dry run above needs no adb and never waits, and neither does a run with no package left
        if action != "enable" and actionable:
            # The same guards as the CLI: nothing in use as home screen, keyboard, phone or SMS app is turned
            # off, and only a system app is uninstalled, because restore cannot bring another one back.
            # A phone that does not answer one of the two questions is not changed.
            try:
                system = set(pm_list(adb_path, serial, *PACKAGE_VIEWS["system"], needed=True)) if action == "uninstall" else set()
            except RuntimeError as exc:
                self._send_failure(exc, "cannot tell which packages are system apps, nothing changed: ")
                return
            # The Android release, for an uninstall: before Android 8.0 restore can bring nothing back. No answer
            # names no release; when the phone is gone, the question that follows fails as well.
            sdk = getprop(adb_path, serial, "ro.build.version.sdk") if action == "uninstall" else ""
            said: list[str] = []  # why the in-use question got no answer: adb's own words, never the phone's partial answer

            def ask(script: str) -> tuple[int, str, str]:
                try:
                    answer = run_adb(["shell", script], adb_path, serial=serial, timeout=15.0)
                except RuntimeError as exc:
                    said.append(str(exc))
                    raise
                said.append(answer[2].strip() or "the phone gave no full answer")
                return answer

            in_use = in_use_packages(ask)
            if in_use is None:
                self._send_error(502, "adb_failed", f"cannot tell which apps are in use, nothing changed: {said[0]}")
                return
            allowed = []
            for pkg in actionable:
                reason = protected_reason(pkg, action, in_use, system, sdk)
                if reason:
                    results.append({"package": pkg, "status": "skipped_protected", "output": reason})
                    _log(f"skipped {pkg}: {reason}")
                else:
                    allowed.append(pkg)
            actionable = allowed
        if not actionable:
            self._send_json(200, {"success": True, "mode": "apply", "action": action, "results": results})
            return

        # Pre-mutation snapshot. None for an enable: it would record the packages as turned off, so restoring
        # it could bring nothing back, and the CLI's `--restore` would take it as the newest snapshot.
        snap: Path | None = None
        if action != "enable":
            try:
                snap = take_snapshot(getprop(adb_path, serial, "ro.product.model") or "unknown", adb_path, serial, actionable, action)
                _log(f"snapshot written: {snap}")
            except (OSError, RuntimeError) as exc:
                message = f"snapshot failed, nothing changed: {exc}"
                _log(message)
                # No code of its own exists for this answer: an adb failure keeps its code, and a
                # snapshot file that cannot be written is reported as adb_failed too.
                self._send_error(500, failure_code(exc)[1], message)
                return

        done, stopped = run_batch(actionable, command, adb_path, serial, action)
        untried = [result["status"] == "not_attempted" for result in done]
        if snap and (all(untried) or stopped == UNINSTALL_REFUSED and all(untried[1:])):
            # The bridge was stopped before the first package, or the phone said no to it, so nothing was changed.
            # Left in place, this snapshot would be the newest one and undo nothing. Not after a lost phone, and
            # not when a package before the refusal failed: without an answer it may have changed. The CLI has
            # the same rule for the refusal.
            try:
                snap.unlink()
                _log(f"snapshot removed, nothing was changed: {snap}")
            except OSError as exc:
                _log(f"snapshot of a run that changed nothing could not be removed: {exc}")
        self._send_json(200, {"success": True, "mode": "apply", "action": action, "results": results + done,
                              **({"stopped": stopped} if stopped else {})})

    def _handle_restore(self, body: dict[str, Any]) -> None:
        serial = body.get("serial", "")
        packages = body.get("packages", [])
        if not serial or not isinstance(serial, str):
            self._send_error(400, "bad_request", "serial is required (string)")
            return
        if not isinstance(packages, list) or not all(isinstance(p, str) for p in packages):
            self._send_error(400, "bad_request", "packages must be a list of strings")
            return

        adb_path = discover_adb()
        valid = [pkg for pkg in packages if is_valid_package(pkg)]
        if valid:
            wait_for_adb()
        # No critical guard: reinstalling a package for user 0 is recovery.
        done, stopped = run_batch(valid, "cmd package install-existing", adb_path, serial, "restore")
        # In request order: a name that could not be run takes its place between the results of the others.
        ran = iter(done)
        results = [next(ran) if is_valid_package(pkg) else {"package": pkg, "status": "failed", "output": "invalid package name"}
                   for pkg in packages]
        self._send_json(200, {"success": True, "results": results, **({"stopped": stopped} if stopped else {})})

    def _handle_pair_start(self) -> None:
        """Start the one QR pairing session in a daemon thread and answer with its QR matrix.

        The matrix encodes the pairing password: it goes only into this response, never a log.
        """
        with _PAIR_LOCK:
            busy = _PAIR["manager"] is not None
        error = ""
        status, code = 502, "pair_failed"  # unless adb itself is the reason
        if not busy:
            # The session's thread runs adb at once. Waiting happens outside _PAIR_LOCK, so
            # that /pair/status and /pair/cancel still answer; a refused start does not wait.
            wait_for_adb()
            # The phone that scans the code announces itself over adb's mDNS discovery: without it the wait
            # for the scan could only run out. Asked here, outside _PAIR_LOCK, because adb can take seconds.
            try:
                if not adb_mdns_available(discover_adb()):
                    error = "adb reports no running mDNS service, so the QR code cannot work. Pair with the six-digit code instead."
            except RuntimeError as exc:
                error = str(exc)
                status, code = failure_code(exc)
        with _PAIR_LOCK:
            running = _PAIR["manager"] is not None
            if not running and not error:
                try:
                    from connection.qr_generator import generate_qr_matrix

                    manager = new_pairing_manager(discover_adb())
                    session = manager.create_pairing_session(ttl_seconds=PAIR_TIMEOUT)
                    matrix = [[int(cell) for cell in row] for row in generate_qr_matrix(session.qr_payload)]
                except (ImportError, OSError, RuntimeError, ValueError) as exc:  # no connection package, no adb
                    error = str(exc) or type(exc).__name__
                    if isinstance(exc, AdbError):
                        code = exc.code
                else:
                    _PAIR.update({**_PAIR_IDLE, "state": "waiting", "id": session.session_id, "manager": manager})
                    threading.Thread(target=_pair_worker, args=(manager, session), daemon=True).start()
        if running:
            self._send_error(409, "busy", "a pairing session is already running; cancel it first")
        elif error:
            _log(f"QR pairing could not start: {error}")
            self._send_error(status, code, f"QR pairing could not start: {error}")
        else:
            _log("QR pairing started: waiting for the phone to scan the code")
            self._send_json(200, {"success": True, "state": "waiting", "id": session.session_id,
                                  "matrix": matrix, "timeout": int(PAIR_TIMEOUT)})


# ---------------------------------------------------------------------------
# Server & Lifecycle
# ---------------------------------------------------------------------------

class ReusableThreadingHTTPServer(ThreadingHTTPServer):
    """ThreadingHTTPServer with immediate address reuse (POSIX only)."""

    # On Windows SO_REUSEADDR would let a second bridge bind the same port.
    allow_reuse_address = os.name != "nt"
    daemon_threads = True

    def server_bind(self) -> None:
        # Not HTTPServer.server_bind: it asks the system resolver for the name of the address (socket.getfqdn) to fill
        # server_name, which nothing reads. A slow resolver would hold up every start of the bridge.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


def start_bridge(port: int = DEFAULT_PORT, allow_origins: tuple[str, ...] | list[str] = (), adb_path: str | None = None) -> None:
    """Start the bridge on 127.0.0.1:``port``; exits non-zero if it cannot start safely."""
    if not CRITICAL_PACKAGES:
        sys.exit(f"[bridge] refusing to start: no critical packages loaded from {CRITICAL_FILE}")
    if valid_port(port) is None:  # port 0 too: the system would choose a port that no line of the bridge names
        sys.exit(f"[bridge] refusing to start: port {port} is outside 1 to 65535")
    ALLOWED_ORIGINS.update(o.rstrip("/") for o in allow_origins)
    global ADB_PATH, BRIDGE_TOKEN
    BRIDGE_TOKEN = session_token()
    ADB_PATH = adb_path
    try:
        get_adb(adb_path, _log)  # here, not for a request: a download takes longer than the web app waits for an answer
    except AdbChoiceError as exc:
        sys.exit(f"[bridge] refusing to start: {exc}")
    except NoAdbError as exc:  # the bridge runs without adb, and /health reports adb_available false
        _log(str(exc))
    except KeyboardInterrupt:  # Ctrl+C while the download runs: the handler below is not registered yet
        sys.exit(130)
    try:
        httpd = ReusableThreadingHTTPServer(("127.0.0.1", port), BridgeHandler)
    except OSError as err:
        sys.exit(f"[bridge] port {port} in use — is the bridge already running? ({err})")

    _log(f"AI-Phone-Debloater Local ADB Bridge running at http://127.0.0.1:{port} (v{VERSION})")
    # The token rides in the fragment, which browsers never send to a server or a proxy log.
    _log("Open this URL to connect (it carries this session's token, so do not share it):")
    for origin in sorted(ALLOWED_ORIGINS):
        _log(f"  {origin}/app?bridge=1#token={BRIDGE_TOKEN}")
    if port != DEFAULT_PORT:  # the lines above stay: nothing else shows the token, which a direct caller needs
        _log(f"The web app at debloater.rovoxia.com connects only to port {DEFAULT_PORT}, so a page opened from its address "
             "cannot reach this bridge.")

    # The port is bound and announced; now start the adb server without making anyone wait
    # for it. Requests that need adb queue behind this (_ADB_READY), /health does not.
    _STOP.clear()
    _ADB_READY.clear()
    try:
        threading.Thread(target=warm_adb_server, name="adb-start-server", daemon=True).start()
    except RuntimeError:  # no thread to spare: the first adb command starts the server instead
        _ADB_READY.set()

    stop_event = threading.Event()

    def handle_signal(sig_num: int, _frame: Any) -> None:
        # Python calls this in the main thread, which can sleep to the end of its poll in serve_forever first, so the
        # flag can be set up to half a second after the signal. run_adb waits for it after a command that a signal
        # ended. A stop that ends no adb command is seen that late, and a run can start packages until then.
        if not stop_event.is_set():
            stop_event.set()
            _STOP.set()  # held /devices requests answer now, and a run starts no further package
            _log(f"Received signal {sig_num}, shutting down bridge server...")
            threading.Thread(target=httpd.shutdown, daemon=True).start()

    # Register POSIX & Windows termination signals
    for sig in (getattr(signal, "SIGINT", None), getattr(signal, "SIGTERM", None)):
        if sig is not None:
            try:
                signal.signal(sig, handle_signal)
            except (ValueError, OSError):
                pass

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        _log("KeyboardInterrupt received, stopping...")
    finally:
        _STOP.set()
        # First, so that no new request arrives. A run that holds the lock then gets the time to end and to send its
        # answer, which goes out on the connection of its request. When the time is up, the run ends with the process.
        httpd.server_close()
        if _APPLY_LOCK.locked():
            _log(f"Waiting for the run in progress to end: it starts no further package (at most {APPLY_STOP_WAIT:g} seconds)...")
        if _APPLY_LOCK.acquire(timeout=APPLY_STOP_WAIT):
            _APPLY_LOCK.release()
        _log("bridge server stopped")


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="AI-Phone-Debloater Local ADB Bridge HTTP Server")
    parser.add_argument("--port", "-p", type=int, default=DEFAULT_PORT, help=f"HTTP server port (default: {DEFAULT_PORT})")
    parser.add_argument("--allow-origin", action="append", default=[], metavar="URL",
                        help="Extra web origin allowed to call the bridge, e.g. https://my-fork.example (repeatable)")
    parser.add_argument("--adb-path",
                        help="Path to the adb executable (default: $AI_PHONE_DEBLOATER_ADB_PATH, then the platform-tools beside the tool, the PATH and the usual install folders)")
    parser.add_argument("--strict-port", action="store_true", help=argparse.SUPPRESS)  # no-op, kept for old launch scripts
    parser.add_argument("--version", "-v", action="version", version=f"AI-Phone-Debloater Bridge Server v{VERSION}")
    args = parser.parse_args()
    if args.adb_path == "":  # an unset shell variable: read as "flag not given", another adb would run
        parser.error("--adb-path needs a value")

    try:
        start_bridge(port=args.port, allow_origins=args.allow_origin, adb_path=args.adb_path)
        return 0
    except (OSError, RuntimeError) as exc:
        _log(f"Server error: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
