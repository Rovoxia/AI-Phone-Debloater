#!/usr/bin/env bash
set -euo pipefail

# With a CDPATH that names a folder, "cd" prints the folder that it went to: the three lines below would take that
# for a part of their path, and a start as "bash cli/bin/debloat.sh" would end here with an error.
unset CDPATH
BIN_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CLI_DIR="$(cd "$BIN_DIR/.." && pwd)"
ROOT_DIR="$(cd "$BIN_DIR/../.." && pwd)"

# Installed flat layout (VERSION beside bin/) first, then the repo root.
# No "cd" outside the subshells above: the engine starts in the folder the user called from, so a relative
# path in an argument (--packages-from, --report-json, --export-ai) means the file there.
if [ -f "$CLI_DIR/VERSION" ]; then
    APP_VERSION=$(tr -d '\r\n' < "$CLI_DIR/VERSION")
elif [ -f "$ROOT_DIR/VERSION" ]; then
    APP_VERSION=$(tr -d '\r\n' < "$ROOT_DIR/VERSION")
else
    echo "[ERROR] VERSION file not found at $CLI_DIR/VERSION or $ROOT_DIR/VERSION" >&2
    # A sync of the one-line install command removes VERSION first and copies it last: one that was stopped leaves the
    # installed copy without the file. The error then says what to do.
    echo "[INFO] If this copy came from the one-line install command, an install or update did not finish. Run that command again to complete it." >&2
    exit 1
fi

# Opened, not looked at: /dev/tty has its read and write bits also for a process without a terminal (cron, CI, ssh without -t).
have_terminal() { (: </dev/tty) 2>/dev/null; }

# Sets PY to the first Python that is 3.11 or newer. Without one, FOUND says what there is,
# and OLD_PYTHON is the path of a Python that runs but is too old.
find_python() {
    local cmd version
    PY=""
    OLD_PYTHON=""
    FOUND="No Python was found."
    # python3 and python first: a user whose own Python is new enough keeps that interpreter. Then the versioned
    # names, newest first: python3.20 down to python3.11, so that a new Python needs no edit here each year.
    for cmd in python3 python python3.{20..11}; do
        command -v "$cmd" >/dev/null 2>&1 || continue
        if version="$("$cmd" -c 'import sys; print("%d.%d.%d" % sys.version_info[:3]); sys.exit(sys.version_info < (3, 11))' 2>/dev/null)"; then
            PY="$cmd"
            return 0
        # 131: Ctrl+\ ended the check. bash ignores that key, so the loop would go on to the next name and start the tool
        # with it. Who stops the launcher does not want the tool to start. A Python that ends otherwise is looked at below.
        elif [ "$?" -eq 131 ]; then
            exit 131
        # No version printed means it cannot run, like /usr/bin/python3 on a Mac without the developer tools: that is no Python.
        elif [ -n "$version" ] && [ -z "$OLD_PYTHON" ]; then
            OLD_PYTHON="$(command -v "$cmd")"
            FOUND="Found Python $version at $OLD_PYTHON, which is too old."
        fi
    done
    return 1
}

if ! find_python; then
    OS="$(uname -s)"
    INSTALL=""
    AS_ROOT=""
    case "$OS" in
        Linux)
            SUDO=""
            if [ "$(id -u 2>/dev/null)" != "0" ]; then
                # Without sudo this user cannot run the command: it is not offered, and the error says to run it as root.
                if command -v sudo >/dev/null 2>&1; then SUDO="sudo "; else AS_ROOT=" as root"; fi
            fi
            # No offer when the Python that is there is too old: as a rule it is the distribution's python3 package, so the command would change nothing.
            if [ -n "$OLD_PYTHON" ]; then
                :
            elif command -v apt-get >/dev/null 2>&1; then
                INSTALL="${SUDO}apt-get update -qq && ${SUDO}apt-get install -y -qq python3"
            elif command -v apk >/dev/null 2>&1; then
                INSTALL="${SUDO}apk add python3"
            elif command -v pacman >/dev/null 2>&1; then
                INSTALL="${SUDO}pacman -S --needed --noconfirm python"
            elif command -v dnf >/dev/null 2>&1; then
                INSTALL="${SUDO}dnf install -y python3"
            elif command -v yum >/dev/null 2>&1; then
                INSTALL="${SUDO}yum install -y python3"
            fi
            ;;
        Darwin)
            # Offered also when the Python that is there is too old: Homebrew installs a newer one of its own.
            if command -v brew >/dev/null 2>&1; then
                INSTALL="brew install python"
            fi
            ;;
    esac
    # Nothing is installed without a yes. The terminal is asked, not stdin: with "curl ... | bash" stdin is the script.
    if [ -n "$INSTALL" ] && [ -z "$AS_ROOT" ] && have_terminal; then
        {
            # A line typed before the question shows is no answer to it: a second Enter after the pasted command would be
            # a yes that nobody gave. Such lines are read and dropped, until a read has waited one second for nothing.
            # In a subshell: when that second ends while a line comes in, bash keeps the rest of the line for its next
            # read. After "n" and Enter that rest is an empty line, a yes. What the subshell keeps ends with it.
            # "read -t 0" after a time-out reads nothing and says whether a line waits. One does when it came in while
            # the second ended: then the second was not a quiet one, and the loop goes on. Only bash 4 and newer ask.
            # LINE is a line break before each read: no line holds one, so that value says that the read set nothing.
            # Did the last read wait its second? bash 4 and newer give a time-out an exit code above 128. bash 3.2 gives
            # it the code 1, as for the end of the input, but sets the variable only at the end of the input. The read
            # is asked, not the clock: a Ctrl+D may come at any moment of the wait.
            if (
                while LINE=$'\n'; IFS= read -r -t 1 LINE; CODE=$?; [ "$CODE" -eq 0 ] || { [ "$CODE" -gt 128 ] && read -t 0; }; do :; done
                [ "$CODE" -gt 128 ] || [ "$LINE" = $'\n' ]
            ); then
                echo "[INFO] Python 3.11 or newer is required. $FOUND This command installs Python:"
                echo "    $INSTALL"
                printf '%s' "Run it now? No answer within 60 seconds means no. [Y/n] "
                # The limit: a start that nobody watches must not wait forever. No line means no: the time is over, or the
                # input ended (Ctrl+D). The cursor then still stands behind the question, so that line is ended first.
                # "|| true": the terminal may be gone by then, and the error below must still be printed.
                if ! IFS= read -r -t 60 ANSWER; then
                    echo || true
                    ANSWER="n"
                fi
            else
                # The input ended before the second was over: Ctrl+D typed ahead, or the terminal is gone. Nothing is
                # asked, because a line may wait behind the Ctrl+D. The answer is no, as for Ctrl+D at the question.
                ANSWER="n"
            fi
        } </dev/tty >/dev/tty
        case "$ANSWER" in
            ""|[Yy]|[Yy][Ee][Ss])
                # eval: the text that was shown is the text that runs. It may ask too, so its stdin is the terminal as well.
                # Its standard output is the terminal too: there a question of the command shows where its answer is read,
                # and the standard output of the launcher stays that of the engine.
                eval "$INSTALL" </dev/tty >/dev/tty || {
                    # 131: Ctrl+\ ended the command, and the launcher ends as in the check of a Python above. A command
                    # that was stopped has not failed: a Python that it had put in place by then would start the tool.
                    [ "$?" -ne 131 ] || exit 131
                    echo "[WARNING] The install command failed." >&2
                }
                INSTALL=""
                find_python || true
                ;;
        esac
    fi
fi

if [ -z "$PY" ]; then
    # INSTALL is still set when its command was not run: no terminal to ask on, the answer was no, or the user has no sudo.
    if [ -n "$INSTALL" ]; then
        HOW="Run this command$AS_ROOT to install Python, then start again: $INSTALL"
    elif [ "$OS" != "Linux" ]; then
        HOW="Install Python from https://www.python.org/downloads/ and start again."
    elif [ -n "$OLD_PYTHON" ]; then
        HOW="Install a newer one from the packages of your distribution, for example python3.12 or python3.11, and start again."
    else
        HOW="Install it with the package manager of your distribution and start again."
    fi
    echo "[ERROR] Python 3.11 or newer is required. $FOUND $HOW" >&2
    exit 1
fi
# This line and the "Launching" line below go to the error stream: the standard output of the launcher is that of the
# engine, so a script can read it.
echo "Using Python: $PY" >&2

# Started from this launcher, the engine may download adb when a command needs it and none is found. A value the user set stays: 0 forbids it.
export AI_PHONE_DEBLOATER_FETCH_ADB="${AI_PHONE_DEBLOATER_FETCH_ADB-1}"

echo "Launching AI-Phone-Debloater v$APP_VERSION..." >&2
if [ "$#" -eq 0 ] && [ ! -t 0 ]; then
    if have_terminal; then
        exec "$PY" "$CLI_DIR/src/debloat_engine.py" --interactive </dev/tty
    else
        exec "$PY" "$CLI_DIR/src/debloat_engine.py"
    fi
elif [ "$#" -eq 0 ]; then
    exec "$PY" "$CLI_DIR/src/debloat_engine.py" --interactive
else
    exec "$PY" "$CLI_DIR/src/debloat_engine.py" "$@"
fi
