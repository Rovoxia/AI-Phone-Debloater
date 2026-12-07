#!/usr/bin/env python3
"""
AI-Phone-Debloater — Comprehensive Connection Subsystem Test Suite
==================================================================
Tests all connection architecture modules using mocked subprocesses and
isolated temporary environments:
- Exception hierarchy
- Data models and transport detection
- QR payload and matrix generation
- ADB client execution, redaction, and discovery
- Network and endpoint security validation
- Device identity correlation across transports
- Persistent device registry
- USB and Wireless handlers
- QR pairing state machine
- Connection diagnostics suite
- Centralized ConnectionManager lifecycle and safety checks
"""

import io
import logging
import os
import subprocess
import sys
import tempfile
import unittest
import warnings
from pathlib import Path
from unittest.mock import MagicMock, patch

# Ensure cli/src is on sys.path
TEST_DIR = Path(__file__).resolve().parent
CLI_SRC = TEST_DIR.parent / "src"
if str(CLI_SRC) not in sys.path:
    sys.path.insert(0, str(CLI_SRC))

import adb_tools
from connection.adb_client import AdbClient, _LoggerAdapter, _redact_command
from connection.device_identity import DeviceIdentityManager
from connection.device_registry import DeviceRegistry
from connection.diagnostics import ConnectionDiagnostics
from connection.discovery import (
    MdnsDiscovery,
    validate_endpoint,
    validate_ip_address,
    validate_port,
)
from connection.exceptions import (
    AdbNotFoundError,
    AdbServerError,
    AdbVersionError,
    ConnectionError,
    DeviceAmbiguousError,
    DeviceNotFoundError,
    DeviceOfflineError,
    DeviceUnauthorizedError,
    DiscoveryError,
    OperationCancelledError,
    PairingError,
    PairingTimeoutError,
    SecurityValidationError,
)
from connection.manager import ConnectionManager
from connection.models import (
    ConnectionState,
    DeviceInfo,
    DiagnosticReport,
    DiscoveredService,
    PairingSession,
    TransportType,
)
from connection.qr_generator import (
    _data_codewords,
    generate_android_qr_payload,
    generate_qr_matrix,
    render_qr_for_terminal,
)
from connection.qr_pairing import QrPairingManager
from connection.ui import ConnectionUI
from connection.usb import UsbConnectionHandler
from connection.wireless import WirelessConnectionHandler


class TestConnectionExceptions(unittest.TestCase):
    """Test exception hierarchy and inheritance."""

    def test_inheritance(self):
        self.assertTrue(issubclass(AdbNotFoundError, ConnectionError))
        self.assertTrue(issubclass(AdbServerError, ConnectionError))
        self.assertTrue(issubclass(AdbVersionError, ConnectionError))
        self.assertTrue(issubclass(DeviceNotFoundError, ConnectionError))
        self.assertTrue(issubclass(DeviceUnauthorizedError, ConnectionError))
        self.assertTrue(issubclass(DeviceOfflineError, ConnectionError))
        self.assertTrue(issubclass(DeviceAmbiguousError, ConnectionError))
        self.assertTrue(issubclass(PairingError, ConnectionError))
        self.assertTrue(issubclass(PairingTimeoutError, PairingError))
        self.assertTrue(issubclass(DiscoveryError, ConnectionError))
        self.assertTrue(issubclass(SecurityValidationError, ConnectionError))
        self.assertTrue(issubclass(OperationCancelledError, ConnectionError))


class TestConnectionModels(unittest.TestCase):
    """Test dataclasses, enums, and transport detection."""

    def test_transport_type_detection(self):
        self.assertEqual(TransportType.from_serial("R5CR10ABCDE"), TransportType.USB)
        self.assertEqual(TransportType.from_serial("192.168.1.100:5555"), TransportType.WIRELESS)
        self.assertEqual(TransportType.from_serial("10.0.0.5:41235"), TransportType.WIRELESS)
        self.assertEqual(TransportType.from_serial("[fe80::1]:5555"), TransportType.WIRELESS)
        self.assertEqual(TransportType.from_serial("emulator-5554"), TransportType.EMULATOR)
        self.assertEqual(TransportType.from_serial("usb:1-2.3"), TransportType.USB)
        self.assertEqual(
            TransportType.from_serial("adb-R5CR10ABCDE-AbCdEf._adb-tls-connect._tcp"),
            TransportType.WIRELESS,
        )

    def test_device_info_methods(self):
        dev = DeviceInfo(
            serial="192.168.1.50:5555",
            state="device",
            transport_type=TransportType.WIRELESS.value,
            manufacturer="Google",
            model="Pixel 8",
            release="14",
            sdk_int="34",
        )
        self.assertTrue(dev.is_authorized())
        self.assertTrue(dev.is_wireless())
        self.assertIn("Google Pixel 8", dev.summary())
        d = dev.to_dict()
        self.assertEqual(d["serial"], "192.168.1.50:5555")
        self.assertEqual(d["manufacturer"], "Google")

    def test_discovered_service(self):
        s1 = DiscoveredService(
            name="adb-pairing",
            service_type="_adb-tls-pairing._tcp.",
            address="192.168.1.20",
            port=43210,
        )
        self.assertTrue(s1.is_pairing)
        self.assertFalse(s1.is_connect)
        self.assertEqual(s1.endpoint, "192.168.1.20:43210")

        s2 = DiscoveredService(
            name="adb-connect",
            service_type="_adb-tls-connect._tcp.",
            address="192.168.1.20",
            port=38999,
        )
        self.assertFalse(s2.is_pairing)
        self.assertTrue(s2.is_connect)


class TestQrGenerator(unittest.TestCase):
    """Test QR payload generation and terminal rendering."""

    def test_generate_android_qr_payload(self):
        payload = generate_android_qr_payload("studio-rovoxia-1234", "654321")
        self.assertEqual(payload, "WIFI:T:ADB;S:studio-rovoxia-1234;P:654321;;")

    def test_qr_matrix_generation(self):
        payload = generate_android_qr_payload("test-service", "123456")
        matrix = generate_qr_matrix(payload, ec_level="M")
        self.assertIsInstance(matrix, list)
        self.assertGreater(len(matrix), 20)
        self.assertEqual(len(matrix), len(matrix[0]))
        # Finder pattern upper left is black (True)
        self.assertTrue(matrix[0][0])

    def test_render_terminal_double_half_block(self):
        payload = "WIFI:T:ADB;S:test;P:111111;;"
        rendered = render_qr_for_terminal(payload, ec_level="M", quiet_zone=2)
        self.assertIsInstance(rendered, str)
        self.assertGreater(len(rendered), 100)
        # Verify half-block characters
        self.assertTrue(any(c in rendered for c in ("▀", "▄", "█", " ")))

    def test_qr_standards_compliance(self):
        # 1. Byte mode indicator must strictly be 0100 (4), not Kanji 1000 (8)
        data = b"WIFI:T:ADB;S:test;P:123456;;"
        codewords = _data_codewords(data, version=4, total_data_codewords=80)
        # First nibble of first codeword is mode indicator
        mode = (codewords[0] >> 4) & 0x0F
        self.assertEqual(mode, 0x04)  # 0100 = Byte mode

        # 2. Format information placement consistency between primary and redundant copies
        payload = "WIFI:T:ADB;S:studio-rovoxia-1234;P:654321;;"
        matrix = generate_qr_matrix(payload, ec_level="M")
        size = len(matrix)

        # Bit 14 (MSB): primary at (8, 0), redundant at (8, size - 1)
        self.assertEqual(matrix[8][0], matrix[8][size - 1])
        # Bit 0 (LSB): primary at (0, 8), redundant at (size - 1, 8)
        self.assertEqual(matrix[0][8], matrix[size - 1][8])


class TestDiscoveryAndSecurityValidation(unittest.TestCase):
    """Test IP and endpoint security validation against injection."""

    def test_validate_ip_address(self):
        self.assertTrue(validate_ip_address("192.168.1.1"))
        self.assertTrue(validate_ip_address("10.0.0.1"))
        self.assertTrue(validate_ip_address("127.0.0.1"))
        self.assertTrue(validate_ip_address("::1"))
        self.assertTrue(validate_ip_address("fe80::1"))

        self.assertFalse(validate_ip_address("192.168.1.999"))
        self.assertFalse(validate_ip_address("example.com"))
        self.assertFalse(validate_ip_address("192.168.1.1; rm -rf /"))
        self.assertFalse(validate_ip_address(""))

    def test_validate_port(self):
        self.assertTrue(validate_port(5555))
        self.assertTrue(validate_port("41235"))
        self.assertFalse(validate_port(0))
        self.assertFalse(validate_port(70000))
        self.assertFalse(validate_port("abc"))

    def test_validate_endpoint_valid(self):
        host, port = validate_endpoint("192.168.1.50:5555")
        self.assertEqual(host, "192.168.1.50")
        self.assertEqual(port, 5555)

        host, port = validate_endpoint("10.0.0.1")
        self.assertEqual(host, "10.0.0.1")
        self.assertEqual(port, 5555)

        host, port = validate_endpoint("[fe80::1]:41235")
        self.assertEqual(host, "fe80::1")
        self.assertEqual(port, 41235)

        # Domain names and mDNS .local hostnames
        host, port = validate_endpoint("android.local:5555")
        self.assertEqual(host, "android.local")
        self.assertEqual(port, 5555)

        host, port = validate_endpoint("pixel-phone.lan:41235")
        self.assertEqual(host, "pixel-phone.lan")
        self.assertEqual(port, 41235)

    def test_validate_endpoint_injection_attempts(self):
        bad_endpoints = [
            "192.168.1.50:5555; rm -rf /",
            "192.168.1.50:5555 & calc.exe",
            "192.168.1.50:5555 | cat /etc/passwd",
            "`reboot`",
            "$(id):5555",
            "192.168.1.50:5555\nreboot",
        ]
        for bad in bad_endpoints:
            with self.assertRaises(SecurityValidationError):
                validate_endpoint(bad)


class TestAdbClient(unittest.TestCase):
    """Test AdbClient command execution and credential redaction."""

    def test_command_redaction(self):
        cmd = ["adb", "pair", "192.168.1.50:41235", "123456"]
        redacted = _redact_command(cmd)
        self.assertNotIn("123456", redacted)
        self.assertIn("[REDACTED]", redacted)

        connect_cmd = ["adb", "connect", "192.168.1.50:5555"]
        redacted_conn = _redact_command(connect_cmd)
        self.assertNotIn("192.168.1.50:5555", redacted_conn)
        self.assertIn("[REDACTED]", redacted_conn)

    @patch("shutil.which")
    def test_discover_adb_explicit(self, mock_which):
        with tempfile.NamedTemporaryFile(suffix=".exe" if os.name == "nt" else "", delete=False) as f:
            temp_adb = f.name
        try:
            os.chmod(temp_adb, 0o755)
            client = AdbClient(adb_path=temp_adb)
            self.assertEqual(client.adb_path, temp_adb)
        finally:
            os.remove(temp_adb)

    def test_discover_adb_on_path_returns_resolved_path(self):
        with tempfile.TemporaryDirectory() as folder:
            resolved = Path(folder).resolve() / ("adb.exe" if os.name == "nt" else "adb")
            resolved.write_text("", encoding="utf-8")
            resolved.chmod(0o755)
            env = {k: v for k, v in os.environ.items() if k != "AI_PHONE_DEBLOATER_ADB_PATH"}
            with patch.dict(os.environ, {**env, "PATH": str(resolved.parent)}, clear=True), \
                    patch.object(adb_tools, "TOOLS_DIR", resolved.parent / "none"):
                client = AdbClient()
        self.assertEqual(client.adb_path, str(resolved))

    def _temp_client(self):
        with tempfile.NamedTemporaryFile(suffix=".exe" if os.name == "nt" else "", delete=False) as f:
            temp_adb = f.name
        self.addCleanup(os.remove, temp_adb)
        os.chmod(temp_adb, 0o755)  # POSIX: adb candidates must be executable
        return AdbClient(adb_path=temp_adb)

    def test_getprop_holds_no_control_character_from_the_phone(self):
        # Its value is printed in menus, messages and titles, where an escape sequence would drive the terminal.
        client = self._temp_client()
        with patch.object(client, "run_shell", return_value=(0, "SM\x1b]0;owned\x07-S911B \u00e9\n", "")):
            self.assertEqual(client.getprop("ro.product.model"), "SM?]0;owned?-S911B \u00e9")  # a letter of another alphabet stays

    def test_adapter_warning_reaches_a_standard_logger_without_its_deprecated_alias(self):
        # On a logger of the standard library, warn() is the deprecated alias of warning().
        with self.assertLogs("test.adapter", "WARNING") as logs, warnings.catch_warnings():
            warnings.simplefilter("error", DeprecationWarning)
            _LoggerAdapter(logging.getLogger("test.adapter")).warning("mdns check failed: %s", "boom")
        self.assertEqual(logs.output, ["WARNING:test.adapter:mdns check failed: boom"])

    @patch("subprocess.run", side_effect=subprocess.TimeoutExpired(["adb"], 1))
    def test_run_cmd_timeout_raises_server_error(self, _mock_run):
        with self.assertRaises(AdbServerError):
            self._temp_client().run_adb(["devices"])

    @patch("subprocess.run", side_effect=FileNotFoundError("adb"))
    def test_run_cmd_missing_binary_raises_not_found(self, _mock_run):
        with self.assertRaises(AdbNotFoundError):
            self._temp_client().run_adb(["devices"])

    @patch("subprocess.run", side_effect=PermissionError("denied"))
    def test_run_cmd_oserror_raises_server_error(self, _mock_run):
        with self.assertRaises(AdbServerError):
            self._temp_client().run_adb(["devices"])

    def test_run_cmd_child_gets_the_environment_and_no_input(self):
        code = "import os, sys; sys.stdout.write(os.environ['AIPD_TEST'] + repr(sys.stdin.read())); sys.stderr.write('warn'); sys.exit(3)"
        with patch.dict(os.environ, {"AIPD_TEST": "seen"}):  # adb finds its keys and its server through the environment
            self.assertEqual(self._temp_client().run_cmd([sys.executable, "-c", code]), (3, "seen''", "warn"))

    @patch("subprocess.run")
    def test_run_adb_shell_false(self, mock_run):
        mock_proc = MagicMock()
        mock_proc.returncode = 0
        mock_proc.stdout = "List of devices attached\nR5CR10ABCDE device\n"
        mock_proc.stderr = ""
        mock_run.return_value = mock_proc

        with tempfile.NamedTemporaryFile(suffix=".exe" if os.name == "nt" else "", delete=False) as f:
            temp_adb = f.name
        try:
            os.chmod(temp_adb, 0o755)
            client = AdbClient(adb_path=temp_adb)
            rc, out, _err = client.run_adb(["devices"])
            self.assertEqual(rc, 0)
            self.assertIn("R5CR10ABCDE", out)
            # Verify shell=False was strictly enforced
            kwargs = mock_run.call_args[1]
            self.assertFalse(kwargs.get("shell", False))
            self.assertEqual(kwargs.get("stdin"), subprocess.DEVNULL)
        finally:
            os.remove(temp_adb)

    @patch("subprocess.run")
    def test_list_devices_parsing(self, mock_run):
        mock_proc = MagicMock()
        mock_proc.returncode = 0
        mock_proc.stdout = (
            "List of devices attached\n"
            "R5CR10ABCDE            device product:e1sxxx model:SM_S921B device:e1s\n"
            "192.168.1.100:5555     device product:pixel8 model:Pixel_8 device:shiba\n"
            "emulator-5554          offline\n"
        )
        mock_proc.stderr = ""
        mock_run.return_value = mock_proc

        with tempfile.NamedTemporaryFile(suffix=".exe" if os.name == "nt" else "", delete=False) as f:
            temp_adb = f.name
        try:
            os.chmod(temp_adb, 0o755)
            client = AdbClient(adb_path=temp_adb)
            devices = client.list_devices()
            self.assertEqual(len(devices), 3)
            self.assertEqual(devices[0]["serial"], "R5CR10ABCDE")
            self.assertEqual(devices[0]["state"], "device")
            self.assertEqual(devices[0].get("model"), "SM_S921B")
            self.assertEqual(devices[1]["serial"], "192.168.1.100:5555")
            self.assertEqual(devices[2]["state"], "offline")
        finally:
            os.remove(temp_adb)


class TestDeviceIdentity(unittest.TestCase):
    """Test device hardware identification and multi-transport correlation."""

    def test_populate_reads_the_sdk_level(self):
        # The engine's uninstall guard reads it: an old phone that came out as a new one would not be refused.
        client = MagicMock()
        client.getprop.side_effect = lambda prop, serial=None: {"ro.build.version.sdk": "25", "ro.build.version.release": "7.1.2"}.get(prop, "")
        info = DeviceIdentityManager(client).populate("S1")
        self.assertEqual((info.sdk_int, info.release), ("25", "7.1.2"))

    def test_same_physical_device_correlation(self):
        mock_client = MagicMock()
        mgr = DeviceIdentityManager(mock_client)

        dev_usb = DeviceInfo(
            serial="R5CR10ABCDE",
            state="device",
            transport_type="usb",
            physical_id="R5CR10ABCDE",
            manufacturer="Samsung",
            model="SM-S921B",
        )

        dev_wifi = DeviceInfo(
            serial="192.168.1.105:41235",
            state="device",
            transport_type="wireless",
            physical_id="R5CR10ABCDE",
            manufacturer="Samsung",
            model="SM-S921B",
        )

        dev_different = DeviceInfo(
            serial="988A10XYZ",
            state="device",
            transport_type="usb",
            physical_id="988A10XYZ",
            manufacturer="Google",
            model="Pixel 8",
        )

        self.assertTrue(mgr.is_same_physical_device(dev_usb, dev_wifi))
        self.assertFalse(mgr.is_same_physical_device(dev_usb, dev_different))

        # Two units of the same model with different known ids are different phones.
        dev_twin = DeviceInfo(
            serial="R5CR10ZZZZZ",
            state="device",
            transport_type="usb",
            physical_id="R5CR10ZZZZZ",
            manufacturer="Samsung",
            model="SM-S921B",
            architecture="arm64-v8a",
        )
        dev_usb.architecture = "arm64-v8a"
        self.assertFalse(mgr.is_same_physical_device(dev_usb, dev_twin))

    def test_verify_consistency_authorized(self):
        mock_client = MagicMock()
        mock_client.get_device_state.return_value = "device"
        mock_client.getprop.side_effect = lambda prop, **kw: "SM-S921B" if "model" in prop else "R5CR10ABCDE"

        mgr = DeviceIdentityManager(mock_client)
        dev = DeviceInfo(
            serial="R5CR10ABCDE",
            state="device",
            physical_id="R5CR10ABCDE",
            model="SM-S921B",
        )

        is_valid, reason = mgr.verify_consistency(dev)
        self.assertTrue(is_valid)
        self.assertEqual(reason, "")

    def test_verify_consistency_disconnected_or_unauthorized(self):
        mock_client = MagicMock()
        mock_client.get_device_state.side_effect = DeviceNotFoundError("device not found")

        mgr = DeviceIdentityManager(mock_client)
        dev = DeviceInfo(serial="R5CR10ABCDE", state="device")

        is_valid, reason = mgr.verify_consistency(dev)
        self.assertFalse(is_valid)
        self.assertIn("disconnected", reason)


class TestDeviceRegistry(unittest.TestCase):
    """Test remembered device persistent registry."""

    def test_remember_and_load(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            reg_file = Path(tmpdir) / "test_known_devices.json"
            registry = DeviceRegistry(registry_file=reg_file)

            dev = DeviceInfo(
                serial="R5CR10ABCDE",
                state="device",
                physical_id="SERIAL-12345",
                manufacturer="Samsung",
                model="SM-S921B",
                transport_type="usb",
            )

            record = registry.remember(dev, friendly_name="Galaxy S24")
            self.assertEqual(record.friendly_name, "Galaxy S24")
            self.assertTrue(reg_file.is_file())

            # Load back
            (loaded,) = registry.load_all()
            self.assertEqual(loaded.physical_id, "SERIAL-12345")
            self.assertEqual(loaded.friendly_name, "Galaxy S24")
            self.assertEqual(loaded.model, "SM-S921B")


class TestUsbHandler(unittest.TestCase):
    """Test USB connection handler."""

    def test_list_usb_devices(self):
        mock_client = MagicMock()
        mock_client.list_devices.return_value = [
            {"serial": "R5CR10ABCDE", "state": "device", "model": "SM-S921B"},
            {"serial": "192.168.1.100:5555", "state": "device"},
            {"serial": "emulator-5554", "state": "device"},
        ]

        handler = UsbConnectionHandler(mock_client)
        usb_list = handler.list_usb_devices()
        self.assertEqual(len(usb_list), 1)
        self.assertEqual(usb_list[0]["serial"], "R5CR10ABCDE")

    def test_wait_for_authorization_timeout(self):
        mock_client = MagicMock()
        mock_client.list_devices.return_value = [{"serial": "R5CR10ABCDE", "state": "unauthorized"}]
        mock_client.get_device_state.return_value = "unauthorized"

        handler = UsbConnectionHandler(mock_client)
        with self.assertRaises(DeviceUnauthorizedError):
            handler.wait_for_authorization("R5CR10ABCDE", timeout=0.1, poll_interval=0.05)


class TestWirelessHandler(unittest.TestCase):
    """Test wireless connection and pairing."""

    def test_connect_success(self):
        mock_client = MagicMock()
        mock_client.run_adb.return_value = (0, "connected to 192.168.1.50:5555\n", "")

        handler = WirelessConnectionHandler(mock_client)
        ok, msg = handler.connect("192.168.1.50:5555")
        self.assertTrue(ok)
        self.assertIn("Connected", msg)

    def test_connect_failure_with_rc_zero(self):
        mock_client = MagicMock()
        # adb connect returns rc=0 on failure with text 'cannot connect to ...'
        mock_client.run_adb.return_value = (0, "cannot connect to 192.168.1.50:5555: No connection could be made", "")

        handler = WirelessConnectionHandler(mock_client)
        ok, msg = handler.connect("192.168.1.50:5555")
        self.assertFalse(ok)
        self.assertIn("cannot connect", msg)

    def test_pair_with_code_invalid_pin(self):
        mock_client = MagicMock()
        handler = WirelessConnectionHandler(mock_client)

        with self.assertRaises(SecurityValidationError):
            handler.pair_with_code("192.168.1.50:41235", "123")  # Not 6 digits

        with self.assertRaises(SecurityValidationError):
            handler.pair_with_code("192.168.1.50:41235", "12345a")  # Non-numeric


class TestQrPairingManager(unittest.TestCase):
    """Test QR pairing session creation and mDNS flow."""

    def test_create_pairing_session(self):
        mock_client = MagicMock()
        mgr = QrPairingManager(mock_client)
        session = mgr.create_pairing_session(ttl_seconds=60.0)

        self.assertIsInstance(session, PairingSession)
        self.assertTrue(session.service_name.startswith("AI_Phone_Debloater_Rovoxia_"))
        self.assertEqual(len(session.password), 6)
        self.assertTrue(session.password.isdigit())
        self.assertIn(f"S:{session.service_name}", session.qr_payload)
        self.assertIn(f"P:{session.password}", session.qr_payload)

    def test_mdns_discovery_with_spaces_in_name(self):
        mock_client = MagicMock()
        mock_client.run_adb.return_value = (
            0,
            ("List of discovered mdns services\n"
            "Samsung Galaxy S24 Ultra    _adb-tls-connect._tcp    192.168.1.105:38921\n"
            "AI_Phone_Debloater_Rovoxia 123    _adb-tls-pairing._tcp    192.168.1.105:41235\n"),
            "",
        )
        discovery = MdnsDiscovery(mock_client)
        services = discovery.discover_services()
        self.assertEqual(len(services), 2)

        s1 = services[0]
        self.assertEqual(s1.name, "Samsung Galaxy S24 Ultra")
        self.assertEqual(s1.service_type, "_adb-tls-connect._tcp")
        self.assertEqual(s1.address, "192.168.1.105")
        self.assertEqual(s1.port, 38921)
        self.assertTrue(s1.is_connect)
        self.assertFalse(s1.is_pairing)

        s2 = services[1]
        self.assertEqual(s2.name, "AI_Phone_Debloater_Rovoxia 123")
        self.assertEqual(s2.service_type, "_adb-tls-pairing._tcp")
        self.assertEqual(s2.address, "192.168.1.105")
        self.assertEqual(s2.port, 41235)
        self.assertTrue(s2.is_pairing)
        self.assertFalse(s2.is_connect)


    def test_auto_connect_requires_exact_address(self):
        """192.168.1.5 must not match an already-attached 192.168.1.50:5555."""
        mock_client = MagicMock()
        mock_client.list_devices.return_value = [{"serial": "192.168.1.50:5555", "state": "device"}]
        mdns = MagicMock()
        wireless = MagicMock()
        wireless.pair_with_code.return_value = (True, "Successfully paired")
        mgr = QrPairingManager(mock_client, wireless_handler=wireless, mdns_discovery=mdns)
        session = mgr.create_pairing_session(ttl_seconds=60.0)
        mdns.get_pairing_services.return_value = [
            DiscoveredService(
                name=session.service_name,
                service_type="_adb-tls-pairing._tcp",
                address="192.168.1.5",
                port=41235,
            )
        ]
        mdns.get_connect_services.return_value = []
        fake_time = MagicMock()
        fake_time.time.side_effect = [float(t) for t in range(0, 1000, 5)]
        with patch("connection.qr_pairing.time", fake_time), self.assertRaises(PairingError):
            mgr.execute_qr_pairing_flow(session=session, timeout=60.0)
        wireless.verify_and_get_info.assert_not_called()

    # -- Phase 3: finding the connect port after a successful pairing --------

    PHONE_IP = "192.168.0.48"
    LEGACY = DiscoveredService("adb-R58M123ABC", "_adb._tcp", PHONE_IP, 5555)
    TLS = DiscoveredService("adb-R58M123ABC-xYz12", "_adb-tls-connect._tcp", PHONE_IP, 37215)

    def _paired_flow(self, devices=(), **flow_kwargs):
        """Pair with PHONE_IP, with adb and mDNS mocked. Returns (mgr, session, wireless, mdns, clock, run).

        The clock only moves when the code sleeps, so nothing really waits.
        """
        client = MagicMock()
        client.list_devices.return_value = list(devices)
        client.getprop.return_value = "x"
        mdns = MagicMock()
        wireless = MagicMock()
        wireless.pair_with_code.return_value = (True, "Successfully paired")
        wireless.connect.return_value = (True, "Connected")
        mgr = QrPairingManager(client, wireless_handler=wireless, mdns_discovery=mdns)
        session = mgr.create_pairing_session(ttl_seconds=60.0)
        mdns.get_pairing_services.return_value = [
            DiscoveredService(session.service_name, "_adb-tls-pairing._tcp", self.PHONE_IP, 41235)
        ]
        clock = MagicMock()
        clock.now = 0.0
        clock.time.side_effect = lambda: clock.now
        clock.sleep.side_effect = lambda seconds: setattr(clock, "now", clock.now + seconds)

        def run():
            with patch("connection.qr_pairing.time", clock):
                return mgr.execute_qr_pairing_flow(session=session, timeout=60.0, **flow_kwargs)

        return mgr, session, wireless, mdns, clock, run

    def test_connects_to_tls_port_not_legacy_5555(self):
        """A legacy _adb._tcp entry on 5555, listed first, must not be the connect target."""
        _, session, wireless, mdns, _, run = self._paired_flow()
        mdns.get_connect_services.return_value = [self.LEGACY, self.TLS]
        run()
        self.assertEqual([c.args[0] for c in wireless.connect.call_args_list], ["192.168.0.48:37215"])
        wireless.verify_and_get_info.assert_called_once_with("192.168.0.48:37215")
        self.assertEqual(session.status, "connected")

    def test_auto_connected_under_mdns_serial(self):
        """adb lists the paired phone as <instance>.<service type>: use that serial, do not connect again."""
        other = DiscoveredService("adb-OTHER-aaaaaa", "_adb-tls-connect._tcp", "192.168.0.99", 40000)
        devices = [
            {"serial": "adb-OTHER-aaaaaa._adb-tls-connect._tcp", "state": "device"},
            {"serial": "adb-R58M123ABC-xYz12._adb-tls-connect._tcp", "state": "device"},
        ]
        _, session, wireless, mdns, _, run = self._paired_flow(devices)
        mdns.get_connect_services.return_value = [other, self.LEGACY, self.TLS]
        info = run()
        wireless.connect.assert_not_called()
        self.assertEqual(info.serial, "adb-R58M123ABC-xYz12._adb-tls-connect._tcp")
        self.assertEqual(info.endpoint, "192.168.0.48:37215")
        self.assertEqual((info.state, info.transport_type), ("device", "wireless"))
        self.assertEqual(session.status, "connected")

    def test_connect_retried_until_it_succeeds(self):
        """The port can show up late or change: a refused connect is retried on a later poll."""
        moved = DiscoveredService(self.TLS.name, self.TLS.service_type, self.PHONE_IP, 40001)
        _, _, wireless, mdns, clock, run = self._paired_flow()
        mdns.get_connect_services.side_effect = [[self.LEGACY], [self.LEGACY, self.TLS], [moved]]
        wireless.connect.side_effect = [(False, "connection refused"), (True, "Connected")]
        run()
        self.assertEqual(
            [c.args[0] for c in wireless.connect.call_args_list],
            ["192.168.0.48:37215", "192.168.0.48:40001"],
        )
        wireless.verify_and_get_info.assert_called_once_with("192.168.0.48:40001")
        self.assertEqual(clock.sleep.call_count, 2)

    def test_only_legacy_service_gives_clear_error(self):
        """No TLS connect service: no guess at 5555, a bounded wait and an error both front ends can show."""
        _, session, wireless, mdns, clock, run = self._paired_flow()
        mdns.get_connect_services.return_value = [self.LEGACY]
        with self.assertRaises(PairingError) as ctx:
            run()
        wireless.connect.assert_not_called()
        wireless.verify_and_get_info.assert_not_called()
        msg = str(ctx.exception)
        self.assertIn("connect port was not announced", msg)
        self.assertIn("Turn Wireless debugging off and on", msg)
        self.assertIn("--wireless IP:PORT", msg)
        self.assertNotIn("option 2", msg)
        self.assertEqual(clock.now, 30.0)
        self.assertEqual(session.status, "paired")

    def test_connect_never_succeeds_reports_last_error(self):
        _, _, wireless, mdns, clock, run = self._paired_flow()
        mdns.get_connect_services.return_value = [self.TLS]
        wireless.connect.return_value = (False, "cannot connect to 192.168.0.48:37215: refused (10061)")
        with self.assertRaises(PairingError) as ctx:
            run()
        msg = str(ctx.exception)
        self.assertIn("connection to 192.168.0.48:37215 failed", msg)
        self.assertIn("refused (10061)", msg)
        self.assertIn("--wireless IP:PORT", msg)
        self.assertEqual(wireless.connect.call_count, 30)
        self.assertEqual(clock.now, 30.0)

    def test_port_prompt_fallback(self):
        """With no TLS connect service the caller's port prompt is still used."""
        prompt = MagicMock(return_value=40123)
        _, _, wireless, mdns, _, run = self._paired_flow(port_prompt_cb=prompt)
        mdns.get_connect_services.return_value = [self.LEGACY]
        run()
        prompt.assert_called_once_with("192.168.0.48")
        self.assertEqual([c.args[0] for c in wireless.connect.call_args_list], ["192.168.0.48:40123"])
        wireless.verify_and_get_info.assert_called_once_with("192.168.0.48:40123")

    def test_cancel_while_waiting_for_connect_port(self):
        mgr, _, wireless, mdns, _, run = self._paired_flow()

        def cancel_then_nothing():
            mgr.cancel()
            return []

        mdns.get_connect_services.side_effect = cancel_then_nothing
        with self.assertRaises(OperationCancelledError):
            run()
        self.assertEqual(mdns.get_connect_services.call_count, 1)
        wireless.connect.assert_not_called()

    def test_cancel_while_the_scan_finds_the_phone_does_not_pair(self):
        """A cancel that arrives during the mDNS query that finds the phone stops before adb pair."""
        mgr, session, wireless, mdns, _, run = self._paired_flow()
        found = mdns.get_pairing_services.return_value

        def cancel_then_found():
            mgr.cancel()
            return found

        mdns.get_pairing_services.side_effect = cancel_then_found
        with self.assertRaises(OperationCancelledError):
            run()
        wireless.pair_with_code.assert_not_called()
        mdns.get_connect_services.assert_not_called()
        self.assertEqual(session.status, "cancelled")

    def test_pairing_service_name_must_contain_session_name(self):
        """A short or foreign pairing name is not ours; an mDNS rename suffix is still accepted."""
        _, session, wireless, mdns, _, run = self._paired_flow()
        mdns.get_pairing_services.return_value = [
            DiscoveredService("AI", "_adb-tls-pairing._tcp", "192.168.0.99", 40000),
            DiscoveredService(f"{session.service_name} (2)", "_adb-tls-pairing._tcp", self.PHONE_IP, 41235),
        ]
        mdns.get_connect_services.return_value = [self.TLS]
        run()
        self.assertEqual(wireless.pair_with_code.call_args.args[0], "192.168.0.48:41235")


class TestDiscoveredServiceFlags(unittest.TestCase):
    """Regression: pairing port must never be used as connect port."""

    def test_pairing_port_is_not_connect_port(self):
        svc = DiscoveredService(
            name="phone", service_type="_adb-tls-pairing._tcp",
            address="192.168.1.50", port=41235,
        )
        self.assertTrue(svc.is_pairing)
        self.assertFalse(svc.is_connect)

    def test_connect_service_is_not_pairing_port(self):
        svc = DiscoveredService(
            name="phone", service_type="_adb-tls-connect._tcp",
            address="192.168.1.50", port=38921,
        )
        self.assertTrue(svc.is_connect)
        self.assertFalse(svc.is_pairing)


class TestConnectionDiagnostics(unittest.TestCase):
    """Test Connection Diagnostics suite."""

    def test_diagnostics_run_all(self):
        mock_client = MagicMock()
        mock_client.adb_path = sys.executable  # Existing file
        mock_client.get_version.return_value = "1.0.41"
        mock_client.is_server_running.return_value = True
        mock_client.list_devices.return_value = [
            {"serial": "R5CR10ABCDE", "state": "device", "model": "SM-S921B"}
        ]

        mock_mdns = MagicMock()
        mock_mdns.check_mdns.return_value = True
        mock_mdns.discover_services.return_value = []

        mock_lan = MagicMock()
        mock_lan.get_local_ip.return_value = "192.168.1.10"

        diag = ConnectionDiagnostics(mock_client, mdns_discovery=mock_mdns, lan_discovery=mock_lan)
        # The run asks the system resolver for the addresses of this computer's name: no test may wait for that.
        with patch("socket.gethostbyname_ex", return_value=("this-computer", [], ["192.168.1.10"])):
            report = diag.run_all()

        self.assertIsInstance(report, DiagnosticReport)
        self.assertGreaterEqual(report.summary.get("OK", 0), 4)
        report_text = report.to_text()
        self.assertIn("ADB Installation", report_text)
        self.assertIn("1.0.41", report_text)

    def test_report_asks_nothing_without_a_terminal(self):
        # A script or an agent has no terminal: an open pipe on stdin would hold a question forever.
        mgr = MagicMock()
        mgr.run_diagnostics.return_value = DiagnosticReport()
        # isatty() says yes, as it does for NUL on Windows: the check of the tool decides, not that of Python.
        with patch("sys.stdin") as stdin, patch("sys.stdout", io.StringIO()), patch("connection.ui.stdin_is_terminal", lambda: False), \
                patch("builtins.input", side_effect=AssertionError("asked without a terminal")):
            stdin.isatty.return_value = True
            ConnectionUI(mgr).handle_diagnostics_flow()

    def test_the_null_device_is_not_a_terminal(self):
        # A program without a terminal is often started with the null device as its input. On Windows isatty() says yes
        # for it: a question asked there got the end of the input, which ended the run as "User cancelled input."
        code = ("import sys; sys.path.insert(0, sys.argv[1]); from connection.ui import stdin_is_terminal; "
                "print(sys.stdin.isatty(), stdin_is_terminal())")
        said = subprocess.run([sys.executable, "-c", code, str(CLI_SRC)], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                              timeout=60, check=True).stdout
        self.assertEqual(said.split(), [str(sys.platform == "win32"), "False"], "isatty() for the null device, then stdin_is_terminal()")


class TestConnectionManager(unittest.TestCase):
    """Test central ConnectionManager coordination and safety checks."""

    @patch("connection.manager.AdbClient")
    def test_state_transitions_and_pre_mutation_safety(self, mock_client_cls):
        mock_client = MagicMock()
        mock_client.is_server_running.return_value = True
        mock_client_cls.return_value = mock_client

        mgr = ConnectionManager(adb_path="dummy_adb", registry=MagicMock())
        self.assertEqual(mgr.state, ConnectionState.DISCONNECTED)

        # 1. Pre-mutation validation fails when no device is connected
        is_valid, reason = mgr.validate_active_device()
        self.assertFalse(is_valid)
        self.assertIn("No active device", reason)

        # 2. Set active device
        dev = DeviceInfo(
            serial="R5CR10ABCDE",
            state="device",
            physical_id="R5CR10ABCDE",
            model="SM-S921B",
        )
        mgr.set_active_device(dev)
        self.assertEqual(mgr.state, ConnectionState.CONNECTED)
        self.assertEqual(mgr.active_device, dev)

        # 3. Pre-mutation validation succeeds when device is authorized
        mock_client.get_device_state.return_value = "device"
        mock_client.getprop.side_effect = lambda prop, **kw: "SM-S921B" if "model" in prop else "R5CR10ABCDE"

        is_valid, reason = mgr.validate_active_device()
        self.assertTrue(is_valid)
        self.assertEqual(reason, "")

    @patch("connection.manager.AdbClient")
    def test_reconnect_takes_the_phone_that_was_named_and_none_without_a_name(self, mock_client_cls):
        from connection.models import RememberedDevice

        mock_client_cls.return_value = MagicMock()
        registry = MagicMock()
        old = RememberedDevice("OLD123", "Old", "Google", "Pixel 6", "usb", "", "2024-01-01T00:00:00")
        new = RememberedDevice("NEW456", "New", "Google", "Pixel 9", "usb", "", "2026-01-01T00:00:00")
        registry.load_all.return_value = [old, new]
        mgr = ConnectionManager(adb_path="dummy_adb", registry=registry)
        attached = [DeviceInfo(serial=serial, state="device", physical_id=serial) for serial in ("NEW456", "OLD123")]
        with patch.object(mgr, "get_attached_devices", return_value=attached):
            with self.assertRaises(TypeError):  # without the id of a phone it took the one that was connected last
                mgr.reconnect_remembered(timeout=1.0)
            self.assertIsNone(mgr.active_device)
            dev = mgr.reconnect_remembered(physical_id="OLD123", timeout=1.0)
        self.assertIs(dev, attached[1])  # the phone that was named, not the one that was connected last

    @patch("connection.manager.AdbClient")
    def test_reconnect_identity_mismatch_does_not_touch_registry(self, mock_client_cls):
        from connection.models import RememberedDevice

        mock_client_cls.return_value = MagicMock()
        registry = MagicMock()
        registry.load_all.return_value = [
            RememberedDevice("MINE123", "Mine", "Google", "Pixel 9", "wireless",
                             "192.168.1.50:5555", "2026-01-01T00:00:00")
        ]
        mgr = ConnectionManager(adb_path="dummy_adb", registry=registry)
        mgr.wireless = MagicMock()
        mgr.wireless.connect.return_value = (True, "Connected")
        mgr.wireless.verify_and_get_info.return_value = DeviceInfo(
            serial="192.168.1.50:5555", state="device", physical_id="OTHER999"
        )
        with patch.object(mgr, "get_attached_devices", return_value=[]):
            dev = mgr.reconnect_remembered(physical_id="MINE123", timeout=1.0)

        self.assertIsNone(dev)
        self.assertIsNone(mgr.active_device)
        registry.remember.assert_not_called()
        mgr.wireless.disconnect.assert_called_once_with("192.168.1.50:5555")


if __name__ == "__main__":
    unittest.main()
