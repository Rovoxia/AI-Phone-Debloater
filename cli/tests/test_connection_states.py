"""
AI-Phone-Debloater — What the CLI makes of adb's answers about the connection (no device, no network)

The engine, the connection layer and the bridge all start adb through subprocess.run. Here a fake
stands in for it: every command line is recorded and answered as adb and a phone would.
"""

import io
import itertools
import json
import os
import platform
import re
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

TEST_DIR = Path(__file__).resolve().parent
CLI_SRC = TEST_DIR.parent / "src"
if str(CLI_SRC) not in sys.path:
    sys.path.insert(0, str(CLI_SRC))

import bridge_server
import debloat_engine as eng
from connection import device_registry, ui
from connection.adb_client import AdbClient
from connection.discovery import LanDiscovery, MdnsDiscovery
from connection.exceptions import SecurityValidationError
from connection.manager import ConnectionManager
from connection.models import DeviceInfo

HEADER = "List of devices attached\n"
PIXEL = "R58M12ABCDE            device usb:1-1 product:shiba model:Pixel_8 device:shiba transport_id:3"
MOTO = "ZY22ABCDEF             device usb:1-2 product:lake model:moto_g device:lake transport_id:4"
# Linux without udev rules for the phone: the state is a sentence.
DENIED = ("R58M12ABCDE            no permissions (user in plugdev group; are your udev rules wrong?); "
          "see [http://developer.android.com/tools/device.html] usb:1-1 transport_id:1")
MDNS_UP = (0, "mdns daemon version [adb discovery 0.0.0]\n", "")
MDNS_OFF = (0, "ERROR: mdns discovery disabled\n", "")  # exit code 0, like the answer of a running one

# adb's own answers, as a current adb prints them.
ADB_SAYS = {
    "version": (0, "Android Debug Bridge version 1.0.41\nVersion 35.0.2-12147458\n", ""),
    "tcpip 5555": (0, "restarting in TCP mode port: 5555\n", ""),
    "mdns check": MDNS_UP,
    "mdns services": (0, "List of discovered mdns services\n", ""),
}
PROPS = {"ro.product.manufacturer": "Google", "ro.product.model": "Pixel 8",
         "ro.build.version.release": "14", "ro.build.version.sdk": "34"}
# Two entries of the list of known phones (known_devices.json), as the tool writes them: the Pixel last on Wi-Fi, the moto g before it on USB.
KNOWN_ON_WIFI = {"physical_id": "R58M12ABCDE", "friendly_name": "Google Pixel 8", "manufacturer": "Google", "model": "Pixel 8",
                 "last_transport": "wireless", "last_endpoint": "192.168.1.20:5555", "last_connected": "2026-12-01T10:00:00+00:00"}
KNOWN_ON_USB = {"physical_id": "ZY22ABCDEF", "friendly_name": "motorola moto g", "manufacturer": "motorola", "model": "moto g",
                "last_transport": "usb", "last_endpoint": "", "last_connected": "2026-11-01T10:00:00+00:00"}


class ConnectionCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.adb_file = self.tmp / ("adb.exe" if os.name == "nt" else "adb")
        self.adb_file.write_text("", encoding="utf-8")
        self.adb_file.chmod(0o755)
        self.devices = [PIXEL]             # the lines of `adb devices -l`
        self.hardware: dict[str, str] = {}  # adb serial -> ro.serialno, where the two differ (a phone on Wi-Fi)
        self.props: dict[str, dict[str, str]] = {}  # adb serial -> the properties in which that phone differs from PROPS
        self.answers: dict = {}             # command without "-s SERIAL" -> (rc, stdout, stderr) or an exception to raise
        self.commands: list[str] = []       # every adb command line, without the path of adb
        self.probes: list[str] = []         # the addresses a TCP probe was asked to open
        self.listening: set[str] = set()    # the addresses where such a probe finds port 5555 open
        self.asked: list[str] = []          # the questions put to the user
        backups = self.tmp / "backups"

        class Engine(eng.DebloatEngine):  # main() builds it from the flags; only the snapshots go to the test folder
            def __init__(self, **kwargs):
                super().__init__(backups_dir=backups, **kwargs)

        for p in (
            patch.dict(os.environ, {"ANDROID_SERIAL": "", "AI_PHONE_DEBLOATER_ADB_PATH": "", "COLUMNS": "100"}),
            patch("subprocess.run", self.fake_run),
            # Nothing here may reach the network or a real adb server: not a probe, not a lookup, not port 5037.
            patch("socket.socket", side_effect=AssertionError("a test opened a socket")),
            patch("socket.gethostbyname_ex", return_value=("host", [], ["192.168.1.10"])),
            patch.object(AdbClient, "is_server_running", return_value=True),
            patch.object(LanDiscovery, "get_local_ip", return_value="192.168.1.10"),
            patch.object(LanDiscovery, "_probe", self.fake_probe),
            patch.object(device_registry, "DEFAULT_REGISTRY_DIR", self.tmp / "registry"),
            # The tests pass on every computer, also in WSL: the kernel of a plain Linux. TestWsl gives it other names.
            patch("platform.release", return_value="6.8.0-45-generic"),
            patch("time.sleep"),
            patch.object(eng, "DebloatEngine", Engine),
            patch.object(eng, "USE_COLOR", False),
            patch.object(ui, "USE_COLOR", False),
        ):
            p.start()
            self.addCleanup(p.stop)

    def fake_run(self, cmd, **_kwargs):
        args = [str(arg) for arg in cmd[1:]]
        serial = args[1] if args[:1] == ["-s"] else None
        bare = " ".join(args[2:] if serial else args)
        self.commands.append(" ".join(args))
        answer = self.answers.get(bare) or self.phone(serial, bare)
        if isinstance(answer, BaseException):
            raise answer
        return subprocess.CompletedProcess(cmd, *answer)

    def phone(self, serial, bare):
        """What adb and the phones of `self.devices` answer when the test scripted nothing else."""
        if bare == "devices -l":
            return 0, HEADER + "".join(line + "\n" for line in self.devices) + "\n", ""
        if bare == "get-state":
            ready = any(line.split()[:2] == [serial, "device"] for line in self.devices)
            return (0, "device\n", "") if ready else (1, "", f"error: device '{serial}' not found\n")
        if bare.startswith("shell getprop "):
            prop = bare.split()[-1]
            props = {**PROPS, **self.props.get(serial, {})}
            return 0, (self.hardware.get(serial, serial) if prop == "ro.serialno" else props.get(prop, "")) + "\n", ""
        if bare.startswith("connect "):  # the phone answers there, and adb lists it from now on
            endpoint = bare.split()[1]
            self.devices.append(f"{endpoint}      device product:shiba model:Pixel_8 device:shiba transport_id:6")
            return 0, f"connected to {endpoint}\n", ""
        if bare.startswith("disconnect "):  # adb lists that phone no longer
            endpoint = bare.split()[1]
            self.devices = [line for line in self.devices if line.split()[0] != endpoint]
            return 0, f"disconnected {endpoint}\n", ""
        if bare.startswith("shell pm list packages"):  # a phone has packages: the engine takes an empty list for a failed answer
            return 0, "package:android\n", ""
        return ADB_SAYS.get(bare, (0, "", ""))

    def fake_probe(self, ip, port, _timeout):
        """Stands in for the TCP connection of the sweep: nothing is opened."""
        self.probes.append(ip)
        return f"{ip}:{port}" if ip in self.listening else None

    def typing(self, answers, tty, isatty=True):
        """The patches of a session at the keyboard: `answers` are typed in turn, then the input ends.

        An answer is taken only when its question is asked, so a generator can check what happened before it.
        """
        replies = iter(answers)

        def fake_input(prompt=""):
            self.asked.append(prompt)
            try:
                return next(replies)
            except StopIteration:
                raise EOFError from None

        stdin = MagicMock()
        # True also without a terminal, unless the test says otherwise: Python says that of NUL on Windows, the input that a
        # program without a terminal often gets there, so a question that looks at sys.stdin.isatty() alone is asked in such
        # a test. `isatty=False` is what Python says of a pipe or a file: for a question that must be asked there.
        stdin.isatty.return_value = isatty
        return (patch("builtins.input", fake_input), patch("sys.stdin", stdin),
                patch.object(eng.DebloatEngine, "_tty", staticmethod(lambda: tty)), patch("connection.ui.stdin_is_terminal", lambda: tty))

    def run_main(self, *argv, answers=None, tty=True, isatty=True):
        """Exit code, stdout and stderr of main() for a command line, on the fake adb.

        Without a terminal and without `answers` the run must ask nothing. For a run that asks by design and gets the end
        of its input (the menu, the y/N question of a change without --yes), pass answers=().
        """
        keyboard, stdin, engine_terminal, ui_terminal = self.typing(answers or (), tty, isatty)
        asked_before = len(self.asked)
        with keyboard, stdin, engine_terminal, ui_terminal, patch("sys.stdout", io.StringIO()) as out, patch("sys.stderr", io.StringIO()) as err:
            code = eng.main(["--adb-path", str(self.adb_file), *argv])
        if not tty and answers is None:  # nobody is there: a question would get the end of the input, or wait at an open pipe
            self.assertEqual(self.asked[asked_before:], [], f"{argv} asked without a terminal. If it asks by design, pass answers=().")
        return code, out.getvalue(), err.getvalue()

    def client(self):
        return AdbClient(adb_path=str(self.adb_file))


class TestDeviceStates(ConnectionCase):
    """K1: `adb devices -l` and `adb mdns check`, read by the CLI as the bridge reads them."""

    USE_HINT = "This computer does not let adb use the USB device R58M12ABCDE."
    UDEV_HINT = "On Linux, install the Android udev rules (or add your user to the plugdev group) and plug the cable in again."

    def test_no_permissions_is_explained_and_never_called_state_no(self):
        self.devices = [DENIED]
        code, out, err = self.run_main("--scan")
        self.assertEqual(code, 1)
        self.assertEqual(err, f"  [ERR] {self.USE_HINT} {self.UDEV_HINT}\n")
        self.assertNotIn("R58M12ABCDE is no", out + err)

    def test_no_permissions_is_explained_for_a_phone_named_with_serial(self):
        self.devices = [DENIED]
        code, _out, err = self.run_main("--serial", "R58M12ABCDE", "--scan")
        self.assertEqual(code, 1)
        self.assertEqual(err, f"  [ERR] Failed to connect to specified device 'R58M12ABCDE': {self.USE_HINT} {self.UDEV_HINT}\n")

    def test_no_permissions_is_explained_by_the_diagnostics(self):
        self.devices = [DENIED]
        code, out, _err = self.run_main("--diagnostics", tty=False)
        self.assertEqual(code, 0)
        self.assertIn(f"{self.USE_HINT} {self.UDEV_HINT}", out)
        self.assertNotIn("non-ready state", out)

    def test_no_permissions_is_explained_by_the_check_before_a_change(self):
        mgr = ConnectionManager(adb_path=str(self.adb_file))
        mgr.set_active_device(DeviceInfo(serial="R58M12ABCDE", state="device"))
        self.devices = [DENIED]  # the phone was ready when the run started
        self.assertEqual(mgr.validate_active_device(), (False, f"Device validation failed: {self.USE_HINT} {self.UDEV_HINT}"))

    def test_no_permissions_is_explained_in_a_list_of_several_usb_devices(self):
        self.devices = ["0123456789ABCDEF       unauthorized usb:1-2 transport_id:4", DENIED]
        _code, out, _err = self.run_main(answers=["c", "1", "0", "0"])  # the wizard, its "Connect via USB", and out again
        self.assertIn("  [ERR] Multiple USB devices detected: 0123456789ABCDEF (unauthorized), R58M12ABCDE (no_permissions). "
                      f"Please specify a serial. {self.USE_HINT} {self.UDEV_HINT}\n", out)

    def test_the_cli_and_the_bridge_read_the_same_states(self):
        self.devices = [
            PIXEL, DENIED.replace("R58M12ABCDE", "????????????"),
            "0a388e93               no permissions; see [http://developer.android.com/tools/device.html]",
            "0123456789ABCDEF       unauthorized usb:1-2 transport_id:4",
            "ZY22ABCDEF             offline transport_id:5",
            "(no serial number)     device product:p model:M device:d transport_id:9",
            "adb-R58M12ABCDE-a1b2c3 (2)._adb-tls-connect._tcp device product:shiba model:Pixel_8 device:shiba transport_id:10",
            "FUTURE123              fastbootd usb:1-4 transport_id:11",
            "* daemon started successfully",
        ]
        cli = [(d["serial"], d["state"], d["model"], d["transport_id"]) for d in self.client().list_devices()]
        bridge = [(d["serial"], d["state"], d["model"], d["transport_id"]) for d in bridge_server.adb_devices(str(self.adb_file))]
        self.assertEqual(cli, bridge)
        self.assertEqual([state for _serial, state, _model, _id in cli], [
            "device", "no_permissions", "no_permissions", "unauthorized", "offline", "device", "device", "unknown"])

    @unittest.skipIf(sys.platform == "win32", "on Windows the console is asked, not sys.stdout")
    def test_the_package_the_bridge_now_loads_at_start_needs_no_stdout(self):
        with patch.dict(os.environ, {"NO_COLOR": "", "FORCE_COLOR": ""}), patch("sys.stdout", None):  # started with ">&-"
            self.assertFalse(ui._supports_color())  # runs when the package is imported

    def test_a_serial_cannot_send_control_characters_to_the_terminal(self):
        self.devices = ["R58\x1b[2JM12\x07ABCDE       offline transport_id:5"]
        code, out, err = self.run_main("--scan")
        self.assertEqual(code, 1)
        self.assertIn("R58?[2JM12?ABCDE is offline", err)
        self.assertNotIn("\x1b", out + err)
        self.assertNotIn("\x07", out + err)

    def test_a_service_that_is_announced_on_the_network_holds_no_control_character(self):
        # Any device on the network can announce a name. An escape character, a bell, and a character that Python takes for a line end.
        normal = "adb-R58M12ABCDE-a1b2c3\t_adb-tls-connect._tcp\t192.168.1.20:41234"
        self.answers["mdns services"] = (0, "List of discovered mdns services\n"
                                            "Pixel\x1b[2J\x07 8\x1eb\t_adb-tls-connect._tcp\x9b\t192.168.1.30\x1b:41235\n" + normal + "\n", "")
        odd, plain = MdnsDiscovery(self.client()).discover_services()
        self.assertEqual((odd.name, odd.service_type, odd.address, odd.port), ("Pixel?[2J? 8?b", "_adb-tls-connect._tcp?", "192.168.1.30?", 41235))
        self.assertEqual(odd.raw, "Pixel?[2J? 8?b\t_adb-tls-connect._tcp?\t192.168.1.30?:41235")
        self.assertEqual((plain.name, plain.service_type, plain.address, plain.port, plain.raw),
                         ("adb-R58M12ABCDE-a1b2c3", "_adb-tls-connect._tcp", "192.168.1.20", 41234, normal))

    def test_a_name_that_is_announced_on_the_network_cannot_send_control_characters_to_the_terminal(self):
        announced = "adb-R58\x1b[2JM12\x07ABCDE\t_adb-tls-connect._tcp\t192.168.1.20:41234\n"
        self.answers["mdns services"] = (0, "List of discovered mdns services\n" + announced, "")
        # Menu option w, 4 and Enter. The wizard, which opens when no phone is attached: 3, 3 and Enter. The diagnostics.
        for devices, argv, answers in (([PIXEL], (), ("w", "4", "", "0")), ([], (), ("3", "3", "", "0", "0")), ([PIXEL], ("--diagnostics",), ())):
            self.devices = devices
            _code, out, err = self.run_main(*argv, answers=answers)
            self.assertIn("adb-R58?[2JM12?ABCDE @ 192.168.1.20:41234", out, answers)
            self.assertNotIn("\x1b", out + err, answers)
            self.assertNotIn("\x07", out + err, answers)

    def test_mdns_that_is_switched_off_is_not_reported_as_running(self):
        for answer, running in ((MDNS_OFF, False), (MDNS_UP, True),
                                ((0, "", "mdns daemon version [10970003]\n"), True),
                                ((0, "ERROR: mdns daemon unavailable\n", ""), False), ((1, "", "error: closed\n"), False)):
            self.answers["mdns check"] = answer
            self.assertIs(MdnsDiscovery(self.client()).check_mdns(), running, answer)
            self.assertIs(bridge_server.adb_mdns_available(str(self.adb_file)), running, answer)  # the same reading

    def test_the_diagnostics_say_that_mdns_is_off(self):
        self.answers["mdns check"] = MDNS_OFF
        _code, out, _err = self.run_main("--diagnostics", tty=False)
        self.assertIn("Native ADB mDNS discovery is not reporting active.", out)
        self.assertNotIn("mDNS discovery daemon is active", out)


class TestSwitchToWifi(ConnectionCase):
    """K2, D1: the phone's Wi-Fi address is found before `adb tcpip 5555` is sent, and `adb usb` is never sent.
    A switch that fails after `adb tcpip` says how the phone is left."""

    ROUTE = (0, "192.168.1.0/24 dev wlan0 proto kernel scope link src 192.168.1.20\n", "")
    NO_ADDRESS = "Could not automatically detect the phone's Wi-Fi IP address. Check Wi-Fi settings on the phone or use mDNS discovery."
    # The command names the phone by the serial it has on the cable: after a switch that failed, adb can list the phone a
    # second time, at its address, and "adb usb" without a serial is then refused ("more than one device/emulator").
    TCP_OPEN = 'The phone accepts adb on TCP port 5555 until it restarts. "adb -s R58M12ABCDE usb" or a restart of the phone ends that.'
    TCP_MAYBE_OPEN = TCP_OPEN.replace("accepts", "may accept")
    REFUSED = (0, "failed to connect to '192.168.1.20:5555': Connection refused\n", "")
    ROUTES, DHCP = "-s R58M12ABCDE shell ip route", "-s R58M12ABCDE shell getprop dhcp.wlan0.ipaddress"
    TCPIP, CONNECT = "-s R58M12ABCDE tcpip 5555", "connect 192.168.1.20:5555"

    def setUp(self):
        super().setUp()
        self.hardware["192.168.1.20:5555"] = "R58M12ABCDE"  # the same phone, reached over Wi-Fi

    def run_main(self, *argv, **kwargs):
        result = super().run_main(*argv, **kwargs)
        self.assertEqual([c for c in self.commands if c.endswith(" usb")], [])  # whatever becomes of a switch: never `adb usb`
        return result

    def switch_commands(self):
        """The adb commands of the switch in the order they were sent: all that follow the connection to the phone on the cable."""
        return self.commands[self.commands.index("-s R58M12ABCDE shell getprop ro.serialno") + 1:]

    def test_a_phone_that_gives_no_wifi_address_is_not_sent_tcpip(self):
        # adb's mDNS list names the phone all the while: the address is not taken from there.
        self.answers["mdns services"] = (0, "List of discovered mdns services\nadb-R58M12ABCDE-a1b2c3\t_adb._tcp\t192.168.1.20:5555\n", "")
        # No address at all; one that `adb connect` does not take; one of IPv6, which the port cannot be added to;
        # a name, which adb would look up and connect to on the phone's word.
        for route, asked in (("", [self.ROUTES, self.DHCP]), ("192.168.1.0/24 dev wlan0 src 192.168.1.20;reboot\n", [self.ROUTES]),
                             ("fe80::/64 dev wlan0 src fe80::1\n", [self.ROUTES]), ("192.168.1.0/24 dev wlan0 src wifi.example\n", [self.ROUTES])):
            self.commands.clear()
            self.answers["shell ip route"] = (0, route, "")
            code, _out, err = self.run_main("--switch-transport", "wireless")
            self.assertEqual((code, err), (1, f"  [ERR] {self.NO_ADDRESS}\n"), route)  # no word about TCP port 5555
            self.assertEqual(self.switch_commands(), asked, route)

    def test_tcpip_that_adb_refuses_is_an_error_of_its_own_and_nothing_follows_it(self):
        self.answers["shell ip route"] = self.ROUTE
        for refusal, said in (((1, "", "error: device 'R58M12ABCDE' not found\n"), "error: device 'R58M12ABCDE' not found"),
                              ((1, "error: \x1b[2Jclosed\nsecond line\n", ""), "error: ?[2Jclosed second line"),  # one line, no control character
                              ((1, "* daemon started successfully\n", "error: closed\n"), "error: closed"),  # the error, not the other output
                              ((255, "", ""), "exit code 255")):
            self.commands.clear()
            self.answers["tcpip 5555"] = refusal
            code, _out, err = self.run_main("--switch-transport", "wireless")
            self.assertEqual((code, err), (1, f'  [ERR] "adb tcpip 5555" failed: {said}\n'), refusal)  # no word about the port either
            self.assertEqual(self.switch_commands(), [self.ROUTES, self.TCPIP], refusal)

    def test_a_connect_that_is_refused_leaves_tcp_open_and_the_error_says_so(self):
        self.answers.update({"shell ip route": self.ROUTE, self.CONNECT: self.REFUSED})
        code, _out, err = self.run_main("--switch-transport", "wireless")
        self.assertEqual(code, 1)
        self.assertEqual(self.switch_commands(), [self.ROUTES, self.TCPIP, self.CONNECT])
        self.assertEqual(err, "  [ERR] Wireless connection failed: failed to connect to '192.168.1.20:5555': Connection refused. "
                              f"{self.TCP_OPEN}\n")

    def test_another_phone_at_the_wifi_address_is_refused_and_disconnected(self):
        self.answers["shell ip route"] = self.ROUTE
        self.hardware["192.168.1.20:5555"] = "SOMEONE_ELSES"
        code, _out, err = self.run_main("--switch-transport", "wireless")
        self.assertEqual(code, 1)
        sent = self.switch_commands()
        self.assertEqual((sent[:3], sent[-1]), ([self.ROUTES, self.TCPIP, self.CONNECT], "disconnect 192.168.1.20:5555"))
        self.assertEqual(err, f"  [ERR] Safety check failed: The wireless device does not match the USB phone! {self.TCP_OPEN}\n")

    def test_a_tcpip_command_that_adb_did_not_answer_may_have_reached_the_phone(self):
        self.answers.update({"shell ip route": self.ROUTE, "tcpip 5555": subprocess.TimeoutExpired(["adb", "tcpip", "5555"], 15)})
        code, _out, err = self.run_main("--switch-transport", "wireless")
        self.assertEqual(code, 1)
        self.assertEqual(self.switch_commands(), [self.ROUTES, self.TCPIP])
        self.assertTrue(err.startswith("  [ERR] command timed out after 15.0s: "), err)
        self.assertTrue(err.endswith(f" -s R58M12ABCDE tcpip 5555. {self.TCP_MAYBE_OPEN}\n"), err)

    def test_ctrl_c_during_the_switch_still_says_how_the_phone_is_left(self):
        # Inside `adb tcpip` the phone may have taken the command. Before it, nothing was sent that changes the phone.
        for interrupted, note in ((self.ROUTES, ""), (self.TCPIP, self.TCP_MAYBE_OPEN + "\n"), (self.CONNECT, self.TCP_OPEN + "\n")):
            self.answers = {"shell ip route": self.ROUTE, interrupted.removeprefix("-s R58M12ABCDE "): KeyboardInterrupt()}
            code, _out, err = self.run_main("--switch-transport", "wireless")
            self.assertEqual((code, self.commands[-1]), (130, interrupted))
            self.assertEqual(err, note + "\n", interrupted)  # the sentence has no error to ride on: it is logged, and that goes to stderr

    def test_a_switch_that_works_says_how_long_the_phone_stays_open_on_wifi(self):
        # The address comes from the routes or, when they name none, from the property of the DHCP client.
        for answers, asked in (({"shell ip route": self.ROUTE}, [self.ROUTES]),
                               ({"shell getprop dhcp.wlan0.ipaddress": (0, "192.168.1.20\n", "")}, [self.ROUTES, self.DHCP])):
            self.commands.clear()
            self.devices, self.answers = [PIXEL], answers
            code, out, err = self.run_main("--switch-transport", "wireless")
            self.assertEqual((code, err), (0, ""))
            self.assertEqual(self.switch_commands()[:len(asked) + 3], [*asked, self.TCPIP, self.CONNECT, "-s 192.168.1.20:5555 get-state"])
            self.assertTrue(out.endswith("  [OK] Transport switched to wireless: 192.168.1.20:5555\n"
                                         "  [WARN] The phone accepts adb over Wi-Fi on TCP port 5555 until it restarts.\n"), out)

    def test_the_address_of_the_wifi_interface_is_taken_and_not_that_of_the_mobile_network(self):
        # With mobile data on, the phone has a route for it too, and nothing says that the one of Wi-Fi comes first.
        mobile = "10.54.12.8/30 dev rmnet_data0 proto kernel scope link src 10.54.12.9\n"
        for routes in (mobile + self.ROUTE[1], self.ROUTE[1] + mobile):
            self.commands.clear()
            self.devices, self.answers = [PIXEL], {"shell ip route": (0, routes, "")}
            code, _out, err = self.run_main("--switch-transport", "wireless")
            self.assertEqual((code, err), (0, ""), routes)
            self.assertEqual(self.switch_commands()[:3], [self.ROUTES, self.TCPIP, self.CONNECT], routes)  # it was "connect 10.54.12.9:5555"

    def test_without_a_wlan_interface_the_first_address_of_the_routes_is_taken_as_before(self):
        routes = ("default via 192.168.1.1 dev eth0\n192.168.1.0/24 dev eth0 proto kernel scope link src 192.168.1.20\n"
                  "10.54.12.8/30 dev rmnet_data0 proto kernel scope link src 10.54.12.9\n")
        self.answers["shell ip route"] = (0, routes, "")
        code, _out, err = self.run_main("--switch-transport", "wireless")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(self.switch_commands()[:3], [self.ROUTES, self.TCPIP, self.CONNECT])

    def test_the_phone_gets_a_moment_to_restart_adbd_before_the_connect(self):
        self.answers["shell ip route"] = self.ROUTE
        waited = []
        time.sleep.side_effect = waited.append  # the wait of the tool: no time passes here
        answer = self.phone

        def restarting_phone(serial, bare):  # adbd restarts after `adb tcpip`: a connect that comes at once is refused
            if bare == "tcpip 5555":
                waited.clear()
            return self.REFUSED if bare == self.CONNECT and not waited else answer(serial, bare)

        self.phone = restarting_phone
        code, out, err = self.run_main("--switch-transport", "wireless")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("  [OK] Transport switched to wireless: 192.168.1.20:5555\n", out)

    def test_a_phone_that_is_on_wifi_already_gets_no_tcpip_and_no_such_line(self):
        for port in ("41234", "5555"):  # Wireless debugging, and a phone that an earlier `adb tcpip 5555` left on Wi-Fi
            self.devices = [f"192.168.1.20:{port}     device product:shiba model:Pixel_8 device:shiba transport_id:6"]
            code, out, err = self.run_main("--switch-transport", "wireless")
            self.assertEqual((code, err), (0, ""), port)
            self.assertEqual([c for c in self.commands if "tcpip" in c], [], port)
            self.assertNotIn("TCP port 5555", out, port)

    def test_the_phone_that_wireless_names_is_the_phone_that_is_switched(self):
        # Another phone is on the cable, and it would give an address. The run names the Pixel at its Wi-Fi address.
        self.devices = [MOTO]
        self.answers["shell ip route"] = self.ROUTE
        code, out, err = self.run_main("--wireless", "192.168.1.20:5555", "--switch-transport", "wireless")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual({c.split()[1] for c in self.commands if c.startswith("-s ")}, {"192.168.1.20:5555"})  # nothing went to the moto g
        self.assertEqual([c for c in self.commands if "tcpip" in c], [])
        self.assertTrue(out.endswith("  [OK] Transport switched to wireless: 192.168.1.20:5555\n"), out)

    def test_the_menu_reports_a_failed_switch_in_the_same_way(self):
        self.answers.update({"shell ip route": self.ROUTE, self.CONNECT: self.REFUSED})
        code, out, err = self.run_main(answers=["s", "wireless", "0"])
        self.assertEqual(code, 0)
        self.assertEqual(self.switch_commands(), [self.ROUTES, self.TCPIP, self.CONNECT])
        self.assertEqual(err, "  [ERR] Wireless connection failed: failed to connect to '192.168.1.20:5555': Connection refused. "
                              f"{self.TCP_OPEN}\n")
        self.assertEqual(out.count("0  Exit"), 2)  # the menu came back

    def test_back_on_the_cable_from_port_5555_the_tool_says_that_the_port_stays_open(self):
        switched = ("  [OK] Transport switched to usb: R58M12ABCDE\n"
                    '  [WARN] The phone still accepts adb on TCP port 5555 until it restarts. "adb -s R58M12ABCDE usb" or a restart '
                    "of the phone ends that.\n")
        # The phone as `adb tcpip 5555` left it, named with --serial or --wireless. The flag, and the menu.
        for argv, answers in ((("--serial", "192.168.1.20:5555", "--switch-transport", "usb"), ()),
                              (("--wireless", "192.168.1.20:5555", "--switch-transport", "usb"), ()),
                              (("--serial", "192.168.1.20:5555"), ("s", "usb", "0"))):
            self.devices = [PIXEL]
            code, out, err = self.run_main(*argv, answers=answers)
            self.assertEqual((code, err), (0, ""), argv)
            self.assertEqual((out.count(switched), out.count("TCP port 5555")), (1, 1), argv)

    def test_back_on_the_cable_from_another_port_nothing_is_said_about_port_5555(self):
        self.hardware["192.168.1.20:41234"] = "R58M12ABCDE"  # Wireless debugging: a port of its own, with its own switch on the phone
        code, out, err = self.run_main("--serial", "192.168.1.20:41234", "--switch-transport", "usb")
        self.assertEqual((code, err), (0, ""))
        self.assertTrue(out.endswith("  [OK] Transport switched to usb: R58M12ABCDE\n"), out)


class TestNetworkSweep(ConnectionCase):
    """K3: TCP port 5555 is tried on the 254 addresses of the network only after a yes at the terminal."""

    QUESTION = "No phone found by mDNS. Try TCP port 5555 on the 254 addresses of this network (192.168.1.1-254)? [y/N]: "
    NOT_ASKED = "No phone found by mDNS. The 254 addresses of this network were not tried: that needs a yes at a terminal."
    MDNS_PHONE = (0, "List of discovered mdns services\nadb-R58M12ABCDE-a1b2c3\t_adb-tls-connect._tcp\t192.168.1.20:41234\n", "")
    NETWORK = sorted(f"192.168.1.{i}" for i in range(1, 255))

    def menu(self, answers=(), tty=True, argv=()):
        """Menu option w, 4 on a connected phone: `answers` follow, then the menu is left."""
        return self.run_main(*argv, answers=itertools.chain(("w", "4"), answers, ("0",)), tty=tty)

    def wizard(self, answers=()):
        """The connection wizard, which opens when no phone is attached: option 3, 3, then `answers`; both menus are left."""
        self.devices = []
        return self.run_main(answers=itertools.chain(("3", "3"), answers, ("0", "0")))

    def test_no_question_and_no_sweep_when_mdns_finds_a_phone(self):
        self.answers["mdns services"] = self.MDNS_PHONE
        for flow, listed in ((self.menu, "[1] adb-R58M12ABCDE-a1b2c3 @ 192.168.1.20:41234"),
                             (self.wizard, "[1] adb-R58M12ABCDE-a1b2c3 @ 192.168.1.20:41234 (_adb-tls-connect._tcp)")):
            _code, out, _err = flow([""])  # Enter: none of the listed phones
            self.assertIn(listed, out)
            self.assertNotIn(self.QUESTION, self.asked)
            self.assertEqual(self.probes, [])

    def test_no_and_enter_open_no_connection(self):
        for flow in (self.menu, self.wizard):
            for reply in ("n", "", "no", "yes please"):
                self.asked.clear()
                flow([reply])
                self.assertEqual(self.asked.count(self.QUESTION), 1, reply)
                self.assertEqual(self.probes, [], reply)

    def test_yes_runs_the_sweep_and_only_offers_what_it_finds(self):
        self.listening = {"192.168.1.77"}
        for flow, listed in ((self.menu, "[1] LAN-ADB @ 192.168.1.77:5555"), (self.wizard, "[1] LAN-ADB @ 192.168.1.77:5555 (_adb._tcp)")):
            self.probes.clear()

            def answers():
                self.assertEqual(self.probes, [])  # nothing was tried before the question
                yield "y"
                self.assertEqual(sorted(self.probes), self.NETWORK)
                yield ""  # Enter: not this phone

            _code, out, _err = flow(answers())
            self.assertIn(listed, out)
            self.assertEqual(sorted(self.probes), self.NETWORK)
            self.assertEqual([c for c in self.commands if c.startswith("connect")], [])  # found is not connected

    def test_the_network_that_was_named_in_the_question_is_the_one_that_is_tried(self):
        # The computer moves to another network while the question waits.
        with patch.object(LanDiscovery, "get_local_ip", side_effect=["10.20.30.40", "192.168.99.5"]):
            self.menu(["y"])
        self.assertIn(self.QUESTION.replace("192.168.1.", "10.20.30."), self.asked)
        self.assertEqual(sorted(self.probes), sorted(f"10.20.30.{i}" for i in range(1, 255)))

    def test_the_sweep_takes_only_the_first_three_numbers_of_a_network(self):
        for prefix in ("192.168.1.2", "192.168.", "fe80::", "phone.local."):  # each would lead to other targets than a /24
            with self.assertRaises(SecurityValidationError, msg=prefix):
                LanDiscovery().scan_lan_port(5555, prefix=prefix)
        self.assertEqual(self.probes, [])

    def test_the_yes_flag_does_not_answer_the_question(self):
        self.menu([""], argv=("--yes",))
        self.assertIn(self.QUESTION, self.asked)
        self.assertEqual(self.probes, [])

    def test_without_a_terminal_the_menu_option_searches_nothing_and_says_so(self):
        _code, out, _err = self.menu(tty=False, argv=("--interactive",))
        self.assertEqual(out.count("  [WARN] Auto-discover needs a terminal: nothing was searched.\n"), 1)
        self.assertEqual((self.probes, [q for q in self.asked if "mDNS" in q]), ([], []))
        self.assertNotIn("mdns services", self.commands)

    def test_without_a_terminal_the_wizard_runs_no_sweep_and_says_so(self):
        self.devices = []
        _code, out, _err = self.run_main("--interactive", answers=["c", "3", "3", "0", "0"], tty=False)
        self.assertEqual(out.count(self.NOT_ASKED), 1)
        self.assertIn("mdns services", self.commands)  # the mDNS part ran as before
        self.assertEqual((self.probes, [q for q in self.asked if "mDNS" in q]), ([], []))

    def test_a_caller_that_asks_nobody_gets_no_sweep(self):
        self.assertEqual(ConnectionManager(adb_path=str(self.adb_file)).discover_wireless_devices(), [])
        self.assertEqual(self.probes, [])


class TestConnectionTexts(ConnectionCase):
    """K4: three texts that did not fit the situation they were printed in."""

    HOW = ("To turn USB debugging on, on most phones: Settings > About phone, tap Build number 7 times "
           "(Xiaomi, Redmi, POCO: MIUI version or OS version), then Developer options > USB debugging.")

    def test_a_wrong_option_of_the_wireless_menu_is_named(self):
        _code, out, _err = self.run_main(answers=["w", "9", "w", "", "0"])
        self.assertEqual(out.count("  [WARN] Unknown option '9'\n"), 1)
        self.assertEqual(out.count("Unknown option"), 1)  # Enter leaves the menu without a word, as it did
        self.assertEqual(out.count("0  Exit"), 3)

    def test_a_wrong_option_of_the_wizards_wifi_menu_is_named(self):
        self.devices = []  # no phone attached: the wizard opens
        _code, out, _err = self.run_main(answers=["3", "9", "3", "", "0", "0"])
        self.assertEqual(out.count("Invalid option '9'\n"), 1)
        self.assertEqual(out.count("Invalid option"), 1)

    def test_two_phones_and_no_terminal_get_a_tip_that_names_serial(self):
        self.devices = [PIXEL, MOTO]
        _code, out, _err = self.run_main("--interactive", answers=["0"], tty=False)
        self.assertIn("  [WARN] Initial connection: Multiple devices attached; pass --serial (one of: R58M12ABCDE, ZY22ABCDEF)\n"
                      "Tip: Select '0' to exit, then start again with --serial and one of these serials.\n", out)
        self.assertNotIn("connect wirelessly", out)

    def test_no_phone_keeps_the_tip_about_wifi(self):
        self.devices = []
        _code, out, _err = self.run_main("--interactive", answers=["0"], tty=False)
        self.assertIn("  [WARN] Initial connection: No ADB devices found.", out)
        self.assertIn("Tip: Select 'w' to connect wirelessly.\n", out)

    def test_what_adb_answers_to_a_pairing_or_a_connect_cannot_drive_the_terminal(self):
        # adb passes on what a phone or the network says. The wizard prints the answer of a pairing that failed and the
        # reason of a connection that failed; the engine prints the same two texts for --wireless.
        self.devices = []  # no phone attached: the wizard opens
        said = "failed\x1b[2J\x07 to connect to 192.168.1.30:41234\r\nsecond line"
        self.answers.update({"pair 192.168.1.30:37123 123456": (1, said, ""), "connect 192.168.1.30:41234": (0, said, "")})
        # Wi-Fi by hand (3): pair with a code (2). Then Wi-Fi by hand again: connect to an address (1). Then out.
        _code, out, err = self.run_main(answers=["3", "2", "192.168.1.30:37123", "123456", "3", "1", "192.168.1.30:41234", "0", "0"])
        shown = "failed?[2J? to connect to 192.168.1.30:41234 second line"
        self.assertIn(f"Pairing failed: {shown}\n", out)
        self.assertIn(f"  [ERR] Wireless connection failed: {shown}. {TestWifiConnectAdvice.CHECK_PAIRED}\n", out)  # the advice comes after them
        self.assertNotIn("\x1b", out + err)
        self.assertNotIn("\x07", out + err)

    def test_an_error_of_two_lines_is_shown_in_two_lines_by_the_wizard(self):
        # What adb says when a command fails can have several lines. The wizard printed "?" in the place of the line break;
        # the menu, which shows the same error for w, 4, never did. A character that could drive the terminal is still "?".
        self.devices = []  # no phone attached: the wizard opens
        self.answers["mdns services"] = (1, "", "* daemon not running; starting now at tcp:5037\x1b[2J\nerror: closed\n")
        _code, out, err = self.run_main(answers=["3", "3", "0", "0"])  # Wi-Fi by hand (3): search the network (3). Then out.
        self.assertIn("\n  [ERR] adb mdns services failed (rc=1): * daemon not running; starting now at tcp:5037?[2J\n"
                      "error: closed\n  Tip: Select [5] to run Connection Diagnostics for troubleshooting.\n", out)
        self.assertNotIn("\x1b", out + err)

    def test_no_phone_on_usb_says_how_usb_debugging_is_turned_on(self):
        self.devices = []
        no_phone = ("No Android devices detected via USB. Please connect your phone with a USB cable and ensure 'USB debugging' "
                    f"is enabled in Developer Options. {self.HOW}\n")
        _code, out, _err = self.run_main(answers=["1", "0", "0"])  # no phone attached: the wizard opens. "Connect via USB", then out.
        self.assertIn(f"\n  [ERR] {no_phone}", out)
        # A phone that --serial names is looked for on USB too: the sentence fits there.
        code, _out, err = self.run_main("--serial", "ZY22ABCDEF", "--scan", tty=False)
        self.assertEqual((code, err), (1, f"  [ERR] Failed to connect to specified device 'ZY22ABCDEF': {no_phone}"))

    def diagnostics_on(self, system):
        """The --diagnostics report of a computer where every hint is due: no adb server, no phone, mDNS off."""
        self.devices = []
        self.answers["mdns check"] = MDNS_OFF
        with patch("platform.system", return_value=system), patch.object(AdbClient, "is_server_running", return_value=False):
            _code, out, _err = self.run_main("--diagnostics", tty=False)
        return out

    def test_the_diagnostics_hints_name_no_windows_tool_on_linux_and_macos(self):
        for system in ("Linux", "Darwin"):
            out = self.diagnostics_on(system)
            for hint in ("or antivirus/security software is blocking adb.\n",
                         "2. Unlock phone and enable 'USB Debugging' in Developer Options.\n",
                         f"         {self.HOW}\n",  # a line of its own, under the step that it explains
                         "mDNS discovery may be disabled or blocked by a firewall / security software.\n"):
                self.assertIn(hint, out, system)
            # Whole hints: the report also shows the path of adb, which ends in "adb.exe" when the tests run on Windows.
            for wrong in ("blocking adb.exe", "Windows Firewall", "Device Manager", "3. "):
                self.assertNotIn(wrong, out, system)

    def test_the_diagnostics_hints_keep_the_windows_tools_on_windows(self):
        out = self.diagnostics_on("Windows")
        for hint in ("or antivirus/security software is blocking adb.exe.\n",
                     # The sentence has a line of its own, between the step that it explains and the next one.
                     (f"      2. Unlock phone and enable 'USB Debugging' in Developer Options.\n         {self.HOW}\n"
                      "      3. Verify that OEM USB drivers (Google/Samsung/etc.) are installed in Windows Device Manager.\n"),
                     "mDNS discovery may be disabled or blocked by Windows Firewall / security software.\n"):
            self.assertIn(hint, out)


class TestWifiConnectAdvice(ConnectionCase):
    """A phone at a Wi-Fi address does not connect: after adb's own words about it, the error says what to do next."""

    PAIR_FIRST = ("Pair the phone with this computer first: with --qr-pair, or with the 6-digit code in the menu "
                  "(main menu: w, then 3; connection menu: 3, then 2).")
    CHECK = "Check the IP address and the port"
    CHECK_PAIRED = ("Check that the phone is paired with this computer and that the address is the one on the main "
                    "Wireless debugging screen, not the one in the pairing dialog.")
    NO_ANSWER = ("No answer from 192.168.1.30:41234 within 30 seconds. Check the IP address and the port, that phone and computer "
                 "are on the same network, and that Wireless debugging is on.")

    def connect(self, address, answer, flag="--wireless"):
        """The error line of a scan of the phone at `address`, when `adb connect` gives `answer`."""
        self.answers[f"connect {address if ':' in address else address + ':5555'}"] = answer
        code, _out, err = self.run_main(flag, address, "--scan", tty=False)
        self.assertEqual(code, 1)
        return err

    def test_a_phone_that_is_not_paired_is_sent_to_the_pairing(self):
        said = "failed to authenticate to 192.168.1.30:41234"
        self.assertEqual(self.connect("192.168.1.30:41234", (0, said + "\n", "")), f"  [ERR] Wireless connection failed: {said}. {self.PAIR_FIRST}\n")

    def test_another_refusal_names_the_pairing_and_the_address_of_the_wireless_debugging_screen(self):
        # The port of the pairing dialog in the place of the connect port: the usual mistake, because the phone shows two.
        said = "failed to connect to '192.168.1.30:37001': Connection refused"
        self.assertEqual(self.connect("192.168.1.30:37001", (0, said + "\n", "")), f"  [ERR] Wireless connection failed: {said}. {self.CHECK_PAIRED}\n")

    def test_a_host_that_adb_names_without_its_port_gets_the_advice(self):
        # adb names a host that it cannot look up without the port: the host alone says that adb spoke of the phone.
        said = "failed to resolve host: 'pixel.local': Name or service not known"
        self.assertEqual(self.connect("pixel.local:41234", (0, said + "\n", "")), f"  [ERR] Wireless connection failed: {said}. {self.CHECK_PAIRED}\n")

    def test_localhost_keeps_its_advice_though_adb_does_not_name_it(self):
        # adb reaches "localhost" by the loopback address: it names 127.0.0.1 (Windows) or no address at all.
        refused = "cannot connect to 127.0.0.1:5555: No connection could be made because the target machine actively refused it. (10061)"
        for said in ("Connection refused", refused):
            self.assertEqual(self.connect("localhost:5555", (0, said + "\n", "")), f"  [ERR] Wireless connection failed: {said}. {self.CHECK}.\n", said)

    def test_a_listed_phone_that_refuses_gets_the_advice_that_names_the_pairing(self):
        # A phone that adb's own search lists and that refuses: nobody typed this address, so the pairing is the likely cause.
        self.devices = []  # no phone attached: the connection menu opens
        listed = "List of discovered mdns services\nadb-R58M12ABCDE-abcdef\t_adb-tls-connect._tcp\t192.168.1.30:41234\n"
        said = "failed to connect to 192.168.1.30:41234"  # adb's refusal without a reason of the network
        line = f"  [ERR] Wireless connection failed: {said}. {self.CHECK_PAIRED}\n"
        self.answers.update({"mdns services": (0, listed, ""), "connect 192.168.1.30:41234": (0, said + "\n", "")})
        _code, out, _err = self.run_main(answers=["3", "3", "1", "0", "0"])  # Wi-Fi by hand, the search, the first phone
        self.assertIn(line, out)
        self.assertEqual(self.connect("192.168.1.30:41234", (0, said + "\n", "")), line)  # the same words of adb for a typed address

    def test_on_port_5555_the_pairing_is_never_named(self):
        # The port of "adb tcpip 5555", which needs no pairing. An address without a port gets it too.
        for address in ("192.168.1.30", "192.168.1.30:5555"):
            for said in ("failed to authenticate to 192.168.1.30:5555", "failed to connect to '192.168.1.30:5555': Connection refused"):
                self.assertEqual(self.connect(address, (0, said + "\n", "")), f"  [ERR] Wireless connection failed: {said}. {self.CHECK}.\n",
                                 (address, said))

    def test_the_connection_menu_hands_over_an_address_without_a_port(self):
        # The engine adds ":5555" for --wireless; the menu does not, so the manager decides here. The menu waits 15 seconds.
        self.devices = []  # no phone attached: the connection menu opens
        said = "failed to authenticate to 192.168.1.30:5555"
        for answer, line in (((0, said + "\n", ""), f"  [ERR] Wireless connection failed: {said}. {self.CHECK}.\n"),
                             (subprocess.TimeoutExpired(["adb", "connect", "192.168.1.30:5555"], 15),
                              "  [ERR] No answer from 192.168.1.30:5555 within 15 seconds. ")):
            self.answers["connect 192.168.1.30:5555"] = answer
            _code, out, _err = self.run_main(answers=["3", "1", "192.168.1.30", "0", "0"])
            self.assertIn(line, out)

    def test_an_address_that_does_not_answer_is_reported_as_that_and_not_as_a_command_of_adb(self):
        no_answer = subprocess.TimeoutExpired(["adb", "connect", "192.168.1.30:41234"], 30)
        self.assertEqual(self.connect("192.168.1.30:41234", no_answer), f"  [ERR] {self.NO_ANSWER}\n")
        # --serial with an address goes the same way, and its error holds the same text.
        self.assertEqual(self.connect("192.168.1.30:41234", no_answer, flag="--serial"),
                         f"  [ERR] Failed to connect to specified device '192.168.1.30:41234': {self.NO_ANSWER}\n")
        with self.assertRaises(bridge_server.ConnectFailedError) as ctx:  # the bridge says the same of the same event
            bridge_server.adb_connect(str(self.adb_file), "192.168.1.30", 41234, timeout=30)
        self.assertEqual(str(ctx.exception), self.NO_ANSWER)

    def test_an_adb_that_did_not_reach_its_own_server_gets_no_advice_about_the_phone(self):
        # These words of adb name no phone: adb did not reach its own server (exit code 1), and the phone was never asked.
        said = "error: cannot connect to daemon at tcp:5037: Connection refused"
        for address in ("192.168.1.30:41234", "192.168.1.30:5555"):
            self.assertEqual(self.connect(address, (1, "", said + "\n")), f"  [ERR] Wireless connection failed: {said}.\n", address)

    def test_an_adb_that_cannot_be_started_keeps_its_own_error(self):
        err = self.connect("192.168.1.30:41234", PermissionError(13, "Permission denied"))
        self.assertEqual(err, f"  [ERR] failed to execute {self.adb_file}: [Errno 13] Permission denied\n")

    def test_what_is_no_address_is_refused_as_before_and_adb_is_not_asked(self):
        for address, why in (("192.168.1.30:port", "invalid port (must be an integer 1-65535): 'port'"),
                             ("192.168.1.999:41234", "invalid host or IP address: '192.168.1.999'")):
            code, _out, err = self.run_main("--wireless", address, "--scan", tty=False)
            self.assertEqual((code, err, self.commands), (1, f"  [ERR] {why}\n", []), address)


class TestWsl(ConnectionCase):
    """Linux in WSL gets no USB device from Windows. A run that finds no device at all says so, in a line of its own."""

    WSL = "This is WSL, which sees no USB phone: start the tool in Windows (PowerShell) instead."
    KERNELS = ("5.15.153.1-microsoft-standard-WSL2", "4.4.0-19041-Microsoft")  # as WSL 2 and WSL 1 name theirs
    ON_WIFI = "192.168.1.20:41234     device product:shiba model:Pixel_8 device:shiba transport_id:6"

    def setUp(self):
        super().setUp()
        self.devices = []  # no phone is attached

    def test_without_a_terminal_the_line_comes_before_the_error_which_stays_as_it_is(self):
        for kernel in self.KERNELS:
            platform.release.return_value = kernel
            code, out, err = self.run_main("--scan", tty=False)
            self.assertEqual((code, err, out.count(f"  [WARN] {self.WSL}\n")), (1, TestNoPhoneAndNoTerminal.NO_PHONE, 1), kernel)
            code, out, err = self.run_main("--scan", "--quiet", tty=False)  # warnings go to stderr then: the order shows
            self.assertEqual((code, out, err), (1, "", f"  [WARN] {self.WSL}\n" + TestNoPhoneAndNoTerminal.NO_PHONE), kernel)

    def test_at_a_terminal_the_line_stands_above_the_wizard(self):
        platform.release.return_value = self.KERNELS[0]
        _code, out, _err = self.run_main("--scan", answers=["0"])  # the wizard opens, and is left
        self.assertEqual(out.count(self.WSL), 1)
        self.assertLess(out.index(f"  [WARN] {self.WSL}\n"), out.index("[1] CONNECT VIA USB"))

    def test_the_diagnostics_say_it_before_they_name_the_cable(self):
        platform.release.return_value = self.KERNELS[0]
        _code, out, _err = self.run_main("--diagnostics", tty=False)
        self.assertIn(f"      No USB Android devices detected.\n      {self.WSL}\n      1. Ensure your phone is connected", out)

    def test_a_plain_linux_never_gets_the_line(self):
        for kernel in ("6.8.0-45-generic", "6.8.0-1017-azure", "6.18.44-fc-v3140"):
            platform.release.return_value = kernel
            for argv in (("--scan",), ("--diagnostics",)):
                _code, out, err = self.run_main(*argv, tty=False)
                self.assertNotIn(self.WSL, out + err, (kernel, argv))

    def test_a_device_that_adb_lists_never_gets_the_line(self):
        # A phone on Wi-Fi works in WSL, and so does one on USB that the user passed on to it. One that waits for its
        # authorization is there as well.
        platform.release.return_value = self.KERNELS[0]
        for device in (PIXEL, self.ON_WIFI, "0123456789ABCDEF       unauthorized usb:1-2 transport_id:4"):
            self.devices = [device]
            for argv in (("--scan",), ("--diagnostics",)):
                _code, out, err = self.run_main(*argv, tty=False)
                self.assertNotIn(self.WSL, out + err, (device, argv))
            # For the phone on Wi-Fi the diagnostics have the entry that would hold the line: no phone on USB.
            self.assertEqual("No USB Android devices detected." in out, device == self.ON_WIFI, device)


class TestNoPhoneAndNoTerminal(ConnectionCase):
    """D2: a run that can ask nobody connects to no phone by itself. The phone that was used last over Wi-Fi is named."""

    NO_PHONE = "  [ERR] No ADB devices found. Connect via USB (with USB debugging enabled) or Wi-Fi (--wireless IP:Port).\n"
    LAST_PHONE = ("  [ERR] No ADB devices found. The last phone used over Wi-Fi was Google Pixel 8 at 192.168.1.20:5555: "
                  "pass --wireless 192.168.1.20:5555 to connect to it. Or connect a phone by USB (with USB debugging enabled).\n")

    def setUp(self):
        super().setUp()
        self.devices = []                                   # no phone is attached
        self.hardware["192.168.1.20:5555"] = "R58M12ABCDE"  # the remembered phone would answer at its address

    def known_phones(self, *records):
        """The list of known phones as earlier runs left it, in the folder that stands in for ~/AiPhoneDebloater."""
        folder = self.tmp / "registry"
        folder.mkdir(exist_ok=True)
        (folder / "known_devices.json").write_text(json.dumps(list(records)), encoding="utf-8")

    def test_the_last_wifi_phone_is_named_and_not_connected_to(self):
        self.known_phones(KNOWN_ON_USB, KNOWN_ON_WIFI)
        for argv in (("--scan",), ("--tier", "1", "--yes"), ("--package", "com.example.app", "--action", "uninstall", "--yes"),
                     ("--switch-transport", "usb")):
            self.commands.clear()
            code, _out, err = self.run_main(*argv, tty=False)
            self.assertEqual((code, err), (1, self.LAST_PHONE), argv)
            self.assertEqual(self.commands, ["devices -l"], argv)  # the phone was looked for, and nothing else was sent

    def test_no_known_phone_keeps_the_message(self):
        code, _out, err = self.run_main("--scan", tty=False)
        self.assertEqual((code, err, self.commands), (1, self.NO_PHONE, ["devices -l"]))

    def test_a_phone_that_was_used_on_the_cable_after_it_is_not_named(self):
        self.known_phones(KNOWN_ON_WIFI, {**KNOWN_ON_USB, "last_connected": "2026-12-02T10:00:00+00:00"})
        code, _out, err = self.run_main("--scan", tty=False)
        self.assertEqual((code, err, self.commands), (1, self.NO_PHONE, ["devices -l"]))

    def test_an_address_that_adb_connect_does_not_take_is_not_named(self):
        # The first is what the tool itself stores for a phone that adb lists under its mDNS name.
        for address in ("adb-R58M12ABCDE-a1b2c3._adb-tls-connect._tcp", "192.168.1.20:5555; reboot", "192.168.1.999:5555", "", None, 5555):
            self.known_phones({**KNOWN_ON_WIFI, "last_endpoint": address})
            code, _out, err = self.run_main("--scan", tty=False)
            self.assertEqual((code, err), (1, self.NO_PHONE), address)

    def test_an_address_that_the_wireless_flag_does_not_take_is_not_named(self):
        # --wireless refuses "%", and it hands an IPv6 address to adb without its brackets.
        for address in ("[fe80::1%wlan0]:5555", "[fe80::1]:5555", "[::1]:5555"):
            self.known_phones({**KNOWN_ON_WIFI, "last_endpoint": address})
            code, _out, err = self.run_main("--scan", tty=False)
            self.assertEqual((code, err), (1, self.NO_PHONE), address)

    def test_the_address_is_named_as_the_wireless_flag_takes_it(self):
        for address in (" 192.168.1.20:5555\n", "192.168.1.20"):  # with space around it; without the port, which is 5555 then
            self.known_phones({**KNOWN_ON_WIFI, "last_endpoint": address})
            code, _out, err = self.run_main("--scan", tty=False)
            self.assertEqual((code, err), (1, self.LAST_PHONE), repr(address))

    def test_what_the_file_says_cannot_send_control_characters_to_the_terminal(self):
        self.known_phones({**KNOWN_ON_WIFI, "friendly_name": "Pixel\x1b[2J\x07 8\nsecond line"})
        code, _out, err = self.run_main("--scan", tty=False)
        self.assertEqual((code, err), (1, self.LAST_PHONE.replace("Google Pixel 8", "Pixel?[2J? 8?second line")))

    def test_a_file_that_was_edited_by_hand_ends_the_run_with_the_same_error_line(self):
        self.known_phones({**KNOWN_ON_WIFI, "friendly_name": 8, "last_connected": None}, {**KNOWN_ON_USB, "last_connected": 20261101})
        code, _out, err = self.run_main("--scan", tty=False)
        self.assertEqual(code, 1)
        self.assertTrue(err.startswith("  [ERR] No ADB devices found. "), err)
        self.assertEqual(self.commands, ["devices -l"])

    def test_the_wizards_list_of_known_phones_cannot_send_control_characters_to_the_terminal(self):
        self.hardware["192.168.1.20:5555"] = "SOMEONE_ELSES"  # another phone answers at the address: the tool says so on stderr
        self.known_phones({**KNOWN_ON_WIFI, "friendly_name": "Pixel\x1b[2J\x07 8", "manufacturer": "Goo\x1b]0;gle", "model": "Pixel\x9b 8",
                           "last_transport": "wire\x1b[31mless", "last_endpoint": "192.168.1.20:5555\r"},
                          {**KNOWN_ON_USB, "friendly_name": 8, "manufacturer": None})  # edited by hand: no text
        code, out, err = self.run_main("--scan", answers=["4", "1", "0"])  # "Reconnect remembered device", the first one, and out
        self.assertEqual(code, 1)
        self.assertIn("\n  [1] Pixel?[2J? 8 (Goo?]0;gle Pixel? 8) — last seen via wire?[31mless @ 192.168.1.20:5555?\n"
                      "  [2] 8 (None moto g) — last seen via usb\n", out)
        self.assertIn("\nAttempting to rediscover and connect to Pixel?[2J? 8...\n"
                      "Could not reconnect to Pixel?[2J? 8. Please reconnect via USB or Wi-Fi QR.\n", out)
        self.assertEqual(err, "Device at 192.168.1.20:5555? is not Pixel?[2J? 8; ignoring it.\n"
                              "  [ERR] No device connected. Operation cancelled.\n")
        self.assertEqual(self.commands[-2], "disconnect 192.168.1.20:5555")

    def test_enter_in_the_wizards_list_takes_a_phone_also_when_the_dates_of_the_file_are_no_text(self):
        self.known_phones({**KNOWN_ON_WIFI, "last_connected": None}, {**KNOWN_ON_USB, "last_connected": 20261101})
        code, out, err = self.run_main("--scan", answers=["4", ""])
        self.assertEqual((code, err), (0, ""))
        self.assertIn("Attempting to rediscover and connect to Google Pixel 8...\n", out)  # the one that the message without a terminal names
        self.assertIn("connect 192.168.1.20:5555", self.commands)

    def test_a_known_phone_without_an_id_is_not_swapped_for_the_phone_that_was_connected_last(self):
        # A file edited by hand: the Pixel's entry has no id. The moto g was connected last, and it would answer at its address.
        self.hardware["192.168.1.30:41234"] = "ZY22ABCDEF"
        moto = {**KNOWN_ON_USB, "last_transport": "wireless", "last_endpoint": "192.168.1.30:41234"}
        no_id = {k: v for k, v in KNOWN_ON_WIFI.items() if k != "physical_id"}
        for pixel, last in ((no_id, "2026-12-02T10:00:00+00:00"), ({**no_id, "physical_id": None, "last_connected": None}, 20261202)):
            self.commands.clear()
            self.known_phones(pixel, {**moto, "last_connected": last})
            code, out, err = self.run_main("--scan", answers=["4", "1", "0"])  # "Reconnect remembered device", the Pixel, and out
            # No connect: not to the moto g, which the user did not choose, and not to an address whose phone could not be checked.
            self.assertEqual(set(self.commands), {"devices -l"}, pixel)
            self.assertIn("Could not reconnect to Google Pixel 8. Please reconnect via USB or Wi-Fi QR.\n", out, pixel)
            self.assertNotIn("Attempting to rediscover", out, pixel)  # nothing was attempted
            self.assertEqual((code, err), (1, "  [ERR] No device connected. Operation cancelled.\n"), pixel)

    def test_the_menu_without_a_terminal_names_the_phone_too_and_connects_to_none(self):
        self.known_phones(KNOWN_ON_WIFI)
        _code, out, _err = self.run_main("--interactive", answers=["0"], tty=False)
        self.assertIn("  [WARN] Initial connection: " + self.LAST_PHONE[len("  [ERR] "):], out)
        self.assertEqual(self.commands, ["devices -l"])

    def test_at_a_terminal_the_wizard_opens_and_reconnects_only_when_the_user_chooses_it(self):
        self.known_phones(KNOWN_ON_WIFI)

        def answers():
            yield "4"  # "Reconnect remembered device"
            self.assertEqual(self.commands, ["devices -l", "devices -l"])  # the engine looked, then the wizard: no more until here
            yield ""   # Enter: the most recent one

        code, out, err = self.run_main("--scan", answers=answers())
        self.assertEqual((code, err), (0, ""))
        self.assertIn("  [4] RECONNECT REMEMBERED DEVICE\n", out)
        self.assertEqual(self.commands[2:4], ["devices -l", "connect 192.168.1.20:5555"])
        self.assertIn("  [OK] Connected: Google Pixel 8 (Android 14, SDK 34)\n", out)


class TestDryRunSwitch(ConnectionCase):
    """D5: --dry-run promises that nothing is changed on the phone, so it does not switch the connection."""

    NOT_SWITCHED = "  [ERR] --dry-run changes nothing on the phone, so the connection is not switched.\n"

    def setUp(self):
        super().setUp()
        self.answers["shell ip route"] = TestSwitchToWifi.ROUTE  # the phone is on Wi-Fi: nothing but the dry run stops the switch
        self.hardware["192.168.1.20:5555"] = "R58M12ABCDE"

    def test_the_command_line_ends_with_an_error_and_sends_nothing(self):
        for argv in (("wireless",), ("usb",), ("usb", "--wireless", "192.168.1.20:5555")):  # not a connect to a named address either
            code, _out, err = self.run_main("--dry-run", "--switch-transport", *argv)
            self.assertEqual((code, err), (1, self.NOT_SWITCHED), argv)
        self.assertEqual(self.commands, [])

    def test_the_menu_says_so_and_comes_back(self):
        for target in ("wireless", "usb"):
            self.commands.clear()
            code, out, err = self.run_main("--dry-run", answers=["s", target, "0"])
            self.assertEqual((code, err), (0, self.NOT_SWITCHED), target)
            self.assertEqual([c for c in self.commands if "tcpip" in c or "connect" in c or c.endswith(" usb")], [], target)
            self.assertEqual(out.count("0  Exit"), 2, target)


class QrCase(ConnectionCase):
    """A ConnectionCase with a second phone, a moto g on Wi-Fi, that scans the QR code the CLI shows."""

    QR_SCREEN = "ANDROID WIRELESS DEBUGGING QR PAIRING"
    # adb lists a phone that it paired by QR code under its mDNS name: a wireless serial without a colon.
    MOTO_ON_WIFI = "adb-ZY22ABCDEF-a1b2c3._adb-tls-connect._tcp"

    def setUp(self):
        super().setUp()
        self.hardware[self.MOTO_ON_WIFI] = "ZY22ABCDEF"
        self.props[self.MOTO_ON_WIFI] = {"ro.product.manufacturer": "motorola", "ro.product.model": "moto g"}

    def phone(self, serial, bare):
        # The session's name is in the code that the phone reads from the screen; here it is read from the line below the code.
        shown = re.findall(r"Session ID: (\w+)", sys.stdout.getvalue()) if bare == "mdns services" else []
        if shown:  # the phone has scanned the code: it announces itself under that name
            return 0, ("List of discovered mdns services\n"
                       f"AI_Phone_Debloater_Rovoxia_{shown[-1]}\t_adb-tls-pairing._tcp\t192.168.1.30:37001\n"
                       "adb-ZY22ABCDEF-a1b2c3\t_adb-tls-connect._tcp\t192.168.1.30:41234\n"), ""
        if bare.startswith("pair 192.168.1.30:37001 "):  # adb connects by itself to the phone it has just paired
            self.devices.append(f"{self.MOTO_ON_WIFI} device product:lake model:moto_g device:lake transport_id:7")
            return 0, "Successfully paired to 192.168.1.30:37001 [guid=adb-ZY22ABCDEF-a1b2c3]\n", ""
        return super().phone(serial, bare)

    def pairing_commands(self):
        """The commands of a pairing, in the order they were sent: everything that is not addressed to a phone that is connected."""
        return [c for c in self.commands if c.startswith(("mdns", "pair", "connect"))]


class TestQrPairingWithoutConnectPort(QrCase):
    """The phone was paired, but the network does not announce its connect port. --qr-pair asks for the port at a
    terminal only. The menu and the wizard ask also without one, as in 1.4.0: whoever feeds them their lines can answer."""

    def phone(self, serial, bare):
        shown = re.findall(r"Session ID: (\w+)", sys.stdout.getvalue()) if bare == "mdns services" else []
        if shown:  # the phone has scanned the code; only its pairing service gets through
            return 0, f"List of discovered mdns services\nAI_Phone_Debloater_Rovoxia_{shown[-1]}\t_adb-tls-pairing._tcp\t192.168.1.30:37001\n", ""
        if bare.startswith("pair 192.168.1.30:37001 "):
            return 0, "Successfully paired to 192.168.1.30:37001 [guid=adb-ZY22ABCDEF-a1b2c3]\n", ""
        return ConnectionCase.phone(self, serial, bare)

    PORT_QUESTION = "  Enter the 5-digit port shown under 'IP address & Port' (e.g. 39441): "

    def pair(self, *argv, **keyboard):
        clock = MagicMock()  # the 30 seconds in which the flow looks for the connect port take no real time
        clock.now = 0.0
        clock.time.side_effect = lambda: clock.now
        clock.sleep.side_effect = lambda seconds: setattr(clock, "now", clock.now + seconds)
        with patch("connection.qr_pairing.time", clock):
            return self.run_main(*argv, **keyboard)

    def test_at_a_terminal_the_typed_port_connects_the_phone(self):
        code, _out, err = self.pair("--qr-pair", answers=["41234"])
        self.assertEqual((code, err, self.asked), (0, "", [self.PORT_QUESTION]))
        self.assertEqual(self.pairing_commands()[-1], "connect 192.168.1.30:41234")

    def test_the_menu_asks_for_the_port_also_when_its_answers_come_from_a_pipe(self):
        # Whoever feeds the menu its lines can answer this question too: only --qr-pair has nobody there.
        _code, _out, err = self.pair("--interactive", answers=["w", "1", "41234", "0"], tty=False, isatty=False)
        self.assertEqual((err, self.asked.count(self.PORT_QUESTION)), ("", 1))
        self.assertEqual(self.pairing_commands()[-1], "connect 192.168.1.30:41234")

    def test_the_wizard_asks_for_the_port_also_when_its_answers_come_from_a_pipe(self):
        self.devices = []  # no phone attached; the menu opens all the same, and c opens the wizard
        _code, _out, err = self.pair("--interactive", answers=["c", "2", "41234", "0"], tty=False, isatty=False)
        self.assertEqual((err, self.asked.count(self.PORT_QUESTION)), ("", 1))
        self.assertEqual(self.pairing_commands()[-1], "connect 192.168.1.30:41234")

    def test_at_a_terminal_the_menu_and_the_wizard_ask_for_the_port_too(self):
        for devices, answers in (([PIXEL], ["w", "1", "41234", "0"]), ([], ["2", "41234", "0"])):  # without a phone the wizard opens by itself
            self.devices, self.asked[:] = devices, []
            _code, _out, err = self.pair("--interactive", answers=answers)
            self.assertEqual((err, self.asked.count(self.PORT_QUESTION)), ("", 1), answers)
            self.assertEqual(self.pairing_commands()[-1], "connect 192.168.1.30:41234", answers)

    def test_without_a_terminal_the_port_is_not_asked_for_and_the_error_names_the_way_on(self):
        # An agent runs --qr-pair and the user scans the code. A question there gets no answer: at the end of the input it
        # ended the run as "User cancelled input.", and at a pipe that stays open it waited without end.
        for isatty in (True, False):  # the null device of Windows; a pipe or a file. A port on the pipe is not taken either.
            for answers in ((), ["41234"]):
                with self.subTest(isatty=isatty, answers=answers):
                    code, _out, err = self.pair("--qr-pair", answers=answers, tty=False, isatty=isatty)
                    self.assertEqual((code, self.asked), (1, []))
                    self.assertEqual(err, "  [ERR] Pairing succeeded with 192.168.1.30, but the phone's connect port was not announced on this network. "
                                          "Turn Wireless debugging off and on again on the phone and try again, or use the IP address and port shown "
                                          "on the phone's Wireless debugging screen (in the CLI: --wireless IP:PORT).\n")


class TestQrPairingNeedsMdns(QrCase):
    """D3: the phone that scans the QR code announces itself over adb's mDNS discovery. When that is off, the flow stops before it starts."""

    # The hint is printed in the menu and in the wizard (the connection menu), and the way to the pairing code is not the same in the two.
    NO_MDNS = ("adb reports no running mDNS service. The QR code cannot work without it. Pair with the 6-digit code instead "
               "(main menu: w, then 3; connection menu: 3, then 2), or pass --wireless IP:PORT for a phone that is already paired.")

    def mdns_off(self):
        self.answers["mdns check"] = MDNS_OFF
        # Were the flow to start all the same, its first look for the phone would end it here, not after two minutes.
        self.answers["mdns services"] = KeyboardInterrupt()

    def follow_the_hint(self, menu, *then):
        """A session in which the user types the two keys that the hint names for this menu, then what the phone shows
        under "Pair device with pairing code", then `then`. Returns the commands of a pairing that adb was sent."""
        keys = re.search(rf"{menu}: (\w), then (\w)", self.NO_MDNS).groups()
        self.run_main(answers=[*keys, "192.168.1.30:37001", "123456", *then])
        return self.pairing_commands()

    def test_qr_pair_ends_at_once_with_the_reason_and_the_ways_that_work(self):
        self.mdns_off()
        code, out, err = self.run_main("--qr-pair")
        self.assertEqual((code, err), (1, f"  [ERR] {self.NO_MDNS}\n"))
        self.assertEqual(self.commands, ["mdns check"])
        self.assertNotIn(self.QR_SCREEN, out)

    def test_the_menu_shows_no_code_and_comes_back(self):
        self.mdns_off()
        code, out, err = self.run_main(answers=["w", "1", "0"])
        self.assertEqual((code, err), (0, f"  [ERR] {self.NO_MDNS}\n"))
        self.assertEqual(self.pairing_commands(), ["mdns check"])
        self.assertNotIn(self.QR_SCREEN, out)
        self.assertEqual(out.count("0  Exit"), 2)

    def test_the_wizard_shows_no_code_and_comes_back(self):
        self.mdns_off()
        self.devices = []  # no phone attached: the wizard opens
        _code, out, _err = self.run_main(answers=["2", "0", "0"])
        self.assertEqual(out.count(f"\n  [ERR] {self.NO_MDNS}\n"), 1)
        self.assertEqual(self.pairing_commands(), ["mdns check"])
        self.assertNotIn(self.QR_SCREEN, out)
        self.assertEqual(out.count("[2] CONNECT VIA WI-FI (QR Code Pairing)"), 2)

    def test_both_menus_ask_for_each_address_by_the_screen_of_the_phone_that_shows_it(self):
        questions = ["Enter Pairing IP:Port (shown under 'Pair device with pairing code'): ", "Enter 6-digit Pairing Code: ",
                     "Enter Connection IP:Port (shown on main Wireless debugging screen): "]
        # With the Pixel attached the main menu opens, without a phone the wizard. After the pairing: Enter, no address to connect to.
        for devices, menu, then in (([PIXEL], "main menu", ("", "0")), ([], "connection menu", ("", "", "0"))):
            self.devices, self.asked[:] = devices, []
            self.follow_the_hint(menu, *then)
            self.assertEqual([question for question in self.asked if question.startswith("Enter ")], questions, menu)

    def test_in_the_menu_the_keys_that_the_hint_names_lead_to_the_pairing_code(self):
        # Enter: no address to connect to after the pairing. Then out of the menu.
        self.assertEqual(self.follow_the_hint("main menu", "", "0"), ["pair 192.168.1.30:37001 123456"])

    def test_in_the_wizard_the_keys_that_the_hint_names_lead_to_the_pairing_code(self):
        self.devices = []  # no phone attached: the wizard opens
        # Enter: no address to connect to after the pairing. The wizard then finds the phone that adb connected to by itself:
        # Enter takes it. Then out of the menu.
        self.assertEqual(self.follow_the_hint("connection menu", "", "", "0"), ["pair 192.168.1.30:37001 123456"])

    def test_a_check_that_adb_does_not_answer_counts_as_off(self):
        self.mdns_off()
        self.answers["mdns check"] = subprocess.TimeoutExpired(["adb", "mdns", "check"], 10)
        code, out, err = self.run_main("--qr-pair")
        self.assertEqual((code, err), (1, f"  [ERR] {self.NO_MDNS}\n"))
        self.assertIn("  [WARN] mdns check failed: command timed out after 10.0s: ", out)  # the reason comes first
        self.assertEqual(self.commands, ["mdns check"])

    def test_with_mdns_on_the_code_is_shown_and_the_phone_that_scans_it_is_paired(self):
        code, out, err = self.run_main("--qr-pair")
        self.assertEqual((code, err), (0, ""))
        self.assertIn(self.QR_SCREEN, out)
        password = re.search(r"Code: (\d{6})", out).group(1)
        self.assertEqual(self.pairing_commands(), ["mdns check", "mdns services", f"pair 192.168.1.30:37001 {password}", "mdns services"])
        self.assertIn(f"  Connection:  Wireless ({self.MOTO_ON_WIFI})\n", out)

    def test_a_phone_that_announces_a_control_character_in_its_name_is_connected_to_by_its_address(self):
        # C3: the name is read with "?" in the place of that character, and so is the phone's serial in adb's device list.
        # adb does not know the phone by that spelling: taken from the list, the phone would answer no command.
        paired = self.phone

        def odd_phone(serial, bare):
            rc, out, err = paired(serial, bare)
            if bare.startswith("pair "):  # adb lists the phone it connects to by itself under the name that the phone announces
                self.devices[-1] = self.devices[-1].replace("adb-ZY22", "adb-ZY22\x1b[2J")
            return rc, out.replace("adb-ZY22", "adb-ZY22\x1b[2J") if bare == "mdns services" else out, err

        self.phone = odd_phone
        code, out, err = self.run_main("--qr-pair")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(self.pairing_commands()[-1], "connect 192.168.1.30:41234")
        self.assertIn("  Connection:  Wireless (192.168.1.30:41234)\n", out)


class TestChosenPhone(QrCase):
    """D4: after a connection flow of the menu gave a phone, the run works on that phone: its serial, its summary, its rules."""

    PIXEL_SAYS = "  [OK] Connected: Google Pixel 8 (Android 14, SDK 34)\n"
    MOTO_SAYS = "  [OK] Connected: motorola moto g (Android 14, SDK 34)\n"
    TIPS, GENIE = "com.google.android.apps.tips", "com.motorola.genie"  # a rule for Google's phones only, and one for Motorola's only

    def setUp(self):
        super().setUp()
        for serial in ("ZY22ABCDEF", "192.168.1.30:41234"):  # the moto g on the cable, and at the address of its Wireless debugging
            self.hardware[serial] = "ZY22ABCDEF"
            self.props[serial] = self.props[self.MOTO_ON_WIFI]

    def phone(self, serial, bare):
        if bare.startswith("shell pm list packages"):  # both phones have the same two apps: the rules decide which one is listed
            return 0, f"package:{self.TIPS}\npackage:{self.GENIE}\n", ""
        if bare.startswith("shell echo @0"):  # the apps in use, asked before a change: a home screen that no rule names
            return 0, "@0\ncom.example.launcher/.Home\n@1\n@2\n@3\n@4\n", ""
        if bare.startswith("shell pm disable-user "):
            return 0, f"Package {bare.split()[-1]} new state: disabled-user\n", ""
        return super().phone(serial, bare)

    def menu(self, *answers, argv=()):
        """A session at the menu: `answers` are typed, then the menu is left. An answer of None stands for nothing typed:
        it notes how many commands were sent until then. Returns stdout, stderr and the commands that were sent after that point."""
        noted = []

        def typed():
            for answer in (*answers, "0"):
                if answer is None:
                    noted.append(len(self.commands))
                else:
                    yield answer

        code, out, err = self.run_main(*argv, answers=typed())
        self.assertEqual(code, 0)
        return out, err, self.commands[noted[0]:]

    @staticmethod
    def scan_of(serial):
        """The three commands of a scan, and nothing else, sent to this phone."""
        return [f"-s {serial} shell pm list packages{flag} --user 0" for flag in ("", " -e", " -s")]

    @staticmethod
    def listed(out):
        """The packages that the scans listed as candidates, in the order they were printed."""
        return re.findall(r"^  Tier \d +([a-z]\S+) ", out, re.MULTILINE)  # a line of the tier summary has "(" there

    def test_the_phone_chosen_in_the_wizard_is_the_phone_of_the_run(self):
        on_wifi = f"{self.MOTO_ON_WIFI} device product:lake model:moto_g device:lake transport_id:7"  # as adb lists a phone paired by QR code
        for second, serial in ((MOTO, "ZY22ABCDEF"), (on_wifi, self.MOTO_ON_WIFI)):
            self.commands.clear()
            self.devices = [PIXEL, second]
            # At the start: the Pixel, and a scan of it. Then the wizard, which lists both phones again: the moto g, and a scan.
            out, err, after_the_choice = self.menu("1", "1", "c", None, "2", "1")
            self.assertEqual(err, "", serial)
            self.assertEqual(after_the_choice, self.scan_of(serial))  # no new search, which could come back with another phone
            self.assertEqual((out.count(self.PIXEL_SAYS), out.count(self.MOTO_SAYS)), (1, 1), serial)
            # What must not carry over: the Pixel's rules. The moto g is read by Motorola's.
            self.assertEqual(re.findall(r"OEM: (\w+)", out), ["Google", "motorola"], serial)
            self.assertEqual(self.listed(out), [self.TIPS, self.GENIE], serial)

    def test_a_change_after_the_choice_is_made_on_the_chosen_phone_by_the_rules_of_its_brand(self):
        self.devices = [PIXEL, MOTO]
        # The Pixel at the start. The wizard: the moto g. Then menu option 3, Tier 1: disable, yes, and no restart of the phone.
        out, err, after_the_choice = self.menu("1", "c", None, "2", "3", "d", "y", "n")
        changes = [c for c in self.commands if " pm disable-user " in c]
        self.assertEqual(changes, [f"-s ZY22ABCDEF shell pm disable-user --user 0 {self.GENIE}"])  # the app that Motorola's rules name
        self.assertEqual({c.split()[1] for c in after_the_choice if c.startswith("-s ")}, {"ZY22ABCDEF"})
        self.assertEqual((err, out.count(self.MOTO_SAYS)), ("", 1))

    def test_the_phone_paired_by_qr_code_in_the_menu_is_the_phone_of_the_run(self):
        # The Pixel is on the cable, and is scanned. Then the moto g scans the code of menu option w, 1, or of the wizard. Then a scan.
        for way in (("w", "1"), ("c", "n", "2")):  # "n": not the Pixel, which the wizard offers first
            self.commands.clear()
            self.devices = [PIXEL]
            out, err, after_the_pairing = self.menu("1", *way, None, "1")
            self.assertEqual(err, "", way)
            paired = next(i for i, c in enumerate(self.commands) if c.startswith("pair "))
            self.assertEqual({c.split()[1] for c in self.commands[paired:] if c.startswith("-s ")}, {self.MOTO_ON_WIFI}, way)
            self.assertEqual(after_the_pairing, self.scan_of(self.MOTO_ON_WIFI), way)
            self.assertEqual((out.count(self.PIXEL_SAYS), out.count(self.MOTO_SAYS), self.listed(out)), (1, 1, [self.TIPS, self.GENIE]), way)

    def test_a_wizard_that_gives_no_phone_leaves_the_phone_of_the_run_as_it_was(self):
        # With two phones the wizard's list is left with 0. With one, "n" to "Continue with this device?" and 0 at the wizard's menu.
        for devices, start, leave, said in (([PIXEL, MOTO], ("1",), ("0",), "  [ERR] Device selection cancelled.\n"),
                                            ([PIXEL], (), ("n", "0"), "")):
            self.commands.clear()
            self.devices = devices
            out, err, after_the_wizard = self.menu(*start, "c", *leave, None, "1")
            self.assertEqual(err, said)
            self.assertEqual(after_the_wizard, self.scan_of("R58M12ABCDE"))
            self.assertEqual((out.count(self.PIXEL_SAYS), out.count(self.MOTO_SAYS), self.listed(out)), (1, 0, [self.TIPS]))

    def test_a_qr_pairing_that_is_cancelled_after_the_phone_was_paired_leaves_the_phone_of_the_run_as_it_was(self):
        # Ctrl+C while the card of the paired phone is printed: the flow reports "cancelled", and the menu goes on.
        # In the wizard, which then lists both phones, 0 follows. Then menu option 3, Tier 1: disable, yes, no restart.
        for way, said in ((("w", "1"), "  [ERR] QR pairing cancelled by user.\n"), (("c", "n", "2", "0"), "  [ERR] Device selection cancelled.\n")):
            self.commands.clear()
            self.devices = [PIXEL]
            with patch.object(ui.ConnectionUI, "print_connected_device_banner", side_effect=KeyboardInterrupt):
                out, err, after_the_pairing = self.menu(*way, None, "3", "d", "y", "n")
            self.assertEqual(err, said, way)
            self.assertIn("pair 192.168.1.30:37001 ", " ".join(self.commands), way)
            # The check before the change reads the phone that is changed, and both are the Pixel.
            self.assertEqual({c.split()[1] for c in after_the_pairing if c.startswith("-s ")}, {"R58M12ABCDE"}, way)
            self.assertEqual([c for c in self.commands if " pm disable-user " in c], [f"-s R58M12ABCDE shell pm disable-user --user 0 {self.TIPS}"], way)
            self.assertEqual(out.count(self.MOTO_SAYS), 0, way)

    def test_the_scan_of_the_phone_before_is_not_kept(self):
        self.devices = [PIXEL, MOTO]
        with patch.object(eng, "write_run_report") as report:  # main() hands it the engine at the end of the run
            out, _err, _sent = self.menu("1", "1", "c", "2", None, argv=("--report-json", str(self.tmp / "run.json")))
        engine = report.call_args.args[2]
        self.assertEqual((engine.device.serial, engine.device.model, engine.last_scan), ("ZY22ABCDEF", "moto g", None))
        self.assertEqual(re.findall(r"OEM: (\w+)", out), ["Google", "motorola"])  # its rules are loaded when it is chosen, not at the next scan

    def test_an_address_that_was_typed_or_chosen_in_the_wireless_menu_is_the_phone_of_the_run(self):
        moto = "192.168.1.30:41234"
        self.answers["mdns services"] = (0, f"List of discovered mdns services\nadb-ZY22ABCDEF-a1b2c3\t_adb-tls-connect._tcp\t{moto}\n", "")
        # Menu option w: 2 with the address; 3 with the pairing address, the code and the address; 4 with the first phone that mDNS lists.
        for way in (("2", moto), ("3", "192.168.1.30:37001", "123456", moto), ("4", "1")):
            self.commands.clear()
            self.devices = [PIXEL]
            out, err, after_the_address = self.menu("w", *way, None, "1")
            self.assertEqual(err, "", way)
            self.assertEqual({c.split()[1] for c in self.commands[self.commands.index(f"connect {moto}"):] if c.startswith("-s ")}, {moto}, way)
            self.assertEqual(after_the_address, self.scan_of(moto), way)
            self.assertEqual((out.count(self.PIXEL_SAYS), out.count(self.MOTO_SAYS), self.listed(out)), (1, 1, [self.GENIE]), way)

    def test_after_a_switch_of_the_transport_the_commands_go_to_the_new_serial(self):
        self.hardware["192.168.1.20:5555"] = "R58M12ABCDE"
        self.answers["shell ip route"] = TestSwitchToWifi.ROUTE
        for argv, target, serial in (((), "wireless", "192.168.1.20:5555"), (("--serial", "192.168.1.20:5555"), "usb", "R58M12ABCDE")):
            self.commands.clear()
            self.devices = [PIXEL]
            out, err, after_the_switch = self.menu("s", target, None, "1", argv=argv)
            self.assertEqual(err, "", target)
            self.assertEqual(after_the_switch, self.scan_of(serial), target)
            self.assertEqual((out.count(self.PIXEL_SAYS), self.listed(out)), (1, [self.TIPS]), target)  # the same phone: its rules stay

    # -- B5: the file that --report-json writes names the phone that the reported change was made on

    def report_of(self, answers):
        """What --report-json wrote for a session at the menu: `answers` are typed, then the menu is left."""
        path = self.tmp / "run.json"
        code, _out, _err = self.run_main("--report-json", str(path), answers=itertools.chain(answers, ("0",)))
        self.assertEqual(code, 0)
        return json.loads(path.read_text(encoding="utf-8"))

    def test_the_report_names_the_phone_that_its_change_was_made_on(self):
        self.devices = [PIXEL, MOTO]
        # The Pixel at the start. Menu option 3, Tier 1: disable, yes, no restart of the phone. Then the wizard: the moto g.
        run = self.report_of(("1", "3", "d", "y", "n", "c", "2"))
        self.assertEqual(run["report"]["executed"], [{"package": self.TIPS, "status": "success"}])
        self.assertEqual((run["device"]["serial"], run["device"]["model"]), ("R58M12ABCDE", "Pixel 8"))  # not the moto g: nothing was changed on it

    def test_a_restore_list_that_connects_by_itself_is_reported_with_the_phone_it_connected_to(self):
        self.devices = []  # no phone at the start: the wizard opens

        def typed():
            yield "0"  # out of the wizard, to the menu
            self.devices = [PIXEL]  # the Pixel is plugged in
            yield from ("9", "a", "", "y")  # the restore list starts its report, then connects: every row, Enter, yes
            self.devices = [PIXEL, MOTO]
            yield from ("c", "2")  # the wizard: the moto g

        run = self.report_of(typed())
        self.assertEqual(sorted(run["report"]["restored"]), sorted([self.TIPS, self.GENIE]))
        self.assertEqual((run["device"]["serial"], run["device"]["model"]), ("R58M12ABCDE", "Pixel 8"))

    def test_a_restore_on_a_connected_phone_is_reported_with_that_phone(self):
        self.devices = [PIXEL, MOTO]
        # The Pixel at the start, and a change on it. The wizard: the moto g, and its restore list: every row, Enter, yes.
        # Then the wizard again: the Pixel.
        run = self.report_of(("1", "3", "d", "y", "n", "c", "2", "9", "a", "", "y", "c", "1"))
        self.assertEqual(sorted(run["report"]["restored"]), sorted([self.TIPS, self.GENIE]))
        # Not the Pixel: it is the phone of the report before, and the phone that is connected at the end.
        self.assertEqual((run["device"]["serial"], run["device"]["model"]), ("ZY22ABCDEF", "moto g"))

    def test_a_run_without_a_report_names_the_phone_that_is_connected(self):
        answer = self.phone
        # The moto g does not say which apps are in use: a plan for it ends before it starts, and such a plan has no report.
        self.phone = lambda serial, bare: ((1, "", "error: closed") if serial == "ZY22ABCDEF" and bare.startswith("shell echo @0")
                                           else answer(serial, bare))
        # A scan of the Pixel, or a change on it. Then the wizard: the moto g. After the change, Tier 1 for the moto g as well.
        for on_the_pixel, on_the_moto in ((("1",), ()), (("3", "d", "y", "n"), ("3", "d"))):
            self.devices = [PIXEL, MOTO]
            run = self.report_of(("1", *on_the_pixel, "c", "2", *on_the_moto))
            self.assertEqual((run["report"], run["device"]["serial"], run["device"]["model"]), (None, "ZY22ABCDEF", "moto g"), on_the_pixel)


class TestNamedPhone(ConnectionCase):
    """B3: --serial, or $ANDROID_SERIAL, names the device that adb lists under exactly that name, whatever its transport."""

    PAIRED = "adb-R58M12345-AbCdEf._adb-tls-connect._tcp"  # as adb lists a phone that was paired by QR code: no address, and not on USB
    MOTO_SAYS = "  [OK] Connected: motorola moto g (Android 14, SDK 34)\n"

    def attach(self, name, state="device"):
        """A moto g that adb lists under `name`, beside the Pixel on the cable."""
        self.devices = [PIXEL, f"{name} {state} product:lake model:moto_g device:lake transport_id:7"]
        self.props[name] = {"ro.product.manufacturer": "motorola", "ro.product.model": "moto g"}

    def scan(self, *argv):
        """A scan without a terminal. Returns the exit code, stdout, stderr and the serials that a command was sent to."""
        code, out, err = self.run_main(*argv, "--scan", tty=False)
        return code, out, err, {c.split()[1] for c in self.commands if c.startswith("-s ")}

    def test_a_phone_paired_by_qr_code_is_reached_under_the_name_adb_lists(self):
        self.attach(self.PAIRED)
        code, out, err, asked = self.scan("--serial", self.PAIRED)
        self.assertEqual((code, err), (0, ""))  # it was "USB device with serial '...' was not found."
        self.assertIn(self.MOTO_SAYS, out)
        self.assertIn(f"-s {self.PAIRED} shell pm list packages --user 0", self.commands)  # the scan ran there
        self.assertEqual(asked, {self.PAIRED})

    def test_an_emulator_is_reached_under_its_name(self):
        self.attach("emulator-5554")
        code, out, err, asked = self.scan("--serial", "emulator-5554")
        self.assertEqual((code, err, asked), (0, "", {"emulator-5554"}))
        self.assertIn(self.MOTO_SAYS, out)

    def test_a_phone_on_the_cable_is_reached_by_its_serial_and_no_other_phone_is_asked_anything(self):
        self.attach("ZY22ABCDEF")
        code, out, err, asked = self.scan("--serial", "ZY22ABCDEF")
        self.assertEqual((code, err, asked), (0, "", {"ZY22ABCDEF"}))  # nothing went to the Pixel, which the run did not name
        self.assertIn(self.MOTO_SAYS, out)

    def test_an_address_that_adb_lists_as_ready_is_taken_from_the_list(self):
        self.attach("192.168.1.5:5555")
        code, out, err, asked = self.scan("--serial", "192.168.1.5:5555")
        self.assertEqual((code, err, asked), (0, "", {"192.168.1.5:5555"}))
        self.assertIn(self.MOTO_SAYS, out)
        self.assertEqual([c for c in self.commands if c.startswith("connect")], [])  # adb is connected to it: nothing to connect to

    def test_the_name_can_come_from_the_environment(self):
        self.attach(self.PAIRED)
        with patch.dict(os.environ, {"ANDROID_SERIAL": self.PAIRED}):
            code, out, err, asked = self.scan()
        self.assertEqual((code, err, asked), (0, "", {self.PAIRED}))
        self.assertIn(self.MOTO_SAYS, out)

    def test_a_name_that_adb_does_not_list_ends_with_the_message_it_had(self):
        for name in ("ZY22ABCDEF", self.PAIRED):
            self.commands.clear()
            code, _out, err, asked = self.scan("--serial", name)  # only the Pixel is attached
            self.assertEqual((code, asked), (1, set()), name)
            self.assertEqual(err, f"  [ERR] Failed to connect to specified device '{name}': USB device with serial '{name}' was not found.\n")

    def test_a_named_phone_that_is_not_authorized_yet_is_still_waited_for(self):
        self.attach("ZY22ABCDEF", state="unauthorized")
        listed = self.phone

        def accepting_phone(serial, bare):  # the user accepts "Allow USB debugging?" while the tool asks adb for the third time
            if bare == "devices -l" and self.commands.count("devices -l") == 3:
                self.attach("ZY22ABCDEF")
            return listed(serial, bare)

        self.phone = accepting_phone
        code, out, err, asked = self.scan("--serial", "ZY22ABCDEF")
        self.assertEqual((code, err, asked), (0, "", {"ZY22ABCDEF"}))
        self.assertIn(self.MOTO_SAYS, out)


if __name__ == "__main__":
    unittest.main()
