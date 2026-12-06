"""
AI-Phone-Debloater — What the CLI makes of adb's answers about the connection (no device, no network)

The engine, the connection layer and the bridge all start adb through subprocess.run. Here a fake
stands in for it: every command line is recorded and answered as adb and a phone would.
"""

import io
import itertools
import os
import subprocess
import sys
import tempfile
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
    "usb": (0, "restarting in USB mode\n", ""),
    "mdns check": MDNS_UP,
    "mdns services": (0, "List of discovered mdns services\n", ""),
}
PROPS = {"ro.product.manufacturer": "Google", "ro.product.model": "Pixel 8",
         "ro.build.version.release": "14", "ro.build.version.sdk": "34"}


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
            return 0, (self.hardware.get(serial, serial) if prop == "ro.serialno" else PROPS.get(prop, "")) + "\n", ""
        if bare.startswith("connect "):  # the phone answers there, and adb lists it from now on
            endpoint = bare.split()[1]
            self.devices.append(f"{endpoint}      device product:shiba model:Pixel_8 device:shiba transport_id:6")
            return 0, f"connected to {endpoint}\n", ""
        return ADB_SAYS.get(bare, (0, "", ""))

    def fake_probe(self, ip, port, _timeout):
        """Stands in for the TCP connection of the sweep: nothing is opened."""
        self.probes.append(ip)
        return f"{ip}:{port}" if ip in self.listening else None

    def typing(self, answers, tty):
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
        stdin.isatty.return_value = tty
        return (patch("builtins.input", fake_input), patch("sys.stdin", stdin),
                patch.object(eng.DebloatEngine, "_tty", staticmethod(lambda: tty)))

    def run_main(self, *argv, answers=(), tty=True):
        """Exit code, stdout and stderr of main() for a command line, on the fake adb."""
        keyboard, stdin, terminal = self.typing(answers, tty)
        with keyboard, stdin, terminal, patch("sys.stdout", io.StringIO()) as out, patch("sys.stderr", io.StringIO()) as err:
            code = eng.main(["--adb-path", str(self.adb_file), *argv])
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
    """K2: a switch to Wi-Fi that fails takes `adb tcpip 5555` back, and both outcomes say how the phone is left."""

    ROUTE = (0, "192.168.1.0/24 dev wlan0 proto kernel scope link src 192.168.1.20\n", "")
    NO_ADDRESS = "Could not automatically detect the phone's Wi-Fi IP address. Check Wi-Fi settings on the phone or use mDNS discovery."
    USB_AGAIN = "The phone is back in USB mode."
    STILL_TCP = ('The phone could not be put back in USB mode: it accepts adb on TCP port 5555 until it restarts. '
                 '"adb usb" or a restart of the phone ends that.')

    def setUp(self):
        super().setUp()
        self.hardware["192.168.1.20:5555"] = "R58M12ABCDE"  # the same phone, reached over Wi-Fi

    def switch_commands(self):
        """The adb commands from `tcpip` on, in the order they were sent."""
        return self.commands[self.commands.index("-s R58M12ABCDE tcpip 5555"):]

    def test_a_failed_switch_puts_the_phone_back_in_usb_mode_and_says_so(self):
        code, _out, err = self.run_main("--switch-transport", "wireless")  # this phone reports no Wi-Fi address
        self.assertEqual(code, 1)
        self.assertEqual(self.switch_commands(), [
            "-s R58M12ABCDE tcpip 5555", "-s R58M12ABCDE shell ip route",
            "-s R58M12ABCDE shell getprop dhcp.wlan0.ipaddress", "mdns services", "-s R58M12ABCDE usb"])
        self.assertEqual(err, f"  [ERR] {self.NO_ADDRESS} {self.USB_AGAIN}\n")

    def test_when_usb_mode_cannot_be_restored_the_error_says_that_tcp_stays_open(self):
        self.answers["shell ip route"] = self.ROUTE
        self.answers["connect 192.168.1.20:5555"] = (0, "failed to connect to '192.168.1.20:5555': Connection refused\n", "")
        self.answers["usb"] = (1, "", "error: device 'R58M12ABCDE' not found\n")
        code, _out, err = self.run_main("--switch-transport", "wireless")
        self.assertEqual(code, 1)
        self.assertEqual(self.switch_commands(), [
            "-s R58M12ABCDE tcpip 5555", "-s R58M12ABCDE shell ip route", "connect 192.168.1.20:5555", "-s R58M12ABCDE usb"])
        self.assertEqual(err, "  [ERR] Wireless connection failed: failed to connect to '192.168.1.20:5555': Connection refused. "
                              f"{self.STILL_TCP}\n")

    def test_a_phone_that_did_not_take_tcpip_is_not_sent_usb_and_the_error_claims_nothing(self):
        self.answers["tcpip 5555"] = (1, "", "error: device 'R58M12ABCDE' not found\n")
        code, _out, err = self.run_main("--switch-transport", "wireless")
        self.assertEqual(code, 1)
        self.assertEqual([c for c in self.commands if c.endswith(" usb")], [])
        self.assertEqual(err, f"  [ERR] {self.NO_ADDRESS}\n")

    def test_a_tcpip_command_that_adb_did_not_answer_is_taken_back_too(self):
        self.answers["tcpip 5555"] = subprocess.TimeoutExpired(["adb", "tcpip", "5555"], 15)  # the phone may have taken it
        for usb, note in ((ADB_SAYS["usb"], self.USB_AGAIN),
                          ((1, "", "error: closed\n"), self.STILL_TCP.replace("it accepts", "it may accept"))):
            self.commands.clear()
            self.answers["usb"] = usb
            code, _out, err = self.run_main("--switch-transport", "wireless")
            self.assertEqual(code, 1)
            self.assertEqual(self.switch_commands(), ["-s R58M12ABCDE tcpip 5555", "-s R58M12ABCDE usb"])
            self.assertTrue(err.startswith("  [ERR] command timed out after 15.0s: "), err)
            self.assertTrue(err.endswith(f" -s R58M12ABCDE tcpip 5555. {note}\n"), err)

    def test_a_clean_up_that_fails_never_replaces_the_error_of_the_switch(self):
        for failure in (subprocess.TimeoutExpired(["adb", "usb"], 15), OSError("adb is gone"), KeyboardInterrupt(),
                        (0, "error: closed\n", "")):  # exit code 0, but adb does not say that the phone restarts
            self.answers["usb"] = failure
            code, _out, err = self.run_main("--switch-transport", "wireless")
            self.assertEqual((code, err), (1, f"  [ERR] {self.NO_ADDRESS} {self.STILL_TCP}\n"), failure)

    def test_another_phone_at_the_wifi_address_is_refused_and_usb_mode_restored(self):
        self.answers["shell ip route"] = self.ROUTE
        self.hardware["192.168.1.20:5555"] = "SOMEONE_ELSES"
        code, _out, err = self.run_main("--switch-transport", "wireless")
        self.assertEqual(code, 1)
        self.assertEqual(self.switch_commands()[-2:], ["disconnect 192.168.1.20:5555", "-s R58M12ABCDE usb"])
        self.assertEqual(err, f"  [ERR] Safety check failed: The wireless device does not match the USB phone! {self.USB_AGAIN}\n")

    def test_ctrl_c_during_the_switch_restores_usb_mode_too(self):
        for interrupted in ("tcpip 5555", "connect 192.168.1.20:5555"):  # inside `adb tcpip`, the phone may have taken it
            self.answers = {"shell ip route": self.ROUTE, interrupted: KeyboardInterrupt()}
            with self.assertLogs("rovoxia.connection.manager", "WARNING") as logs:
                code, _out, _err = self.run_main("--switch-transport", "wireless")
            self.assertEqual(code, 130, interrupted)
            self.assertEqual(self.commands[-1], "-s R58M12ABCDE usb", interrupted)
            self.assertEqual(logs.output, [f"WARNING:rovoxia.connection.manager:{self.USB_AGAIN}"], interrupted)

    def test_a_switch_that_works_says_how_long_the_phone_stays_open_on_wifi(self):
        self.answers["shell ip route"] = self.ROUTE
        code, out, err = self.run_main("--switch-transport", "wireless")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(self.switch_commands()[:3], [
            "-s R58M12ABCDE tcpip 5555", "-s R58M12ABCDE shell ip route", "connect 192.168.1.20:5555"])
        self.assertEqual([c for c in self.commands if c.endswith(" usb")], [])
        self.assertTrue(out.endswith("  [OK] Transport switched to wireless: 192.168.1.20:5555\n"
                                     "  [WARN] The phone accepts adb over Wi-Fi on TCP port 5555 until it restarts.\n"), out)

    def test_a_phone_that_is_on_wifi_already_gets_no_tcpip_and_no_such_line(self):
        self.devices = ["192.168.1.20:41234     device product:shiba model:Pixel_8 device:shiba transport_id:6"]
        code, out, err = self.run_main("--switch-transport", "wireless")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual([c for c in self.commands if "tcpip" in c or c.endswith(" usb")], [])
        self.assertNotIn("TCP port 5555", out)

    def test_the_menu_reports_a_failed_switch_in_the_same_way(self):
        code, out, err = self.run_main(answers=["s", "wireless", "0"])
        self.assertEqual(code, 0)
        self.assertEqual(self.switch_commands()[-1], "-s R58M12ABCDE usb")
        self.assertEqual(err, f"  [ERR] {self.NO_ADDRESS} {self.USB_AGAIN}\n")
        self.assertEqual(out.count("0  Exit"), 2)  # the menu came back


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
                         "mDNS discovery may be disabled or blocked by a firewall / security software.\n"):
                self.assertIn(hint, out, system)
            # Whole hints: the report also shows the path of adb, which ends in "adb.exe" when the tests run on Windows.
            for wrong in ("blocking adb.exe", "Windows Firewall", "Device Manager", "3. "):
                self.assertNotIn(wrong, out, system)

    def test_the_diagnostics_hints_keep_the_windows_tools_on_windows(self):
        out = self.diagnostics_on("Windows")
        for hint in ("or antivirus/security software is blocking adb.exe.\n",
                     "3. Verify that OEM USB drivers (Google/Samsung/etc.) are installed in Windows Device Manager.\n",
                     "mDNS discovery may be disabled or blocked by Windows Firewall / security software.\n"):
            self.assertIn(hint, out)


if __name__ == "__main__":
    unittest.main()
