#!/usr/bin/env python3
"""
AI-Phone-Debloater — Picker tests (no terminal needed: keys and screen are faked)
"""

import io
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

TEST_DIR = Path(__file__).resolve().parent
CLI_SRC = TEST_DIR.parent / "src"
if str(CLI_SRC) not in sys.path:
    sys.path.insert(0, str(CLI_SRC))

import picker as pk

GROUPS = (pk.Group("Tier 1 - Safe", "1"), pk.Group("Tier 2 - Advanced", "2"), pk.Group("No rule"))
# Sorted by group, then name: 1 com.a.one, 2 com.c.three (Tier 1), 3 com.b.two (Tier 2), 4 com.z.norule (search only)
ROWS = (pk.Row("com.b.two", 1, "Wallet"), pk.Row("com.a.one", 0, "Store"), pk.Row("com.c.three", 0),
        pk.Row("com.z.norule", 2, listed=False))


class FakeKeys:
    """Stands in for a key reader: hands out the given keys, then reports the end of input."""

    def __init__(self, *keys):
        self.keys = list(keys)

    def read(self):
        if not self.keys:
            raise EOFError
        return self.keys.pop(0)


class TestParseSelection(unittest.TestCase):
    def test_numbers_and_ranges(self):
        self.assertEqual(pk.parse_selection("1, 3 5-7", 9), [0, 2, 4, 5, 6])
        self.assertEqual(pk.parse_selection("2,2", 9), [1])
        self.assertEqual(pk.parse_selection("", 9), [])

    def test_bad_tokens_are_named(self):
        for bad in ("0", "10", "4-2", "x", "1-"):
            with self.assertRaises(ValueError) as ctx:
                pk.parse_selection(f"1 {bad}", 9)
            self.assertIn(f"'{bad}'", str(ctx.exception))


class TestChecklist(unittest.TestCase):
    def setUp(self):
        self.list = pk.Checklist(ROWS, GROUPS)

    def test_rows_are_sorted_by_group_then_name(self):
        self.assertEqual([r.name for r in self.list.rows], ["com.a.one", "com.c.three", "com.b.two", "com.z.norule"])
        self.assertEqual(self.list.view, [0, 1, 2])  # the unlisted row is not shown

    def test_toggle_selects_then_clears_when_all_are_selected(self):
        self.list.toggle([0])
        self.list.toggle([0, 1])  # partly selected: select both
        self.assertEqual(self.list.names(), ["com.a.one", "com.c.three"])
        self.list.toggle([0, 1])
        self.assertEqual(self.list.names(), [])

    def test_toggle_group_uses_the_group_key(self):
        self.assertTrue(self.list.toggle_group("1"))
        self.assertEqual(self.list.names(), ["com.a.one", "com.c.three"])
        self.assertFalse(self.list.toggle_group("9"))
        self.assertEqual(self.list.group_keys(), ["1", "2"])

    def test_toggle_group_never_touches_a_row_that_is_not_shown(self):
        self.list.view = self.list.matches("three")
        self.assertTrue(self.list.toggle_group("1"))
        self.assertEqual(self.list.names(), ["com.c.three"])  # com.a.one is Tier 1 too, but filtered out
        self.assertFalse(self.list.toggle_group("2"))  # no Tier 2 row on screen

    def test_selected_search_only_row_stays_in_the_default_view(self):
        self.list.toggle(self.list.matches("norule"))
        self.assertEqual(self.list.matches(""), [0, 1, 2, 3])
        self.list.toggle([3])
        self.assertEqual(self.list.matches(""), [0, 1, 2])

    def test_search_reaches_unlisted_rows_and_notes(self):
        self.assertEqual(self.list.matches("NORULE"), [3])
        self.assertEqual(self.list.matches("wallet"), [2])
        self.assertEqual(self.list.matches("  "), [0, 1, 2])
        self.assertEqual(self.list.matches("absent"), [])

    def test_search_reads_the_description_too(self):
        rows = [pk.Row("com.a", 0, "Store", detail="Shows adverts on the lock screen."), pk.Row("com.b", 0)]
        self.assertEqual(pk.Checklist(rows, GROUPS).matches("lock screen"), [0])

    def test_all_and_none_act_on_the_rows_shown(self):
        self.list.select_shown()
        self.list.view = self.list.matches("wallet")
        self.list.clear_shown()
        self.assertEqual(self.list.names(), ["com.a.one", "com.c.three"])

    def test_preselection_and_unknown_group(self):
        self.assertEqual(pk.Checklist(ROWS, GROUPS, selected=["com.b.two", "com.not.there"]).names(), ["com.b.two"])
        with self.assertRaises(ValueError):
            pk.Checklist([pk.Row("com.a", 5)], GROUPS)


class TestKeyDecoding(unittest.TestCase):
    def test_arrows_and_navigation_keys(self):
        self.assertEqual(pk.decode_keys("\x1b[A\x1b[B\x1bOA\x1bOB"), ["up", "down", "up", "down"])
        self.assertEqual(pk.decode_keys("\x1b[5~\x1b[6~\x1b[H\x1b[F\x1b[1~\x1b[4~"), ["pgup", "pgdn", "home", "end", "home", "end"])
        self.assertEqual(pk.decode_keys("\x1b[1;5B"), ["down"])  # Ctrl+Down is still Down

    def test_text_and_control_keys(self):
        self.assertEqual(pk.decode_keys("a /\r\n\x7f\x08"), ["a", " ", "/", "enter", "enter", "backspace", "backspace"])
        self.assertEqual(pk.decode_keys("é"), ["é"])
        self.assertEqual(pk.decode_keys("\x03\x04"), ["interrupt", "esc"])
        self.assertEqual(pk.decode_keys("\t\x00\x1a\x1c"), [])  # Tab, NUL, Ctrl+Z, Ctrl+\\: not used

    def test_escape_alone_cancels_but_alt_keys_and_unknown_sequences_do_not(self):
        self.assertEqual(pk.decode_keys("\x1b"), ["esc"])
        self.assertEqual(pk.decode_keys("\x1bq"), [])  # Alt+q
        self.assertEqual(pk.decode_keys("\x1b[200~x\x1b[I"), ["x"])  # bracketed paste start, focus event

    def test_unfinished_escape_sequences_are_recognised(self):
        for text in ("\x1b", "x\x1b[", "\x1b[1;5", "\x1b[B\x1bO"):
            self.assertTrue(pk._UNFINISHED_ESCAPE_RE.search(text), repr(text))
        for text in ("", "x", "\x1b[B", "\x1b[5~", "\x1bOA", "\x1bq"):
            self.assertFalse(pk._UNFINISHED_ESCAPE_RE.search(text), repr(text))

    def make_reader(self, *chunks):
        """A POSIX reader that gets these chunks from its terminal, one per read."""
        reader = pk._PosixKeys.__new__(pk._PosixKeys)
        reader.fd, reader.pending = 0, []
        parts = iter(chunks)
        reader._read_text = lambda: next(parts)
        return reader

    def test_escape_sequence_cut_between_two_reads_is_one_key(self):
        # A burst of keys cut at the read size used to end on a lone ESC (cancel) or leave a stray "1"
        # (which toggles Tier 1). The reader joins the parts before it decodes them.
        reader = self.make_reader("\x1b[B\x1b", "[B\x1b[1;", "5B1", "x")
        with patch("select.select", return_value=([0], [], [])):
            self.assertEqual([reader.read() for _ in range(5)], ["down", "down", "down", "1", "x"])

    def test_escape_key_is_esc_when_nothing_follows(self):
        reader = self.make_reader("\x1b", "x")
        with patch("select.select", return_value=([], [], [])):
            self.assertEqual([reader.read(), reader.read()], ["esc", "x"])

    def test_windows_keys(self):
        self.assertEqual([pk.windows_key("\xe0", code) for code in "HPGOIQ"], ["up", "down", "home", "end", "pgup", "pgdn"])
        self.assertEqual(pk.windows_key("\x00", "H"), "up")
        self.assertEqual(pk.windows_key("\xe0", "S"), "")  # Delete: not used
        self.assertEqual([pk.windows_key(ch) for ch in "\r\x1b\x08\x03 a"], ["enter", "esc", "backspace", "interrupt", " ", "a"])
        self.assertEqual(pk.windows_key("\x01"), "")

    def test_windows_reader_reads_the_scan_code_after_a_prefix(self):
        reader = pk._WindowsKeys()
        typed = iter(["\xe0", "P", "\x00", "I", "\xe0", "S", "\x01", "x"])  # Down, PgUp, Delete and Ctrl+A (unused), "x"
        reader._getwch = lambda: next(typed)
        self.assertEqual([reader.read() for _ in range(3)], ["down", "pgup", "x"])

    @unittest.skipUnless(os.name == "posix", "needs a POSIX pseudo-terminal")
    def test_posix_reader_reads_keys_and_restores_the_terminal(self):
        import signal
        import termios
        master, slave = os.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        # Compare the flags the reader changes; a platform may set others (macOS: PENDIN) when ICANON comes back.
        flags = termios.ICANON | termios.ECHO
        before = termios.tcgetattr(slave)
        handler = signal.getsignal(signal.SIGTERM)
        stream = type("Stream", (), {"fileno": staticmethod(lambda: slave)})()
        with pk._PosixKeys(stream) as keys:
            inside = termios.tcgetattr(slave)
            self.assertFalse(inside[3] & flags)  # key by key, no echo
            off = bytes([os.fpathconf(slave, "PC_VDISABLE")])
            self.assertEqual((inside[6][termios.VSUSP], inside[6][termios.VQUIT]), (off, off))  # no Ctrl+Z, no Ctrl+\\
            self.assertIs(signal.getsignal(signal.SIGTERM), pk._exit_on_signal)
            os.write(master, b"\x1b[B x\r")
            self.assertEqual([keys.read() for _ in range(4)], ["down", " ", "x", "enter"])
        after = termios.tcgetattr(slave)
        self.assertEqual(after[3] & flags, before[3] & flags)
        self.assertEqual((after[6][termios.VSUSP], after[6][termios.VQUIT]), (before[6][termios.VSUSP], before[6][termios.VQUIT]))
        self.assertIs(signal.getsignal(signal.SIGTERM), handler)

    @unittest.skipUnless(os.name == "posix", "needs a POSIX pseudo-terminal")
    def test_terminal_is_restored_when_a_signal_ends_the_process(self):
        import termios
        master, slave = os.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        stream = type("Stream", (), {"fileno": staticmethod(lambda: slave)})()
        with self.assertRaises(SystemExit) as ctx, pk._PosixKeys(stream):
            pk._exit_on_signal(15, None)  # what the SIGTERM handler does while the picker is up
        self.assertEqual(ctx.exception.code, 143)
        self.assertTrue(termios.tcgetattr(slave)[3] & termios.ICANON)

    @unittest.skipUnless(os.name == "posix", "needs a POSIX file descriptor")
    def test_posix_reader_refuses_a_stream_that_is_not_a_terminal(self):
        with open(os.devnull) as stream, self.assertRaises(pk.KeyModeUnavailable), pk._PosixKeys(stream):
            pass


class TestKeyUI(unittest.TestCase):
    def make(self, rows=ROWS, **kwargs):
        return pk.KeyUI(pk.Checklist(rows, GROUPS, **kwargs), "Pick", pk._Style(False))

    def press(self, ui, *keys):
        return [ui.handle(key) for key in keys][-1]

    def test_move_toggle_and_finish(self):
        ui = self.make()
        self.assertEqual(self.press(ui, " ", "down", "down", "x", "enter"), ui.DONE)
        self.assertEqual(ui.list.names(), ["com.a.one", "com.b.two"])

    def test_cursor_stays_inside_the_list(self):
        ui = self.make()
        self.press(ui, "up", "pgup", "home")
        self.assertEqual(ui.cursor, 0)
        self.press(ui, "end", "down", "pgdn", "j")
        self.assertEqual(ui.cursor, 2)
        self.press(ui, "k")
        self.assertEqual(ui.cursor, 1)

    def test_group_all_and_none_keys(self):
        ui = self.make()
        self.press(ui, "1")
        self.assertEqual(ui.list.names(), ["com.a.one", "com.c.three"])
        self.press(ui, "a", "1")
        self.assertEqual(ui.list.names(), ["com.b.two"])
        self.press(ui, "n", "7")  # no group has key 7
        self.assertEqual(ui.list.names(), [])

    def test_search_filters_while_typing_and_keeps_the_selection(self):
        ui = self.make()
        self.press(ui, " ", "/", "n", "o", "r", "u")
        self.assertTrue(ui.typing)
        self.assertEqual([ui.list.rows[i].name for i in ui.list.view], ["com.z.norule"])
        self.press(ui, "enter", " ")  # Enter keeps the filter; Space toggles the row found
        self.assertEqual(ui.list.names(), ["com.a.one", "com.z.norule"])
        self.assertIsNone(ui.handle("esc"))  # the first Esc clears the filter
        self.assertEqual((ui.query, ui.list.view), ("", [0, 1, 2, 3]))  # the ticked search-only row stays on screen
        self.assertIn("com.z.norule", "\n".join(ui.frame(80, 24)))
        self.assertEqual(ui.handle("esc"), ui.CANCEL)

    def test_group_key_acts_on_the_filtered_rows_only(self):
        ui = self.make()
        self.press(ui, "/", "t", "h", "r", "e", "e", "enter", "1", "esc")
        self.assertEqual(ui.list.names(), ["com.c.three"])

    def test_typing_takes_letters_that_are_commands_elsewhere(self):
        ui = self.make()
        self.press(ui, "/", "q", "a", " ", "1")
        self.assertEqual((ui.query, ui.list.names()), ("qa 1", []))
        self.press(ui, "backspace", "backspace", "backspace", "backspace")
        self.assertTrue(ui.typing)
        self.press(ui, "backspace")  # nothing left to delete: leave the search
        self.assertFalse(ui.typing)

    def test_no_match_shows_a_message_and_ignores_toggle(self):
        ui = self.make()
        self.press(ui, "/", "z", "z", "z", "enter", " ")
        self.assertIn("No package matches.", "\n".join(ui.frame(80, 24)))
        self.assertEqual(ui.list.names(), [])

    def test_cancel_and_interrupt(self):
        self.assertEqual(self.make().handle("q"), pk.KeyUI.CANCEL)
        with self.assertRaises(KeyboardInterrupt):
            self.make().handle("interrupt")

    def test_frame_fits_the_terminal(self):
        rows = [pk.Row(f"com.vendor.application.number{i:03d}", i % 2, "A long description of the package " * 4,
                       detail="What this package does, told at length. " * 5) for i in range(60)]
        ui = self.make(rows)
        # The last three: tall enough for the description lines, too narrow for a single word of them.
        for columns, lines in ((80, 24), (40, 10), (200, 50), (10, 3), (5, 1), (12, 6), (30, 8), (1, 1), (3, 30), (2, 40), (1, 30)):
            for key in ("down", "/", "z"):  # the list, then the search box, then "No package matches."
                frame = ui.frame(columns, lines)
                self.assertLessEqual(len(frame), lines, (columns, lines))
                self.assertTrue(all(len(line) < max(columns, 2) for line in frame), (columns, lines, frame))
                ui.handle(key)
            self.press(ui, "esc")

    def test_tiny_terminal_keeps_the_cursor_row(self):
        ui = self.make([pk.Row(f"com.app{i:02d}", 0) for i in range(30)])
        for lines in (1, 2, 3, 4, 5, 6):
            for step in ("down", "down", "end", "home"):
                ui.handle(step)
                self.assertEqual(sum(line.startswith("> ") for line in ui.frame(40, lines)), 1, (lines, step))

    def test_scrolling_keeps_the_cursor_on_screen(self):
        rows = [pk.Row(f"com.app{i:02d}", i % 2) for i in range(40)]
        ui = self.make(rows)
        for step in ["down"] * 39 + ["up"] * 39:
            ui.handle(step)
            frame = ui.frame(80, 12)
            self.assertEqual(sum(line.startswith("> ") for line in frame), 1, step)
        self.assertIn("Tier 1 - Safe", "\n".join(ui.frame(80, 12)))  # back at the top: the heading is back too

    def test_heading_returns_with_the_first_row_of_a_group(self):
        rows = [pk.Row(f"com.app{i:02d}", i // 20) for i in range(40)]
        ui = self.make(rows)
        self.press(ui, "end", *["up"] * 19)  # up to the first Tier 2 row
        self.assertEqual(ui.cursor, 20)
        self.assertIn("Tier 2 - Advanced", "\n".join(ui.frame(80, 12)))

    def test_description_of_the_highlighted_row_sits_above_the_help(self):
        long = "Turning this off stops contactless payment. " * 8
        ui = self.make([pk.Row("com.a", 0, detail="Shows adverts."), pk.Row("com.b", 0, detail=long), pk.Row("com.c", 0)])
        frame = ui.frame(120, 20)  # wide enough for the help to be one line, the last one
        self.assertEqual(frame[-3:-1], ["Shows adverts.", ""])
        ui.handle("down")
        frame = ui.frame(120, 20)
        self.assertTrue(frame[-3].startswith("Turning this off stops contactless payment."))
        self.assertTrue(frame[-2].endswith("..."))  # more text than the two lines hold
        ui.handle("down")
        frame = ui.frame(120, 20)
        self.assertEqual((frame[-3:-1], len(frame)), (["", ""], 20))  # no description: the lines stay, so nothing jumps
        self.assertFalse(self.make().list.has_detail)  # no row has a description: no lines are kept for one

    def test_status_line(self):
        ui = self.make()
        self.press(ui, " ", "down")
        self.assertEqual(ui.frame(80, 24)[1], "1 selected   row 2 of 3")
        self.press(ui, "/", "w")
        self.assertIn("Search: w_", ui.frame(80, 24)[1])

    def test_control_characters_never_reach_the_terminal(self):
        ui = self.make([pk.Row("com.a", 0, "bad\x1b[2Jnote\r\n")])
        self.assertNotIn("\x1b", "\n".join(ui.frame(80, 24)))

    def test_loop_draws_on_the_alternate_screen_and_returns_the_names(self):
        out = io.StringIO()
        with pk._Screen(out) as screen:
            chosen = self.make().loop(FakeKeys(" ", "enter"), screen, size=lambda: (80, 24))
        self.assertEqual(chosen, ["com.a.one"])
        text = out.getvalue()
        self.assertTrue(text.startswith("\033[?1049h\033[?25l"))
        self.assertTrue(text.endswith("\033[?25h\033[?1049l"))
        self.assertIn("com.a.one", text)

    def test_loop_cancels_on_q_and_on_end_of_input(self):
        screen = pk._Screen(io.StringIO())
        self.assertIsNone(self.make().loop(FakeKeys(" ", "q"), screen, size=lambda: (80, 24)))
        self.assertIsNone(self.make().loop(FakeKeys(" "), screen, size=lambda: (80, 24)))

    def test_screen_is_restored_when_the_loop_raises(self):
        out = io.StringIO()
        with self.assertRaises(KeyboardInterrupt), pk._Screen(out) as screen:
            self.make().loop(FakeKeys("interrupt"), screen, size=lambda: (80, 24))
        self.assertTrue(out.getvalue().endswith("\033[?25h\033[?1049l"))


class TestKeyModeChoice(unittest.TestCase):
    def test_environment_asks_for_line_mode(self):
        tty = type("Tty", (), {"isatty": lambda self: True})()
        with patch.dict(os.environ, {pk.PICKER_ENV: "LINE"}):
            self.assertFalse(pk.key_mode_available(tty, tty))

    def test_pipes_and_closed_streams_use_line_mode(self):
        with patch.dict(os.environ, {pk.PICKER_ENV: ""}):
            self.assertFalse(pk.key_mode_available(io.StringIO(), io.StringIO()))
            closed = io.StringIO()
            closed.close()
            self.assertFalse(pk.key_mode_available(closed, closed))

    @unittest.skipIf(sys.platform == "win32", "TERM is a Unix convention")
    def test_dumb_terminal_uses_line_mode(self):
        tty = type("Tty", (), {"isatty": lambda self: True})()
        with patch.dict(os.environ, {pk.PICKER_ENV: "", "TERM": "dumb"}):
            self.assertFalse(pk.key_mode_available(tty, tty))
        with patch.dict(os.environ, {pk.PICKER_ENV: "", "TERM": "xterm-256color"}):
            self.assertTrue(pk.key_mode_available(tty, tty))


class TestLineMode(unittest.TestCase):
    def pick(self, *answers, rows=ROWS, title="Pick", **kwargs):
        with patch.dict(os.environ, {pk.PICKER_ENV: "line"}), patch("builtins.input", side_effect=list(answers)), \
                patch("sys.stdout", io.StringIO()) as out:
            chosen = pk.Picker(rows, title, GROUPS, **kwargs).run()
        return chosen, out.getvalue()

    def test_numbers_ranges_and_groups(self):
        self.assertEqual(self.pick("1,3", "")[0], ["com.a.one", "com.b.two"])
        self.assertEqual(self.pick("1-3", "2", "")[0], ["com.a.one", "com.b.two"])
        self.assertEqual(self.pick("g1", "")[0], ["com.a.one", "com.c.three"])
        self.assertEqual(self.pick("1", "g1", "g1", "")[0], [])  # partly selected group: select all, then clear

    def test_all_and_none_apply_to_the_rows_shown(self):
        self.assertEqual(self.pick("a", "")[0], ["com.a.one", "com.c.three", "com.b.two"])
        self.assertEqual(self.pick("a", "/wallet", "n", "")[0], ["com.a.one", "com.c.three"])
        self.assertEqual(self.pick("/three", "g1", "")[0], ["com.c.three"])  # a group key too
        chosen, out = self.pick("/norule", "4", "l", "")
        self.assertEqual((chosen, out.count("com.z.norule")), (["com.z.norule"], 2))  # ticked: now part of the list

    def test_package_without_rule_is_found_by_search_only(self):
        chosen, out = self.pick("/norule", "a", "")
        self.assertEqual(chosen, ["com.z.norule"])
        self.assertEqual(out.count("com.z.norule"), 1)  # absent from the first listing

    def test_list_is_printed_once_and_toggles_print_one_line(self):
        _chosen, out = self.pick("1", "2", "3", "")
        self.assertEqual(out.count("com.a.one"), 1)
        self.assertEqual(out.count(" selected"), 4)  # under the list, then once per toggle

    def test_bad_input_is_explained_and_changes_nothing(self):
        chosen, out = self.pick("9", "bogus", "g7", "/zzz", "/", "")
        self.assertEqual(chosen, [])
        for message in ("'9' is outside 1-4", "'bogus' is not a number or a range", "No group g7", "No package matches 'zzz'"):
            self.assertIn(message, out)

    def test_cancel_end_of_input_and_interrupt(self):
        self.assertIsNone(self.pick("1", "q")[0])
        with patch.dict(os.environ, {pk.PICKER_ENV: "line"}), patch("sys.stdout", io.StringIO()):
            for error in (EOFError, KeyboardInterrupt):
                with patch("builtins.input", side_effect=error):
                    self.assertIsNone(pk.Picker(ROWS, "Pick", GROUPS).run())

    def test_preselection_selection_view_and_help(self):
        self.assertEqual(self.pick("", selected=["com.b.two"])[0], ["com.b.two"])
        chosen, out = self.pick("3", "s", "n", "?", "l", "")
        self.assertEqual(chosen, [])  # "s" shows the selection, so "n" clears it
        self.assertEqual(out.count("this help"), 2)
        self.assertIn("g1 g2", out)

    def test_describe_command_prints_one_description(self):
        rows = [pk.Row("com.a", 0, detail="Shows adverts."), pk.Row("com.b", 0)]
        chosen, out = self.pick("i 1", "i2", "i 9", "i 0", "", rows=rows)
        self.assertEqual(chosen, [])
        for line in ("  com.a: Shows adverts.", "  com.b: no description", "  No row 9.", "  No row 0.", "i 3      describe row 3"):
            self.assertIn(line, out)
        self.assertNotIn("describe row", self.pick("")[1])  # offered only when a row has a description

    def test_empty_list_returns_at_once(self):
        self.assertEqual(self.pick(rows=())[0], [])

    def test_control_characters_never_reach_the_terminal(self):
        # A row's note comes from a rule file, and the title names a phone or a snapshot file.
        _chosen, out = self.pick("", rows=[pk.Row("com.a", 0, "bad\x1b[2Jnote")], title="Pick - SM\x1b]0;owned\x07-1")
        self.assertIn("Pick - SM?]0;owned?-1", out)
        self.assertFalse(set("\x1b\x07") & set(out))

    def test_falls_back_to_line_mode_when_the_terminal_refuses_key_mode(self):
        with patch.object(pk, "key_mode_available", return_value=True), \
                patch.object(pk.Picker, "_run_keys", side_effect=pk.KeyModeUnavailable("no")), \
                patch("builtins.input", side_effect=["1", ""]), patch("sys.stdout", io.StringIO()):
            self.assertEqual(pk.Picker(ROWS, "Pick", GROUPS).run(), ["com.a.one"])


if __name__ == "__main__":
    unittest.main()
