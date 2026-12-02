"""
Checks the engine and the bridge share, so both refuse the same things for the same reasons.

Pure functions. The caller supplies the phone: `shell` runs one command there and returns
(exit code, stdout, stderr); it may raise RuntimeError (adb failure, timeout).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Collection

NOT_SYSTEM_APP = "Not a system app: an uninstall could not be undone by restore. Disable (freeze) it, or uninstall it on the phone."
UNINSTALL_REFUSED = "This phone does not let adb uninstall system apps (reported for Android 17). Disable (freeze) them instead."
_UNINSTALL_REFUSED_RE = re.compile(r"only root can delete system app", re.IGNORECASE)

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


def in_use_packages(shell: Callable[[str], tuple[int, str, str]], user: int = 0) -> dict[str, str]:
    """{package: role} for the home screen, keyboard, phone app and SMS app the phone uses now. One shell call.

    A query that fails protects nothing; the protected list still applies. Every word a query prints that
    looks like a package ("pkg" or "pkg/component") counts: a word that is no package on this phone can
    never match a plan, so reading too much is harmless.
    """
    script = "; ".join(f"echo @{i}; {command.format(user=int(user))} 2>&1" for i, (_role, command) in enumerate(_IN_USE_QUERIES))
    try:
        _rc, out, _err = shell(script)
    except RuntimeError:
        return {}
    found: dict[str, str] = {}
    role = None
    for line in out.splitlines():
        marker = _MARKER_RE.fullmatch(line.strip())
        if marker:
            index = int(marker.group(1))
            role = _IN_USE_QUERIES[index][0] if index < len(_IN_USE_QUERIES) else None
        elif role:
            for word in line.split():
                name = word.split("/", 1)[0]
                if _PACKAGE_RE.fullmatch(name):
                    found.setdefault(name, role)
    return found


def protected_reason(pkg: str, action: str, in_use: dict[str, str], system: Collection[str]) -> str | None:
    """Why a disable or uninstall must leave this package alone, or None. `system` holds the system apps (`pm list packages -s`)."""
    if pkg in in_use:
        return f"In use as the phone's {in_use[pkg]}."
    if action == "uninstall" and pkg not in system:
        return NOT_SYSTEM_APP
    return None


def stop_reason(message: str, reachable: Callable[[], tuple[bool, str]]) -> str | None:
    """Why the rest of a batch cannot succeed after a failure with this message, or None to go on.

    `reachable()` says whether the phone still answers: (True, "") or (False, detail).
    """
    if _UNINSTALL_REFUSED_RE.search(message):
        return UNINSTALL_REFUSED
    ok, detail = reachable()
    return None if ok else f"The phone is no longer reachable{f' ({detail})' if detail else ''}."
