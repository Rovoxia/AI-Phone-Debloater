# Changelog

All notable changes to AI-Phone-Debloater are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.5.0] - 2026-12-06

### Added

- CLI: the engine downloads adb when it is allowed to. When a command needs adb, the search finds none and `AI_PHONE_DEBLOATER_FETCH_ADB` is `1`, it downloads Google's Android platform-tools into `tools/platform-tools` beside the tool, prints a warning with the address first and checks the download with `adb version`. A download that fails, also at its last step or by Ctrl+C, leaves the platform-tools folder that was there in place. The launchers set the variable unless it is already set, and `0` forbids the download. `--version`, `--help` and `--list-snapshots` download nothing. On Linux with a CPU other than x86-64, for which Google ships no adb, the error names the package to install. The download was tried with a local copy of the archive only
- CLI: a snapshot records the phone's hardware serial. Menu option `8` shows the serial of each snapshot and marks the snapshots of the connected phone
- CLI: after a switch to Wi-Fi (`--switch-transport wireless`, menu option `s`), one line says that the phone accepts adb over Wi-Fi on TCP port 5555 until it restarts. After a switch back to USB from an address with port 5555, one line says that the phone still accepts adb on that port, and names the command that ends it, `adb -s SERIAL usb`
- CLI: `python cli/sync_version.py` writes the two rows of the Supported Versions table in `SECURITY.md` from `VERSION`. `--check` fails when the rows are stale, and when the table is not in the form that the sync writes: it then names that form and says that the table is brought to it by hand
- Bridge: `bridge_server.py` takes `--adb-path`, and `--bridge --adb-path` hands the path on, where it was ignored
- Bridge: with `AI_PHONE_DEBLOATER_FETCH_ADB=1`, a bridge that finds no adb downloads the platform-tools once at start, before it serves, and never for a request. A bridge without adb says so at start
- Bridge: a snapshot records the phone's hardware serial, which is the first of `ro.serialno`, `ro.boot.serialno` and `persist.adb.wifi.guid` that names one, as in the CLI. So the CLI's `--restore` knows the phone on a cable and over Wi-Fi
- Bridge: started on a port other than 53123, the bridge says that the web app connects only to port 53123 and cannot reach it
- CI: the web job runs `npm test` after `npm ci`. It runs the web app's copy of the safety rules (`web/src/lib/guards.ts`) on the cases of `cli/tests/safety_cases.json`, which the unit tests run against `cli/src/safety.py`
- CI: the web job checks TypeScript types (`npx astro sync && npx tsc --noEmit`), so a wrong property name in a `.ts` file fails the run
- CI: a step fails when a built page holds an inline script or style that the page's Content-Security-Policy does not list. Such a block works in `astro dev` and is dead on the live site
- CI: the Windows leg parses `run.ps1` and `bridge.ps1` with Windows PowerShell 5.1, the PowerShell that comes with Windows, and starts `debloat.bat --version` from a folder laid out as the one-click commands lay it out
- CI: every job of the CI workflow and of the release workflow has a time limit (15 minutes, the summary job 5)
- CI: a pull request template asks for the base branch `QA`, a summary, the local checks that were run and, for a rule change, the device details and the tiers
- CI: the bug report template and the two issue forms ask for the tool version and name the `--version` command, also for an install made by a one-click command. They say that the account name can be cut from the path in the output line that starts with `Using adb:`

### Changed

- CLI: the launchers ask before they install Python. Until now they installed it without a question. `debloat.sh` shows the install command and runs it only after Enter, `y` or `yes` typed in the terminal. No answer within 60 seconds means no, and a line typed before the question shows is no answer. As root the command has no `sudo`. `debloat.bat` says what the installer does and asks at a console, where only an answer that starts with `y` is a yes and Enter alone means no
- CLI: where nobody can answer, the launchers ask nothing and install nothing. `debloat.sh` without a terminal says how to install Python, with the install command when it has one, and ends with exit code `1`. `debloat.bat` does the same with the python.org address when its input is a pipe, a file or NUL, or when it has no console, as a script or an AI coding agent starts it
- CLI: `debloat.bat` without arguments opens the menu, and waits for a key at its end, only at a console. Elsewhere it ends with the usage error of the engine (exit code `2`), where it could wait without end before. Menu choices from a pipe or a file need `debloat.bat --interactive`
- CLI: the launchers no longer look for adb, download Android platform-tools or put them on the `PATH`. The engine finds adb, and downloads it when a command needs it and the launcher's variable allows it (see Added)
- CLI: `debloat.sh` also tries the names `python3.20` down to `python3.11` when `python3` and `python` are missing or older than 3.11
- CLI: when `debloat.sh` finds no usable Python, its error names the version and the path of the Python that it found, or says that it found none. On Linux beside an older Python it offers no install command and names the packages `python3.12` and `python3.11`. A user who is not root and has no `sudo` is told to run the command as root. Linux users are no longer sent to python.org
- CLI: the engine, the bridge and the connection layer find adb with one search, in this order: `--adb-path`, `AI_PHONE_DEBLOATER_ADB_PATH`, the platform-tools beside the tool when the adb there starts, the folders of the `PATH`, the usual install folders. The help text of `--adb-path` names the places in that order
- CLI: `--restore FILE` and menu option `8` ask `Restore it to this phone?` before they restore a snapshot that is not known to be the connected phone's (it does not hold both the serial number and the model of that phone). Without a terminal the run stops unless `--yes` is given. A dry run asks nothing
- CLI: `--bridge`, `--diagnostics`, `--list-snapshots`, `--qr-pair` and `--switch-transport` refuse another action on the same command line (exit code `2`). Until now that action was dropped without a word and the run ended with exit code `0`. `--wireless IP:PORT` beside `--switch-transport` is allowed: it names the phone
- CLI: a run without a terminal that finds no phone no longer connects by itself to the phone that was used last over Wi-Fi. It ends with the error for no device, which names the phone that was connected last and `--wireless ADDRESS` when that connection was over Wi-Fi at an IPv4 address. Before, such a run went on with that phone, also a run that changes packages with `--yes`
- CLI: the search for wireless phones (menu option `w` then `4`, and the connection wizard) asks before it tries TCP port 5555 on the 254 addresses of the network. The default is no, `--yes` does not answer the question, and without a terminal the addresses are not tried and the tool says so
- CLI: on a terminal, a scan row names the app before its description. A row that is wider than the window keeps its whole package id and shows that text on a second line, which is cut with `...` only when it is still wider than the window. Before, the whole row was cut there, in a narrow window the package id too. Output to a pipe or a file is unchanged
- CLI: a new `.gitattributes` sets the line endings: `.bat` and `.cmd` files have CRLF in every checkout and in the zip that the one-click commands download, and all other text files have LF, whatever `core.autocrlf` says
- Bridge: reads the device list and the mDNS check with the CLI's code, so it needs the `cli/src/connection` folder at start and no longer only for QR pairing
- Web app: the safety rules of the USB client moved to `web/src/lib/guards.ts` and the client of the local bridge to `web/src/lib/bridge-client.ts`, with no change for users
- Site: `run.sh`, `bridge.sh`, `run.ps1` and `bridge.ps1` are plain files in `web/public/` and no longer TypeScript endpoints
- Site: the Samsung guide and the wireless guide say that the launcher asks before it installs Python and that the tool downloads Google's platform-tools when ADB is missing. The wireless guide says that the QR code needs adb's mDNS discovery, that the tool asks before it tries TCP port 5555 on the 254 addresses of the network, and that the phone accepts adb on TCP port 5555 after a switch to Wi-Fi until it restarts
- CI: the release workflow publishes the section of `CHANGELOG.md` for the version as the release notes, and fails before the release is created when the section lists no entry. `python cli/sync_version.py --check` reports the same gap on the pull request, and it names the sync only when the sync repairs one of the errors that it lists
- CI: the preview smoke test asks for `/`, `/app`, `/oems` and the four one-click scripts, compares each script byte for byte with `web/public`, gives each request a time limit and stops the preview when it ends
- CI: the unit test steps run with `-b`, so the log shows the output of failing tests only
- CI: shellcheck reads `run.sh` and `bridge.sh` as they are served, together with the launcher, and the lint job uses the shellcheck that the runner image ships
- CI: the Windows test job runs `test_all.bat`, and the lint job parses `run.ps1` and `bridge.ps1` with the PowerShell parser
- CI: `test_all.bat` lints with `python -m ruff` and prints its version, checks before the unit tests that the web dataset matches the rule files, runs the unit tests with `-b`, skips the web build when `web\node_modules` is missing, shows the output of the launcher step, and reports `ALL CHECKS PASSED` only when no step failed and none was skipped
- CI: the unit tests compare the rule counts in the documents with the rule files by name: the total, the count of each tier and the count of each rule file, in `README.md`, `llms.txt`, `llms-full.txt` and `pricing.md`. Until now a number passed when it was any current count, and no number under `50` was checked. They also compare the ruff version that `CONTRIBUTING.md` and `test_all.bat` name with the one that CI installs
- CI: Dependabot opens its pull requests for GitHub Actions against `QA`
- CI: the issue templates name only labels that the repository has (`bug`, `enhancement`)
- CI: the unit test that fails when a brand file in `cli/rules/` has no `manufacturers` words for the site names the file to edit, `web/src/data/brands.ts`
- CI: the workflow no longer defines the variables `REGISTRY` and `IMAGE_NAME`, which no step reads
- Docs: README, QUICKSTART, SECURITY and SAFETY_GUIDELINES describe the release: what the launchers do without Python, without a terminal and without arguments; where the engine and the bridge look for adb, with the variables `AI_PHONE_DEBLOATER_ADB_PATH` and `AI_PHONE_DEBLOATER_FETCH_ADB`; which snapshot `--restore` takes and when it asks `Restore it to this phone?`; `--switch-transport` and TCP port 5555; the new cases of wrong usage; and what a bridge started by hand takes and downloads
- Docs: README and `llms-full.txt` have a note on `~/AiPhoneDebloater/known_devices.json`: what the file holds, that the CLI reconnects to a known phone only when asked in its connection menu, and that the file can be deleted
- Docs: `SECURITY.md` names what the tool downloads and runs: Android platform-tools from `dl.google.com`, without a pinned version or a checksum and only when `AI_PHONE_DEBLOATER_FETCH_ADB` is `1`, and for Python, after a yes, the python.org installer (run on Windows only with a valid signature of the Python Software Foundation) or the package manager command that `debloat.sh` shows
- Docs: the master prompt (`prompt/master-prompt.md`, served at `/prompt.md`) follows the release. It tells the agent that the launcher asks before it installs Python and that the agent must not answer that question for the user, where the engine looks for adb, which snapshot `--restore` takes, and to add `--yes` to a restore only after the user said that the snapshot is meant for this phone. Its symptom table has the error that names the last phone used over Wi-Fi, the USB device that the computer does not let adb use, and `--qr-pair` without mDNS
- Docs: `llms-full.txt` describes the launchers and the one-click commands as they are now, and names the new usage errors, `--adb-path` for the bridge, the export paths that are checked before the phone is changed, `hardware_serial` in a snapshot, the question before a restore, TCP port 5555 after a switch to Wi-Fi, and in the repository layout `cli/src/adb_tools.py`, `web/src/lib/bridge-client.ts` and `web/src/lib/guards.ts`
- Docs: section 3 of `CONTRIBUTING.md` lists the local checks as CI runs them: the unit tests with `-b`, shellcheck on the launcher and the two one-click shell scripts, and in check 8 the `npm ci` call, the type check and the tests of the web app before its build. It says what the Windows leg of CI adds and what the tests of the launchers need. The pull request template names the same web checks
- Docs: `CONTRIBUTING.md` names `test_all.bat`, which runs most of the local checks on Windows in one command, and says which checks the script leaves out, skips or runs in another way
- Docs: `CONTRIBUTING.md` says that `python cli/sync_version.py` writes the two rows of the Supported Versions table in `SECURITY.md`, that `--check` also needs a section with an entry in `CHANGELOG.md`, and that the validator checks `recommended_action` and `safe_to_remove`
- Docs: `AGENTS.md` says who is the author of a commit that a coding agent makes in a session of the maintainer, and how the agent tells that the session is the maintainer's

### Removed

- One-click commands: `bridge.sh` no longer reads `BRIDGE_PORT`. The web app reaches only port 53123
- Site: `og-image.jpg`, a second copy of the share image. No page has named it since 1.3.0: the pages use `og-image.png`. The address `/og-image.jpg` now gives the 404 page

### Fixed

- CLI: `--restore` without a file takes only a snapshot that is known to be the connected phone's: it holds that phone's serial number and its model. The same model alone was enough before, so the newest snapshot of another phone of the same model could be restored. A snapshot that an older release took on a cable is still found when the same phone is connected over Wi-Fi, and the snapshot of a phone that reports no serial number is found by adb's name for that phone. A snapshot that names its phone only by a Wi-Fi address, an mDNS name or an emulator name is not known to be the connected phone's, because another phone can have that name later: release 1.4.0 and older wrote such snapshots over Wi-Fi, and the web app writes them for a phone that the bridge reaches over Wi-Fi. `--restore` without a file passes over such a snapshot; pass its file name (`--list-snapshots` shows it) and answer the question
- CLI: in menu option `8`, Enter takes the connected phone's newest snapshot that lists a package, and cancels when no snapshot is known to be that phone's. A snapshot of another phone is chosen by its number. Before, Enter took the newest snapshot of any phone, and nothing asked whether it was meant for the connected one
- CLI: the interactive menu works on the phone that was chosen in the connection wizard (option `c`) or paired by QR code (option `w`, then `1`): the commands go to that phone, the `Connected:` line names it and the rules of its brand are loaded. Before, the menu went on with the phone it had started with, so the next scan, disable or uninstall reached the phone that the user had left
- CLI: a switch to Wi-Fi reads the phone's Wi-Fi address first and sends `adb tcpip 5555` only when it has one, so a phone that is not on Wi-Fi is left as it was. When adb refuses `adb tcpip 5555`, the switch ends with an error that names what adb said. When the switch fails after `adb tcpip 5555`, the error says that the phone accepts adb on TCP port 5555 until it restarts, and that `adb -s SERIAL usb` or a restart ends that. Before, `adb tcpip 5555` was sent first and its result was not read
- CLI: `--dry-run --switch-transport`, and the menu's switch in a dry run, send nothing to the phone and end with the error `--dry-run changes nothing on the phone, so the connection is not switched.` The command ends with exit code `1`. Before, a dry run sent `adb tcpip 5555` to the phone, and the command ended with `0`
- CLI: QR pairing (`--qr-pair`, menu option `w` then `1`, the connection wizard) asks adb first whether its mDNS discovery runs. Without it the tool prints no QR code, says that the code cannot work, and names pairing with the 6-digit code and `--wireless IP:PORT`. Before, it printed the code and waited two minutes for a phone that it could not find
- CLI: `--qr-pair` without a terminal no longer asks for the phone's connect port when the network does not announce it. The run ends with the error that names the phone's address and `--wireless IP:PORT`. Before, the question was asked there too: at the end of the input the run ended with `User cancelled input.`, at an input that stays open it waited without end, and a line on the input was taken as the port. Such a line is no longer read: connect with a second command, `--wireless IP:PORT` and an action such as `--scan`
- CLI: a phone that is connected over Wi-Fi and gives no serial number (`ro.serialno`, `ro.boot.serialno` and `persist.adb.wifi.guid` are all empty) can be changed and restored. In every release so far each change and each restore of such a phone ended with `Physical hardware mismatch`, because the check compared the phone's ID with its address
- CLI: a `--adb-path` or `AI_PHONE_DEBLOATER_ADB_PATH` that names no adb ends the run with one line that names the flag or the variable and the path. No other adb is used in its place
- CLI: an adb in `tools/platform-tools` that cannot start is no longer used in place of a working adb on the `PATH`
- CLI: `--no-backup` without `--tier`, `--package`, `--packages-from` or `--pick` is wrong usage (exit code `2`). Before, the menu, `--scan` and `--bridge` took the flag and ignored it without a word
- CLI: an export path that cannot be written (`--export-json`, `--export-csv` or `--export-ai` with a path) stops the run before the phone is changed. On Windows a `--report-json` path that cannot be written does so too: the check of 1.4.0 passed a folder that the user may not write to, a file that another program holds open, and a file with the Hidden or the System attribute, which Windows opens but does not overwrite. The tool finds out by making the file and removing it again; a file that is already there is not changed
- CLI: a backups folder that cannot be made no longer stops scans, dry runs, restores, `--list-snapshots` and `--diagnostics`. A change stops before its question and names the folder; that also holds for a folder that is there and refuses a new file
- CLI: a snapshot that could not be written leaves no temporary file in the backups folder. The bridge writes its snapshots with the same code
- CLI: a phone that adb lists with "no permissions" (Linux without udev rules) is no longer called state "no". The tool says that the computer does not let adb use the USB device and names the udev rules and the plugdev group
- CLI: start-up lines of adb are no longer read as devices, and a serial with spaces is read whole
- CLI: `--diagnostics` no longer reports adb's mDNS discovery as running when `adb mdns check` says that it is disabled, and its hints name adb.exe, Windows Device Manager and Windows Firewall only on Windows
- CLI: a wrong option in the wireless menu and in the wizard's Wi-Fi menu is named instead of being ignored. With several phones and no terminal, the tip names `--serial` instead of the wireless option
- CLI: `pm list packages failed:` always names a reason: the phone's text from stdout when stderr holds only white space, and `exit N` when the phone printed nothing
- CLI: started on a Python older than 3.11, `debloat_engine.py` and `bridge_server.py` say that they need Python 3.11 or newer. The engine showed a traceback and the bridge had no check
- CLI: `sync_version.py` and `generate_rules_dataset.py` write LF line endings on every system. On Windows git listed the written files as modified after a run
- CLI: `debloat.sh` and `run.sh`, started without arguments and without a terminal (cron, CI, `ssh` without `-t`), end with the usage message of the engine and exit code `2`. Before, they ended with `/dev/tty: No such device or address`
- CLI: `debloat.sh` uses a Python that was installed beside an older one in the same run. Before, that run ended with an error and only the next start worked
- CLI: `bash cli/bin/debloat.sh` starts when the shell profile exports a `CDPATH` that names a folder under which `cli/bin` is found, such as `.`. Before, the launcher ended with a `cd` error before it looked for Python
- CLI: `debloat.bat` clears `PSModulePath` for the Windows PowerShell that downloads the Python installer and checks its signature. Started from PowerShell 7.3 or newer, that PowerShell could fail to load the module of the signature check, and the launcher then ended with `Python 3.11 or newer could not be found or installed` after the download. Found by reading and not reproduced: no Windows with PowerShell 7 was at hand
- CLI: `debloat.bat` starts with a `PATH` that holds an entry in double quotes with a parenthesis in it, such as `"C:\Program Files (x86)\Tool"`. cmd.exe could end there with `... was unexpected at this time.` before the launcher started the engine, also when Python was installed. Found by reading and not reproduced
- CLI: `--serial` and `ANDROID_SERIAL` reach the device that adb lists under exactly that name, whatever its connection: also a phone that was paired by QR code (adb lists it under an mDNS name) and an emulator. Before, a name without a colon was searched for on USB only, and the run ended with `No Android devices detected via USB`, or with `USB device with serial '...' was not found` when another device was on a cable
- CLI: the file that `--report-json` writes names the phone that the reported change or restore was made on. Before, it named the phone that was connected when the run ended, which in the interactive menu can be another one
- CLI: a switch to Wi-Fi takes the address of the phone's Wi-Fi interface (`wlan`) from its routes. Before, the first address was taken, which with mobile data on can be that of the mobile network, and the connect then failed
- CLI: an adb chosen with `--adb-path` or `AI_PHONE_DEBLOATER_ADB_PATH` by a bare name or a relative path is the file that runs. `--adb-path adb` checked the `adb` of the working directory and then started the adb of the `PATH` on Linux and macOS (the bridge uses the same search)
- CLI: the usage errors of `--action` and `--reboot-check` name `--packages-from`, which both accept beside `--tier`, `--package` and `--pick`
- One-click commands: `bridge.sh` and `bridge.ps1` stop with a message when a bridge is already running on this computer, before they download anything or replace the installed files. Before, they opened a page whose token the running bridge refuses
- One-click commands: `bridge.sh` and `bridge.ps1` open the web app only after the launcher has found Python. No page opens when Python is missing and is not installed
- One-click commands: `bridge.sh` starts the program that opens the browser in the background, without input and output. Before, the bridge started only when that program returned, which for some is when the browser closes, and with `curl ... | bash` a program that reads its input could take the rest of the script
- One-click commands: `run.sh` says that neither `unzip` nor `python3` is installed. Before, it ended with `python3: command not found`
- One-click commands: `run.sh` and `bridge.sh` make their temporary folder inside `TMPDIR` on macOS too, and `bridge.sh` removes it at its end also when the name of that folder holds a quote, `$(` or a backquote
- One-click commands: `run.sh` and `bridge.sh` change nothing on the computer before the whole script has arrived. Before, a download of `run.sh` that broke off ran the lines that came, and could leave the install folder without the CLI
- One-click commands: `run.ps1` and `bridge.ps1` no longer close the PowerShell window when a step fails, so the error stays on the screen. They leave no variables and no changed `$ErrorActionPreference` behind in the session
- One-click commands: `run.ps1` and `bridge.ps1` delete their temporary download folder before the tool starts. It stayed behind when the window was closed while the tool ran
- Bridge: `GET /packages` lists package names only. A line of the phone's answer that holds anything else after `package:` is left out, as the CLI and the web app's USB mode leave it out
- Bridge: before a change, a package list that holds no valid package name is a failed read, as an empty list is, and nothing is changed. Before, such lines counted as packages: the snapshot recorded the package as not installed, and the change ran
- Bridge: a chosen adb that is not a file stops the start with one line. The bridge no longer runs another adb in its place
- Bridge: `--version`, the start line and `/health` report the version of the bridge's own install, not a `VERSION` file of the folder above the install folder or of the current folder
- Bridge: a port outside 1 to 65535 is refused with a message that says so (`--port 0` too), in `bridge_server.py --port` and in `debloat_engine.py --bridge --port`
- Bridge: the bridge no longer asks the system resolver for a host name at every start
- Bridge: a bridge that runs on after its terminal is closed, or after the program that read its output has ended, goes on answering: a log line that cannot be written is dropped. Before, such a line ended the request without an answer. An enable or a restore of several packages changed the first one and did not try the others, a disable or an uninstall changed nothing and left its snapshot file, and no error answer was sent. A bridge that was started without an error stream now sends its error answers too
- Web app: over USB, the phone's answer about the apps in use counts as complete only when it holds the exact line `@4`, which the question prints last, as in the CLI and the bridge. A line such as `@04` was taken for it before
- Web app: a screen reader hears the error of a Wi-Fi field or of the bridge token field where it was silent: half a second after the field is left with a wrong value, and after Enter in a field that is wrong
- Web app: the help of the bloat tile, of the "Bloat found" filter, of "Select the N shown" and of "Export CSV", and the reason for a switched-off Restore in the Snapshots dialog, are text on the page. They were tooltips only, which a keyboard or a touch screen does not show
- Web app: the copy button of a package row has "Copy" in its accessible name. It was the package name alone
- Site: the home page and its FAQ, the rule list pages, the footer, two guides, `llms.txt`, `llms-full.txt`, `pricing.md` and the share image say that a snapshot is saved by default before a change. They said before every change, which the CLI flag `--no-backup` makes false
- Site: a browser without the `:has()` selector (Chrome 99 to 104, Firefox 97 to 120) gets the dark theme when the system is dark. It kept the light theme. The header button still changes no colour of the page there
- Site: the package lists call a rule's `recommended_action` the "suggested action" and say that it is the rule file's note, which the CLI and the web app do not use: in Tiers 1 to 3 both disable unless you choose uninstall. The lists called it the recommended action. The sample rules on the home page show it for Tier 1 and Tier 2 and show no action for Tier 3
- Site: the home page says what the launcher does when Python is missing and that the CLI downloads platform-tools when adb is missing, and links to the two launcher scripts. It said that the launcher looks for Python and for ADB and tries to install them
- Rules: the validator refuses a `recommended_action` other than `disable` or `uninstall` (`never` in the protected file) and a `safe_to_remove` that is not `true` or `false`
- CI: the job Pipeline Summary was green when another job failed, was skipped or was cancelled. It now fails unless every job ended with success, so it can be the one required check of a branch rule
- CI: on the Windows leg a failing rule validation no longer passes. The step with the two test commands runs in bash, which stops at the first command that fails
- CI: the check for inline event handlers and style attributes in the built pages no longer misses `onClick=` or `STYLE=`, a tag that runs over two lines, or an attribute behind a `>` inside a value. One limit stays: inside the `<style>`, `<script>`, `<title>` or `<textarea>` of an inline `<svg>` or `<math>`, and behind a `<![CDATA[` that is not closed, the check still reads one line at a time
- Docs: the master prompt and the restore section of the README say that a snapshot is saved by default before a change. They said before every change, which `--no-backup` makes false
- Docs: `CONTRIBUTING.md` no longer says that CI runs every local check: CI runs neither the `--dry-run` call nor `bash -n`
- Docs: README, QUICKSTART, SECURITY, SAFETY_GUIDELINES and `CONTRIBUTING.md` say that the tool works on Android user 0 unless `--user N` names another user. Before, their statements about user 0 left out the flag that release 1.2.0 added
- Docs: QUICKSTART says to check "Always allow from this computer" only on a computer you trust. The wireless examples of the README pair the phone first and give `--wireless <IP>:<PORT>` an action. `CONTRIBUTING.md` gives branch commands that work in a fresh clone of a fork, and says what a rule change also needs

### Security

- CLI: on Windows only `adb.exe` is taken from the `PATH` folders, and only as that exact file. An `adb.bat` or `adb.cmd` there is no longer run, and neither is a file such as `adb.exe.bat`, which Python 3.12 or later took when `adb.exe` was missing. Windows runs such a file through `cmd.exe`, and the bridge passes values of a request to adb. Pass `--adb-path` for a wrapper script
- CLI: on Windows the search for adb, which the bridge shares, no longer looks in `C:\platform-tools` and `C:\Android\platform-tools`, folders that every local account can create, and no longer tries the Linux and macOS paths there. Name an adb in such a folder with the `PATH`, `AI_PHONE_DEBLOATER_ADB_PATH` or `--adb-path`
- CLI: the search for adb reads the `PATH` variable itself, and a missing `PATH` names no folder. Before, a run without that variable searched Python's default folders, which on Windows include `C:\bin`, a folder that every local account can create
- CLI: warnings, errors and `--verbose` debug lines show `?` for every character that is not printable, so what a phone or adb answers (the reason of a failed command, of a failed pairing or of a failed connect) cannot send escape sequences to the terminal. A line break stays. Until now the text of a failed command was printed as the phone gave it
- CLI: the name that a device announces on the network (mDNS) is shown with `?` in the place of each control character, in menu option `w`, in the connection wizard and in `--diagnostics`. Before, such a name could send escape sequences to the terminal
- CLI: control characters in a serial of the device list are shown as `?` and can no longer drive the terminal
- One-click commands: `run.sh` and `bridge.sh` unpack the download without `unzip` through `python3 -I` with the paths as arguments. A `zipfile.py` in the current folder is no longer loaded, and a quote in a path can no longer change the code
- Bridge: the lines that the bridge prints in its terminal show `?` for every character that is not printable. Many of them hold what a phone or adb said
- Bridge: HEAD and every other method that the bridge does not serve pass the `Host`, `Origin` and token checks and get a JSON error (`501`, code `not_implemented`) in place of the HTML page of `http.server`
- Site: every response carries `Strict-Transport-Security: max-age=31536000` (`web/public/_headers` for Cloudflare Pages, and `web/nginx.conf`)

## [1.4.0] - 2026-12-04

### Added

- CLI: package picker. Menu option `p` or `--pick` shows the phone's known bloat as a checklist grouped by tier. On a terminal it is full screen: the arrow keys move, Space toggles a package, `1`-`3` toggle a tier, `a`/`n` select all or none of the rows shown, `/` filters while you type (every package, including those without a rule), Enter confirms and `q` cancels. Keys that tick several packages act only on the rows shown, and a package ticked in a search stays in the list. Where key input is not possible (a pipe, `TERM=dumb`) or when `AI_PHONE_DEBLOATER_PICKER=line` is set, the picker takes typed commands instead: row numbers and ranges (`1,3,5-8`), `g1` for a group, `a`/`n`, `/text`. Critical packages are never listed. `--tier N` limits the list to one tier and `--action` skips the action question. The plan, confirmation, snapshot and `--dry-run` work as for `--package`
- CLI: menu option `9`, now "Pick packages to restore", lists the packages that are uninstalled or disabled for the user in the same picker, so a package can be brought back without typing its id. The chosen packages are listed and confirmed before anything changes
- CLI: `--export-csv [PATH]` writes the scan as CSV, one row per package with the device serial, model and Android release in the first columns. The file is UTF-8 with a byte order mark, like the web app's CSV export, so Excel reads it. It can be combined with `--export-json`. Cells that a spreadsheet would run as a formula are neutralised
- CLI: the menu's tier options ask whether to disable or uninstall; they could only disable before
- CLI: `--restore --package NAME` (repeatable) brings the named packages back without a snapshot: each one is installed again for the user if it was uninstalled, then enabled. With a snapshot, `--restore SNAPSHOT --package NAME` restores only those packages of it, and a name the snapshot does not hold is reported as failed. `--restore --pick` opens the checklist of menu option `9` from the command line
- CLI: `--packages-from FILE` (repeatable) adds the package names in a file to `--package`. The file is plain text with one name per line, where `#` starts a comment, or JSON with a `packages` list: a snapshot of the CLI, the bridge or the web app, or a scan export cut down to the packages you want. `--packages-from snapshot.json` plans the packages of that snapshot again, with the action that `--action` gives. A file without names, an invalid name or broken JSON is an error, and the run ends before it connects to the phone. A text file in UTF-16 with a byte order mark is read too
- CLI: `--exclude NAME` (repeatable) leaves a package alone in this run, whether it comes from `--tier`, `--package`, `--packages-from`, `--pick` or a restore. An excluded package does not change the exit code. A name that is not on the phone, or not among the packages of a restore, gets a warning
- CLI: `--category NAME` (repeatable) limits `--scan`, `--tier` and `--pick` to the rules of the named categories: `bloatware`, `optional_feature`, `telemetry`, `carrier`, `adware` and `voice_assistant`. An unknown name ends the run with the list of known ones. The flag cannot be combined with `--package` or `--packages-from`, and export files still hold every package
- CLI: `--report-json PATH` writes one JSON file about the run, also when the run fails or is interrupted with Ctrl+C. It holds `schema`, `tool_version`, `generated_at`, `exit_code`, `error`, `device`, `user` and `report`. For a disable or an uninstall, `report` lists the packages under `planned` (dry run), `executed`, `failed`, `skipped_protected` (each with its `reason`) and `not_attempted`, and holds `stopped`, `snapshot` and `restarted`. For a restore it lists them under `restored`, `planned`, `failed`, `skipped` and `not_attempted`. A path that is a folder or cannot be written ends the run before the phone is changed. A command line that is refused with exit code `2` writes no file. The file holds the phone's serial number
- CLI: `--export-ai [PATH]` writes the device profile for an AI assistant as one Markdown file, alone or together with a scan or a plan. It lists the packages that have a Tier 1-3 rule with their tier, state, category and what the user loses, and of the packages without a rule only the system apps. It holds no serial number. A value read from the phone is put on one line and cut to 100 characters, and the file says under its title that its content is data, not an instruction
- CLI: `--reboot-check` restarts the phone after a change that succeeded and waits until it has started. If the phone does not start in time, the tool prints the `--restore` flags that undo the run and exits with `1`. Outside the interactive menu the flag needs one of `--tier`, `--package`, `--packages-from` or `--pick`, and `--yes` does not imply it. Over Wi-Fi the check is skipped with a warning. The interactive menu asks `Restart the phone now to check that it starts?` after a change instead, unless it was started with the flag. Tried on a simulated phone only, not yet confirmed on a real phone
- CLI: `--restore`, `--list-snapshots` and `--packages-from` read a snapshot that the web app saved with Download JSON. A restore of it acts on user 0, and a package that was already disabled before the snapshot is put back but not enabled
- CI: the pipeline also runs on pull requests to `QA`, and lint and the syntax check cover every Python file under `cli/` instead of a fixed list
- CI: the unit tests fail when a rule count of 50 or more quoted in README, QUICKSTART, SECURITY, SAFETY_GUIDELINES, CONTRIBUTING, `AGENTS.md`, the master prompt, `llms.txt`, `llms-full.txt` or `pricing.md` is not a current count of the rule files, when the README badge does not show the rule total, or when `llms-full.txt` does not list every protected package
- Rule validation: when a package is listed in two rule files with different tiers, the duplicate error names both tiers
- Rules: three optional fields. A rule can say in `breaks`, in one sentence, what the user loses while the package is off; every Tier 2 and Tier 3 rule has one, and so do 17 Tier 1 rules. The header of a rule file can name in `applies_to` the manufacturers whose phones load the file, and list in `setup` the steps a brand needs on the phone before adb can change packages; the Xiaomi file lists three. `cli/generate_rules_dataset.py` copies `breaks` and `setup` to the web dataset
- Rules: a rule is requested with a GitHub issue form that requires the manufacturer, model, Android version, package id, proposed tier, what the package is, what breaks when it is off and a source. It replaces the Markdown template. A second form, "A package broke something", reports a package whose removal cost a feature
- Web app, Wi-Fi through the local bridge: besides QR pairing, pair with the six-digit pairing code (IP address, pairing port, code), connect to an already paired phone by IP address and connect port, and list the phones that adb's mDNS discovery finds. When QR or code pairing succeeds but the phone announces no connect port, the page asks for the connect port and finishes the connection
- Web app: when several devices are listed, the page shows a list to choose from instead of a browser prompt box; a single ready phone is opened automatically
- Web app: the bridge's session token can be pasted into a form on the page when the bridge asks for it
- Web app: the page explains that the browser may ask for permission before it can reach the bridge on this computer, and shows guidance when that access is blocked
- Web app: a run shows that it is in progress. Over WebUSB the status line counts the packages, and a Stop button ends the run after the package in progress. Through the bridge the page says that the bridge answers when all packages are done. The batch button reads "Running…" meanwhile. A package that failed says so on its row, with the reason, until the next run starts or the package lists are read again
- Web app: Import JSON in the Snapshots dialog also reads the snapshot files that the command-line tool and the local bridge save in `~/AiPhoneDebloater/backups/`. A snapshot of an Android user other than 0 is refused with the reason. A scan export is not taken for a snapshot
- Web app: "How to turn on USB debugging" offers the extra steps a brand needs, taken from the rule files (today for Xiaomi phones), and preselects the brand of the phone that was picked or connected. A browser on a phone or tablet gets a note that the tool runs on a computer
- Bridge: `POST /reconnect` (runs `adb reconnect offline`), `GET /mdns`, `POST /pair/code` (runs `adb pair`, then connects) and `POST /connect` (runs `adb connect`), behind the same `Host`, `Origin` and `X-Bridge-Token` checks as the other routes. `host` must be an IPv4 address, `port` an integer from 1 to 65535 and the code exactly six digits; the pairing code is not logged
- Bridge: `GET /devices` reports every adb state with `revision` and `boot_id`, and can hold the request until the list changes (`since`, `boot` and `wait` query parameters)
- Bridge: `GET /health` reports `api` and `capabilities`, and error responses carry a machine-readable `code` next to the `error` text
- Bridge: `GET /packages?view=system` lists the system apps (`pm list packages -s -u --user 0`). `GET /health` reports the capabilities `packages.system` and `execute.guards`. An older bridge answers the unknown view with every package and `"view": "all"`, so a client checks the capability or the `view` in the answer
- Site: `/skill.md` serves the master prompt as an installable agent skill: a front matter block with a name and a description, then the prompt unchanged. The home page and the footer link to it
- Docs: a root `AGENTS.md` points a coding agent at the master prompt for a debloat, and at CONTRIBUTING for work on the code

### Changed

- CLI: `--scan` lists the Tier 1-3 packages and counts the rest; add `--verbose` to list protected packages and packages without a rule as well. The exports still hold every package. `--tier` and `--package` print the tier counts and the plan, not the full listing. On a terminal a long description is cut at the window edge
- CLI: the interactive menu is grouped into Scan, Debloat, Restore and Connection, in two columns when the terminal is wide enough. The option keys are unchanged
- CLI: "Restore from a backup" in the menu uses the picker. Every package of the snapshot starts selected, so Enter restores all of it
- CLI: an uninstall runs only on system apps, the packages that `pm list packages -s` lists. Any other package is skipped with `Not a system app: an uninstall could not be undone by restore. Disable (freeze) it, or uninstall it on the phone.` and can still be disabled. Before, the tool also uninstalled an app the user had installed, which restore cannot bring back. When the phone lists no system app at all, an uninstall plan is refused. Not yet confirmed on a real phone
- CLI, bridge and web app: no uninstall on Android 7.1 or older. A phone that reports an SDK level below 26 has no `install-existing`, so an uninstall there could not be undone. The CLI and the bridge skip the packages of an uninstall with `This Android release cannot put an uninstalled app back (install-existing came with Android 8). Disable (freeze) it instead.` (a critical package, a package in use and a package that is not a system app keep their own reason), and the web app switches Uninstall off with this reason above the table. A disable is still done, and a phone that reports no SDK level is not refused. Not yet confirmed on a real phone
- CLI and bridge: a restore runs `cmd package install-existing` and no longer tries `pm install-existing` after it. No Android release has the command under `pm` without having it under `cmd package`
- CLI: before a disable or an uninstall, in a dry run too, the tool asks the phone which apps are its home screen, keyboard, phone app and SMS app. The questions name the Android user it acts on, except the one for the phone app, which is asked without a user. It skips them with the reason `In use as the phone's home screen.` (or `keyboard`, `phone app`, `SMS app`), also when they are not on the protected list. When the phone gives no complete answer, or an answer that names no app for any of the four, nothing is changed and the run ends with `Could not ask the phone which apps are in use (home screen, keyboard, phone app, SMS app). Nothing was changed.` Not yet confirmed on a real phone
- CLI: a run stops at the first package that shows the rest cannot be done: the phone is no longer reachable, or it refuses to uninstall system apps (`only root can delete system app`, reported for Android 17). It prints `Stopped:` with the reason and the number of packages that were not attempted; before, it tried every remaining package and each one failed. A restore stops in the same way when the phone is gone. When the phone refuses the first uninstall of a run, the snapshot of that run is removed, because there is nothing to undo. Ctrl+C during a run ends it with its summary, the remaining packages reported as not attempted, and exit code `130`. The refusal was produced on a simulated phone only, not on a phone with Android 17
- CLI: a package named with `--package` or `--packages-from` that the run skips as in use, as not a system app or because of the Android release makes the run end with exit code `1`, also in a dry run. A package left out with `--exclude` does not
- CLI: the plan and the confirmation list show under a package what the user loses, when its rule has a `breaks` sentence. The picker shows a description of the highlighted package under the list: what stops working without it, then what the package is. `/` also searches that text, the typed-command mode describes a row with `i 3`, and a package that is not a system app is marked `not a system app`
- CLI: each package in the `--export-json` file gains `app_name`, `system` (true for a system app), `category` and `breaks`, and a protected package carries its name and category too. The CSV export gains the columns `system`, `category` and `breaks`. Snapshots of the CLI and the bridge record the `action` (`disable` or `uninstall`), and `--list-snapshots` shows it
- CLI: menu option `6` writes the same Markdown file as `--export-ai`. Before, it wrote a JSON scan export, which holds the serial number, and a Markdown table of every package
- CLI: `--quiet` no longer hides warnings. They go to stderr, like errors. Most warnings say that the run does less than was asked, for example that a package was skipped or that no snapshot is written
- CLI: flags must be written in full. A shortened flag such as `--list` for `--list-snapshots` or `--dry` for `--dry-run` is refused, where it was completed before; `--export` stays valid for `--export-json`. `--restore` refuses `--no-backup`, which it ignored
- CLI: the refusal of critical packages that `--package` or `--packages-from` names (`Refusing critical (Tier 4) package(s): ...`) lists at most five of them by name and counts the rest, as in `and 3 more`. It printed every name with its description before
- CLI: a restore prints `restore: NAME` for a package it brought back and `restore FAILED: NAME` with the reason for one that failed. The lines read `Restored: NAME` and `Restore FAILED: NAME` before. A package that a snapshot restore leaves out because it was not installed before the change is named in `Was not installed before the change, skipped: NAME`; it was only counted as skipped before
- Bridge: starts the adb server in the background when it launches
- Bridge: `POST /execute` with mode `apply` makes the same checks as the CLI before a disable or an uninstall. A package in use as home screen, keyboard, phone app or SMS app gets the status `skipped_protected` with the reason in `output`. For an uninstall, a package that is not a system app gets the same status. So does a package the phone does not have, because the bridge does not check that a package exists. Without an answer from the phone nothing is changed and the request fails with `502`, or `504` when the list of system apps timed out: `cannot tell which apps are in use, nothing changed: ...` or `cannot tell which packages are system apps, nothing changed: ...`. A dry run asks neither question, and its `output` now reads `dry-run (planned; apply asks the phone and may still skip it)`. Not yet confirmed on a real phone
- Bridge: `/execute` and `/restore` stop at the first package that shows the rest cannot be done: the phone is no longer reachable, or it refuses to uninstall system apps (reported for Android 17). The packages after it get the new status `not_attempted` with the output `Not attempted: the run stopped.`, and the answer carries `stopped`, the reason as one sentence. When the phone refuses the first uninstall of a request, the snapshot of that request is removed
- Rules: the protected list grows from 89 to 142 packages. New on it are 33 stock home screen, keyboard, phone, SMS and contacts packages of Samsung, Xiaomi and POCO, Google Pixel, OnePlus, Oppo, Vivo, Motorola, Huawei and Honor, Transsion and AOSP; not every brand has all five kinds on the list. Also new are the Google-named package installer, permission controller, network stack, documents UI, cell broadcast receiver and media provider, the AOSP permission controller, seven time zone packages of Android, Samsung and Motorola, Samsung Payment Services (`com.samsung.android.kgclient`), MIUI Security with its core and its permission manager, Xiaomi Find Device, and `com.vzw.apnlib`, which was a Tier 1 rule. SwiftKey, a third-party keyboard that some brands preload, is not on the list; the check for apps in use covers whichever keyboard is in use
- Rules: 17 rules move to a higher tier. Tier 1 to Tier 2: `com.xiaomi.joyose`, `com.vivo.game`, `com.oplus.cosa`, `com.heytap.mcs`, `com.coloros.assistantscreen`, `com.samsung.android.smartcallprovider`, `com.motorola.motosignature.app`, `com.amazon.venezia`, `com.android.bookmarkprovider`, `com.verizon.mips.services` and `com.sprint.ms.smf.services`. Tier 1 to Tier 3: `com.sec.android.diagmonagent` and `com.coloros.pictorial`. Tier 2 to Tier 3: `com.google.android.apps.turbo`, `com.sec.android.app.samsungapps`, `com.samsung.android.app.routines` and `com.vivo.imanager`. The rule set now has 403 entries: 182 Tier 1, 72 Tier 2, 7 Tier 3 and 142 protected. It had 352: 196, 66, 1 and 89
- Rules: 20 rules change category. 15 of them leave `telemetry` for `optional_feature`, `bloatware` or `voice_assistant`, because the package is a feature or an app, for example Device Health Services, COSA Game Acceleration, Knox Attestation Service, Huawei Push Service and Samsung Members. 14 rules get a corrected name: `com.bsb.hike` is Hike Messenger, `com.google.android.apps.subscriptions.red` is Google One and `com.vcast.mediamanager` is Verizon Cloud, for example
- Rules: OnePlus, Oppo and Realme phones load both `oneplus-oxygenos.json` and `bbk-oppo-vivo-realme.json`, and Honor phones load `huawei-emui.json`. Before, a OnePlus phone got only the first file, an Oppo or Realme phone only the second, and an Honor phone the universal rules only
- Rule validation: `validate_rules.py` checks more. A package id must be a valid package name. Every entry needs a `description`, and `name` and `description` are printable text on one line. A rule's `category` must be one of the six. A protected entry must not have a `tier`. A Tier 2 or Tier 3 rule needs a `breaks` sentence, and a `breaks` value is one printable sentence of at most 140 characters that ends with a period. `applies_to` and `setup` are non-empty lists of strings without repeats, and an `applies_to` entry is one lowercase word other than `redmi`, `poco` and `iqoo`. A protected entry whose `package` is not text is reported; before, a list or an object there ended the validator with a traceback, and a number passed
- Web app: Uninstall is offered for system apps only. The page reads the list of system apps with the other package lists. A package that is not on it carries the tag "Not a system app", and its Uninstall button is switched off with the reason. A batch Uninstall leaves such packages out, and the confirmation says how many. When the list cannot be read, Uninstall is not offered at all and a note above the table says why
- Web app, WebUSB: before a Freeze or an Uninstall the page asks the phone which apps are its home screen, keyboard, phone app and SMS app, and skips them. Without a complete answer nothing is changed. A run stops when the phone refuses to uninstall system apps (reported for Android 17) or no longer answers, and the packages after that are reported as not attempted. A package whose command got no answer reads `No answer from the phone (...). It may or may not have been changed.` The page made none of these checks over WebUSB before. Not yet confirmed on a real phone
- Web app, local bridge: Freeze and Uninstall need a bridge of this version. Through a bridge that does not report `execute.guards` both are switched off and Restore stays, because an older bridge turns off whatever it is told to, the home screen in use included. The messages about a bridge that is too old now say how to update it: stop the running bridge, then run the one-click command again
- Web app, local bridge: the package lists are read again when the phone is back, when the bridge was started again and after a run that ended with an error. When that read fails, the log says so and tells the user to connect again
- Web app: a row's Freeze or Uninstall is switched off when it would change nothing: Freeze on a package that is disabled or uninstalled, Uninstall on one that is uninstalled. A run of several packages leaves such packages out, and the confirmation says how many and why. Restore stays available on every row
- Web app: in the Snapshots dialog, Restore also puts back a package that was already disabled before the snapshot, without enabling it, as the CLI's `--restore` does with the same file. Before, it left such a package alone, so one that the run had uninstalled stayed uninstalled. Android can bring such a package back enabled, so the page reads the package lists again after such a restore. On Android 7.1 or older, which has no command that puts a package back, such a package is left as it is and the log says how many
- Web app: the package table lists Tier 1, Tier 2 and Tier 3 first, then the packages without a rule, then Tier 4. The packages without a rule came first before. A phone opens on the new filter "Bloat found", which shows the Tier 1 to 3 packages that are still enabled, or on "All" when the phone cannot say which packages are installed. The bloat tile of the device panel is a button that applies this filter and clears the others. After an action on a row that then leaves the list, the keyboard focus goes to the row that follows, not to the start of the table. In the Snapshots dialog the focus stays on its button, or goes to Close, when the phone leaves or comes back
- Web app: "Select the Tier 1 packages shown" is replaced by "Select the N shown". It takes the rows shown that the chosen action would change, one tier at a time: Tier 1, or Tier 2 or Tier 3 while that tier's filter is chosen. It never takes a package without a rule or a Tier 4 package
- Web app: the summary of a run says "stopped" when the run ended early, counts the packages that were skipped and those that were not attempted, and gives the reasons. The confirmation dialog shows under a package what the user loses, when its rule has a `breaks` sentence
- Web app, WebUSB: when the USB connection ends, the phone stays open with its rows and its selection, and Freeze, Uninstall and Restore are switched off. When the same phone is plugged in again, the page opens it without the browser's device picker, reads its package lists again and resumes. It runs nothing by itself. Before, a lost connection closed the phone, and the selection was gone. A command that was waiting for an answer when the connection ended now ends with an error instead of staying pending. Not yet confirmed on a real phone
- Site: the home page, the FAQ, `/oems` and the brand pages describe the new checks (uninstall only for system apps, apps in use skipped, early stop), name the kinds of stock apps that are now protected, and say which rule files load for which manufacturer. The tier descriptions no longer speak of Tier 3 as one rule. On `/oems` the protected rows are labelled "Critical list" instead of "Core system"
- Site: nine of the ten guides follow the rule changes. They name the Tier 3 rules of their brand or say that Tier 3 selects nothing there, list moved rules under their new tier, call a stock app protected only where it is, and say that OnePlus, Oppo and Realme phones load two brand files
- Site: `llms.txt`, `llms-full.txt` and `pricing.md` carry the current rule counts and link `/skill.md`. `llms-full.txt` also describes the new flags and checks and lists every protected package
- Site: the build accepts any number of Tier 3 rules, where it stopped unless there was exactly one. It now stops when a rule that a page names as an example of a tier is no longer in that tier, and the message names the package
- Site: the social share image (`og-image`) carries no rule counts. It showed 352 rules and 89 protected packages, numbers that go stale with every rule change; its three tiles now read "Curated rules in three safety tiers", "Protected core system packages" and "Snapshot before every change"
- Site: the dark theme follows the system setting in the style sheet alone, so a visitor without JavaScript whose system is dark gets the dark theme; the page was always light there. The header button pins the other scheme in `<meta name="color-scheme">`, and a second click goes back to the system setting, where it pinned the scheme of that moment before. The button is named for what a click does: "Switch to dark theme" or "Switch to light theme". The dark theme needs a browser that knows the `:has()` selector (Chrome 105, Firefox 121, Safari 15.4); an older one keeps the light theme
- Docs: the master prompt (`prompt/master-prompt.md`, served at `/prompt.md`) follows the new checks. It tells the agent to report a package the engine skipped or a run it stopped, and not to retry it or get around it with raw adb. Step 2 reads the scan fields `app_name`, `system`, `category` and `breaks`. Step 3 plans with `--exclude` and `--category`. Step 4 runs with `--report-json`, explains its keys and the exit codes, and lists how each safety check shows in the report. Step 5 adds `--restore --package`. Raw ADB mode makes the checks for system apps and apps in use by hand. The chat-only path plans from the AI profile of menu option `6`, and for a plan by hand it asks only for the manufacturer, the model, the Android version and the list of system apps, not for the serial number or the full package list
- Docs: README, QUICKSTART, SAFETY_GUIDELINES, SECURITY and CONTRIBUTING describe the tool as it is now: the current rule counts, which rule files load for which brand, the new flags and checks, the exit codes, and the rule fields `breaks`, `applies_to` and `setup` with what the validator checks. QUICKSTART no longer carries a second, older prompt: three lines send the assistant to `/prompt.md` and repeat the `PROCEED` rule. The bug report template asks for the output of `--scan` without `--verbose`, which would add the serial number and every app on the phone

### Removed

- Rules: the Tier 2 rule for `com.huawei.sysappcontrol`, because nobody could say what turning the package off does
- CLI: the `installed_any_user` field of the `--export-json` file. It was `true` for every package
- Docs: the root `pricing.md`. The site serves `web/public/pricing.md` at `/pricing.md`, and nothing read the root copy

### Fixed

- Web app, local bridge: a phone that was not already attached and authorized when the page listed devices was never picked up. After you choose the bridge (the connect button or `/app?bridge=1`), the page now waits for the bridge to start (up to about 90 seconds when opened by the launcher) and keeps the device list up to date without a reload. A phone still showing "Allow USB debugging?" is listed with instructions and connects once you tap Allow. Offline phones, phones without USB permissions (Linux udev rules) and phones in recovery, sideload or bootloader mode each get their own guidance; offline and unauthorized phones have a Retry button. Nothing is sent to 127.0.0.1 before you choose the bridge
- Web app, local bridge: when the phone or the bridge is lost during a session, the page says so, switches off Freeze, Uninstall and Restore, keeps the package selection and resumes when the same phone is back. It never starts or repeats an operation by itself
- Web app: a phone that lists no packages is not opened, over WebUSB or through the local bridge. The page shows `The phone did not list its packages. If it was just restarted, wait until it has started.` Before, the phone was opened with an empty package table
- QR pairing: a cancel that arrived while the phone was being discovered could still go on to pair the phone; pairing now stops there
- CLI: `--restore` no longer ends with a Python traceback when a snapshot file has a `device` entry that is not an object. One such file in the backups folder also stopped `--restore` without a snapshot name. The file is now read as a snapshot of an unknown device
- CLI: `--restore --dry-run` printed `Restored:` for each package and counted it as restored, although nothing was changed. It now prints `Would restore` only and reports the packages as planned
- CLI: `--restore` refuses a file that is no snapshot. A scan export from `--export-json` was taken for one: the restore brought back every package the scan listed and enabled those that were enabled at scan time, whatever had been disabled or uninstalled since. It now ends with `Not a snapshot file (a scan export records no change to undo)`. A snapshot that lists no package ends with an error instead of `0 restored` and exit code `0`, and a snapshot whose `user` is `true` or a fraction is refused instead of being read as another user
- CLI: a run ends before any change when the phone's package lists no longer hold the planned packages at the moment the snapshot is written (`the phone's package lists no longer match the plan`). Before, a list that came back cut short went into the snapshot, the planned packages were recorded as not installed, and a later restore skipped them
- CLI: an empty value for `--wireless`, `--serial`, `--adb-path`, `--manufacturer`, `--restore`, `--export-json` or `--export-csv`, as an unset shell variable leaves it, is an error. It counted as "flag not given" before: `--wireless ""` went on with the phone on the cable, and `--export-json ""` wrote no file. A failed `--wireless` connection is reported once, where the message repeated its first words
- CLI: a phone that reports no manufacturer gets the universal rules only, with a warning that names `--manufacturer`. It got the rules of every brand before
- CLI: `--diagnostics` asks whether to export its report only at a terminal. Run by a script or an AI agent, whose stdin is an open pipe, it waited for that answer and did not end
- CLI: `debloat.sh` and `debloat.bat` start the engine in the folder they were called from, so a relative path in an argument such as `--export-json scan.json` means the file there. They changed to the tool's folder first. The change to `debloat.bat` was not run on Windows
- Bridge: `/execute` with mode `apply` writes no snapshot when no package of the request is left to change, for example when every package is critical. It wrote a snapshot that lists no package before, and the CLI's `--restore` took it for the newest snapshot of the phone. `--restore` without a snapshot name passes over such a file that an older bridge left in the backups folder, and so does Enter in menu option `8`
- Bridge: `/execute` writes no snapshot and changes nothing when a package list comes back without a package of the request that the phone then lists by name (`the phone's list came back without NAME`). Before, such a list went into the snapshot: the package was recorded as not installed or as disabled, and a restore skipped it or did not enable it
- Bridge and web app: a package list that the phone could not give is no longer read as an empty list. `GET /packages` answers with an error when `pm list packages` prints an error text with exit code 0, and the page does not open a phone whose list of disabled packages, or any list asked through the bridge, could not be read. Before, the table showed such a phone without disabled packages. Over WebUSB a line of an error text is no longer taken for a package name
- Web app: a Restore on Android 7.1 or older sends `pm enable` only. It also sent `cmd package install-existing`, which such a phone does not have, and reported the package as failed although it was enabled. Not run on such a phone
- Web app: a text selection that starts in the confirmation dialog or the Snapshots dialog and ends outside it no longer closes the dialog. A click outside still closes it
- Web app: while a confirmation is open, and until the answer to it has been handled, a request for another change is dropped. A second click that the browser handled in the moment after a press on the confirm button could open the confirmation for another package. The answer already given then started the change of that other package, which nobody had confirmed, and the confirmed one did not run. Seen in tests only: with both clicks sent at once, and with a double-click while the page was busy
- Web app: the second click of a double-click on a row's Freeze, Uninstall or Restore button no longer answers the confirmation. In some window sizes the confirm button comes up under the pointer, and the change then started before anyone could read the dialog. A click or a tap on the confirm button in the first half second after the dialog opens is now ignored, and the dialog stays open. The keyboard is not held back. Not checked with a screen reader
- Web app, screen readers: when the Snapshots dialog was closed and opened again before the browser had reported the closing, the messages of that dialog were not announced until it was closed and opened once more. Seen in tests only, as the region left outside the open dialog: with both steps sent at once, and with a double-click on the dimmed Snapshots button while the page was busy. Not checked with a screen reader
- Web app, screen readers: a message that repeats, such as a second "Copied the command.", is announced again; VoiceOver stayed silent on it. The copy buttons of the site do the same
- Web app, screen readers: Firefox and Safari no longer report an empty Wi-Fi field as invalid before anything is typed. The fields carry `aria-invalid="false"` until a check fails
- Site, forced colours (Windows contrast themes): the chosen tier filter of the web app has a thick border, and the bar that marks the current page in the header is drawn in the system's link colour. The filter looked like the unchosen ones there, and the bar was not drawn
- Site, screen readers: the separators that the style sheet draws (the `/` of the breadcrumb, the dot in a tier badge and in the rule table on a phone) have an empty text alternative, so they are not read
- Bridge: `/execute` with the action `enable` writes no snapshot. The snapshot it wrote recorded the packages as disabled, so restoring it changed nothing, and the CLI's `--restore` took it for the newest snapshot of the phone
- One-click commands (`run.sh`, `run.ps1`, `bridge.sh`, `bridge.ps1`): an update keeps the `backups` folder inside the install folder (`~/.ai-phone-debloater/backups`). An older version saved its snapshots there and the engine still restores from them, but every run of a one-click command deleted the folder with the rest of the old install. The PowerShell scripts were not run
- Docs: README no longer states outcomes that the project does not measure or control. The RAM and battery figures, "100% reversible" and the Knox, warranty and Play Integrity statements are replaced by what the tool does

### Security

- CLI: a property that the phone reports, such as the model and the manufacturer, loses its control characters where it is read: the `Connected:` line, the connection menus, the titles of the pick lists and the exports show `?` in their place. So does what a snapshot file says, where snapshots are listed or restored. A `pm list packages` line that is not one valid package name is dropped. Before, a model name could send escape sequences to the terminal, and a line that was no package name was listed and exported as one. The text of a failed command is still printed as the phone gave it
- Site: the Content-Security-Policy enforces Trusted Types (`require-trusted-types-for 'script'`). A script that gives a string to `innerHTML`, `document.write` or a similar sink fails in a browser that knows the directive. No script of the site does that, and the directive keeps it so
- Site: `Cross-Origin-Opener-Policy: same-origin-allow-popups` and `Permissions-Policy: camera=(), geolocation=(), microphone=()` are sent with every response (`web/public/_headers`, `web/nginx.conf`). A page of another site that opens this one keeps no handle to its window. In a browser that applies `Permissions-Policy` (Chromium browsers; Firefox and Safari ignore the header) the three features, which no page uses, are off

## [1.3.0] - 2026-11-23

### Added

- Web app: device panel with phone art, connection state and live stats (device, Android version, connection, serial, packages, enabled, disabled, uninstalled, bloat found by tier, protected, selected, last snapshot). Unknown values show a dash
- A page per brand at `/oems/<brand>` with that brand's rules grouped by tier, how to apply them and the matching guide, plus `/oems/critical` listing the protected packages and why they are never changed
- `/oems` shows each rule's description, filters by brand and tier, and a filtered view has a linkable URL
- `/rss.xml` feed for the guides; sitemap `lastmod` for blog URLs
- Light/dark theme toggle, skip link, visible keyboard focus and a web manifest with app icons
- Structured data on every page from one graph (Organization, WebSite, SoftwareApplication, FAQPage, Dataset, BlogPosting, BreadcrumbList), and a CI step that fails on invalid JSON-LD
- Copy buttons on the CLI commands of each brand page; RSS feed discovery link on every indexable page
- Web app: deleting a snapshot asks for confirmation, and a note explains that the tool needs JavaScript when it is turned off

### Changed

- Site redesigned on one shared layout and design system that keeps the earlier look (deep navy dark theme, emerald gradient headline, rounded cards with soft shadows, glass navbar, window-style code blocks): fluid type and spacing from 320px to 2560px, light and dark, self-hosted Inter and JetBrains Mono (no request to Google Fonts)
- Home page rebuilt: new heading and product definition, five-step "How it works", three ways to use it with copy buttons, per-brand rule table, "How to undo a change"; FAQ and its structured data come from one source
- Guides are Markdown files in a content collection; tables, lists and code render as real HTML, and tier counts and package tables are generated from the rule set
- All ten guides rewritten against the rule set
- Web app rebuilt on the shared layout: package list becomes cards on narrow screens, activity log and batch bar share one dock, Snapshots is a modal dialog, package status "Installed" is shown as "Enabled"
- `llms.txt` follows the llms.txt convention with links to every page and guide; `robots.txt` reduced to one allow-all group plus the sitemap
- Social share image redrawn
- URLs no longer redirect: pages are built as flat files, so `/app`, `/oems`, `/blog` and guides answer directly instead of redirecting to a trailing slash
- `/_astro/*` assets are served with long-lived immutable caching
- Web app: the dry-run/live mode switch is removed. Every batch and per-package action opens a confirmation dialog that names the action, device and packages, and runs only after it is confirmed. Dry run remains a CLI feature (`--dry-run`)
- Web app: the batch button names the action and count ("Freeze 3 selected") and is disabled when nothing is selected, and while a snapshot restore runs
- Web app: the activity log keeps the newest 800 lines; the CSV export uses the same status words as the table (Enabled, Disabled, Uninstalled)
- Tier badges read "Tier 1: Safe" to screen readers and in copied text
- The master prompt and the wireless guide use the product's and the pairing button's current names

### Fixed

- Home page structured data was invalid JSON and was ignored by search engines
- Guides no longer contain invented tier tables and counts, unmeasured RAM and battery figures, "tested on" lists, the false "enable OEM unlocking" step, or advice to remove the Samsung keyboard, messages app, launcher and a critical package
- Unmeasured performance figures and absolute guarantees removed from the site, `llms.txt`, `llms-full.txt`, `pricing.md`, the share image and six rule descriptions
- `/oems` counts are computed from the rule set (cards now sum to the total and Huawei is listed); features and brands with no rule were removed
- FAQ structured data now matches the visible FAQ
- Huawei rule file used a lower-case manufacturer name
- QR pairing connects only through the phone's `_adb-tls-connect` port. It no longer picks a legacy `_adb._tcp` entry on port 5555, which failed with "target machine actively refused it"
- QR pairing recognises a phone that adb already auto-connected under its mDNS name, retries the connect step for up to 30 seconds while the port appears, and ignores pairing services whose name does not contain the session name
- The "connect port not announced" pairing error gives steps that apply to both the web app and the CLI
- Missing spaces between words and links or numbers on several pages (HTML whitespace compression setting)
- Commands in running text no longer break after a hyphen; in tables they stay on one line and the table scrolls
- Links and keyboard focus no longer land under the sticky header
- With enlarged text, the header, code captions, wide tables and the web app's status line stay inside the page
- With reduced motion, switching theme on the full package list no longer stalls
- Web app: importing a file that is not a snapshot shows a plain message instead of a parser error
- `llms-full.txt` no longer states Knox or Play Integrity outcomes that the project does not check
- README and home page FAQ no longer say debloating never affects OTA updates: the Tier 3 Transsion updater rule stops them. The README CI badge now shows the real workflow status, and the documented one-liners use `curl -fsSL`

## [1.2.0] - 2026-11-22

### Added

- CLI: `--package NAME` (repeatable) limits the plan to named packages; critical packages are refused with a non-zero exit
- CLI: `--restore` with no value restores the newest snapshot of the connected phone; `--list-snapshots` lists snapshots newest first without a device
- CLI: `--user N` targets another Android user, such as a work profile; snapshots record the user and restore uses it (old snapshots restore user 0)
- CLI: `--bridge` accepts `--allow-origin URL` (repeatable) and forwards it to the bridge
- CLI: the plan and confirmation list show the app name beside each package id
- Web app: in bridge mode, "Pair over Wi-Fi (QR)" pairs and connects an Android 11+ phone by scanning a QR code. The bridge gains token-protected `POST /pair/qr`, `GET /pair/status` and `POST /pair/cancel`, which reuse the CLI's QR pairing code
- Web app: the live-run confirmation lists each package with its app name
- Web app: "Export CSV" downloads the currently filtered package list, with spreadsheet formula injection neutralised
- `.github/dependabot.yml` opens update PRs for the SHA-pinned GitHub Actions

### Security

- Every page ships a Content-Security-Policy: hash-based scripts and styles, no `unsafe-inline` or `unsafe-eval`, connections limited to the site and the local bridge at `http://127.0.0.1:53123`. Inline `onclick`/`onload` handlers and `style` attributes were replaced, and CI fails if built HTML contains one
- `frame-ancestors 'none'`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff` and `Referrer-Policy: strict-origin-when-cross-origin` are set in `web/public/_headers` and `web/nginx.conf`
- Local bridge requires a per-session token (`X-Bridge-Token`) on every route except `GET /health`. The one-liner scripts generate it and pass it to the web app in the URL fragment; a bridge started by hand prints the URL to open
- Engine no longer picks up `adb` from the current working directory unless it is passed with `--adb-path` or `AI_PHONE_DEBLOATER_ADB_PATH`
- All GitHub Actions are pinned to full commit SHAs; the release job token is reduced to `contents: write` and the workflow no longer pushes to `main`
- Local bridge no longer loses its Tier 4 guard in the one-liner install layout: rules are resolved relative to the script, and the bridge refuses to start if the critical list is empty
- Local bridge now rejects requests from unknown origins. `Access-Control-Allow-Origin: *` is replaced by an allowlist (`https://debloater.rovoxia.com`, plus origins opted into with `--allow-origin URL`, for example `http://localhost:4321` for local web development), the `Host` header must be loopback (blocks DNS rebinding), and `POST` requires `Content-Type: application/json`
- Package-name validation in the engine and bridge uses `fullmatch`, so a name with a trailing newline can no longer bypass the critical list
- Removed the unauthenticated bridge `POST /shutdown` route and the `--host` flag; the bridge always binds `127.0.0.1`
- Web app derives its Tier 4 set from `rules-dataset.json` instead of a hand-copied list that had drifted from `critical-do-not-touch.json` by 44 packages in each direction
- Removed the `/api/adb` dev endpoint, which ran arbitrary `adb shell` commands from a query parameter
- `debloat.bat` runs the downloaded Python installer only if it carries a valid Authenticode signature from the Python Software Foundation, and checks its exit code
- `adb` and `rules/` are no longer loaded from the current working directory
- `VERSION` is validated with a strict SemVer `fullmatch`, and `release.yml` passes the tag to shell steps through `env` instead of inline interpolation
- Installer one-liners use `curl -fsSL`, so an HTTP error page is no longer handed to `unzip`

### Fixed

- Web app: dismissing the confirm dialog by its backdrop left a stale handler that ran the previous package set on the next "Apply live"; the dialog is now a native `<dialog>` with a single close path
- Web app: per-row Freeze/Uninstall in Live mode now asks for confirmation
- Web app: command success is decided by exit code and output, so `Failure [not installed for 0]` is no longer reported as success
- Web app: a live run aborts if its snapshot cannot be saved, and results are written to the correct snapshot
- Web app: packages uninstalled for user 0 show as "Uninstalled"; restore reinstalls then enables, and leaves packages that were disabled before the snapshot alone
- Web app: `?bridge=1` waits up to 20 seconds for the bridge; busy USB interface, unplugged device and multiple bridge devices are handled
- `bridge.sh` aborted on start with `BRIDGE_PORT: unbound variable`; `bridge.ps1` threw in `finally` and hid the bridge output
- Bridge one-liners start through the launcher, so `adb` is downloaded when missing
- `run.sh` no longer leaks its temp directory; served scripts no longer contain a literal CR/LF
- Launchers require Python 3.11+ (the code already did) and report it clearly; `debloat.bat` works from a folder whose name contains `)`
- Missing `adb` now gives a one-line error instead of a traceback
- Every `adb` timeout and missing-binary error in the connection layer raised `AttributeError`
- Reconnect no longer connects to other phones found over mDNS; QR pairing no longer falls back to a different phone or matches an address by substring
- `is_same_physical_device` returned true for two different phones of the same model
- Diagnostics reported "ADB not installed" when `adb` was on `PATH`, and aborted when mDNS discovery failed
- Bridge: URL-encoded serials (wireless devices) are decoded; malformed bodies return `400`; a failed snapshot aborts the apply; critical packages can be enabled and restored; error responses are logged
- Engine refuses to plan or apply changes when the critical list cannot be loaded
- Web app: the batch run button is no longer hidden behind the collapsed terminal drawer on `/app`, and the drawer now expands
- Mobile menu backdrop covers the screen, so tapping outside the menu closes it
- Reconnecting to a remembered phone, or switching from USB to Wi-Fi, no longer saves a different phone found at the same address to `known_devices.json` or leaves it active; the wrong phone is disconnected
- The legacy snapshot folder resolves beside `src/` in both the repository and the installed layout (was `~/cli/backups` when installed)
- Bridge finds `adb.exe` on `PATH` on Windows with Python 3.11
- Bridge reads the request body before rejecting a `POST`, so the client sees the `403`/`415`/`401` instead of a connection reset on Windows
- `bridge.sh` no longer stops when `python3` is missing (the launcher installs it), reports clearly when neither `unzip` nor `python3` can extract the download, and quotes the temp directory in its cleanup trap
- Rules: Transsion categories `ad`, `browser` and `theme_store` normalised to `adware`, `bloatware` and `optional_feature`; the critical `com.android.calendar` entry no longer duplicates the calendar provider's name and description
- Tier 1/2/3 descriptions in README, QUICKSTART, CONTRIBUTING, `llms.txt`, `llms-full.txt`, the master prompt and the home page now match the rule data (Tier 3 is only the Transsion OTA updater; stock dialer, contacts, SMS, keyboards and launchers are Tier 4)
- Unknown paths return a real 404 in `nginx.conf`; sitemap lists all pages
- Home page sample table, README, SAFETY_GUIDELINES, SECURITY, pricing, `llms.txt` and the master prompt corrected to match the code (Python version, flags, rule counts, tier examples, restore commands)

### Changed

- Bridge listens only on the requested port and exits with a clear message if it is in use (the web app only ever used 53123); `--strict-port` is accepted and ignored
- Bridge `GET /packages` accepts `view=installed`
- `validate_rules.py`, `generate_rules_dataset.py` and `astro.config.mjs` no longer rewrite version files. After editing `VERSION`, run `python cli/sync_version.py`; CI now fails on drift
- Remembered devices are stored in `~/AiPhoneDebloater/known_devices.json`, which survives reinstall (the old registry is not migrated)
- Unit tests run with `python -m unittest discover -s cli/tests` in CI and `test_all.bat`, so new test files run automatically
- A GitHub release is created only when `VERSION` changes on `main` (or by manual dispatch), with generated notes. The workflow no longer appends commit lists to this file; add entries under `[Unreleased]` by hand
- Master prompt (`prompt/master-prompt.md`, served at `/prompt.md`) rewritten for AI agents: classification comes from the engine's JSON scan, the new `--package`, `--restore` and `--list-snapshots` flags are used, approval must come from the user in chat, stop conditions and exit codes are stated, and the plan report no longer asks for invented RAM or battery figures
- CI pins ruff to 0.17.6
- `sync_version.py` also writes and checks the root version in `web/package-lock.json`
- Removed unused helpers from the connection layer (ADB client, device registry, connection manager, wireless handler, `DeviceState`)
- Contributors target the `QA` branch (CONTRIBUTING)

### Removed

- Launcher modes `dump-rules` and `apply-rules`, which called a script that is not in the repository
- Newsletter form and `/api/newsletter`, which never worked on the static site
- Hand-written `/sitemap.xml`; use `/sitemap-index.xml`

## [1.1.1] - 2026-11-10

### Added

- Single-Source-of-Truth (SSOT) versioning architecture centered on root `VERSION`
- Dedicated standard-library `cli/sync_version.py` utility with `--check` verification gate
- Comprehensive SSOT test suite (`cli/tests/test_version_ssot.py`) validating SemVer formatting and multi-manifest consistency
- Added `sync-version` and `check-version` npm scripts in `web/package.json`
- Automatic version sync hooks in `cli/generate_rules_dataset.py`, `cli/tests/validate_rules.py`, and `web/astro.config.mjs`
- `ReusableThreadingHTTPServer` socket reuse (`allow_reuse_address`) and graceful signal termination in `cli/src/bridge_server.py`

### Changed

- Python CLI engine (`debloat_engine.py`) and Local ADB Bridge (`bridge_server.py`) resolve application version dynamically from root `VERSION`
- Centralized web components (`Navbar`, `Footer`, `404`, `index.astro`) to consume `SITE_VERSION` from `web/src/lib/version.ts`
- Added `--port`, `--host`, and `--strict-port` command line arguments to `bridge_server.py`

### Fixed

- Robust compile-time version injection via Vite define (`__SITE_VERSION__`) in `astro.config.mjs`
- Fixed stale `v1.0.0` header badge in Cloudflare Pages build sandbox caused by runtime relative path resolution

## [1.1.0] - 2026-11-10

### Added

- In-browser WebApp Workspace at `/app` (`web/src/pages/app.astro`) with direct WebUSB ADB connection via `@yume-chan/adb`
- Universal 1-click Local ADB Bridge for cross-browser support (Firefox, Safari, driver-locked environments):
  - Windows: `irm https://debloater.rovoxia.com/bridge.ps1 | iex`
  - macOS / Linux: `curl -sSL https://debloater.rovoxia.com/bridge.sh | bash`
- Standalone Python standard library bridge server (`cli/src/bridge_server.py`) on `127.0.0.1:53123`
- Defense-in-depth enforcement of 89 Tier 4 critical packages across browser UI, WebADB client, and bridge server
- Pre-mutation snapshot backups with JSON export, import, and 1-click restore
- Interactive execution drawer, dry-run simulation mode, and search filters

## [1.0.1] - 2026-11-10

### Added

- Social media Open Graph poster (`og-image.png` & `og-image.jpg`)
- AI search discovery files (`llms.txt`, `llms-full.txt`, `robots.txt`, `pricing.md`)
- Supported OEMs package matrix sync (352 rules)

## [1.0.0] - 2026-11-03

### Added

- Initial public release of AI-Phone-Debloater
- Cross-platform CLI (`debloat.bat` / `debloat.sh`) with Python/ADB auto-bootstrap
- 10 curated OEM rule databases (324 packages) + critical core blacklist (89 packages)
- 4 safety tiers (Safe/Advanced/Extreme/Critical-hard-blocked)
- User-0 preservation architecture (`pm disable-user`, `pm uninstall -k`)
- Automatic snapshot backups (`~/AiPhoneDebloater/backups/`)
- Interactive TUI dashboard with wireless ADB + QR pairing (Android 11+)
- Astro + Tailwind web dashboard with rule explorer, OEM directory, FAQ
- Zero-Git runners (`run.sh` / `run.ps1`) for one-line installation
- Connection subsystem test suite (28 tests covering QR pairing, mDNS, ADB client, security validation)
- Security vulnerability scanning (Gitleaks)

### Fixed

- TTY stdin detection for `curl ... | bash` launches (redirects to `/dev/tty`)
- Critical package count corrected: 89 unique Tier 4 packages (was 64+61=125)
- Total rule count corrected: 324 packages across 10 OEM rule files (was 320+)
- `debloat.sh` now execs `--interactive </dev/tty` when piped and TTY available
- Zero-Git runner `run.sh.ts` redirects stdin from `/dev/tty` for interactive menu

### Security

- Non-destructive ADB commands only (no root, no `rm -rf /data`)
- Critical packages hard-blocked against all removal attempts
- Input validation on all package names and ADB endpoints
- Shell injection prevention in wireless connection handlers
- Gitleaks secret scanning in CI
