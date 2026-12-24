#!/usr/bin/env bash
# AI-Phone-Debloater Zero-Git Runner for Linux & macOS

set -euo pipefail

ARCHIVE_URL="https://github.com/Rovoxia/AI-Phone-Debloater/archive/refs/heads/main.zip"
SUBFOLDER="cli"
INSTALL_DIR="$HOME/.ai-phone-debloater"

# One function that the last line calls. Under "curl ... | bash" the script is run line by line while it arrives: a
# download that breaks off would run the lines that came, and could end between the removal of the old install and the
# copy of the new one. So nothing runs before the whole script is here.
# The arguments of the script are those of the tool: "curl ... | bash -s -- --tier 1 --dry-run".
main() {
    echo "========================================================"
    echo "  AI-Phone-Debloater Zero-Git Runner (Linux/macOS)"
    echo "========================================================"

    if ! command -v curl >/dev/null 2>&1; then
        echo "[ERROR] Required tool 'curl' is not installed." >&2
        exit 1
    fi

    # A full template: without one, the mktemp of macOS asks the system for the folder and uses TMPDIR only when the system names none.
    TEMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/aipd.XXXXXXXX")"
    ZIP_FILE="${TEMP_DIR}/repo.zip"

    cleanup() {
        if [ -d "$TEMP_DIR" ]; then
            rm -rf "$TEMP_DIR"
        fi
    }
    trap cleanup EXIT

    LAUNCHER="$INSTALL_DIR/bin/debloat.sh"
    INSTALLED_VERSION_FILE="$INSTALL_DIR/VERSION"
    INSTALLED_VERSION=""
    if [ -f "$INSTALLED_VERSION_FILE" ]; then
        INSTALLED_VERSION=$(tr -d '\r\n' < "$INSTALLED_VERSION_FILE")
    fi

    # The one place that starts the launcher, with the arguments of this script. It does not return.
    # The tilde is printed as it stands: so the command also works where the name of the home folder holds a blank.
    start_launcher() {
        echo "[INFO] Installed in ~/.ai-phone-debloater. Start it again, also with options: bash ~/.ai-phone-debloater/bin/debloat.sh --help"
        echo "[INFO] Launching the debloater..."
        cleanup
        # Opened, not looked at: /dev/tty has its read and write bits also for a process without a terminal (cron, CI, ssh without -t).
        if (: </dev/tty) 2>/dev/null; then
            exec bash "$LAUNCHER" "$@" </dev/tty
        else
            exec bash "$LAUNCHER" "$@"
        fi
    }

    # Called when the download failed or cannot be unpacked: "$1" says which, then come the arguments of this script.
    # Nothing in the install folder has changed by then, so a complete copy of an earlier run is started as it is:
    # a restore must not need the network. VERSION marks a complete copy, because a sync removes it first and copies it last.
    # Without such a copy the script ends as before, with the exit code of the command that failed.
    start_installed_copy() {
        local code=$? why="$1"
        shift
        # Not a failed download: a signal ended the command (a code above 128), or unzip was stopped with Ctrl+C, which
        # it answers with its exit code 80. Then the user stopped the script, and nothing is started.
        if [ "$code" -gt 128 ] || [ "$code" -eq 80 ] || [ -z "$INSTALLED_VERSION" ] || [ ! -f "$LAUNCHER" ]; then
            exit "$code"
        fi
        echo "[WARN] $why Starting the installed version $INSTALLED_VERSION as it is, without an update." >&2
        start_launcher "$@"
    }

    # Behind a line of the sync that may fail without harm. "|| true" there would also hide a stop key: Ctrl+\ ends the
    # command and not bash, which ignores that key, and the script would go on, copy the new files and start the tool.
    # So a command that a signal ended (a code above 128) ends the script with that code.
    unless_stopped() {
        local code=$?
        if [ "$code" -gt 128 ]; then
            exit "$code"
        fi
    }

    echo "[INFO] Fetching latest repository files..."
    curl -fsSL "$ARCHIVE_URL" -o "$ZIP_FILE" || start_installed_copy "The download failed." "$@"

    echo "[INFO] Extracting archive..."
    if command -v unzip &> /dev/null; then
        unzip -q "$ZIP_FILE" -d "$TEMP_DIR"
    elif command -v python3 >/dev/null 2>&1; then
        # -I: "python3 -c" would otherwise look for zipfile.py in the user's current folder first.
        python3 -I -c 'import sys, zipfile; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])' "$ZIP_FILE" "$TEMP_DIR"
    else
        echo "[ERROR] Cannot extract the download: neither 'unzip' nor 'python3' is installed. Install unzip and run this command again." >&2
        exit 1
    fi || start_installed_copy "The download could not be unpacked." "$@"

    EXTRACTED_ROOT=$(find "$TEMP_DIR" -mindepth 1 -maxdepth 1 -type d | head -n 1)
    SOURCE_SUBFOLDER="${EXTRACTED_ROOT}/${SUBFOLDER}"

    if [ ! -d "$SOURCE_SUBFOLDER" ]; then
        echo "[ERROR] Subfolder '$SUBFOLDER' not found in repository archive." >&2
        exit 1
    fi

    NEW_VERSION_FILE="${EXTRACTED_ROOT}/VERSION"
    if [ -f "$NEW_VERSION_FILE" ]; then
        NEW_VERSION=$(tr -d '\r\n' < "$NEW_VERSION_FILE")
    else
        echo "[ERROR] VERSION file not found in repository archive." >&2
        exit 1
    fi

    echo "[INFO] Syncing CLI to ${INSTALL_DIR} (Version: ${NEW_VERSION})..."

    # First the mark of a complete copy goes: a sync that is stopped from here on leaves no folder that the next
    # start without a network takes for a complete copy.
    rm -f "$INSTALLED_VERSION_FILE"

    # If the version changed, remove the old tools folder. The engine downloads the platform-tools again when it needs adb and finds none.
    if [ "$INSTALLED_VERSION" != "$NEW_VERSION" ]; then
        if [ -n "$INSTALLED_VERSION" ]; then
            echo "[INFO] Version update detected (${INSTALLED_VERSION} -> ${NEW_VERSION}). Refreshing binaries and ADB tools..."
        fi
        rm -rf "$INSTALL_DIR/tools" 2>/dev/null || unless_stopped
    fi

    mkdir -p "$INSTALL_DIR"
    # Clean existing install directory except tools (tools only purged if version changed) and
    # backups: an older version saved its snapshots there, and the engine still restores from them
    # No "/" behind the folder: find does not go into a start folder that is a link, so this line deletes nothing
    # through a link that the user made. Such a folder keeps the files that a new version no longer has.
    find "$INSTALL_DIR" -mindepth 1 -maxdepth 1 ! -name 'tools' ! -name 'backups' -exec rm -rf {} + 2>/dev/null || unless_stopped

    # Copy updated CLI files
    cp -R "${SOURCE_SUBFOLDER}/"* "$INSTALL_DIR/"

    # Copy VERSION file
    if [ -f "$NEW_VERSION_FILE" ]; then
        cp "$NEW_VERSION_FILE" "$INSTALL_DIR/"
    fi

    if [ ! -f "$LAUNCHER" ]; then
        LAUNCHER="$INSTALL_DIR/debloat.sh"
    fi

    if [ -f "$LAUNCHER" ]; then
        start_launcher "$@"
    else
        echo "[ERROR] Launcher script not found at bin/debloat.sh or root." >&2
        exit 1
    fi
}

# In braces: bash runs a group only when its closing brace has arrived. A last line that is cut off behind "main" would
# else start the tool without the arguments. "exit": should main ever return, bash reads no further input as commands.
{ main "$@"; exit; }
