"""
Checklist picker for the terminal.

One selection model (Checklist), two front ends:

* key mode  - full screen; the arrow keys move and the space bar toggles. Used on a real terminal.
* line mode - typed commands at a "pick>" prompt. Used when the terminal cannot do key mode (a pipe,
  TERM=dumb, a Windows console without VT support) or when AI_PHONE_DEBLOATER_PICKER=line asks for
  it, which also suits screen readers.

The module does not import the engine, so it can be tested and reused by itself.
"""

from __future__ import annotations

import importlib.util
import os
import re
import shutil
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

PICKER_ENV = "AI_PHONE_DEBLOATER_PICKER"
NAME_WIDTH = 48  # longer package ids are printed in full and take the space from the note


@dataclass(frozen=True)
class Group:
    """A heading in the list. `key` is the digit that toggles every listed row of the group ("" for none)."""
    label: str
    key: str = ""


@dataclass(frozen=True)
class Row:
    name: str
    group: int = 0  # index into the picker's groups
    note: str = ""
    listed: bool = True  # False: the row is reachable by search only


def parse_selection(text: str, count: int) -> list[int]:
    """'1,3 5-8' -> 0-based row indices, in the order given. ValueError names the first bad token."""
    picked: list[int] = []
    for token in re.split(r"[,\s]+", text.strip()):
        if not token:
            continue
        m = re.fullmatch(r"(\d+)(?:-(\d+))?", token)
        if not m:
            raise ValueError(f"'{token}' is not a number or a range")
        lo, hi = int(m.group(1)), int(m.group(2) or m.group(1))
        if not 1 <= lo <= hi <= count:
            raise ValueError(f"'{token}' is outside 1-{count}")
        picked.extend(range(lo - 1, hi))
    return list(dict.fromkeys(picked))


class Checklist:
    """Selection state shared by both front ends.

    Rows are sorted by group, then name. A row keeps its index for the whole session, so the
    numbers of line mode stay valid after a search.
    """

    def __init__(self, rows: Iterable[Row], groups: Sequence[Group], selected: Iterable[str] = ()):
        self.groups = tuple(groups)
        self.rows = sorted(rows, key=lambda r: (r.group, r.name))
        for row in self.rows:
            if not 0 <= row.group < len(self.groups):
                raise ValueError(f"{row.name}: group {row.group} does not exist")
        names = set(selected)
        self.selected = {i for i, r in enumerate(self.rows) if r.name in names}
        self.listed = [i for i, r in enumerate(self.rows) if r.listed]
        self.view = list(self.listed)  # the rows on screen

    def toggle(self, indices: Iterable[int]) -> None:
        """Select the rows, or clear them when every one is already selected."""
        wanted = set(indices)
        if wanted and wanted <= self.selected:
            self.selected -= wanted
        else:
            self.selected |= wanted

    def toggle_group(self, key: str) -> bool:
        """Toggle the listed rows of the group with this key. False when no row belongs to it."""
        members = [i for i in self.listed if self.groups[self.rows[i].group].key == key]
        self.toggle(members)
        return bool(members)

    def select_shown(self) -> None:
        self.selected |= set(self.view)

    def clear_shown(self) -> None:
        self.selected -= set(self.view)

    def matches(self, text: str) -> list[int]:
        """Rows whose name or note contains the text, unlisted rows included. Empty text: the listed rows."""
        text = text.strip().lower()
        if not text:
            return list(self.listed)
        return [i for i, r in enumerate(self.rows) if text in r.name.lower() or text in r.note.lower()]

    def group_keys(self) -> list[str]:
        return [g.key for g in self.groups if g.key]

    def names(self) -> list[str]:
        return [r.name for i, r in enumerate(self.rows) if i in self.selected]


class _Style:
    """SGR styling that turns into plain text when colour is off (NO_COLOR, no terminal)."""

    def __init__(self, on: bool):
        self.on = on

    def _wrap(self, text: str, code: str) -> str:
        return f"\033[{code}m{text}\033[0m" if self.on and text else text

    def bold(self, text: str) -> str: return self._wrap(text, "1")
    def dim(self, text: str) -> str: return self._wrap(text, "2")
    def green(self, text: str) -> str: return self._wrap(text, "32")
    def reverse(self, text: str) -> str: return self._wrap(text, "7")


def _safe(text: str) -> str:
    """The text with control characters replaced, so data from a phone or a file cannot drive the terminal."""
    return "".join(ch if ch.isprintable() else "?" for ch in text)


def _clip(text: str, width: int) -> str:
    """The text cut to `width` columns, ending in "..." when something was removed."""
    if len(text) <= width:
        return text
    return text[:width - 3] + "..." if width > 3 else text[:max(width, 0)]


def _pack(items: Sequence[str], width: int) -> list[str]:
    """Join the items with two spaces, starting a new line when the next item does not fit."""
    lines: list[str] = []
    for item in items:
        if lines and len(lines[-1]) + 2 + len(item) <= width:
            lines[-1] += "  " + item
        else:
            lines.append(item)
    return lines


# ---------------------------------------------------------------------------- key input

_CONTROL_KEYS = {"\r": "enter", "\n": "enter", "\x7f": "backspace", "\x08": "backspace",
                 "\x1b": "esc", "\x03": "interrupt", "\x04": "esc"}
_CSI_KEYS = {"A": "up", "B": "down", "H": "home", "F": "end", "1~": "home", "7~": "home",
             "4~": "end", "8~": "end", "5~": "pgup", "6~": "pgdn"}
_ESCAPE_RE = re.compile(r"\x1b(?:\[([0-9;]*)([A-Za-z~])|O([A-Za-z]))")
_WINDOWS_SCAN = {"H": "up", "P": "down", "G": "home", "O": "end", "I": "pgup", "Q": "pgdn"}
_WINDOWS_PREFIXES = ("\x00", "\xe0")
_STEPS = {"up": -1, "k": -1, "down": 1, "j": 1}


def decode_keys(data: bytes) -> list[str]:
    """Key names for the bytes of one terminal read.

    A key is "up", "down", "pgup", "pgdn", "home", "end", "enter", "esc", "backspace",
    "interrupt" or one printable character. Unknown escape sequences and Alt combinations are dropped.
    """
    text = data.decode("utf-8", errors="ignore")
    keys: list[str] = []
    pos = 0
    while pos < len(text):
        m = _ESCAPE_RE.match(text, pos)
        if m:
            # "1;5A" (Ctrl+Up) is still Up; "5~" keeps its number because the number is the key.
            code = m.group(3) or (m.group(1) + "~" if m.group(2) == "~" else m.group(2))
            if code in _CSI_KEYS:
                keys.append(_CSI_KEYS[code])
            pos = m.end()
            continue
        ch = text[pos]
        pos += 1
        if ch == "\x1b" and pos < len(text):
            pos += 1  # Alt+key arrives as ESC and the key: not a cancel
        elif ch in _CONTROL_KEYS:
            keys.append(_CONTROL_KEYS[ch])
        elif ch.isprintable():
            keys.append(ch)
    return keys


def windows_key(first: str, second: str = "") -> str:
    """Key name for msvcrt.getwch() output. "" when the key is not one the picker uses.

    A navigation key arrives as a "\\x00" or "\\xe0" prefix and a scan code (`second`). "\\xe0" is
    also the letter "à", which arrives with nothing after it.
    """
    if first in _WINDOWS_PREFIXES and second:
        return _WINDOWS_SCAN.get(second, "")
    if first in _CONTROL_KEYS:
        return _CONTROL_KEYS[first]
    return first if first.isprintable() else ""


class KeyModeUnavailable(Exception):
    """The terminal refused key-by-key input; the caller falls back to line mode."""


class _PosixKeys:
    """Key-by-key input from a Unix terminal. Restores the terminal mode on exit."""

    def __init__(self, stream):
        self.fd = stream.fileno()
        self.pending: list[str] = []
        self._saved = None

    def __enter__(self):
        import termios
        import tty
        try:
            self._saved = termios.tcgetattr(self.fd)
            tty.setcbreak(self.fd)  # no echo, no line buffering; Ctrl+C still raises KeyboardInterrupt
        except (termios.error, OSError) as exc:
            raise KeyModeUnavailable(str(exc)) from exc
        return self

    def __exit__(self, *exc):
        import termios
        if self._saved is not None:
            try:
                termios.tcsetattr(self.fd, termios.TCSADRAIN, self._saved)
            except (termios.error, OSError):
                pass  # the terminal is gone; there is nothing left to restore

    def read(self) -> str:
        import select
        while not self.pending:
            data = os.read(self.fd, 64)
            if not data:
                raise EOFError
            if data == b"\x1b" and select.select([self.fd], [], [], 0.05)[0]:
                data += os.read(self.fd, 64)  # an escape sequence that arrived in two parts
            self.pending = decode_keys(data)
        return self.pending.pop(0)


class _WindowsKeys:
    """Key-by-key input from a Windows console."""

    def __enter__(self):
        import msvcrt
        self._getwch = msvcrt.getwch
        self._kbhit = msvcrt.kbhit
        return self

    def __exit__(self, *exc):
        return None

    def read(self) -> str:
        while True:
            first = self._getwch()
            # The scan code of a navigation key is already waiting; a typed "à" has nothing behind it.
            second = self._getwch() if first in _WINDOWS_PREFIXES and self._kbhit() else ""
            key = windows_key(first, second)
            if key:
                return key


def _ansi_ready(stream) -> bool:
    """True when the stream obeys ANSI escape sequences; a Windows console is switched to VT mode."""
    if sys.platform != "win32":
        return os.environ.get("TERM", "") not in ("", "dumb")
    try:
        import ctypes
        import msvcrt
        kernel32 = ctypes.windll.kernel32
        handle = ctypes.c_void_p(msvcrt.get_osfhandle(stream.fileno()))
        mode = ctypes.c_uint32()
        if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        return bool(kernel32.SetConsoleMode(handle, mode.value | 0x0004))  # ENABLE_VIRTUAL_TERMINAL_PROCESSING
    except (OSError, AttributeError, ValueError):
        return False


def key_mode_available(stdin=None, stdout=None) -> bool:
    """True when the full-screen picker can run on these streams."""
    if os.environ.get(PICKER_ENV, "").strip().lower() == "line":
        return False
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    try:
        if not (stdin.isatty() and stdout.isatty()):
            return False
    except (AttributeError, ValueError):  # a replaced or closed stream
        return False
    if sys.platform != "win32" and importlib.util.find_spec("termios") is None:
        return False
    return _ansi_ready(stdout)


class _Screen:
    """The terminal's alternate screen: the picker draws there and the scrollback returns on exit."""

    def __init__(self, out):
        self.out = out

    def __enter__(self):
        self.out.write("\033[?1049h\033[?25l")  # alternate screen on, cursor hidden
        self.out.flush()
        return self

    def __exit__(self, *exc):
        self.out.write("\033[?25h\033[?1049l")
        self.out.flush()

    def draw(self, lines: Sequence[str]) -> None:
        # One write per frame: home, each line cleared to its end, then everything below cleared.
        self.out.write("\033[H" + "\033[K\n".join(lines) + "\033[K\033[J")
        self.out.flush()


def _terminal_size() -> tuple[int, int]:
    size = shutil.get_terminal_size((80, 24))
    return size.columns, size.lines


# ---------------------------------------------------------------------------- key mode

class KeyUI:
    """Full-screen front end: owns the cursor, the scroll position and the search text."""

    DONE = "done"
    CANCEL = "cancel"

    def __init__(self, checklist: Checklist, title: str, style: _Style):
        self.list = checklist
        self.title = title
        self.style = style
        self.cursor = 0  # position in checklist.view
        self.top = 0  # first body line on screen
        self.page = 10  # rows a PgUp/PgDn moves; set from the terminal height by frame()
        self.typing = False
        self.query = ""

    # -- input

    def handle(self, key: str) -> str | None:
        """Apply one key. Returns DONE or CANCEL when the picker ends, else None."""
        if key == "interrupt":
            raise KeyboardInterrupt
        if key in ("up", "down", "pgup", "pgdn", "home", "end"):
            self._move(key)
            return None
        if self.typing:
            self._type(key)
            return None
        if key == "enter":
            return self.DONE
        if key in ("q", "Q"):
            return self.CANCEL
        if key == "esc":
            if not self.query:
                return self.CANCEL
            self._search("")  # the first Esc only clears the filter
        elif key in _STEPS:
            self._move(key)
        elif key in (" ", "x"):
            if self.list.view:
                self.list.toggle([self.list.view[self.cursor]])
        elif key == "a":
            self.list.select_shown()
        elif key == "n":
            self.list.clear_shown()
        elif key == "/":
            self.typing = True
        elif key.isdigit():
            self.list.toggle_group(key)
        return None

    def _move(self, key: str) -> None:
        last = len(self.list.view) - 1
        if key == "home":
            target = 0
        elif key == "end":
            target = last
        elif key in ("pgup", "pgdn"):
            target = self.cursor + (self.page if key == "pgdn" else -self.page)
        else:
            target = self.cursor + _STEPS[key]
        self.cursor = max(0, min(target, last))

    def _type(self, key: str) -> None:
        if key == "enter":
            self.typing = False  # keep the filter, go back to the list keys
        elif key == "esc":
            self.typing = False
            self._search("")
        elif key == "backspace":
            if self.query:
                self._search(self.query[:-1])
            else:
                self.typing = False
        elif len(key) == 1:
            self._search(self.query + key)

    def _search(self, text: str) -> None:
        self.query = text
        self.list.view = self.list.matches(text)
        self.cursor = self.top = 0

    # -- output

    def _help(self) -> list[str]:
        if self.typing:
            return ["Type to filter", "Enter keep filter", "Esc clear filter", "Up/Down move"]
        keys = self.list.group_keys()
        group = [f"{keys[0]}-{keys[-1]} group" if len(keys) > 1 else f"{keys[0]} group"] if keys else []
        return ["Up/Down move", "Space toggle", "a all", "n none", *group, "/ search", "Enter done", "q cancel"]

    def _status(self) -> str:
        parts = [f"{len(self.list.selected)} selected"]
        if self.list.view:
            parts.append(f"row {self.cursor + 1} of {len(self.list.view)}")
        if self.typing:
            parts.append(f"Search: {self.query}_")
        elif self.query:
            parts.append(f"Filter: {self.query} (Esc clears)")
        return "   ".join(parts)

    def _body(self, width: int) -> tuple[list[str], int, int]:
        """Every body line for the current view, the line the cursor is on, and the line to scroll up to.

        The last value is the group heading when the cursor is on the first row of a group, so
        scrolling up brings the heading back with the row.
        """
        view = self.list.view
        if not view:
            return [self.style.dim("  No package matches.")], 0, 0
        name_w = min(max(len(self.list.rows[i].name) for i in view), NAME_WIDTH)
        lines: list[str] = []
        cursor_line = anchor = 0
        group = None
        for pos, index in enumerate(view):
            row = self.list.rows[index]
            heading = row.group != group
            if heading:
                group = row.group
                head = self.list.groups[group]
                hint = _clip(f"   {head.key} toggles the group" if head.key else "", max(width - len(head.label), 0))
                lines.append(self.style.bold(_clip(head.label, width)) + self.style.dim(hint))
            picked = index in self.list.selected
            box = "[x]" if picked else "[ ]"
            name = _clip(f"{_safe(row.name):<{name_w}}", max(width - 6, 0))  # 6: marker, box and their spaces
            note = _clip(_safe(row.note), max(width - 8 - len(name), 0))
            if pos == self.cursor:
                cursor_line = len(lines)
                anchor = cursor_line - 1 if heading else cursor_line
                lines.append(self.style.reverse(f"> {box} {name}  {note}".rstrip()))
            else:
                mark = self.style.green(box) if picked else self.style.dim(box)
                lines.append(f"  {mark} {name}  {self.style.dim(note)}".rstrip())
        return lines, cursor_line, anchor

    def frame(self, columns: int, rows: int) -> list[str]:
        """The screen content for a terminal of this size, at most `rows` lines."""
        width = max(columns - 1, 20)  # the last column stays empty so no terminal wraps the line
        help_lines = _pack(self._help(), width)
        height = max(rows - 4 - len(help_lines), 3)  # title, status and two blank lines around the body
        self.page = max(height - 1, 1)
        body, cursor_line, anchor = self._body(width)
        self.top = min(self.top, anchor)
        if cursor_line >= self.top + height:
            self.top = cursor_line - height + 1
        self.top = max(0, min(self.top, len(body) - height))
        window = body[self.top:self.top + height]
        window += [""] * (height - len(window))  # the help stays on the same line
        lines = [self.style.bold(_clip(self.title, width)), _clip(self._status(), width), "", *window, "",
                 *(self.style.dim(line) for line in help_lines)]
        return lines[:max(rows, 1)]

    def loop(self, keys, screen: _Screen, size=_terminal_size) -> list[str] | None:
        while True:
            screen.draw(self.frame(*size()))
            try:
                result = self.handle(keys.read())
            except EOFError:
                return None
            if result == self.DONE:
                return self.list.names()
            if result == self.CANCEL:
                return None


# ---------------------------------------------------------------------------- picker

class Picker:
    """Let the user tick rows of a grouped list.

    run() returns the names of the selected rows in list order, [] when nothing is selected
    and None when the user cancels.
    """

    def __init__(self, rows: Iterable[Row], title: str, groups: Sequence[Group] = (Group("Packages"),),
                 selected: Iterable[str] = (), color: bool = False):
        self.list = Checklist(rows, groups, selected)
        self.title = title
        self.style = _Style(color)

    def run(self) -> list[str] | None:
        if not self.list.rows:
            return []
        try:
            if key_mode_available():
                try:
                    return self._run_keys()
                except KeyModeUnavailable:
                    pass
            return self._run_lines()
        except KeyboardInterrupt:
            print()
            return None

    def _run_keys(self) -> list[str] | None:
        reader = _WindowsKeys() if sys.platform == "win32" else _PosixKeys(sys.stdin)
        with reader as keys, _Screen(sys.stdout) as screen:
            return KeyUI(self.list, self.title, self.style).loop(keys, screen)

    # -- line mode

    def _line_help(self) -> str:
        keys = self.list.group_keys()
        group = f"{' '.join('g' + k for k in keys):<9} toggle a group" if keys else ""
        return (f"  1,3,5-8  toggle rows     {group:<27}a / n  all / none of the rows shown\n"
                "  /text    search          l         show the list    s      show the selection\n"
                "  Enter    done            q         cancel           ?      this help")

    def _print_status(self) -> None:
        print(f"  {self.style.bold(str(len(self.list.selected)))} selected")

    def _print_rows(self, view: list[int]) -> None:
        """Print these rows under their headings and make them the rows that `a` and `n` act on."""
        self.list.view = view
        width = shutil.get_terminal_size((100, 24)).columns
        digits = len(str(len(self.list.rows)))
        name_w = min(max((len(self.list.rows[i].name) for i in view), default=0), NAME_WIDTH)
        group = None
        for index in view:
            row = self.list.rows[index]
            if row.group != group:
                group = row.group
                head = self.list.groups[group]
                print(f"\n  {self.style.bold(head.label)}{self.style.dim('  g' + head.key) if head.key else ''}")
            mark = self.style.green("[x]") if index in self.list.selected else self.style.dim("[ ]")
            note = _clip(_safe(row.note), max(width - (max(len(row.name), name_w) + digits + 12), 0))
            print(f"    {mark} {index + 1:>{digits}}  {_safe(row.name):<{name_w}}  {self.style.dim(note)}".rstrip())
        print()
        self._print_status()

    def _run_lines(self) -> list[str] | None:
        print(f"\n{self.style.bold(self.title)}")
        self._print_rows(self.list.listed)
        print(self.style.dim(self._line_help()))
        while True:
            try:
                command = input("pick> ").strip()
            except EOFError:
                return None  # no more input: nothing was confirmed
            low = command.lower()
            if not command:
                return self.list.names()
            if low == "q":
                return None
            if low == "?":
                print(self.style.dim(self._line_help()))
            elif low == "l":
                self._print_rows(self.list.listed)
            elif low == "s":
                if self.list.selected:
                    self._print_rows(sorted(self.list.selected))
                else:
                    self._print_status()
            elif command.startswith("/"):
                found = self.list.matches(command[1:]) if command[1:].strip() else []
                if found:
                    self._print_rows(found)
                else:
                    print(f"  No package matches '{command[1:].strip()}'.")
            elif self._apply(command, low):
                self._print_status()

    def _apply(self, command: str, low: str) -> bool:
        """Run a command that changes the selection. False (with a message) when it is not valid."""
        if low == "a":
            self.list.select_shown()
        elif low == "n":
            self.list.clear_shown()
        elif re.fullmatch(r"g\d", low):
            if not self.list.toggle_group(low[1]):
                print(f"  No group {low}. Enter ? for help.")
                return False
        else:
            try:
                for index in parse_selection(command, len(self.list.rows)):
                    self.list.toggle([index])
            except ValueError as exc:
                print(f"  {exc}. Enter ? for help.")
                return False
        return True
