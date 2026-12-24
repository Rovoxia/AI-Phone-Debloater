#!/usr/bin/env python3
"""
Sync VERSION across all repository manifests and metadata files.
Single source of truth is the root `VERSION` file.
Standard library only (zero third-party dependencies).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
VERSION_FILE = REPO_ROOT / "VERSION"
PKG_FILE = REPO_ROOT / "web" / "package.json"
LOCK_FILE = REPO_ROOT / "web" / "package-lock.json"
VERSION_JSON_FILE = REPO_ROOT / "web" / "src" / "data" / "version.json"
LLMS_FILE = REPO_ROOT / "web" / "public" / "llms-full.txt"
CHANGELOG_FILE = REPO_ROOT / "CHANGELOG.md"
SECURITY_FILE = REPO_ROOT / "SECURITY.md"
BY_HAND = "by hand: the sync does not"  # how the message of --check ends for what the sync cannot repair
LLMS_VERSION_LINE = re.compile(r"^Version:\s*[^\n\r]+", re.MULTILINE)  # the line of llms-full.txt that the sync rewrites
# The two rows of the "Supported Versions" table: the release line that gets fixes, and every line before it.
# They must be the whole table, directly under its line of dashes and with no row after them. Beside a third row
# the sync would name one release line twice, so such a table is not written and --check reports it.
SUPPORTED_ROWS = re.compile(r"(?<=-\|\n)\| (\d+\.\d+\.x) +\| :white_check_mark: \|\n\| (< \d+\.\d+) +\| :x: \|$(?!\n\|)", re.MULTILINE)


def read_version() -> str:
    if not VERSION_FILE.is_file():
        raise FileNotFoundError(f"Missing root VERSION file at {VERSION_FILE}")
    v = VERSION_FILE.read_text(encoding="utf-8").strip()
    if not re.fullmatch(r"\d+\.\d+\.\d+(-[a-zA-Z0-9.]+)?(\+[a-zA-Z0-9.]+)?", v):
        raise ValueError(f"Invalid SemVer in {VERSION_FILE}: '{v}'")
    return v


def changelog_section(text: str, version: str) -> str:
    """The text under `## [version]` in CHANGELOG.md, up to the next version heading: the notes of that release."""
    match = re.search(rf"^## \[{re.escape(version)}\][^\n]*\n(.*?)(?=^## \[|\Z)", text, re.MULTILINE | re.DOTALL)
    return match.group(1).strip() if match else ""


def release_notes(version: str) -> str:
    """The CHANGELOG.md section of `version`; empty when the section is missing or lists no entry."""
    notes = changelog_section(CHANGELOG_FILE.read_text(encoding="utf-8"), version)
    return notes if re.search(r"^- ", notes, re.MULTILINE) else ""


def sync_package_json(version: str) -> bool:
    if not PKG_FILE.is_file():
        return False
    try:
        data = json.loads(PKG_FILE.read_text(encoding="utf-8"))
        if data.get("version") != version:
            data["version"] = version
            PKG_FILE.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")
            print(f"[sync] Updated {PKG_FILE.relative_to(REPO_ROOT)} -> {version}")
            return True
    except (OSError, json.JSONDecodeError):
        print(f"[sync] Error updating {PKG_FILE}", file=sys.stderr)
    return False


def _lock_versions(data: dict) -> list[dict]:
    """The two places npm records the root package version in a lockfile."""
    root = data.get("packages", {}).get("")
    return [data, root] if isinstance(root, dict) else [data]


def sync_package_lock(version: str) -> bool:
    if not LOCK_FILE.is_file():
        return False
    try:
        data = json.loads(LOCK_FILE.read_text(encoding="utf-8"))
        targets = _lock_versions(data)
        if any(t.get("version") != version for t in targets):
            for t in targets:
                t["version"] = version
            LOCK_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
            print(f"[sync] Updated {LOCK_FILE.relative_to(REPO_ROOT)} -> {version}")
            return True
    except (OSError, json.JSONDecodeError):
        print(f"[sync] Error updating {LOCK_FILE}", file=sys.stderr)
    return False


def sync_version_json(version: str) -> bool:
    try:
        VERSION_JSON_FILE.parent.mkdir(parents=True, exist_ok=True)
        if not VERSION_JSON_FILE.is_file() or json.loads(VERSION_JSON_FILE.read_text(encoding="utf-8")).get("version") != version:
            VERSION_JSON_FILE.write_text(json.dumps({"version": version}, indent=2) + "\n", encoding="utf-8", newline="\n")
            print(f"[sync] Updated {VERSION_JSON_FILE.relative_to(REPO_ROOT)} -> {version}")
            return True
    except (OSError, json.JSONDecodeError):
        print(f"[sync] Error updating {VERSION_JSON_FILE}", file=sys.stderr)
    return False


def sync_llms_full(version: str) -> bool:
    if not LLMS_FILE.is_file():
        return False
    try:
        content = LLMS_FILE.read_text(encoding="utf-8")
        updated = LLMS_VERSION_LINE.sub(f"Version: {version} (tracked in root `VERSION` file)", content)
        if updated != content:
            LLMS_FILE.write_text(updated, encoding="utf-8", newline="\n")
            print(f"[sync] Updated {LLMS_FILE.relative_to(REPO_ROOT)} -> {version}")
            return True
    except OSError:
        print(f"[sync] Error updating {LLMS_FILE}", file=sys.stderr)
    return False


def supported_rows(version: str) -> list[str]:
    """What the two rows of the table in SECURITY.md name for `version`: its release line, and every line before it."""
    line = ".".join(version.split(".")[:2])
    return [f"{line}.x", f"< {line}"]


def written_rows(version: str) -> str:
    """The two rows as the sync writes them: the names padded, so that the columns of the table keep their width."""
    supported, older = supported_rows(version)
    return f"| {supported:<7} | :white_check_mark: |\n| {older:<7} | :x: |"


def sync_security_md(version: str) -> bool:
    if not SECURITY_FILE.is_file():
        return False
    try:
        content = SECURITY_FILE.read_text(encoding="utf-8")
        updated = SUPPORTED_ROWS.sub(written_rows(version), content)
        if updated != content:
            SECURITY_FILE.write_text(updated, encoding="utf-8", newline="\n")
            print(f"[sync] Updated {SECURITY_FILE.relative_to(REPO_ROOT)} -> {version}")
            return True
    except OSError:
        print(f"[sync] Error updating {SECURITY_FILE}", file=sys.stderr)
    return False


def sync_all() -> str:
    version = read_version()
    sync_package_json(version)
    sync_package_lock(version)
    sync_version_json(version)
    sync_llms_full(version)
    sync_security_md(version)
    return version


def _unreadable(path: Path, exc: Exception) -> str:
    """What --check says of a file that it cannot read or parse. The sync cannot either, and leaves such a file as it is."""
    return f"Failed to read {path.relative_to(REPO_ROOT)}: {exc}. Repair the file {BY_HAND}"


def check_all(version: str | None = None) -> list[str]:
    """Verify all manifests match root VERSION without writing to disk."""
    if version is None:
        version = read_version()

    errors: list[str] = []

    if PKG_FILE.is_file():
        try:
            pkg_data = json.loads(PKG_FILE.read_text(encoding="utf-8"))
            if pkg_data.get("version") != version:
                errors.append(f"{PKG_FILE.relative_to(REPO_ROOT)} has version '{pkg_data.get('version')}', expected '{version}'")
        except (OSError, json.JSONDecodeError) as e:
            errors.append(_unreadable(PKG_FILE, e))

    if LOCK_FILE.is_file():
        try:
            lock_versions = [t.get("version") for t in _lock_versions(json.loads(LOCK_FILE.read_text(encoding="utf-8")))]
            if any(v != version for v in lock_versions):
                errors.append(f"{LOCK_FILE.relative_to(REPO_ROOT)} has version {lock_versions}, expected '{version}'")
        except (OSError, json.JSONDecodeError) as e:
            errors.append(_unreadable(LOCK_FILE, e))

    if VERSION_JSON_FILE.is_file():
        try:
            v_data = json.loads(VERSION_JSON_FILE.read_text(encoding="utf-8"))
            if v_data.get("version") != version:
                errors.append(f"{VERSION_JSON_FILE.relative_to(REPO_ROOT)} has version '{v_data.get('version')}', expected '{version}'")
        except (OSError, json.JSONDecodeError) as e:
            errors.append(_unreadable(VERSION_JSON_FILE, e))

    if LLMS_FILE.is_file():
        try:
            llms_text = LLMS_FILE.read_text(encoding="utf-8")
            expected_prefix = f"Version: {version}"
            match = re.search(r"^Version:\s*([^\s\(\r\n]+)", llms_text, re.MULTILINE)
            if not LLMS_VERSION_LINE.search(llms_text):  # no line for the sync to rewrite
                errors.append(f"{LLMS_FILE.relative_to(REPO_ROOT)} has no 'Version:' line. Add it {BY_HAND}")
            elif not match or match.group(1) != version:
                current_v = match.group(1) if match else "missing"
                errors.append(f"{LLMS_FILE.relative_to(REPO_ROOT)} has version '{current_v}', expected '{expected_prefix}'")
        except OSError as e:
            errors.append(_unreadable(LLMS_FILE, e))

    if SECURITY_FILE.is_file():
        try:
            match = SUPPORTED_ROWS.search(SECURITY_FILE.read_text(encoding="utf-8"))
            expected = supported_rows(version)
            if not match:  # a third row, another form of a line, no table: sync_security_md() writes nothing there
                first, second = written_rows(version).split("\n")
                errors.append(f"{SECURITY_FILE.relative_to(REPO_ROOT)}: the version table is not in the form that the sync writes "
                              f"('{first}' and '{second}' right under a line of dashes that ends in '-|', no blank at the end of "
                              f"these lines, and no row after them). Bring it to that form {BY_HAND}")
            elif list(match.groups()) != expected:
                errors.append(f"{SECURITY_FILE.relative_to(REPO_ROOT)} has version rows {list(match.groups())}, expected {expected}")
        except OSError as e:
            errors.append(_unreadable(SECURITY_FILE, e))

    try:
        if not release_notes(version):
            errors.append(f"{CHANGELOG_FILE.relative_to(REPO_ROOT)} lists no entry under '## [{version}]': the release notes are that section. "
                          f"Write it {BY_HAND}")
    except OSError as e:
        errors.append(_unreadable(CHANGELOG_FILE, e))

    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Synchronize or check SemVer consistency against root VERSION file.")
    parser.add_argument("--check", action="store_true", help="Check manifests for drift without modifying files (exits 1 on drift)")
    parser.add_argument("--release-notes", action="store_true", help="Print the CHANGELOG.md section of the current version (the release workflow publishes it as the release notes)")
    args = parser.parse_args()

    try:
        version = read_version()
        if args.release_notes:
            notes = release_notes(version)
            if not notes:
                print(f"CHANGELOG.md lists no entry under '## [{version}]'", file=sys.stderr)
                return 1
            sys.stdout.buffer.write((notes + "\n").encode("utf-8"))  # bytes: a Windows console code page must not decide what the notes hold
            return 0
        if args.check:
            errors = check_all(version)
            if errors:
                print(f"[ERROR] Version drift detected against root VERSION (v{version}):", file=sys.stderr)
                for err in errors:
                    print(f"  - {err}", file=sys.stderr)
                if not all(err.endswith(BY_HAND) for err in errors):  # the hint only where the sync repairs something
                    print("\nRun 'python cli/sync_version.py' to synchronize.", file=sys.stderr)
                return 1
            print(f"[OK] All metadata manifests match root VERSION: v{version}")
            return 0

        sync_all()
        print(f"AI-Phone-Debloater version synced: v{version}")
        return 0
    except (OSError, ValueError) as e:
        print(f"Error syncing version: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
