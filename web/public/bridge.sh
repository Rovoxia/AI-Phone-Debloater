#!/usr/bin/env bash
# AI-Phone-Debloater WebApp Local ADB Bridge (Linux / macOS)

set -euo pipefail

ARCHIVE_URL="https://github.com/Rovoxia/AI-Phone-Debloater/archive/refs/heads/main.zip"
SUBFOLDER="cli"
INSTALL_DIR="${HOME}/.ai-phone-debloater"
# Not a setting: the web app reaches only 127.0.0.1:53123 (its Content-Security-Policy allows no other port).
PORT=53123
HEALTH_URL="http://127.0.0.1:${PORT}/health"
APP_URL="https://debloater.rovoxia.com/app?bridge=1"

echo "========================================================"
echo "  AI-Phone-Debloater WebApp Local ADB Bridge (Linux/macOS)"
echo "========================================================"

# Behind a line of the sync that may fail without harm. "|| true" there would also hide a stop key: Ctrl+\ ends the
# command and not bash, which ignores that key, and the script would go on, copy the new files and start the bridge.
# So a command that a signal ended (a code above 128) ends the script with that code.
unless_stopped() {
    local code=$?
    if [ "${code}" -gt 128 ]; then
        exit "${code}"
    fi
}

# --- Helper: sync repo zip ---
sync_repo() {
    local zipfile extracted_root source_subfolder new_versionfile installed_version

    # Not local: the trap runs when the script ends, after this function has returned. The trap is in single quotes:
    # the name is expanded only when it runs, as data. Pasted into the trap text, a name with a quote or "$(" would be code.
    # A full template: without one, the mktemp of macOS asks the system for the folder and uses TMPDIR only when the system names none.
    TEMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/aipd.XXXXXXXX")"
    zipfile="${TEMP_DIR}/repo.zip"
    trap 'rm -rf "${TEMP_DIR}"' EXIT

    echo "[INFO] Fetching latest repository files..."
    curl -fsSL "${ARCHIVE_URL}" -o "${zipfile}"

    echo "[INFO] Extracting archive..."
    if command -v unzip &>/dev/null; then
        unzip -q "${zipfile}" -d "${TEMP_DIR}"
    elif command -v python3 &>/dev/null; then
        # -I: "python3 -c" would otherwise look for zipfile.py in the user's current folder first.
        python3 -I -c 'import sys, zipfile; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])' "${zipfile}" "${TEMP_DIR}"
    else
        echo "[ERROR] Cannot extract the download: neither 'unzip' nor 'python3' is installed. Install unzip and run this command again." >&2
        exit 1
    fi

    extracted_root="$(find "${TEMP_DIR}" -mindepth 1 -maxdepth 1 -type d | head -n 1)"
    source_subfolder="${extracted_root}/${SUBFOLDER}"

    if [ ! -d "${source_subfolder}" ]; then
        echo "[ERROR] Subfolder '${SUBFOLDER}' not found in repository archive." >&2
        exit 1
    fi

    installed_version=""
    installed_version_file="${INSTALL_DIR}/VERSION"
    if [ -f "${installed_version_file}" ]; then
        installed_version="$(tr -d '\r\n' < "${installed_version_file}")"
    fi

    new_versionfile="${extracted_root}/VERSION"
    new_version=""
    if [ -f "${new_versionfile}" ]; then
        new_version="$(tr -d '\r\n' < "${new_versionfile}")"
    else
        echo "[ERROR] VERSION file not found in repository archive." >&2
        exit 1
    fi

    version_changed=1
    if [ -n "${installed_version}" ] && [ "${installed_version}" = "${new_version}" ]; then
        version_changed=0
    fi

    echo "[INFO] Syncing CLI to ${INSTALL_DIR} (Version: ${new_version})..."

    # First the mark of a complete copy goes: a sync that is stopped from here on leaves no folder that run.sh
    # takes for a complete copy when it starts without a network.
    rm -f "${installed_version_file}"

    if [ "${version_changed}" -eq 1 ]; then
        if [ -n "${installed_version}" ]; then
            echo "[INFO] Version update detected (${installed_version} -> ${new_version}). Refreshing binaries and ADB tools..."
        fi
        rm -rf "${INSTALL_DIR}/tools" 2>/dev/null || unless_stopped
    fi

    mkdir -p "${INSTALL_DIR}"
    # Clean existing install directory except tools (tools only purged if version changed) and
    # backups: an older version saved its snapshots there, and the engine still restores from them
    # No "/" behind the folder: find does not go into a start folder that is a link, so this line deletes nothing
    # through a link that the user made. Such a folder keeps the files that a new version no longer has.
    find "${INSTALL_DIR}" -mindepth 1 -maxdepth 1 ! -name 'tools' ! -name 'backups' -exec rm -rf {} + 2>/dev/null || unless_stopped

    # Copy updated CLI files
    cp -R "${source_subfolder}/"* "${INSTALL_DIR}/"

    # Copy VERSION file
    if [ -f "${new_versionfile}" ]; then
        cp "${new_versionfile}" "${INSTALL_DIR}/"
    fi
}

# --- Helpers / prerequisites ---
if ! command -v curl >/dev/null 2>&1; then
    echo "[ERROR] Required tool 'curl' is not installed." >&2
    exit 1
fi

# No python3 check here: the launcher (bin/debloat.sh) finds Python itself, or asks before it installs one.

# While a bridge of an earlier run holds the port, a new one cannot start, and the page opened below would carry a
# token that the running bridge refuses. Asked before sync_repo, which replaces the files that the running bridge uses.
# Only the headers are read: the bridge names itself in the Server header of every answer.
# --noproxy: a proxy of the environment must not get this request.
RUNNING="$(curl -s -o /dev/null -D - -m 2 --noproxy 127.0.0.1 "${HEALTH_URL}" 2>/dev/null || true)"
case "${RUNNING}" in
    *"Server: AI-Phone-DebloaterBridge"*)
        echo "[ERROR] A bridge is already running on this computer. Open the URL that it printed in its terminal window, or stop it there with Ctrl+C and run this command again." >&2
        exit 1
        ;;
esac

# Per-session token: the bridge refuses device calls without it. It reaches the web app
# in the URL fragment, which a browser never sends to any server.
TOKEN="$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')"
if [ "${#TOKEN}" -ne 32 ]; then
    echo "[ERROR] Could not generate a session token from /dev/urandom." >&2
    exit 1
fi
APP_URL="${APP_URL}#token=${TOKEN}"

# Open default browser to the app with bridge=1 query param
# In the background: an opener may return only when the browser closes, and the page needs the bridge that starts below.
# No input: with "curl ... | bash" stdin is the rest of this script, and an opener that reads it would take it.
# No output: an opener that keeps the output of this script open would hold a reader of it ("| tee") after the script ends.
# A failure of the opener does not end this script: the exit code of a background command is not looked at.
# bash starts a background command of a script with Ctrl+C ignored: Ctrl+C stops the bridge, not the opener.
open_browser() {
    if command -v xdg-open >/dev/null 2>&1; then
        xdg-open "${APP_URL}" </dev/null >/dev/null 2>&1 &
    elif command -v open >/dev/null 2>&1; then
        open "${APP_URL}" </dev/null >/dev/null 2>&1 &
    elif command -v start >/dev/null 2>&1; then
        start "" "${APP_URL}" </dev/null >/dev/null 2>&1 &
    else
        echo "[WARN] No browser opener found. Open this URL yourself: ${APP_URL}" >&2
    fi
}

# --- Main ---
# One function that the last line calls. Under "curl ... | bash" the script is run line by line while it arrives: a
# download that breaks off would run the lines that came, for example the launcher with a part of its arguments.
main() {
    sync_repo
    # Python first: without one the launcher asks on the terminal before it installs it, or ends with an error that names
    # the command. No page is open by then: its window would cover the question, and its token would be for a bridge that
    # never starts. With "set -e" a failure of the launcher ends this script here. The output is not hidden: its error
    # stream says why the launcher failed, and after a yes the package manager writes its own errors there.
    bash "${INSTALL_DIR}/bin/debloat.sh" --version
    open_browser

    echo "[INFO] Starting bridge server on http://127.0.0.1:${PORT}"
    echo "[INFO] Press Ctrl+C in this terminal to stop the bridge when done."
    # The token is set for the bridge process only, not exported to the browser opened above.
    AIPD_BRIDGE_TOKEN="${TOKEN}" bash "${INSTALL_DIR}/bin/debloat.sh" --bridge --port "${PORT}"
}

main
