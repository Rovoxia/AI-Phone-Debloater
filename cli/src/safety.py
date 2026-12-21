"""
What the engine and the bridge share, so both refuse the same things, read the result of a command the
same way, end a batch for the same reasons and write the same snapshot file.

No adb in here. The caller supplies the phone as functions: `shell` runs one command there and returns
(exit code, stdout, stderr); it may raise RuntimeError (adb failure, timeout). Given arguments of the
types named, nothing in here raises an error of its own: only what the caller's functions raise, and
write_snapshot the OSError of a file that cannot be written.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable, Collection, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

NOT_SYSTEM_APP = "Not a system app: an uninstall could not be undone by restore. Disable (freeze) it, or uninstall it on the phone."
NO_INSTALL_EXISTING = "This Android release cannot put an uninstalled app back (install-existing came with Android 8). Disable (freeze) it instead."
_INSTALL_EXISTING_SDK = 26  # Android 8.0: the first release whose "cmd package" has install-existing
UNINSTALL_REFUSED = "This phone does not let adb uninstall system apps (reported for Android 17). Disable (freeze) them instead."
_UNINSTALL_REFUSED_RE = re.compile(r"only root can delete system app", re.IGNORECASE)
_PM_FAILED_RE = re.compile(r"failure|error:|exception|unknown package|not installed for", re.IGNORECASE)

# The apps a phone cannot be used without. Asked from the phone, so a launcher or keyboard the user
# installed is covered as well as the stock one. No root needed for any of these.
_IN_USE_QUERIES = (
    ("home screen", "cmd package resolve-activity --brief --user {user} -a android.intent.action.MAIN -c android.intent.category.HOME"),
    ("keyboard", "settings --user {user} get secure default_input_method"),
    ("phone app", "telecom get-default-dialer"),
    ("SMS app", "settings --user {user} get secure sms_default_application"),
)
_PACKAGE_RE = re.compile(r"[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)+")
_MARKER_RE = re.compile(r"@(\d+)")
TIMESTAMP_FORMAT = "%Y%m%d_%H%M%S"  # the time in the name of a snapshot or an export file


def in_use_packages(shell: Callable[[str], tuple[int, str, str]], user: int = 0) -> dict[str, str] | None:
    """{package: role} for the home screen, keyboard, phone app and SMS app the phone uses now. One shell call.

    `user` is the Android user the queries name; int() must accept it, or ValueError or TypeError is
    raised before the phone is asked.

    None means the phone gave no usable answer, and the caller must then change nothing: `shell` raised
    RuntimeError; or its stdout lacks the last "@N" line, which the script prints after its last query
    whatever the queries do (an answer that was cut off says nothing about the roles it did not reach);
    or the answer names no app for any role, which no phone in use does, so all four queries failed.
    Any other exception from `shell` passes through.

    Every other answer is a dict with at least one app. One query that fails or prints nothing useful
    protects nothing for its role: a phone without the command, or a tablet without a phone app, can
    still be changed, and the protected list still applies. Every word a query prints that looks like a
    package ("pkg" or "pkg/component") counts: a word that is no package on this phone can never match a
    plan.
    """
    # ponytail: such a word in an error text (a Java class name, a permission) counts as an app too, so four
    # failed queries of which one prints it pass as an answer, and then only the protected list applies.
    # Counting only the names that `pm list packages` gives would close it.
    end = str(len(_IN_USE_QUERIES))  # the number of the line that ends the answer
    script = "; ".join(f"echo @{i}; {command.format(user=int(user))} 2>&1" for i, (_role, command) in enumerate(_IN_USE_QUERIES))
    try:
        _rc, out, _err = shell(f"{script}; echo @{end}")
    except RuntimeError:
        return None
    found: dict[str, str] = {}
    complete = False
    role = None
    for line in out.splitlines():
        marker = _MARKER_RE.fullmatch(line.strip())
        if marker:
            complete = complete or marker.group(1) == end
            try:
                role = _IN_USE_QUERIES[int(marker.group(1))][0]
            except (IndexError, ValueError):  # a number past the last role, or of more digits than int() converts
                role = None
        elif role:
            for word in line.split():
                name = word.split("/", 1)[0]
                if _PACKAGE_RE.fullmatch(name):
                    found.setdefault(name, role)
    return found if complete and found else None


def protected_reason(pkg: str, action: str, in_use: dict[str, str], system: Collection[str], sdk: str) -> str | None:
    """Why a disable or uninstall must leave this package alone, or None.

    `in_use` is the dict in_use_packages answered (its None answer never gets here: nothing is changed
    then). `system` holds the system apps (`pm list packages -s`). `sdk` is what the phone printed for
    ro.build.version.sdk: a release before Android 8.0 has no command that undoes an uninstall. Text
    that is no number names no such release and refuses nothing.
    """
    if pkg in in_use:
        return f"In use as the phone's {in_use[pkg]}."
    if action == "uninstall":
        if pkg not in system:
            return NOT_SYSTEM_APP
        try:
            if int(sdk) < _INSTALL_EXISTING_SDK:
                return NO_INSTALL_EXISTING
        except ValueError:  # no number, or one of more digits than int() converts
            pass
    return None


def pm_succeeded(rc: int, out: str, err: str, pkg: str = "") -> bool:
    """Whether a `pm` or `cmd package` command worked: exit code 0 and no failure word in what it printed.

    The exit code alone does not say it: pm prints some failures with exit code 0, and an old `adb shell`
    always exits 0. `pkg` is the package the command named. It is left out of the text that is searched,
    because a package name can hold such a word itself.
    """
    if rc != 0:
        return False
    text = f"{out}\n{err}"
    if pkg:
        text = text.replace(pkg, "")
    return not _PM_FAILED_RE.search(text)


def failure_text(rc: int, out: str, err: str) -> str:
    """What a failed command said: stderr, then stdout, each stripped and on its own line; "exit N" when both are empty.

    Both streams, because the reason can be on stdout while stderr holds only a warning.
    """
    return "\n".join(part for part in (err.strip(), out.strip()) if part) or f"exit {rc}"


def listed_packages(rc: int, out: str, err: str, valid: Callable[[str], bool], needed: bool = False,
                    user: int | None = None) -> tuple[list[str], str | None]:
    """What `pm list packages` answered: (the names, None), or ([], why the answer is no list).

    A name is what follows "package:" on a line of stdout, when `valid`, the caller's rule for a package
    name, accepts it. Every other line is dropped: what a phone prints must not reach a terminal, a page,
    an export or a command line as a package name.

    No list: the command failed; or it listed no package and printed a failure word, because pm prints
    some errors with exit code 0; or, with `needed`, it listed no package at all. `needed` is for a list
    that every phone has packages in: read as a list, an empty one says that nothing is a system app, or
    that nothing is installed. `user` is the Android user the list was asked for: the reason of such an
    empty list names it, so that a mistyped user id shows.
    """
    names = [name for line in map(str.strip, out.splitlines())
             if line.startswith("package:") and valid(name := line.removeprefix("package:").strip())]
    if rc != 0 or not (names or pm_succeeded(rc, out, err)):
        return [], f"pm list packages failed: {err.strip() or out.strip() or f'exit {rc}'}"
    if needed and not names:
        return [], f"pm list packages failed: the phone listed no package{'' if user is None else f' for user {user}'}"
    return names, None


def stop_reason(message: str, reachable: Callable[[], tuple[bool, str]]) -> str | None:
    """Why the rest of a batch cannot succeed after a failure with this message, or None to go on.

    `reachable()` says whether the phone still answers: (True, anything) or (False, detail), where the
    detail may be empty. It is not asked when the message itself holds the reason. Raises only what
    `reachable` raises.
    """
    if _UNINSTALL_REFUSED_RE.search(message):
        return UNINSTALL_REFUSED
    ok, detail = reachable()
    return None if ok else f"The phone is no longer reachable{f' ({detail})' if detail else ''}."


def run_each(packages: Sequence[str], step: Callable[[str], tuple[bool, str, str | None]],
             reachable: Callable[[], tuple[bool, str]]) -> tuple[list[tuple[str, bool, str]], list[str], str | None]:
    """Run `step` for each package, in order, until one of them shows that the rest cannot be done.

    `step(pkg)` changes one package and returns (ok, message, stop). `message` is what there is to say
    about the package; for a failure it is what the phone said (failure_text). `stop` is None, or the
    reason the batch must end after this package when the step itself knows one (the user pressed
    Ctrl+C). After a failed step that names no reason, stop_reason(message, reachable) decides, so
    `reachable` is as described there; it is asked at no other time.

    Returns (outcomes, rest, stopped). `outcomes` is [(package, ok, message)] for the packages that were
    tried, in order. `rest` holds the packages that were not tried. `stopped` is the reason the batch
    ended, or None when it ran to its end without one; a reason found at the last package is returned as
    well, with an empty `rest`.

    Catches nothing: what `step` or `reachable` raises ends the batch and reaches the caller, without the
    outcomes so far. A step that can fail with an exception, or that must not lose an outcome, sees to
    that itself.
    """
    outcomes: list[tuple[str, bool, str]] = []
    stopped = None
    for pkg in packages:
        ok, message, stop = step(pkg)
        outcomes.append((pkg, ok, message))
        stopped = stop or (None if ok else stop_reason(message, reachable))
        if stopped:
            break
    return outcomes, list(packages[len(outcomes):]), stopped


def safe_filename(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", text or "unknown")


def write_snapshot(folder: Path, device: dict[str, Any], action: str, names: Sequence[str], installed: Collection[str],
                   enabled: Collection[str], rows: Mapping[str, Mapping[str, Any]] | None = None, user: int | None = None) -> Path:
    """Save how the packages `names` are before `action` changes them, for `--restore`. Returns the new file.

    `device` is what the caller knows of the phone; its "model" names the file. `installed` and `enabled`
    are the phone's two lists for the user of the change, read now: the caller reads them and decides
    whether they can be trusted. `rows` holds the rule data of a package ("tier", "reason", "source");
    for a package without it they are 0 and "". `user` is that user. None leaves it out of the file, and
    a restore takes such a file for one of user 0.

    Raises OSError when the folder cannot be made or the file cannot be written.
    """
    folder.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime(TIMESTAMP_FORMAT)
    stem = f"snapshot_{safe_filename(device['model'])}_{ts}"
    path = folder / f"{stem}.json"
    n = 1
    while path.exists():  # two snapshots in the same second must not overwrite each other
        path = folder / f"{stem}_{n}.json"
        n += 1
    entries = []
    for name in names:
        row = (rows or {}).get(name, {})
        entries.append({"name": name, "enabled": name in enabled, "installed_user0": name in installed,
                        "tier": row.get("tier", 0), "reason": row.get("reason", ""), "source": row.get("source", "")})
    snapshot = {"created_at": datetime.now().isoformat(), "timestamp": ts, "device": device, **({} if user is None else {"user": user}),
                "action": action, "package_count": len(entries), "packages": entries}
    tmp = path.with_suffix(".json.tmp")
    try:
        with tmp.open("w", encoding="utf-8") as fh:
            json.dump(snapshot, fh, indent=2)
        os.replace(tmp, path)
    except BaseException:
        try:  # what was begun is no snapshot; the caller gets the error of the write, also when the file cannot be removed
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    return path
