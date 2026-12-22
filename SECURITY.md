# Security Policy

## Supported Versions

AI-Phone-Debloater is an open-source Android debloating utility. Security updates apply to the latest release branch.

| Version | Supported |
|---------|-----------|
| 1.5.x   | :white_check_mark: |
| < 1.5   | :x: |

## Reporting a Vulnerability

AI-Phone-Debloater does not expose network services by default. The optional local WebApp bridge (`python cli/src/bridge_server.py` or `debloat_engine.py --bridge`) listens only on 127.0.0.1 (port 53123 by default) and only accepts browser requests from https://debloater.rovoxia.com or origins you pass with `--allow-origin` (localhost origins are not trusted by default). Every route except `GET /health` also requires a per-session token in the `X-Bridge-Token` header; requests without it get `401`. A request with a method other than GET, POST or OPTIONS must pass the same checks and then gets `501` (`not_implemented`). The one-click scripts (`bridge.sh` / `bridge.ps1`) generate a fresh random token per run, pass it to the bridge in `AIPD_BRIDGE_TOKEN`, and open `https://debloater.rovoxia.com/app?bridge=1#token=<token>`; the token is in the URL fragment, which browsers do not send to servers, and the web app moves it to `sessionStorage` and removes it from the address bar. A bridge started by hand generates a token and prints the URL to open. Treat that URL as a password for the session. `bridge.sh` hands the URL to the browser opener of the system (`xdg-open`, `open` or `start`) as an argument, so the token stands on a command line. Where other accounts of the computer can read the command lines of running processes, as on Linux by default, a person who is logged in at the same time can read the token there and use the bridge with it. A custom `AIPD_BRIDGE_TOKEN` must be at least 16 characters from `A-Z a-z 0-9 . _ ~ -`. It operates locally on your machine via ADB commands issued to your own Android device. After `--switch-transport wireless` (menu option `s`) the phone accepts adb over Wi-Fi on TCP port `5555` until it restarts.

Besides listing devices and packages, freezing, uninstalling and restoring packages, and Wi-Fi QR pairing, a caller that holds the session token can make the bridge run `adb pair` (`POST /pair/code`) and `adb connect` (`POST /connect`) against an IPv4 address and port it supplies, and `adb reconnect offline` (`POST /reconnect`), which affects every tool that uses the same adb server. `GET /mdns` reports what adb's mDNS discovery sees. The bridge accepts only an IPv4 address, a port from 1 to 65535 and a six-digit pairing code, and does not log the pairing code. The full route list is in the docstring at the top of `cli/src/bridge_server.py`.

If you believe you've found a security issue (for example, a rules-file injection risk, unsafe package-removal bypass, or hard-coded credential exposure), please:

1. **Do not** open a public GitHub issue.
2. Email the maintainer at the address listed in the repository profile or contact the organization at https://rovoxia.com.
3. Include: affected version, Android version/OEM skin, ADB commands involved, and steps to reproduce.

We will acknowledge receipt within 3 business days and provide an initial assessment within 7 business days.

## Safety Architecture (Defense in Depth)

- **Rootless execution only** — operates on one Android user (user 0 unless you pass `--user N` to the CLI) via `pm disable-user` / `pm uninstall -k`. Never modifies `/system`, never requires root or an unlocked bootloader.
- **Critical blacklist** — the core system packages (SystemUI, Telephony, Keystore, package installer, etc.) and the stock home screen, phone and SMS apps and each brand's own keyboard, all listed in `cli/rules/critical-do-not-touch.json`, are permanently blocked in code and cannot be disabled or uninstalled by any flag, argument, or AI prompt.
- **In-use check** — before a disable or an uninstall the engine and the bridge ask the phone which app is its home screen, keyboard, phone app and SMS app, and skip those. Over WebUSB the web app asks the phone itself. If the phone gives no full answer, none of them changes anything.
- **Uninstall limited to system apps** — a package that `pm list packages -s` does not list is not uninstalled, because restore could not bring it back.
- **Early stop** — a run stops when the phone is no longer reachable or refuses to uninstall system apps; the remaining packages are reported as not attempted.
- **Restart check** — with `--reboot-check` the engine restarts the phone after a change and waits until it has started; if it does not, it prints how to restore.
- **Automatic JSON snapshots** — timestamped backup of package state before every disable or uninstall (unless `--no-backup` is passed); 1-click rollback via `--restore`.
- **Tiered rules** — 4 safety tiers (Tier 1 safe → Tier 4 critical), never exceeded without explicit user confirmation.
- **Bridge gate** — loopback `Host` check, web-origin allowlist and per-session token on the local bridge.
- **No pip dependencies** — Python standard library only, reducing supply-chain surface. When a command needs adb and none is found, the CLI and the bridge download Google's Android platform-tools from `dl.google.com` over HTTPS and run the adb from it. The download has no pinned version and no checksum; the only check is that `adb version` runs. It happens only when `AI_PHONE_DEBLOATER_FETCH_ADB` is `1`: the launchers set that unless the variable is already set, and `0` forbids the download. The bridge downloads only at its start, never for a request. Without Python 3.11 or newer, the launchers install it only after a yes: `debloat.bat` downloads the Python installer from `python.org` and runs it only when it carries a valid signature of the Python Software Foundation, and `debloat.sh` runs the install command of the system's package manager that it shows.

The in-use check, the uninstall limit, the early stop and the restart check were tried on a simulated phone only: they are not yet confirmed on a real phone.

## Disclaimer

AI-Phone-Debloater is provided under the MIT License "as is," without warranty. Modifying system packages carries inherent risk. Always back up important data before running Tier 2 or Tier 3 debloating.
