"""
AI-Phone-Debloater — ADB Client
===============================

Thin, stdlib-only wrapper around the Android Debug Bridge (``adb``) binary.
Responsibilities:

* Locate the ``adb`` executable (explicit path, environment variable,
  bundled platform-tools, system ``PATH``, standard candidate locations).
* Spawn ``adb`` safely with ``shell=False``, strict encoding handling and
  redaction of sensitive data (pairing codes / passwords) from logs.
* Manage the ADB server lifecycle (start / kill / health-check / version).
* Enumerate devices and query per-device state.

Everything returns simple tuples / dicts / strings so callers stay decoupled
from ``subprocess`` internals.
"""

from __future__ import annotations

import logging
import os
import re
import subprocess

from .exceptions import (
    AdbNotFoundError,
    AdbServerError,
    AdbVersionError,
    ConnectionError,
    DeviceNotFoundError,
)

try:
    from adb_tools import AdbChoiceError, find_adb
except ImportError:
    from ..adb_tools import AdbChoiceError, find_adb

logger = logging.getLogger("ai_phone_debloater.connection.adb_client")


def _redact_command(cmd: list[str]) -> str:
    """Return a human-readable command string with sensitive tokens masked.

    When ``cmd`` contains 'pair', both the endpoint and the pairing code are redacted.
    When ``cmd`` contains 'connect' or 'disconnect', the endpoint is redacted.
    """
    parts: list[str] = []
    redact_count = 0
    for part in cmd:
        if part == "pair":
            parts.append(part)
            redact_count = 2  # Redact endpoint AND pairing code
            continue
        elif part in ("connect", "disconnect"):
            parts.append(part)
            redact_count = 1  # Redact endpoint
            continue

        if redact_count > 0:
            parts.append("[REDACTED]")
            redact_count -= 1
            continue

        if re.fullmatch(r"\d{6}", str(part)):
            parts.append("[REDACTED]")
            continue

        parts.append(str(part))
    return " ".join(parts)


class _LoggerAdapter:
    """Bridges logging.Logger (*args) and custom Logger (single arg) interfaces."""
    def __init__(self, target) -> None:
        self._target = target

    def _fmt(self, msg: str, *args) -> str:
        if args:
            try:
                return msg % args
            except (TypeError, ValueError):
                return f"{msg} {' '.join(str(a) for a in args)}"
        return msg

    def info(self, msg: str, *args) -> None:
        formatted = self._fmt(msg, *args)
        if hasattr(self._target, "info"):
            try:
                self._target.info(formatted)
            except TypeError:
                pass
        elif hasattr(self._target, "verbose_log"):
            self._target.verbose_log(formatted)

    def debug(self, msg: str, *args) -> None:
        formatted = self._fmt(msg, *args)
        if hasattr(self._target, "verbose_log"):
            self._target.verbose_log(formatted)
        elif hasattr(self._target, "debug"):
            try:
                self._target.debug(formatted)
            except TypeError:
                pass

    def warning(self, msg: str, *args) -> None:
        formatted = self._fmt(msg, *args)
        if hasattr(self._target, "warning"):
            try:
                self._target.warning(formatted)
            except TypeError:
                pass


# ---------------------------------------------------------------------------
# What adb prints: read here for the CLI and for the bridge alike
# ---------------------------------------------------------------------------

# Every state adb prints as one word, its own "unknown" included. "no permissions" is a
# sentence and is handled apart. A word that is not listed here is reported as "unknown" too.
DEVICE_STATES = frozenset({
    "device", "unauthorized", "authorizing", "connecting", "offline", "recovery",
    "sideload", "bootloader", "rescue", "host", "detached", "unknown",
})
_NO_PERMISSIONS = "no permissions"
_NO_PERMISSIONS_RE = re.compile(r"\sno permissions\b")
_DEVICE_FIELDS = ("product", "model", "device", "transport_id")


def parse_device_line(line: str) -> dict[str, str] | None:
    """One line of `adb devices [-l]` as a device entry, or None if it is not a device.

    The state is found by its known words, not as "the second word": a serial can hold
    spaces ("(no serial number)", an mDNS name ending in " (2)") and so can the state
    ("no permissions (...); see [...]"). The short form is serial<TAB>state; the long form is
    serial, spaces, state, then optional fields that end with transport_id:N.
    """
    line = line.rstrip()
    # Daemon start-up and version-mismatch notes belong on stderr; old adb mixes them in.
    if not line.strip() or line.lstrip().startswith(("*", "adb server")):
        return None

    serial, tab, rest = line.partition("\t")
    if not tab:
        no_perm = _NO_PERMISSIONS_RE.search(line)
        words = list(re.finditer(r"\S+", line))
        # From the right: nothing after the state is a bare state word, a serial may hold one.
        state_at = next((w.start() for w in reversed(words[1:]) if w.group() in DEVICE_STATES), None)
        if no_perm:
            cut = no_perm.start() + 1
        elif state_at is not None:
            cut = state_at
        elif len(words) > 1:  # a state this code does not know: take the second word
            cut = words[1].start()
        else:
            return None
        serial, rest = line[:cut], line[cut:]
    serial, rest = serial.strip(), rest.strip()
    if not serial or not rest:
        return None

    entry = {"serial": serial, "state": "unknown", "raw_state": "", "detail": "", "model": "",
             "product": "", "device": "", "transport_id": ""}
    if rest.startswith(_NO_PERMISSIONS):
        entry["state"], entry["raw_state"] = "no_permissions", _NO_PERMISSIONS
        rest = rest[len(_NO_PERMISSIONS):]
        end = rest.rfind("]")  # the sentence ends with "see [URL]"; fields may follow it
        if end >= 0:
            detail, fields = rest[:end + 1], rest[end + 1:].split()
        else:
            fields = [w for w in rest.split() if w.startswith("transport_id:")]
            detail = " ".join(w for w in rest.split() if w not in fields)
        entry["detail"] = detail.strip().lstrip(";").strip()
    else:
        raw_state, *fields = rest.split()
        entry["raw_state"] = raw_state
        if raw_state in DEVICE_STATES:
            entry["state"] = raw_state
    for field in fields:  # the unnamed device path (usb:1-1) is skipped
        key, sep, value = field.partition(":")
        if sep and key in _DEVICE_FIELDS:
            entry[key] = value
    return entry


def no_permissions_hint(serial: str) -> str:
    """What to tell the user about a device in state "no_permissions".

    adb's own sentence is not repeated: it can name the user's account.
    """
    return (f"This computer does not let adb use the USB device {serial}. On Linux, install the "
            "Android udev rules (or add your user to the plugdev group) and plug the cable in again.")


def mdns_daemon_runs(check_output: str) -> bool:
    """Whether adb's mDNS discovery runs, by what `adb mdns check` printed. It exits 0 either way."""
    return "mdns daemon version" in check_output


class AdbClient:
    """Safe wrapper around the ``adb`` executable.

    Parameters
    ----------
    adb_path:
        Explicit path to the ``adb`` binary. When ``None`` the client runs
        through its discovery chain (environment variable, bundled
        platform-tools, system ``PATH``, standard candidate locations).
    timeout:
        Default command timeout in seconds. Individual calls may override.
    logger:
        Optional :class:`logging.Logger`-like object. When omitted a
        module-level logger is used.
    """

    DEFAULT_TIMEOUT: float = 30.0
    ADB_SERVER_HOST: str = "127.0.0.1"
    ADB_SERVER_PORT: int = 5037

    def __init__(
        self,
        adb_path: str | None = None,
        timeout: float = DEFAULT_TIMEOUT,
        logger=None,
        logger_obj=None,
    ) -> None:
        self.timeout = timeout
        raw_logger = logger or logger_obj or logging.getLogger("ai_phone_debloater.connection.adb_client")
        self._logger = _LoggerAdapter(raw_logger)
        self.adb_path = self._discover_adb(adb_path)

    # ------------------------------------------------------------------
    # Path discovery
    # ------------------------------------------------------------------

    def _discover_adb(self, adb_path: str | None) -> str:
        """Resolve the adb executable with the search that the engine and the bridge use (adb_tools.find_adb)."""
        try:
            resolved = find_adb(adb_path)
        except AdbChoiceError as exc:
            raise AdbNotFoundError(str(exc)) from None
        if not resolved:
            raise AdbNotFoundError(
                "adb executable not found. Set AI_PHONE_DEBLOATER_ADB_PATH or "
                "install Android platform-tools and add adb to your PATH."
            )
        self._logger.info("Using adb: %s", resolved)
        return resolved

    # ------------------------------------------------------------------
    # Safe subprocess execution
    # ------------------------------------------------------------------

    def run_cmd(
        self,
        cmd: list[str],
        timeout: float | None = None,
    ) -> tuple[int, str, str]:
        """Execute an arbitrary command list safely.

        Guarantees:

        * ``shell=False`` strictly.
        * ``stdin=subprocess.DEVNULL``.
        * ``text=True`` with ``encoding="utf-8"`` and ``errors="replace"``.
        * Timeouts terminate the process and raise :class:`AdbServerError`
          (or :class:`ConnectionError`).
        * :class:`FileNotFoundError` becomes :class:`AdbNotFoundError`.
        * :class:`OSError` becomes :class:`AdbServerError`.

        Returns ``(returncode, stdout, stderr)``.
        """
        if timeout is None:
            timeout = self.timeout

        self._logger.debug("> %s", _redact_command(cmd))

        try:
            proc = subprocess.run(
                cmd,
                timeout=timeout,
                capture_output=True,
                stdin=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise AdbServerError(
                f"command timed out after {timeout}s: {_redact_command(cmd)}"
            ) from exc
        except FileNotFoundError:
            raise AdbNotFoundError(
                f"executable not found: {cmd[0] if cmd else '<empty>'}"
            ) from None
        except OSError as exc:
            raise AdbServerError(
                f"failed to execute {cmd[0] if cmd else '<empty>'}: {exc}"
            ) from None

        self._logger.debug(
            "< rc=%d out=%r err=%r", proc.returncode, proc.stdout[:200], proc.stderr[:200]
        )
        return proc.returncode, proc.stdout, proc.stderr

    def run_adb(
        self,
        args: list[str],
        timeout: float | None = None,
        serial: str | None = None,
    ) -> tuple[int, str, str]:
        """Run ``adb [-s serial] <args...>``.

        Prepends the resolved adb binary path and an optional ``-s serial``
        selector before the supplied arguments.
        """
        cmd: list[str] = [self.adb_path]
        if serial:
            cmd.extend(["-s", serial])
        cmd.extend(args)
        return self.run_cmd(cmd, timeout=timeout)

    def run_shell(
        self,
        command: str,
        timeout: float | None = None,
        serial: str | None = None,
    ) -> tuple[int, str, str]:
        """Run ``adb [-s serial] shell <command>`` on the device."""
        return self.run_adb(["shell", command], timeout=timeout, serial=serial)

    # ------------------------------------------------------------------
    # Server lifecycle
    # ------------------------------------------------------------------

    def start_server(self) -> bool:
        """Start the ADB server. Returns True when the server is reachable
        afterwards."""
        self.run_adb(["start-server"])
        return self.is_server_running()

    def is_server_running(self) -> bool:
        """Check whether the ADB server is reachable on localhost:5037.

        Falls back to running ``adb start-server`` (which is a no-op when the
        server is already up) and inspecting its output / exit code.
        """
        import socket

        try:
            with socket.create_connection(
                (self.ADB_SERVER_HOST, self.ADB_SERVER_PORT), timeout=2.0
            ):
                return True
        except OSError:
            pass

        # Fallback: probe via adb itself.
        rc, _, _ = self.run_adb(["get-state"], timeout=5.0)
        return rc == 0

    def get_version(self) -> str:
        """Return the adb version string (e.g. ``1.0.41``) parsed from
        ``adb version`` output."""
        rc, stdout, stderr = self.run_adb(["version"], timeout=10.0)
        if rc != 0:
            raise AdbServerError(
                f"adb version failed (rc={rc}): {stderr.strip() or stdout.strip()}"
            )
        # Typical output:
        #   Android Debug Bridge version 1.0.41
        #   Version 33.0.3-...
        for line in stdout.splitlines():
            line = line.strip()
            if line.lower().startswith("android debug bridge version"):
                parts = line.split()
                if len(parts) >= 5:
                    return parts[4]
        # Fallback: first version-like token anywhere in output.
        match = re.search(r"(\d+\.\d+\.\d+)", stdout)
        if match:
            return match.group(1)
        raise AdbVersionError(f"could not parse adb version from output: {stdout!r}")

    # ------------------------------------------------------------------
    # Device listing
    # ------------------------------------------------------------------

    def list_devices(self) -> list[dict[str, str]]:
        """Run ``adb devices -l`` (without ``-s``) and parse the listing.

        Returns a list of dicts with keys: ``serial``, ``state``, ``raw_state``,
        ``detail``, ``model``, ``device``, ``product``, ``transport_id`` (see
        :func:`parse_device_line`). Missing properties default to the empty string.

        A character that is not printable comes back as "?": a serial is the phone's own word, and it is
        printed in menus and messages, where an escape sequence would drive the terminal.
        """
        rc, stdout, stderr = self.run_adb(["devices", "-l"], timeout=15.0)
        if rc != 0:
            raise AdbServerError(
                f"adb devices -l failed (rc={rc}): {stderr.strip() or stdout.strip()}"
            )

        lines = "".join(ch if ch.isprintable() or ch in "\t\r\n" else "?" for ch in stdout).splitlines()
        # Everything up to the header is noise. Output without a header is read line by line.
        start = next((i + 1 for i, line in enumerate(lines) if line.startswith("List of devices")), 0)
        return [entry for line in lines[start:] if (entry := parse_device_line(line))]

    def get_device_state(self, serial: str) -> str:
        """Return the state string for a single serial via ``adb -s <serial>
        get-state``, falling back to the ``list_devices`` listing."""
        try:
            rc, stdout, _stderr = self.run_adb(
                ["get-state"], timeout=10.0, serial=serial
            )
            if rc == 0:
                return stdout.strip()
        except (AdbNotFoundError, AdbServerError, ConnectionError):
            pass

        # Fallback: consult the full listing.
        for dev in self.list_devices():
            if dev["serial"] == serial:
                return dev["state"]

        raise DeviceNotFoundError(f"device not found: {serial}")

    def getprop(self, prop: str, serial: str | None = None, timeout: float | None = None) -> str:
        """Query an Android system property via `getprop <prop>`.

        A character that is not printable comes back as "?": the value is the phone's own word, and it is
        printed in menus and messages, where an escape sequence would drive the terminal.
        """
        if not re.match(r"^[A-Za-z0-9._-]+$", prop):
            return ""
        try:
            rc, out, _ = self.run_shell(f"getprop {prop}", timeout=timeout or 10.0, serial=serial)
            return "".join(ch if ch.isprintable() else "?" for ch in out.strip()) if rc == 0 else ""
        except (OSError, AdbServerError):
            return ""

