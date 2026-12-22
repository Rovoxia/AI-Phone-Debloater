"""
AI-Phone-Debloater — Centralized Connection Manager
===================================================
The single architectural authority for ADB lifecycle, device identity validation,
USB auto-detection, QR wireless pairing, mDNS discovery, and state machine transitions.
All application modules and debloating operations delegate to this manager.
"""

from __future__ import annotations

import ipaddress
import logging
import subprocess
import threading
import time
from collections.abc import Callable
from typing import Any

from .adb_client import AdbClient
from .device_identity import DeviceIdentityManager
from .device_registry import DeviceRegistry
from .diagnostics import ConnectionDiagnostics
from .discovery import LanDiscovery, MdnsDiscovery, validate_endpoint
from .exceptions import (
    AdbServerError,
    ConnectionError,
    DeviceNotFoundError,
    DeviceOfflineError,
    DeviceUnauthorizedError,
    OperationCancelledError,
    SecurityValidationError,
)
from .models import (
    ConnectionState,
    DeviceInfo,
    DiagnosticReport,
    DiscoveredService,
    PairingSession,
    TransportType,
)
from .qr_pairing import QrPairingManager
from .usb import UsbConnectionHandler
from .wireless import WirelessConnectionHandler

logger = logging.getLogger("rovoxia.connection.manager")

# The keys that lead to the pairing with the 6-digit code. A text that names them is shown in the main menu and in the
# menu of the connection wizard, and the keys differ: both ways are named.
PAIRING_CODE_KEYS = "main menu: w, then 3; connection menu: 3, then 2"


def _sentence(text: str) -> str:
    """`text` with a full stop at its end, unless it ends a sentence already: another sentence follows it."""
    text = text.rstrip()
    return text if not text or text.endswith((".", "!", "?")) else f"{text}."


class ConnectionManager:
    """Centralized coordinator for all ADB interactions and device connections."""

    def __init__(
        self,
        adb_path: str | None = None,
        timeout: float = 30.0,
        logger_obj: Any | None = None,
        registry: DeviceRegistry | None = None,
    ) -> None:
        self._state_lock = threading.RLock()
        self._state = ConnectionState.DISCONNECTED
        self._active_device: DeviceInfo | None = None

        # Core ADB low-level client
        self.adb = AdbClient(adb_path=adb_path, timeout=timeout, logger_obj=logger_obj)

        # Specialized subsystem handlers
        self.identity = DeviceIdentityManager(self.adb)
        self.registry = registry or DeviceRegistry()
        self.mdns = MdnsDiscovery(self.adb, logger_obj=logger_obj)
        self.lan = LanDiscovery(logger_obj=logger_obj)
        self.usb = UsbConnectionHandler(self.adb, self.identity)
        self.wireless = WirelessConnectionHandler(self.adb, self.identity)
        self.qr_pairing = QrPairingManager(
            self.adb, self.identity, self.wireless, self.mdns, logger_obj=logger_obj
        )
        self.diagnostics = ConnectionDiagnostics(self.adb, self.mdns, self.lan)

        self._set_state(ConnectionState.INITIALIZING)
        self.initialize()

    # -----------------------------------------------------------------------
    # State Management
    # -----------------------------------------------------------------------

    @property
    def state(self) -> ConnectionState:
        with self._state_lock:
            return self._state

    def _set_state(self, new_state: ConnectionState) -> None:
        with self._state_lock:
            old_state = self._state
            self._state = new_state
            logger.debug(f"Connection state transition: {old_state.value} -> {new_state.value}")

    @property
    def active_device(self) -> DeviceInfo | None:
        with self._state_lock:
            return self._active_device

    def set_active_device(self, device: DeviceInfo | None) -> None:
        with self._state_lock:
            self._active_device = device
            if device:
                if device.is_authorized():
                    self._set_state(ConnectionState.CONNECTED)
                    # Automatically record in persistent registry
                    try:
                        self.registry.remember(device)
                    except (OSError, RuntimeError) as exc:
                        logger.debug(f"Could not update registry for {device.serial}: {exc}")
                elif device.state == "unauthorized":
                    self._set_state(ConnectionState.UNAUTHORIZED)
                elif device.state == "offline":
                    self._set_state(ConnectionState.OFFLINE)
            else:
                self._set_state(ConnectionState.DISCONNECTED)

    # -----------------------------------------------------------------------
    # Lifecycle
    # -----------------------------------------------------------------------

    def initialize(self) -> bool:
        """Start or verify the ADB server daemon."""
        with self._state_lock:
            if not self.adb.is_server_running():
                logger.info("Initializing ADB server daemon...")
                self.adb.start_server()
            self._set_state(ConnectionState.DISCONNECTED)
            return self.adb.is_server_running()

    def shutdown(self) -> None:
        """Clean up active connection state and background pairing sessions."""
        with self._state_lock:
            self.qr_pairing.cancel()
            self._active_device = None
            self._set_state(ConnectionState.DISCONNECTED)
            logger.info("Connection manager shut down.")

    # -----------------------------------------------------------------------
    # Device Query & Auto-Priority Detection
    # -----------------------------------------------------------------------

    def get_attached_devices(self, only: str | None = None) -> list[DeviceInfo]:
        """
        Query all attached ADB devices, deduplicate USB and Wi-Fi transports
        belonging to the same physical phone where possible, and return DeviceInfo records.

        With `only`, just the device that adb lists under exactly that serial: a caller that was given
        the name of one device asks no other device for its properties.
        """
        raw_list = self.adb.list_devices()
        devices: list[DeviceInfo] = []

        for d in raw_list:
            serial = d.get("serial", "")
            state = d.get("state", "unknown")
            if not serial or (only and serial != only):
                continue
            try:
                info = self.identity.populate(serial, state=state)
                devices.append(info)
            except (OSError, ValueError, RuntimeError) as exc:
                logger.debug(f"Failed to query hardware info for {serial}: {exc}")
                tt = TransportType.from_serial(serial).value
                devices.append(DeviceInfo(serial=serial, state=state, transport_type=tt))

        return devices

    # -----------------------------------------------------------------------
    # Connection Operations
    # -----------------------------------------------------------------------

    def connect_usb(
        self,
        serial: str | None = None,
        timeout: float = 30.0,
        progress_cb: Callable[[str], None] | None = None,
    ) -> DeviceInfo:
        """Connect to an Android device over physical USB."""
        with self._state_lock:
            self._set_state(ConnectionState.INITIALIZING)
            try:
                self._set_state(ConnectionState.DISCOVERING)
                device = self.usb.detect_and_connect(
                    serial=serial, timeout=timeout, progress_cb=progress_cb
                )
                self.set_active_device(device)
                return device
            except DeviceUnauthorizedError:
                self._set_state(ConnectionState.UNAUTHORIZED)
                raise
            except DeviceOfflineError:
                self._set_state(ConnectionState.OFFLINE)
                raise
            except Exception:
                self._set_state(ConnectionState.ERROR)
                raise

    def connect_wifi(
        self,
        address: str,
        timeout: float = 15.0,
        progress_cb: Callable[[str], None] | None = None,
    ) -> DeviceInfo:
        """Connect to a wireless device via HOST:PORT."""
        with self._state_lock:
            self._set_state(ConnectionState.CONNECTING)
            if progress_cb:
                progress_cb(f"Connecting to wireless ADB at {address}...")

            host, port = validate_endpoint(address)  # what is no address is refused here as connect() refuses it
            try:
                ok, said = self.wireless.connect(address, timeout=timeout)
            except AdbServerError as exc:
                if not isinstance(exc.__cause__, subprocess.TimeoutExpired):
                    raise  # adb did not start: the error says so
                # An address that drops packets makes adb wait: the usual way a wrong address fails. The bridge says the same.
                self._set_state(ConnectionState.ERROR)
                raise ConnectionError(
                    f"No answer from {host}:{port} within {timeout:g} seconds. Check the IP address and the port, "
                    "that phone and computer are on the same network, and that Wireless debugging is on."
                ) from None
            if not ok:
                self._set_state(ConnectionState.ERROR)
                # adb's words rarely say what to do next. They come first, filtered.
                # adb reaches "localhost" by the loopback address, and names that address or none.
                if host not in said and host != "localhost":  # adb did not speak of the phone: it did not reach its server, or it said nothing
                    hint = ""
                elif port == 5555:  # the port of "adb tcpip", which needs no pairing, and the port of an address typed without one
                    hint = "Check the IP address and the port."
                elif "failed to authenticate" in said:
                    hint = ("Pair the phone with this computer first: with --qr-pair, or with the 6-digit code in the menu "
                            f"({PAIRING_CODE_KEYS}).")
                else:
                    hint = ("Check that the phone is paired with this computer and that the address is the one on the main "
                            "Wireless debugging screen, not the one in the pairing dialog.")
                raise ConnectionError(f"Wireless connection failed: {_sentence(said)} {hint}".rstrip())

            if progress_cb:
                progress_cb("Verifying device authorization...")

            try:
                device = self.wireless.verify_and_get_info(address)
                self.set_active_device(device)
                return device
            except Exception:
                self._set_state(ConnectionState.ERROR)
                raise

    def pair_wireless_code(
        self,
        address: str,
        code: str,
        timeout: float = 20.0,
    ) -> tuple[bool, str]:
        """Pair with an Android 11+ device using a 6-digit numeric pairing code."""
        with self._state_lock:
            self._set_state(ConnectionState.PAIRING)
            ok, msg = self.wireless.pair_with_code(address, code, timeout=timeout)
            if ok:
                self._set_state(ConnectionState.PAIRED)
            else:
                self._set_state(ConnectionState.ERROR)
            return ok, msg

    def start_qr_pairing(
        self,
        timeout: float = 120.0,
        progress_cb: Callable[[str, int], None] | None = None,
    ) -> tuple[PairingSession, str]:
        """
        Initiate a QR code pairing session:
        Generates session and returns (session, rendered_terminal_qr_code).
        """
        with self._state_lock:
            self._set_state(ConnectionState.INITIALIZING)
            session = self.qr_pairing.create_pairing_session(ttl_seconds=timeout)
            qr_text = self.qr_pairing.render_qr_code(session)
            self._set_state(ConnectionState.WAITING_FOR_AUTHORIZATION)
            return session, qr_text

    def execute_qr_pairing_wait(
        self,
        session: PairingSession,
        timeout: float = 120.0,
        progress_cb: Callable[[str, int], None] | None = None,
        port_prompt_cb: Callable[[str], int | None] | None = None,
    ) -> DeviceInfo:
        """Wait for phone scan, complete pairing and connection."""
        try:
            device = self.qr_pairing.execute_qr_pairing_flow(
                session=session,
                timeout=timeout,
                progress_cb=progress_cb,
                port_prompt_cb=port_prompt_cb,
            )
            self.set_active_device(device)
            return device
        except OperationCancelledError:
            self._set_state(ConnectionState.CANCELLED)
            raise
        except Exception:
            self._set_state(ConnectionState.ERROR)
            raise

    def cancel_qr_pairing(self) -> None:
        """Cancel an in-flight QR pairing process."""
        self.qr_pairing.cancel()
        self._set_state(ConnectionState.CANCELLED)

    def discover_wireless_devices(
        self,
        confirm_sweep: Callable[[str], bool] | None = None,
    ) -> list[DiscoveredService]:
        """Discover connectable wireless ADB services via mDNS.

        When mDNS lists none, TCP port 5555 can be tried on the 254 addresses of the computer's
        /24 network. That opens a connection to every one of them, so it runs only when
        `confirm_sweep(prefix)` says yes: the caller asks the user there. Without it, nothing is tried.
        """
        services = self.mdns.get_connect_services()
        if services or not confirm_sweep:
            return services
        prefix = self.lan.local_subnet()
        if confirm_sweep(prefix):
            lan_endpoints = self.lan.scan_lan_port(5555, timeout=0.2, prefix=prefix)
            for ep in lan_endpoints:
                host, port = ep.split(":")
                services.append(
                    DiscoveredService(
                        name="LAN-ADB",
                        service_type="_adb._tcp",
                        address=host,
                        port=int(port),
                        raw=ep,
                    )
                )
        return services

    def reconnect_remembered(
        self,
        physical_id: str,
        timeout: float = 15.0,
    ) -> DeviceInfo | None:
        """
        Attempt automatic rediscovery and reconnection to the previously paired device with this id.
        Never assumes the IP/port remains static.
        """
        with self._state_lock:
            # The caller names the phone. No phone is taken because it was the one connected last.
            target_record = next((r for r in self.registry.load_all() if r.physical_id == physical_id), None)
            if not target_record:
                return None

            self._set_state(ConnectionState.RECONNECTING)
            logger.info(f"Attempting reconnection to remembered device: {target_record.friendly_name}")

            # 1. First check if it's currently connected via USB
            for dev in self.get_attached_devices():
                if dev.physical_id == target_record.physical_id and dev.is_authorized():
                    self.set_active_device(dev)
                    return dev

            # 2. Try last known endpoint as fallback. Verify identity before
            # activating, because set_active_device() writes to the registry.
            endpoint = target_record.last_endpoint
            if endpoint:
                try:
                    dev = self._open_wifi(endpoint, timeout=timeout)
                    if dev.physical_id == target_record.physical_id:
                        self.set_active_device(dev)
                        return dev
                    said = f"Device at {endpoint} is not {target_record.friendly_name}; ignoring it."
                    # A warning is printed, and these are the words of a file.
                    logger.warning("".join(ch if ch.isprintable() else "?" for ch in said))
                    self.wireless.disconnect(endpoint)
                except (ConnectionError, OSError) as exc:
                    logger.debug(f"Reconnection via {endpoint} failed: {exc}")

            self._set_state(ConnectionState.DISCONNECTED)
            return None

    def last_wifi_phone(self) -> tuple[str, str] | None:
        """(name, address) of the phone that was connected last, when that was at a Wi-Fi address connect_wifi() can reach.

        Nothing is sent to it: the caller names it to the user, who can then ask for it.
        The name is the file's own word: the caller filters it before it prints it.
        """
        # str(): a file that was edited by hand can hold a date that is no text.
        last = max(self.registry.load_all(), key=lambda r: str(r.last_connected), default=None)
        try:
            host, port = validate_endpoint(last.last_endpoint if last else "")
        except SecurityValidationError:
            return None
        if ":" in host:  # IPv6: connect_wifi() would send it to adb without its brackets, which reads as another address
            return None
        return str(last.friendly_name), f"{host}:{port}"

    def _open_wifi(self, address: str, timeout: float = 15.0) -> DeviceInfo:
        """`adb connect` and read the device's identity without activating or remembering it."""
        ok, msg = self.wireless.connect(address, timeout=timeout)
        if not ok:
            raise ConnectionError(f"Wireless connection failed: {msg}")
        return self.wireless.verify_and_get_info(address)

    # -----------------------------------------------------------------------
    # Device Consistency & Safety Validation
    # -----------------------------------------------------------------------

    def validate_active_device(self) -> tuple[bool, str]:
        """
        CRITICAL SAFETY CHECK:
        Must be called immediately before ANY package disable, uninstall, or restore.
        Verifies:
        1. An active device is selected.
        2. Device is still physically connected to ADB.
        3. ADB state is still strictly 'device' (authorized).
        4. Hardware parameters (model, physical_id) match expectations.
        """
        with self._state_lock:
            if not self._active_device:
                return False, "No active device is currently selected or connected."

            is_valid, reason = self.identity.verify_consistency(self._active_device)
            if not is_valid:
                self._set_state(ConnectionState.ERROR)
                return False, f"Device validation failed: {reason}"

            return True, ""

    # -----------------------------------------------------------------------
    # Transport Switching (USB <-> Wi-Fi)
    # -----------------------------------------------------------------------

    def switch_transport(self, target_transport: str) -> DeviceInfo:
        """
        Switch active connection between USB and Wi-Fi safely without losing
        device consistency or prematurely closing the existing transport.
        """
        with self._state_lock:
            if not self._active_device:
                raise DeviceNotFoundError("No active device to switch transports for.")

            current = self._active_device
            if current.transport_type.lower() == target_transport.lower():
                return current

            logger.info(f"Switching transport from {current.transport_type} to {target_transport}...")

            if target_transport.lower() == "wireless":
                # The address first, over the connection that is there: a phone that gives none is not touched.
                _rc, out, _ = self.adb.run_shell("ip route", serial=current.serial)
                # With mobile data on, the phone has a route of that network too ("dev rmnet_data0"), and nothing says
                # that the one of Wi-Fi comes first. The line of a wlan interface wins; without one, the first address.
                ip_match = None
                for line in out.splitlines():
                    parts = line.split()
                    if "src" not in parts[:-1]:
                        continue
                    address = parts[parts.index("src") + 1]
                    if "dev" in parts[:-1] and parts[parts.index("dev") + 1].startswith("wlan"):
                        ip_match = address
                        break
                    ip_match = ip_match or address

                if not ip_match:
                    _rc, out, _ = self.adb.run_shell("getprop dhcp.wlan0.ipaddress", serial=current.serial)
                    ip_match = out.strip()

                try:  # the phone's own text: only an IPv4 address is one. A name would be looked up and connected to.
                    new_endpoint = f"{ipaddress.IPv4Address(ip_match)}:5555"
                except ValueError:
                    raise ConnectionError(
                        "Could not automatically detect the phone's Wi-Fi IP address. "
                        "Check Wi-Fi settings on the phone or use mDNS discovery."
                    ) from None

                # None: adb gave no answer (time-out, Ctrl+C), so the phone may have taken the command.
                tcpip_on: bool | None = None
                try:
                    # Enable TCP/IP on device via current transport
                    tcpip_on, said = self.wireless.enable_tcpip(5555, serial=current.serial)
                    if not tcpip_on:
                        raise ConnectionError(f'"adb tcpip 5555" failed: {said}')
                    time.sleep(1.0)

                    new_device = self._open_wifi(new_endpoint)

                    # Verify same physical device before activating (which also remembers it)
                    if not self.identity.is_same_physical_device(current, new_device):
                        self.wireless.disconnect(new_endpoint)
                        raise ConnectionError(
                            "Safety check failed: The wireless device does not match the USB phone!"
                        )

                    self.set_active_device(new_device)
                    logger.info(f"Successfully switched transport to Wireless: {new_endpoint}")
                    return new_device
                except BaseException as exc:
                    # The phone listens on the network now, or may, for a switch that did not happen.
                    if tcpip_on is not False:
                        self._note_open_tcp_port(exc, current.serial, sure=bool(tcpip_on))
                    raise

            elif target_transport.lower() == "usb":
                # Connect USB device matching physical_id
                usb_devs = self.usb.get_ready_devices()
                matching_usb = next(
                    (d for d in usb_devs if self.identity.is_same_physical_device(current, d)),
                    None,
                )
                if not matching_usb:
                    raise DeviceNotFoundError(
                        "No ready USB connection matching the active device was found. "
                        "Please plug in the USB cable and approve any prompts."
                    )

                self.set_active_device(matching_usb)
                logger.info(f"Successfully switched transport to USB: {matching_usb.serial}")
                return matching_usb

            else:
                raise SecurityValidationError(f"Unknown transport type: {target_transport}")

    @staticmethod
    def _note_open_tcp_port(exc: BaseException, serial: str, sure: bool) -> None:
        """Say how the phone is left by a switch to Wi-Fi that failed with `exc`, in the text of that error.

        `adb usb` would take `adb tcpip` back, but it restarts adbd a second time and was never tried on a phone
        right after the first: the user is told how to end it instead.
        `serial` is the one the phone has on the cable. The command names it: adb can list the phone a second time
        by now, at its address, and it then refuses a command that names no serial.
        `sure` is False when adb never said that the phone took `adb tcpip`.
        """
        note = (f"The phone {'accepts' if sure else 'may accept'} adb on TCP port 5555 until it restarts. "
                f'"adb -s {serial} usb" or a restart of the phone ends that.')
        if isinstance(exc, Exception):
            exc.args = (f"{_sentence(str(exc))} {note}".lstrip(),)
        if note not in str(exc):  # Ctrl+C has no text to add to, and some errors do not show their args
            logger.warning(note)

    # -----------------------------------------------------------------------
    # Diagnostics & Status
    # -----------------------------------------------------------------------

    def run_diagnostics(self) -> DiagnosticReport:
        """Run the comprehensive connection diagnostics suite."""
        return self.diagnostics.run_all()
